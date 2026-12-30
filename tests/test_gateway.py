from __future__ import annotations

import base64
import pathlib
import socket
import sys
import tempfile
import threading
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server import gateway
from server.config import Config
from server.protocol import crypto, ptypes, wire
from server.store.store import Store


class GatewayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.store = Store.open(cls._tmp.name)
        cls.account = cls.store.login_or_create("gwuser", "pw123")
        assert cls.account is not None
        cls.config = Config.load(ROOT / "config.json")
        cls._orig_random = gateway._random_bytes
        cls.server_rand_key = b"\x11" * 8
        gateway._random_bytes = lambda n: cls.server_rand_key
        cls.server = gateway.GatewayServer(cls.config, "127.0.0.1:0", cls.store)
        cls.server.start()
        cls.host, cls.port = cls.server.address
        cls.initial_vector = gateway._load_initial_vector()

    @classmethod
    def tearDownClass(cls) -> None:
        gateway._random_bytes = cls._orig_random
        cls.server.shutdown()
        cls.store.close()
        cls._tmp.cleanup()

    def _send_frame(self, sock, cmd_id: int, head_obj, body_obj, vector: bytes | None) -> None:
        head = ptypes.encode(head_obj)
        body = bytearray(ptypes.encode(body_obj))
        if vector is not None and body:
            wire.xor_body(body, vector)
        sock.sendall(wire.encode_frame(cmd_id, head, bytes(body)))

    def _recv_frame(self, reader):
        frame = wire.receive_frame(reader)
        return frame

    def _parse_response(self, frame, vector: bytes):
        head = ptypes.decode("PacketHead", frame.head)
        plain = bytes(wire.xor_bytes(frame.body, vector))
        return head, plain

    def test_handshake_and_login_chain(self) -> None:
        sock = socket.create_connection((self.host, self.port), timeout=5)
        reader = sock.makefile("rb")
        try:
            client_rand_key = b"\x22" * 8
            encrypted_client_key = base64.b64encode(
                crypto.encrypt_for_server(client_rand_key)
            )
            token_req = ptypes.make(
                "PlayerGetTokenCsReq",
                account_uid=str(self.account.uid).encode(),
                token=self.account.token.encode(),
                client_rand_key=encrypted_client_key,
            )
            self._send_frame(
                sock,
                ptypes.get_cmd_id("PlayerGetTokenCsReq"),
                ptypes.make("PacketHead"),
                token_req,
                self.initial_vector,
            )
            frame = self._recv_frame(reader)
            self.assertEqual(frame.cmd_id, ptypes.get_cmd_id("PlayerGetTokenScRsp"))
            head, plain = self._parse_response(frame, self.initial_vector)
            self.assertEqual(head.packet_id, 0)
            self.assertEqual(head.ack_packet_id, 0)
            rsp = ptypes.decode("PlayerGetTokenScRsp", plain)
            self.assertEqual(rsp.retcode, 0)
            self.assertEqual(rsp.uid, self.account.uid)
            expected_ct, expected_sign = crypto.encrypt_and_sign(self.server_rand_key)
            self.assertEqual(rsp.server_rand_key, expected_ct.encode())
            self.assertEqual(rsp.sign, expected_sign.encode())

            rand_key = crypto.derive_rand_key(client_rand_key, self.server_rand_key)
            vector = crypto.get_decrypt_vector(rand_key)

            # PlayerLoginCsReq
            self._send_frame(
                sock,
                ptypes.get_cmd_id("PlayerLoginCsReq"),
                ptypes.make("PacketHead", packet_id=77),
                ptypes.make("PlayerLoginCsReq"),
                vector,
            )
            frame = self._recv_frame(reader)
            self.assertEqual(frame.cmd_id, ptypes.get_cmd_id("PlayerLoginScRsp"))
            head, plain = self._parse_response(frame, vector)
            self.assertEqual(head.packet_id, 0)
            self.assertEqual(head.ack_packet_id, 77)
            rsp = ptypes.decode("PlayerLoginScRsp", plain)
            self.assertEqual(rsp.retcode, 0)

            # GetSelfBasicInfoCsReq
            self._send_frame(
                sock,
                ptypes.get_cmd_id("GetSelfBasicInfoCsReq"),
                ptypes.make("PacketHead", packet_id=78),
                ptypes.make("GetSelfBasicInfoCsReq"),
                vector,
            )
            frame = self._recv_frame(reader)
            self.assertEqual(frame.cmd_id, ptypes.get_cmd_id("GetSelfBasicInfoScRsp"))
            head, plain = self._parse_response(frame, vector)
            self.assertEqual(head.packet_id, 1)
            self.assertEqual(head.ack_packet_id, 78)
            rsp = ptypes.decode("GetSelfBasicInfoScRsp", plain)
            self.assertEqual(rsp.retcode, 0)
            info = rsp.self_basic_info
            self.assertEqual(info.nick_name, b"xeondev")
            self.assertEqual(info.level, 60)
            self.assertEqual(info.control_avatar_id, 2011)

            # GetServerTimestampCsReq
            self._send_frame(
                sock,
                ptypes.get_cmd_id("GetServerTimestampCsReq"),
                ptypes.make("PacketHead", packet_id=79),
                ptypes.make("GetServerTimestampCsReq"),
                vector,
            )
            frame = self._recv_frame(reader)
            head, plain = self._parse_response(frame, vector)
            self.assertEqual(head.packet_id, 2)
            self.assertEqual(head.ack_packet_id, 79)
            rsp = ptypes.decode("GetServerTimestampScRsp", plain)
            now_ms = int(time.time() * 1000)
            self.assertLess(abs(rsp.timestamp - now_ms), 10_000)
            self.assertEqual(rsp.utc_offset, 3)

            # unhandled cmd -> DummyScRsp（请求 packet_id != 0）
            self._send_frame(
                sock,
                9999,
                ptypes.make("PacketHead", packet_id=80),
                ptypes.make("DummyScRsp"),
                vector,
            )
            frame = self._recv_frame(reader)
            self.assertEqual(frame.cmd_id, ptypes.get_cmd_id("DummyScRsp"))
            head, plain = self._parse_response(frame, vector)
            self.assertEqual(head.packet_id, 3)
            self.assertEqual(head.ack_packet_id, 80)
            rsp = ptypes.decode("DummyScRsp", plain)
            self.assertEqual(rsp.retcode, 0)

            # KeepAliveNotify -> no response; 用后续命令确认连接仍可用
            self._send_frame(
                sock,
                ptypes.get_cmd_id("KeepAliveNotify"),
                ptypes.make("PacketHead", packet_id=81),
                ptypes.make("KeepAliveNotify"),
                vector,
            )
            self._send_frame(
                sock,
                ptypes.get_cmd_id("GetServerTimestampCsReq"),
                ptypes.make("PacketHead", packet_id=82),
                ptypes.make("GetServerTimestampCsReq"),
                vector,
            )
            frame = self._recv_frame(reader)
            head, _ = self._parse_response(frame, vector)
            self.assertEqual(head.packet_id, 4)
            self.assertEqual(head.ack_packet_id, 82)
        finally:
            try:
                reader.close()
            except OSError:
                pass
            sock.close()

    def test_bad_token_rejected(self) -> None:
        sock = socket.create_connection((self.host, self.port), timeout=5)
        reader = sock.makefile("rb")
        try:
            req = ptypes.make(
                "PlayerGetTokenCsReq",
                account_uid=str(self.account.uid).encode(),
                token=b"badtoken",
                client_rand_key=base64.b64encode(
                    crypto.encrypt_for_server(b"\x33" * 8)
                ),
            )
            self._send_frame(
                sock,
                ptypes.get_cmd_id("PlayerGetTokenCsReq"),
                ptypes.make("PacketHead"),
                req,
                self.initial_vector,
            )
            sock.settimeout(2.0)
            data = sock.recv(1)
            self.assertEqual(data, b"")
        finally:
            reader.close()
            sock.close()


if __name__ == "__main__":
    unittest.main()

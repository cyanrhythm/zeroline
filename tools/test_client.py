#!/usr/bin/env python3
"""最小协议测试客户端（P0/P1）。

流程：query_dispatch / query_gateway / loadConfig → appLoginByPassword →
Gateway PlayerGetToken 握手 →（可选）PlayerLogin 等命令。

由于握手响应里的 server_rand_key 由固定的 client 公钥加密，普通测试客户端
没有 client 私钥，默认验证到握手响应结构为止；若你在测试中用固定随机源
启动服务端，可用 --server-rand-key-hex 继续发命令。
"""
from __future__ import annotations

import argparse
import base64
import http.client
import json
import os
import pathlib
import socket
import sys
from typing import Any, Sequence

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server.paths import generated_path
from server.protocol import crypto, ptypes, wire


def _http_json(
    host: str,
    port: int,
    method: str,
    path: str,
    obj: dict[str, Any] | None = None,
    timeout: float = 5.0,
) -> tuple[int, bytes]:
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        body = None if obj is None else json.dumps(obj).encode("utf-8")
        headers = {"Content-Type": "application/json"} if body is not None else {}
        conn.request(method, path, body=body, headers=headers)
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


class TestClient:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.host = args.host
        self.http_port = args.http_port
        self.gate_port = args.gate_port
        self.uid: int | None = None
        self.token: str | None = None

    def check_http(self) -> None:
        status, data = _http_json(
            self.host,
            self.http_port,
            "GET",
            f"/query_dispatch?version={self.args.version}",
        )
        if status != 200:
            raise RuntimeError(f"query_dispatch HTTP {status}")
        dispatch = json.loads(data)
        print(f"[http] dispatch retcode={dispatch.get('retcode')}")
        status, data = _http_json(
            self.host,
            self.http_port,
            "GET",
            f"/query_gateway?version={self.args.version}",
        )
        if status != 200:
            raise RuntimeError(f"query_gateway HTTP {status}")
        gateway = json.loads(data)
        content = base64.b64decode(gateway["content"])
        if len(content) == 0 or len(content) % 128 != 0:
            raise RuntimeError("bad query_gateway content length")
        print(
            f"[http] gateway content={len(content)}B sign={len(gateway['sign'])}B"
        )
        status, data = _http_json(
            self.host,
            self.http_port,
            "GET",
            "/nap_global/mdk/shield/api/loadConfig",
        )
        if status != 200 or json.loads(data).get("retcode") != 0:
            raise RuntimeError("loadConfig failed")
        print("[http] loadConfig ok")

    def login(self) -> None:
        account_b64 = base64.b64encode(
            crypto.encrypt_for_server(self.args.account.encode("utf-8"))
        ).decode("ascii")
        password_b64 = base64.b64encode(
            crypto.encrypt_for_server(self.args.password.encode("utf-8"))
        ).decode("ascii")
        status, data = _http_json(
            self.host,
            self.http_port,
            "POST",
            "/nap_global/account/ma-passport/api/appLoginByPassword",
            {"account": account_b64, "password": password_b64},
        )
        if status != 200:
            raise RuntimeError(f"login HTTP {status}")
        obj = json.loads(data)
        if obj.get("retcode") != 0:
            raise RuntimeError(f"login retcode={obj.get('retcode')}")
        self.uid = int(obj["data"]["user_info"]["aid"])
        self.token = obj["data"]["token"]["token"]
        print(f"[http] login ok uid={self.uid} token_len={len(self.token)}")
        status, data = _http_json(
            self.host,
            self.http_port,
            "POST",
            "/nap_global/account/ma-passport/token/verifySToken",
            {"mid": str(self.uid), "stoken": self.token},
        )
        if status != 200 or json.loads(data).get("retcode") != 0:
            raise RuntimeError("verifySToken failed")
        print("[http] verifySToken ok")

    def _send(
        self,
        sock: socket.socket,
        cmd_id: int,
        head: ptypes.Message,
        body: ptypes.Message,
        vector: bytes,
    ) -> None:
        body_raw = bytearray(ptypes.encode(body))
        if body_raw:
            wire.xor_body(body_raw, vector)
        sock.sendall(
            wire.encode_frame(cmd_id, ptypes.encode(head), bytes(body_raw))
        )

    def handshake(self, sock: socket.socket, reader: Any) -> bytes | None:
        assert self.uid is not None and self.token is not None
        initial_vector = generated_path("encryption", "initial_vector.bin").read_bytes()
        client_rand_key = os.urandom(crypto.RANDOM_KEY_SIZE)
        req = ptypes.make(
            "PlayerGetTokenCsReq",
            account_uid=str(self.uid).encode("utf-8"),
            token=self.token.encode("utf-8"),
            client_rand_key=base64.b64encode(
                crypto.encrypt_for_server(client_rand_key)
            ),
        )
        self._send(
            sock,
            ptypes.get_cmd_id("PlayerGetTokenCsReq"),
            ptypes.make("PacketHead"),
            req,
            initial_vector,
        )
        frame = wire.receive_frame(reader)
        if frame.cmd_id != ptypes.get_cmd_id("PlayerGetTokenScRsp"):
            raise RuntimeError(f"unexpected handshake rsp cmd={frame.cmd_id}")
        head = ptypes.decode("PacketHead", frame.head)
        plain = bytes(wire.xor_bytes(frame.body, initial_vector))
        rsp = ptypes.decode("PlayerGetTokenScRsp", plain)
        if rsp.retcode != 0:
            raise RuntimeError(f"PlayerGetToken retcode={rsp.retcode}")
        if rsp.uid != self.uid:
            raise RuntimeError(f"uid mismatch: {rsp.uid} != {self.uid}")
        print(
            f"[gateway] handshake ok uid={rsp.uid} "
            f"server_rand_key_b64={len(rsp.server_rand_key)}B "
            f"sign={len(rsp.sign)}B head=({head.packet_id},{head.ack_packet_id})"
        )
        if self.args.server_rand_key_hex:
            server_rand_key = bytes.fromhex(self.args.server_rand_key_hex)
            if len(server_rand_key) != crypto.RANDOM_KEY_SIZE:
                raise RuntimeError("--server-rand-key-hex must be 8 bytes")
            rand_key = crypto.derive_rand_key(client_rand_key, server_rand_key)
            return crypto.get_decrypt_vector(rand_key)
        return None

    def _request(
        self,
        sock: socket.socket,
        reader: Any,
        vector: bytes,
        packet_id: int,
        request: ptypes.Message,
    ) -> ptypes.Message:
        cmd_id = ptypes.get_cmd_id(request.type_name)
        if cmd_id is None:
            raise RuntimeError(f"no cmd_id for {request.type_name}")
        self._send(
            sock,
            cmd_id,
            ptypes.make("PacketHead", packet_id=packet_id),
            request,
            vector,
        )
        if request.type_name.endswith("Notify"):
            raise RuntimeError("notify expects no response")
        frame = wire.receive_frame(reader)
        response_name = request.type_name[: -len("CsReq")] + "ScRsp"
        plain = bytes(wire.xor_bytes(frame.body, vector))
        head = ptypes.decode("PacketHead", frame.head)
        if head.ack_packet_id != packet_id:
            raise RuntimeError(
                f"ack mismatch: got {head.ack_packet_id} expected {packet_id}"
            )
        return ptypes.decode(response_name, plain)

    def run_commands(
        self,
        sock: socket.socket,
        reader: Any,
        vector: bytes,
    ) -> None:
        login_rsp = self._request(
            sock,
            reader,
            vector,
            1,
            ptypes.make("PlayerLoginCsReq"),
        )
        print(f"[gateway] PlayerLogin retcode={getattr(login_rsp, 'retcode', 0)}")
        info_rsp = self._request(
            sock,
            reader,
            vector,
            2,
            ptypes.make("GetSelfBasicInfoCsReq"),
        )
        info = info_rsp.self_basic_info
        print(
            f"[gateway] GetSelfBasicInfo nick={info.nick_name!r} "
            f"level={info.level} avatar={info.control_avatar_id}"
        )
        ts_rsp = self._request(
            sock,
            reader,
            vector,
            3,
            ptypes.make("GetServerTimestampCsReq"),
        )
        print(
            f"[gateway] GetServerTimestamp ts={ts_rsp.timestamp} "
            f"utc_offset={ts_rsp.utc_offset}"
        )

    def run(self) -> int:
        self.check_http()
        self.login()
        sock = socket.create_connection((self.host, self.gate_port), timeout=5)
        reader = sock.makefile("rb")
        try:
            vector = self.handshake(sock, reader)
            if vector is not None:
                self.run_commands(sock, reader, vector)
        finally:
            try:
                reader.close()
            except OSError:
                pass
            sock.close()
        print("[done] test_client finished successfully")
        return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--http-port", type=int, default=12401)
    parser.add_argument("--gate-port", type=int, default=20501)
    parser.add_argument("--account", default="test")
    parser.add_argument("--password", default="test")
    parser.add_argument("--version", default="CNPRODWin3.4.0")
    parser.add_argument(
        "--server-rand-key-hex",
        default=None,
        help="8-byte hex server_rand_key (only for deterministic test servers)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return TestClient(args).run()
    except Exception as exc:
        print(f"test_client failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

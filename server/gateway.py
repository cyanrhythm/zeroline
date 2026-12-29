"""Gateway TCP 服务：握手、帧循环与命令分发（对应 zinni src/main/gateway.zig）。"""
from __future__ import annotations

import json
import logging
import os
import random
import socket
import threading
import time
from typing import Any

from server.config import Config
from server.game.player import Player
from server.game.storage import Storage, add_random_equipment
from server.game.temporaries import Temporaries
from server.handlers import execute
from server.net_util import parse_host_port
from server.paths import generated_path
from server.protocol import crypto, ptypes, wire
from server.session import Session, SessionTime, Sink
from server.store.store import Store

GATE_DEFAULT_ADDRESS = "127.0.0.1:20501"
FIRST_COMMAND_NAME = "PlayerGetTokenCsReq"
FIRST_RESPONSE_NAME = "PlayerGetTokenScRsp"

_log = logging.getLogger("zeroline.gateway")

# 测试可替换（例如固定 server_rand_key）
_random_bytes = os.urandom


def _load_initial_vector() -> bytes:
    return generated_path("encryption", "initial_vector.bin").read_bytes()


class GatewayServer:
    def __init__(
        self,
        config: Config,
        address: str = GATE_DEFAULT_ADDRESS,
        store: Store | None = None,
    ) -> None:
        self.config = config
        self.host, self.port = parse_host_port(address)
        if store is None:
            raise ValueError("GatewayServer requires a Store")
        self.store = store
        self._initial_vector = _load_initial_vector()
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.bound_port: int | None = None

    @property
    def address(self) -> tuple[str, int]:
        if self._sock is not None:
            return self._sock.getsockname()[:2]
        return self.host, self.port

    def _bind(self) -> None:
        if self._sock is not None:
            return
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.host, self.port))
        sock.listen(64)
        sock.settimeout(0.5)
        self._sock = sock
        self.bound_port = int(sock.getsockname()[1])

    def start(self) -> None:
        self._bind()
        self._thread = threading.Thread(
            target=self._accept_loop, name="zeroline-gateway", daemon=True
        )
        self._thread.start()

    def serve_forever(self) -> None:
        self._bind()
        self._accept_loop()

    def _accept_loop(self) -> None:
        assert self._sock is not None
        _log.info("gateway is listening at tcp://%s:%d", *self.address)
        while not self._stop.is_set():
            try:
                conn, addr = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(
                target=self._handle_connection,
                args=(conn, addr),
                name=f"zeroline-gw-{addr}",
                daemon=True,
            ).start()

    def shutdown(self) -> None:
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=2.0)
            self._thread = None

    def _handle_connection(self, conn: socket.socket, addr: Any) -> None:
        try:
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self._serve_connection(conn, addr)
        except (ConnectionError, OSError):
            _log.debug("connection from %s closed: %s", addr, "socket error")
        except Exception:
            _log.exception("failed to serve client from %s", addr)
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _serve_connection(self, conn: socket.socket, addr: Any) -> None:
        _log.info("new client from %s", addr)
        reader = conn.makefile("rb")
        try:
            try:
                first_frame = wire.receive_frame(reader)
            except EOFError:
                return
            if first_frame.cmd_id != ptypes.get_cmd_id(FIRST_COMMAND_NAME):
                _log.debug(
                    "unexpected first cmd %d from %s", first_frame.cmd_id, addr
                )
                return
            body = wire.xor_bytes(first_frame.body, self._initial_vector)
            request = ptypes.decode(FIRST_COMMAND_NAME, bytes(body))
            client_rand_key = crypto.decrypt_base64_block(request.client_rand_key)
            if client_rand_key is None or len(client_rand_key) != crypto.RANDOM_KEY_SIZE:
                _log.debug("failed to decrypt client_rand_key from %s", addr)
                return
            try:
                uid = int(request.account_uid.decode("ascii"))
            except (UnicodeDecodeError, ValueError):
                _log.debug("invalid account_uid from %s", addr)
                return
            account = self.store.verify_token(uid, request.token)
            if account is None:
                _log.debug("token verification failed for %s", addr)
                return
            server_rand_key = _random_bytes(crypto.RANDOM_KEY_SIZE)
            cipher_b64, sign_b64 = crypto.encrypt_and_sign(server_rand_key)
            rsp = ptypes.make(
                FIRST_RESPONSE_NAME,
                uid=account.uid,
                server_rand_key=cipher_b64,
                sign=sign_b64,
            )
            head = ptypes.encode(ptypes.make("PacketHead"))
            rsp_body = bytearray(ptypes.encode(rsp))
            wire.xor_body(rsp_body, self._initial_vector)
            conn.sendall(
                wire.encode_frame(
                    ptypes.get_cmd_id(FIRST_RESPONSE_NAME),
                    head,
                    bytes(rsp_body),
                )
            )
            rand_key = crypto.derive_rand_key(client_rand_key, server_rand_key)
            decrypt_vector = crypto.get_decrypt_vector(rand_key)
            storage = self._load_or_create_storage(account.uid)
            self._command_loop(conn, reader, decrypt_vector, account, storage)
        finally:
            try:
                reader.close()
            except OSError:
                pass
            _log.info("client from %s disconnected", addr)

    def _load_or_create_storage(self, uid: int) -> Storage:
        raw = self.store.load_player_data(uid)
        if raw is not None:
            try:
                return Storage.from_dict(json.loads(raw))
            except (ValueError, KeyError, TypeError):
                _log.exception("failed to parse stored player data for uid %d", uid)
        storage = Storage.init_defaults()
        rng = random.Random(int(time.time() * 1000))
        add_random_equipment(storage, rng, 500)
        self._save_storage(uid, storage)
        return storage

    def _save_storage(self, uid: int, storage: Storage) -> None:
        self.store.save_player_data(
            uid,
            json.dumps(storage.to_dict(), ensure_ascii=False, separators=(",", ":")),
        )

    def _command_loop(
        self,
        conn: socket.socket,
        reader: Any,
        decrypt_vector: bytes,
        account: Any,
        player_storage: Storage,
    ) -> None:
        counter = [0]
        temporaries = Temporaries()
        while not self._stop.is_set():
            try:
                frame = wire.receive_frame(reader)
            except EOFError:
                return
            except wire.WireError as exc:
                _log.debug("bad frame from %s: %s", account.uid, exc)
                return
            try:
                head = ptypes.decode("PacketHead", frame.head)
                plain_body = bytes(wire.xor_bytes(frame.body, decrypt_vector))
                command = wire.Frame(frame.cmd_id, frame.head, plain_body)
                request_name = ptypes.request_message_name(frame.cmd_id)
                if request_name is None:
                    request_name = f"Unknown_{frame.cmd_id}"
                _log.debug("C->S cmd=%d %s", frame.cmd_id, request_name)
                player = Player(player_storage, temporaries)
                sink = Sink(
                    decrypt_vector, counter, int(getattr(head, "packet_id", 0))
                )
                session = Session(
                    self.config,
                    player,
                    command,
                    SessionTime(int(time.time() * 1000)),
                    sink,
                    request_name,
                )
                execute(session)
                if player.needs_save:
                    self._save_storage(account.uid, player_storage)
                output = sink.written()
                if output:
                    conn.sendall(output)
            except (ConnectionError, OSError):
                return
            except Exception:
                _log.exception("failed to handle cmd %d", frame.cmd_id)
                return


def handle_connection(connection: Any, config: Config, store: Store | None) -> None:
    """兼容占位函数（实际由 GatewayServer 处理连接）。"""
    raise NotImplementedError("use GatewayServer")


__all__ = [
    "FIRST_COMMAND_NAME",
    "FIRST_RESPONSE_NAME",
    "GATE_DEFAULT_ADDRESS",
    "GatewayServer",
]

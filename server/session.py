"""Session / Sink / notify 链（对应 zinni src/session.zig）。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from server.protocol import features, ptypes, wire

if TYPE_CHECKING:
    from server.config import Config
    from server.game.player import Player


class Sink:
    """一轮请求的响应/通知缓冲区。

    - 响应帧 packet_id = counter++，ack_packet_id = 请求的 packet_id；
    - 通知帧 ack_packet_id = 0；
    - 帧体与 decrypt_vector 循环 XOR 后按序拼接。
    """

    def __init__(
        self,
        decrypt_vector: bytes,
        packet_id_counter: list[int],
        ack_packet_id: int,
    ) -> None:
        self.decrypt_vector = decrypt_vector
        self.packet_id_counter = packet_id_counter
        self.ack_packet_id = ack_packet_id
        self._buffer = bytearray()

    def _append(self, message: ptypes.Message, ack_packet_id: int) -> None:
        pid = self.packet_id_counter[0] & 0xFFFFFFFF
        self.packet_id_counter[0] = (pid + 1) & 0xFFFFFFFF
        cmd_id = ptypes.get_cmd_id(message.type_name)
        if cmd_id is None:
            raise ValueError(f"message {message.type_name} has no cmd_id")
        head = ptypes.encode(
            ptypes.make("PacketHead", packet_id=pid, ack_packet_id=ack_packet_id)
        )
        body = bytearray(ptypes.encode(message))
        wire.xor_body(body, self.decrypt_vector)
        self._buffer += wire.encode_frame(cmd_id, head, bytes(body))

    def respond(self, message: ptypes.Message) -> None:
        self._append(message, self.ack_packet_id)

    def notify(self, message: ptypes.Message) -> None:
        self._append(message, 0)

    def respond_minimal(self, message_name: str, retcode: int) -> None:
        retcode = int(retcode)
        if ptypes.has_message(message_name) and any(
            f["name"] == "retcode" for f in ptypes.get_message_schema(message_name)["fields"]
        ):
            message = ptypes.make(message_name, retcode=retcode)
        else:
            message = ptypes.make("DummyScRsp", retcode=retcode)
        self.respond(message)

    def written(self) -> bytes:
        return bytes(self._buffer)


@dataclass(frozen=True)
class SessionTime:
    stamp_ms: int


class Session:
    """单个请求的处理上下文（对应 zinni session.TypeErased）。"""

    def __init__(
        self,
        config: "Config",
        player: "Player",
        command: wire.Frame,
        time: SessionTime,
        sink: Sink,
        request_name: str | None,
    ) -> None:
        self.config = config
        self.player = player
        self.command = command
        self.time = time
        self.sink = sink
        self.request_name = request_name

    @property
    def time_ms(self) -> int:
        return self.time.stamp_ms

    @property
    def response_name(self) -> str:
        if self.request_name and self.request_name.endswith("CsReq"):
            return self.request_name[: -len("CsReq")] + "ScRsp"
        return self.request_name or "DummyScRsp"

    def decode_body(self) -> ptypes.Message:
        if not self.request_name:
            raise ValueError(f"unknown request message for cmd {self.command.cmd_id}")
        return ptypes.decode(self.request_name, self.command.body)

    def _notify(self) -> None:
        player = self.player
        sink = self.sink
        msg = player.build_player_sync_sc_notify()
        if msg is not None:
            sink.notify(msg)
        msg = player.build_enter_scene_sc_notify()
        if msg is not None:
            sink.notify(msg)
        if features.hall_refresh:
            msg = player.build_hall_refresh()
            if msg is not None:
                sink.notify(msg)
        if features.big_scene_floor:
            msg = player.build_enter_floor_sc_notify()
            if msg is not None:
                sink.notify(msg)
        player.notify_view_objects(sink)

    def respond(self, message: ptypes.Message) -> None:
        self._notify()
        self.sink.respond(message)

    def notify(self, message: ptypes.Message) -> None:
        self.sink.notify(message)

    def success(self) -> None:
        self._notify()
        self.sink.respond_minimal(self.response_name, 0)

    def fail(self, retcode: int) -> None:
        if int(retcode) == 0:
            raise ValueError("session.fail() requires a non-zero retcode")
        self.sink.respond_minimal(self.response_name, int(retcode))


__all__ = ["Session", "SessionTime", "Sink"]

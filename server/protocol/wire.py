"""Command 帧格式与 XOR（对应 zinni src/Command.zig）。

帧布局（全部大端）：
    0..4   head magic 01 23 45 67
    4..6   cmd_id (u16)
    6..8   head_len (u16)
    8..12  body_len (u32)
    12..   head (PacketHead protobuf)
    ...    body (protobuf，与 4096 字节解密向量循环 XOR)
    末尾   tail magic 89 AB CD EF
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import BinaryIO

HEADER_OVERHEAD = 12
TAIL_OVERHEAD = 4
HEAD_MAGIC = bytes((0x01, 0x23, 0x45, 0x67))
TAIL_MAGIC = bytes((0x89, 0xAB, 0xCD, 0xEF))
CMD_ID_OFFSET = 4
HEAD_LEN_OFFSET = 6
BODY_LEN_OFFSET = 8

DEFAULT_MAX_FRAME_SIZE = 16 * 1024 * 1024


class WireError(Exception):
    """帧格式错误（magic 不匹配、长度非法、超限等）。"""


@dataclass
class Frame:
    cmd_id: int
    head: bytes
    body: bytes


def _read_exact(reader: BinaryIO, size: int) -> bytes:
    chunks: list[bytes] = []
    remaining = size
    while remaining > 0:
        chunk = reader.read(remaining)
        if not chunk:
            raise EOFError(f"unexpected EOF (wanted {size} bytes, got {size - remaining})")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def receive_frame(reader: BinaryIO, *, max_frame_size: int = DEFAULT_MAX_FRAME_SIZE) -> Frame:
    """读取一个完整帧；流结束/半包抛 EOFError，格式错误抛 WireError。"""
    header = _read_exact(reader, HEADER_OVERHEAD)
    if header[:4] != HEAD_MAGIC:
        raise WireError(f"bad head magic: {header[:4].hex()}")
    cmd_id, head_len, body_len = struct.unpack(">HHI", header[4:12])
    total = head_len + body_len + TAIL_OVERHEAD
    if total > max_frame_size:
        raise WireError(
            f"frame too large: cmd={cmd_id} head={head_len} body={body_len}"
        )
    rest = _read_exact(reader, total)
    tail = rest[-TAIL_OVERHEAD:]
    if tail != TAIL_MAGIC:
        raise WireError(f"bad tail magic: {tail.hex()}")
    head = rest[:head_len]
    body = rest[head_len : head_len + body_len]
    return Frame(cmd_id=cmd_id, head=head, body=body)


def encode_frame(cmd_id: int, head: bytes, body: bytes) -> bytes:
    """编码一个完整帧（长度字段大端）。"""
    if not 0 <= cmd_id <= 0xFFFF:
        raise ValueError(f"cmd_id out of range: {cmd_id}")
    if len(head) > 0xFFFF:
        raise ValueError("head too long")
    header = HEAD_MAGIC + struct.pack(">HHI", cmd_id, len(head), len(body))
    return header + head + body + TAIL_MAGIC


def xor_body(body: bytearray, vector: bytes) -> None:
    """原地将 body 与 vector 按 index % len(vector) 循环 XOR。"""
    if not vector:
        raise ValueError("empty decrypt vector")
    n = len(vector)
    if len(body) <= n:
        for i in range(len(body)):
            body[i] ^= vector[i]
        return
    # 完整块用整数 XOR 加速
    vec_int = int.from_bytes(vector, "little")
    offset = 0
    while offset + n <= len(body):
        chunk = int.from_bytes(body[offset : offset + n], "little") ^ vec_int
        body[offset : offset + n] = chunk.to_bytes(n, "little")
        offset += n
    for i in range(len(body) - offset):
        body[offset + i] ^= vector[i]


def xor_bytes(data: bytes | bytearray, vector: bytes) -> bytearray:
    result = bytearray(data)
    xor_body(result, vector)
    return result


__all__ = [
    "BODY_LEN_OFFSET",
    "CMD_ID_OFFSET",
    "DEFAULT_MAX_FRAME_SIZE",
    "Frame",
    "HEADER_OVERHEAD",
    "HEAD_LEN_OFFSET",
    "HEAD_MAGIC",
    "TAIL_MAGIC",
    "TAIL_OVERHEAD",
    "WireError",
    "encode_frame",
    "receive_frame",
    "xor_body",
    "xor_bytes",
]

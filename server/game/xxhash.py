"""纯 Python XXH64（用于 NpcTransform 的 UTF-16LE 名称哈希）。"""
from __future__ import annotations

PRIME64_1 = 11400714785074694791
PRIME64_2 = 14029467366897019727
PRIME64_3 = 1609587929392839161
PRIME64_4 = 9650029242287828579
PRIME64_5 = 2870177450012600261
MASK64 = 0xFFFFFFFFFFFFFFFF


def _rotl(x: int, r: int) -> int:
    return ((x << r) | (x >> (64 - r))) & MASK64


def _round(acc: int, lane: int) -> int:
    acc = (acc + lane * PRIME64_2) & MASK64
    acc = _rotl(acc, 31)
    return (acc * PRIME64_1) & MASK64


def _merge_round(acc: int, val: int) -> int:
    val = _round(0, val)
    acc ^= val
    return (acc * PRIME64_1 + PRIME64_4) & MASK64


def xxh64(data: bytes, seed: int = 0) -> int:
    length = len(data)
    pos = 0
    if length >= 32:
        v1 = (seed + PRIME64_1 + PRIME64_2) & MASK64
        v2 = (seed + PRIME64_2) & MASK64
        v3 = seed & MASK64
        v4 = (seed - PRIME64_1) & MASK64
        limit = length - 32
        while pos <= limit:
            v1 = _round(v1, int.from_bytes(data[pos : pos + 8], "little"))
            v2 = _round(v2, int.from_bytes(data[pos + 8 : pos + 16], "little"))
            v3 = _round(v3, int.from_bytes(data[pos + 16 : pos + 24], "little"))
            v4 = _round(v4, int.from_bytes(data[pos + 24 : pos + 32], "little"))
            pos += 32
        h64 = (
            _rotl(v1, 1) + _rotl(v2, 7) + _rotl(v3, 12) + _rotl(v4, 18)
        ) & MASK64
        h64 = _merge_round(h64, v1)
        h64 = _merge_round(h64, v2)
        h64 = _merge_round(h64, v3)
        h64 = _merge_round(h64, v4)
    else:
        h64 = (seed + PRIME64_5) & MASK64

    h64 = (h64 + length) & MASK64
    while pos + 8 <= length:
        k1 = _round(0, int.from_bytes(data[pos : pos + 8], "little"))
        h64 ^= k1
        h64 = (_rotl(h64, 27) * PRIME64_1 + PRIME64_4) & MASK64
        pos += 8
    if pos + 4 <= length:
        h64 ^= (int.from_bytes(data[pos : pos + 4], "little") * PRIME64_1) & MASK64
        h64 = (_rotl(h64, 23) * PRIME64_2 + PRIME64_3) & MASK64
        pos += 4
    while pos < length:
        h64 ^= (data[pos] * PRIME64_5) & MASK64
        h64 = (_rotl(h64, 11) * PRIME64_1) & MASK64
        pos += 1
    h64 ^= h64 >> 33
    h64 = (h64 * PRIME64_2) & MASK64
    h64 ^= h64 >> 29
    h64 = (h64 * PRIME64_3) & MASK64
    h64 ^= h64 >> 32
    return h64


def xxh64_utf16le(text: str, seed: int = 0) -> int:
    return xxh64(text.encode("utf-16-le"), seed)


__all__ = ["xxh64", "xxh64_utf16le"]

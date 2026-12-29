"""RSA 与 MT19937-64 解密向量（对应 zinni src/rsa.zig、src/random.zig）。"""
from __future__ import annotations

import base64
import hashlib
import struct

RSA_BLOCK_SIZE = 128
RSA_PLAINTEXT_PER_BLOCK = RSA_BLOCK_SIZE - 11
DECRYPT_VECTOR_SIZE = 4096
RANDOM_KEY_SIZE = 8
INITIAL_VECTOR_SIZE = 4096

CLIENT_PUBLIC_MODULUS = bytes((
    0xae, 0x44, 0x28, 0x0a, 0xd1, 0x92, 0xe5, 0x84, 0xab, 0xcf, 0x19, 0xbc,
    0xf5, 0x6a, 0xb7, 0x19, 0x24, 0x7f, 0xbb, 0x0e, 0x40, 0x24, 0x3c, 0x06,
    0xaa, 0xef, 0xad, 0x91, 0x75, 0x62, 0x67, 0x03, 0x85, 0xf0, 0x7e, 0xb1,
    0x80, 0xbe, 0xca, 0x3e, 0x2d, 0x8e, 0x54, 0x04, 0xc7, 0x0a, 0x86, 0x8d,
    0x14, 0xb4, 0xc0, 0x0f, 0x99, 0xe5, 0x2d, 0x28, 0xe0, 0xd2, 0x91, 0xc4,
    0x02, 0xa1, 0xda, 0x7e, 0xf5, 0xed, 0xce, 0x3e, 0x06, 0x87, 0xcb, 0x6f,
    0x17, 0x60, 0x3a, 0xff, 0xcc, 0x81, 0xe5, 0xc7, 0x93, 0xdc, 0xeb, 0x33,
    0xa3, 0xd5, 0x11, 0xe5, 0xde, 0xe1, 0xb0, 0x8e, 0x79, 0xb3, 0x16, 0xf7,
    0xed, 0x05, 0x29, 0x40, 0xb1, 0xd8, 0xa3, 0x12, 0xac, 0xef, 0xd1, 0x68,
    0x84, 0x9e, 0xf8, 0x67, 0x95, 0x76, 0x2e, 0x04, 0x98, 0xfb, 0x45, 0xef,
    0x6c, 0x6c, 0x4c, 0x1f, 0x18, 0x71, 0x1d, 0x37,
))
CLIENT_PUBLIC_EXPONENT = 65537

SERVER_PRIVATE_MODULUS = bytes((
    0x7c, 0x01, 0x67, 0x63, 0xf5, 0x2f, 0x97, 0xbd, 0x43, 0x7d, 0x8e, 0xa8,
    0x56, 0x72, 0xa8, 0x2c, 0xe3, 0x75, 0xb3, 0x5e, 0x14, 0x89, 0x19, 0x42,
    0x10, 0x0e, 0x58, 0x03, 0x63, 0x86, 0xa8, 0xc3, 0xf4, 0x20, 0x5b, 0xd2,
    0xd7, 0x09, 0x63, 0xf9, 0xde, 0x76, 0x37, 0xdb, 0x59, 0x2c, 0x55, 0xcf,
    0x8d, 0x85, 0x65, 0x96, 0x1e, 0x70, 0x5c, 0x1e, 0x80, 0x53, 0xd7, 0xae,
    0xc7, 0x6e, 0xe5, 0xa5, 0xe7, 0x3a, 0x12, 0xdf, 0x29, 0x57, 0x69, 0x44,
    0x60, 0xc1, 0x45, 0xa9, 0x56, 0xc0, 0x36, 0x0b, 0xac, 0x0d, 0x93, 0x68,
    0xc9, 0x2a, 0x1e, 0x6b, 0xa8, 0x63, 0x59, 0x7c, 0xba, 0x35, 0x71, 0x28,
    0x2f, 0x33, 0xeb, 0x94, 0x3f, 0xbd, 0xd0, 0x7e, 0x32, 0x0e, 0xaa, 0x54,
    0x67, 0x98, 0xa2, 0xdb, 0x96, 0xbc, 0xb4, 0xb2, 0x27, 0xd9, 0x14, 0xc4,
    0xc1, 0xb3, 0x77, 0x8e, 0x7d, 0x8d, 0x82, 0x01,
))
SERVER_PRIVATE_EXPONENT = bytes((
    0x2d, 0xe9, 0x37, 0x26, 0x42, 0xf8, 0xc3, 0xed, 0x46, 0xb7, 0x8d,
    0xc1, 0xb5, 0x7f, 0xed, 0xd3, 0xf0, 0xc2, 0xfb, 0x0d, 0xb1, 0xfc,
    0xb0, 0x65, 0x4d, 0x1c, 0x82, 0x69, 0x7e, 0xc7, 0xb4, 0x64, 0x18,
    0x56, 0x82, 0xa8, 0xa5, 0x04, 0xcd, 0x07, 0x0d, 0xde, 0x27, 0x00,
    0x07, 0x1b, 0xeb, 0x09, 0x55, 0x14, 0x36, 0x70, 0x46, 0x04, 0xc3,
    0x96, 0x67, 0x5c, 0xa3, 0x56, 0x0a, 0x70, 0x7c, 0x85, 0x53, 0xf5,
    0x0c, 0x0a, 0xd5, 0xe8, 0xd5, 0x2a, 0x6c, 0xfa, 0xaa, 0xd5, 0xc9,
    0x91, 0xd3, 0x31, 0x37, 0x0a, 0x4e, 0x9a, 0x5a, 0x5b, 0x44, 0x2e,
    0x6e, 0x88, 0x8f, 0xdf, 0x6a, 0x53, 0x5a, 0xd3, 0x69, 0xe5, 0x72,
    0x33, 0x59, 0xe0, 0x58, 0x53, 0xbb, 0x49, 0x8b, 0xd1, 0xf2, 0xbc,
    0x99, 0x78, 0x83, 0xca, 0x11, 0xbc, 0x04, 0xae, 0xe9, 0x91, 0xdd,
    0xe9, 0xaa, 0xa5, 0x39, 0x2f, 0xed, 0xa1,
))

_CLIENT_N = int.from_bytes(CLIENT_PUBLIC_MODULUS, "big")
_SERVER_N = int.from_bytes(SERVER_PRIVATE_MODULUS, "big")
_SERVER_D = int.from_bytes(SERVER_PRIVATE_EXPONENT, "big")
SERVER_PUBLIC_EXPONENT = 65537

_SHA256_OID = bytes((
    0x30, 0x31, 0x30, 0x0d, 0x06, 0x09, 0x60, 0x86, 0x48, 0x01, 0x65, 0x03,
    0x04, 0x02, 0x01, 0x05, 0x00, 0x04, 0x20,
))


class CryptoError(Exception):
    """RSA 解密/签名/填充错误。"""


def _pkcs1_encrypt_block(plaintext: bytes) -> bytes:
    if len(plaintext) > RSA_PLAINTEXT_PER_BLOCK:
        raise CryptoError(
            f"plaintext block too long: {len(plaintext)} > {RSA_PLAINTEXT_PER_BLOCK}"
        )
    padding = b"\xff" * (RSA_BLOCK_SIZE - len(plaintext) - 3)
    block = b"\x00\x02" + padding + b"\x00" + plaintext
    cipher = pow(int.from_bytes(block, "big"), CLIENT_PUBLIC_EXPONENT, _CLIENT_N)
    return cipher.to_bytes(RSA_BLOCK_SIZE, "big")


def _pkcs1_sign_block(data: bytes) -> bytes:
    digest = hashlib.sha256(data).digest()
    padding_len = RSA_BLOCK_SIZE - len(_SHA256_OID) - len(digest) - 3
    block = b"\x00\x01" + b"\xff" * padding_len + b"\x00" + _SHA256_OID + digest
    signature = pow(int.from_bytes(block, "big"), _SERVER_D, _SERVER_N)
    return signature.to_bytes(RSA_BLOCK_SIZE, "big")


def decrypt_rsa_block(block: bytes) -> bytes:
    """用 server 私钥解密单个 128 字节 RSA 块（PKCS#1 风格去填充）。"""
    if len(block) != RSA_BLOCK_SIZE:
        raise CryptoError(f"bad RSA block size: {len(block)}")
    cipher = int.from_bytes(block, "big")
    if cipher >= _SERVER_N:
        raise CryptoError("RSA block out of range")
    plaintext = pow(cipher, _SERVER_D, _SERVER_N).to_bytes(RSA_BLOCK_SIZE, "big")
    zero_index = plaintext[2:].find(b"\x00")
    if zero_index < 0:
        raise CryptoError("missing PKCS#1 padding terminator")
    return plaintext[3 + zero_index :]


def encrypt_rsa_block(plaintext: bytes) -> bytes:
    """用 client 公钥加密单个块（PKCS#1 v1.5 type 2，最多 117 字节）。"""
    return _pkcs1_encrypt_block(plaintext)


def encrypt_for_server(plaintext: bytes) -> bytes:
    """用 server 公钥加密单个块（供测试客户端/HTTP 登录请求使用）。"""
    if len(plaintext) > RSA_PLAINTEXT_PER_BLOCK:
        raise CryptoError(
            f"plaintext block too long: {len(plaintext)} > {RSA_PLAINTEXT_PER_BLOCK}"
        )
    padding = b"\xff" * (RSA_BLOCK_SIZE - len(plaintext) - 3)
    block = b"\x00\x02" + padding + b"\x00" + plaintext
    cipher = pow(int.from_bytes(block, "big"), SERVER_PUBLIC_EXPONENT, _SERVER_N)
    return cipher.to_bytes(RSA_BLOCK_SIZE, "big")


def encrypt_all(plaintext: bytes) -> bytes:
    """对应 rsa.encryptAlloc：分块加密并拼接（每块 128 字节）。"""
    if not plaintext:
        return b""
    blocks = []
    for offset in range(0, len(plaintext), RSA_PLAINTEXT_PER_BLOCK):
        blocks.append(_pkcs1_encrypt_block(plaintext[offset : offset + RSA_PLAINTEXT_PER_BLOCK]))
    return b"".join(blocks)


def sign_rsa_block(data: bytes) -> bytes:
    """用 server 私钥签名（PKCS#1 v1.5 + SHA-256 OID）。"""
    return _pkcs1_sign_block(data)


def encrypt_and_sign(plaintext: bytes) -> tuple[str, str]:
    """对应 rsa.encryptAndSign：返回 (ciphertext_b64, sign_b64)。"""
    ciphertext = _pkcs1_encrypt_block(plaintext)
    signature = _pkcs1_sign_block(plaintext)
    return (
        base64.b64encode(ciphertext).decode("ascii"),
        base64.b64encode(signature).decode("ascii"),
    )


def decrypt_base64_block(text: str | bytes) -> bytes | None:
    """base64 解码单个块并解密（失败返回 None，对应 rsa.decryptString）。"""
    try:
        raw = base64.b64decode(text, validate=True)
    except Exception:
        return None
    if len(raw) != RSA_BLOCK_SIZE:
        return None
    try:
        return decrypt_rsa_block(raw)
    except CryptoError:
        return None


def encrypt_and_sign_b64(plaintext: bytes) -> tuple[str, str]:
    return encrypt_and_sign(plaintext)


def derive_rand_key(client_rand_key: bytes, server_rand_key: bytes) -> int:
    """gateway: LE64(client_rand_key) XOR LE64(server_rand_key)。"""
    if len(client_rand_key) != RANDOM_KEY_SIZE or len(server_rand_key) != RANDOM_KEY_SIZE:
        raise ValueError("rand keys must be 8 bytes")
    return struct.unpack("<Q", client_rand_key)[0] ^ struct.unpack("<Q", server_rand_key)[0]


def get_decrypt_vector(seed: int) -> bytes:
    """MT19937-64 生成 4096 字节 XOR 向量（seed = rand_key，输出大端）。

    逐参复刻 zinni src/random.zig（标准 MT19937-64 参数）。
    """
    n, m, r, a = 312, 156, 31, 0xB5026F5AA96619E9
    u, d, s, b = 29, 0x5555555555555555, 17, 0x71D67FFFEDA60000
    t, c, l, f = 37, 0xFFF7EEE000000000, 43, 6364136223846793005
    mask64 = 0xFFFFFFFFFFFFFFFF
    lm = (1 << r) - 1
    um = (~lm) & mask64

    mt = [0] * n
    mt[0] = seed & mask64
    for i in range(1, n):
        prev = mt[i - 1]
        mt[i] = (i + f * (prev ^ (prev >> 62))) & mask64
    index = n

    def next_u64() -> int:
        nonlocal index
        if index >= n:
            for i in range(n - m):
                x = (mt[i] & um) | (mt[i + 1] & lm)
                mt[i] = mt[i + m] ^ (x >> 1) ^ (a if (x & 1) else 0)
            for i in range(n - m, n - 1):
                x = (mt[i] & um) | (mt[i + 1] & lm)
                mt[i] = mt[i + m - n] ^ (x >> 1) ^ (a if (x & 1) else 0)
            x = (mt[n - 1] & um) | (mt[0] & lm)
            mt[n - 1] = mt[m - 1] ^ (x >> 1) ^ (a if (x & 1) else 0)
            index = 0
        x = mt[index]
        index += 1
        x ^= (x >> u) & d
        x ^= ((x << s) & mask64) & b
        x ^= ((x << t) & mask64) & c
        x ^= x >> l
        return x & mask64

    return b"".join(next_u64().to_bytes(8, "big") for _ in range(DECRYPT_VECTOR_SIZE // 8))


__all__ = [
    "CLIENT_PUBLIC_EXPONENT",
    "CLIENT_PUBLIC_MODULUS",
    "CryptoError",
    "DECRYPT_VECTOR_SIZE",
    "INITIAL_VECTOR_SIZE",
    "RANDOM_KEY_SIZE",
    "RSA_BLOCK_SIZE",
    "RSA_PLAINTEXT_PER_BLOCK",
    "SERVER_PRIVATE_EXPONENT",
    "SERVER_PRIVATE_MODULUS",
    "decrypt_base64_block",
    "decrypt_rsa_block",
    "derive_rand_key",
    "encrypt_all",
    "encrypt_and_sign",
    "encrypt_for_server",
    "encrypt_rsa_block",
    "get_decrypt_vector",
    "sign_rsa_block",
]

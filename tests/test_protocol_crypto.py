from __future__ import annotations

import base64
import hashlib
import io
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server.protocol import crypto, features, retcode, wire


class WireTest(unittest.TestCase):
    def test_frame_roundtrip(self) -> None:
        raw = wire.encode_frame(8882, b"head", b"body")
        self.assertEqual(
            raw.hex(),
            "01234567" "22b2" "0004" "00000004" "68656164" "626f6479" "89abcdef",
        )
        frame = wire.receive_frame(io.BytesIO(raw))
        self.assertEqual((frame.cmd_id, frame.head, frame.body), (8882, b"head", b"body"))

    def test_frame_errors(self) -> None:
        raw = bytearray(wire.encode_frame(1, b"", b"data"))
        raw[0] ^= 0xFF
        with self.assertRaises(wire.WireError):
            wire.receive_frame(io.BytesIO(bytes(raw)))
        with self.assertRaises(EOFError):
            wire.receive_frame(io.BytesIO(b""))
        with self.assertRaises(EOFError):
            wire.receive_frame(io.BytesIO(wire.encode_frame(1, b"", b"data")[:-1]))

    def test_xor_body(self) -> None:
        vector = bytes((i * 7 + 3) & 0xFF for i in range(4096))
        original = bytes((i * 13) & 0xFF for i in range(9000))
        body = bytearray(original)
        wire.xor_body(body, vector)
        expected = bytearray(original)
        for i in range(len(expected)):
            expected[i] ^= vector[i % 4096]
        self.assertEqual(bytes(body), bytes(expected))
        wire.xor_body(body, vector)
        self.assertEqual(bytes(body), original)
        with self.assertRaises(ValueError):
            wire.xor_body(bytearray(b"x"), b"")


class CryptoTest(unittest.TestCase):
    def test_rsa_decrypt_and_base64(self) -> None:
        n = int.from_bytes(crypto.SERVER_PRIVATE_MODULUS, "big")
        data = b"hello-zeroline"
        padded = b"\x00\x02" + b"\xff" * (128 - len(data) - 3) + b"\x00" + data
        block = pow(int.from_bytes(padded, "big"), 65537, n).to_bytes(128, "big")
        self.assertEqual(crypto.decrypt_rsa_block(block), data)
        b64 = base64.b64encode(block).decode("ascii")
        self.assertEqual(crypto.decrypt_base64_block(b64), data)
        self.assertIsNone(crypto.decrypt_base64_block("not-base64!"))
        self.assertIsNone(crypto.decrypt_base64_block(base64.b64encode(b"short").decode()))
        with self.assertRaises(crypto.CryptoError):
            crypto.decrypt_rsa_block(b"\x00" * 127)

    def test_rsa_sign_and_encrypt(self) -> None:
        n = int.from_bytes(crypto.SERVER_PRIVATE_MODULUS, "big")
        data = b"12345678"
        signature = crypto.sign_rsa_block(data)
        recovered = pow(int.from_bytes(signature, "big"), 65537, n).to_bytes(128, "big")
        self.assertTrue(recovered.startswith(b"\x00\x01\xff"))
        self.assertTrue(recovered.endswith(hashlib.sha256(data).digest()))
        cipher_b64, sign_b64 = crypto.encrypt_and_sign(data)
        self.assertEqual(len(base64.b64decode(cipher_b64)), 128)
        self.assertEqual(len(base64.b64decode(sign_b64)), 128)
        self.assertEqual(len(crypto.encrypt_rsa_block(b"x" * 117)), 128)
        with self.assertRaises(crypto.CryptoError):
            crypto.encrypt_rsa_block(b"x" * 118)
        self.assertEqual(len(crypto.encrypt_all(b"a" * 200)), 256)
        self.assertEqual(crypto.encrypt_all(b""), b"")

    def test_decrypt_vector(self) -> None:
        v1 = crypto.get_decrypt_vector(0x1122334455667788)
        v2 = crypto.get_decrypt_vector(0x1122334455667788)
        v3 = crypto.get_decrypt_vector(0)
        self.assertEqual(len(v1), 4096)
        self.assertEqual(v1, v2)
        self.assertNotEqual(v1, v3)
        # 仅检查稳定性/长度；与 zinni 二进制对拍留给后续 P1 集成测试
        self.assertEqual(crypto.derive_rand_key(b"\x01" + b"\x00" * 7, b"\x02" + b"\x00" * 7), 3)


class RetcodeFeaturesTest(unittest.TestCase):
    def test_retcode(self) -> None:
        self.assertEqual(int(retcode.Retcode.RET_SUCC), 0)
        self.assertEqual(int(retcode.Retcode.RET_FAIL), -1)
        self.assertEqual(int(retcode.Retcode.RET_FORBID_MOD_TIME), 1822)

    def test_features(self) -> None:
        computed = features.compute_features()
        self.assertTrue(computed["hall_npcs"])
        self.assertTrue(computed["big_scene_floor"])
        self.assertIs(features.hall_refresh, True)


if __name__ == "__main__":
    unittest.main()

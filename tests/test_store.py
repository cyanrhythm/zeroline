from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server.store.store import Store
from tools.import_zinni_accounts import parse_accounts


class StoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = Store.open(self._tmp.name)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_login_or_create(self) -> None:
        account = self.store.login_or_create("alice", "pw1")
        self.assertIsNotNone(account)
        assert account is not None
        self.assertEqual(account.uid, 1)
        self.assertEqual(len(account.token), 64)
        self.assertIsNone(self.store.login_or_create("alice", "wrong"))
        again = self.store.login_or_create("alice", "pw1")
        self.assertEqual(again, account)
        self.assertIsNone(self.store.login_or_create("bad name!", "pw"))
        self.assertIsNone(self.store.login_or_create("a" * 16, "pw"))
        self.assertIsNotNone(self.store.verify_token(1, account.token))
        self.assertIsNone(self.store.verify_token(1, "bad"))
        self.assertIsNone(self.store.verify_token(99, account.token))

    def test_imported_account_password_claim(self) -> None:
        self.store.import_account(
            uid=1,
            username="zero",
            token="t" * 64,
            password_hash="zinni_bcrypt$deadbeef",
        )
        self.assertIsNotNone(self.store.verify_token(1, "t" * 64))
        claimed = self.store.login_or_create("zero", "newpw")
        self.assertIsNotNone(claimed)
        assert claimed is not None
        self.assertEqual(claimed.uid, 1)
        self.assertEqual(claimed.token, "t" * 64)  # token 保持
        self.assertIsNone(self.store.login_or_create("zero", "other"))
        self.assertEqual(self.store.login_or_create("zero", "newpw"), claimed)

    def test_player_data_roundtrip(self) -> None:
        self.assertIsNone(self.store.load_player_data(1))
        self.store.save_player_data(1, '{"x":1}')
        self.assertEqual(self.store.load_player_data(1), '{"x":1}')
        self.store.save_player_data(1, '{"x":2}')
        self.assertEqual(self.store.load_player_data(1), '{"x":2}')

    def test_parse_zinni_accounts(self) -> None:
        record = (
            b"zero" + b"\x00" * 12
            + b"$bcrypt$" + b"x" * 59
            + b"a" * 64
        )
        self.assertEqual(len(record), 147)
        accounts = parse_accounts(record)
        self.assertEqual(len(accounts), 1)
        self.assertEqual(accounts[0]["uid"], 1)
        self.assertEqual(accounts[0]["username"], "zero")
        self.assertEqual(accounts[0]["token"], "a" * 64)
        with self.assertRaises(ValueError):
            parse_accounts(b"bad")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""把 zinni 的 sdk_accounts.bin 账号（uid/token）导入 zeroline SQLite。

zinni 账号记录固定大小 = Username[16] + Password(hash)[67] + Token[64]。
导入后保留 uid 与 token，使已缓存的客户端账号可直接通过 verifySToken / gateway 校验。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server.store.store import Store

DEFAULT_INPUT = "zinni-storage/sdk_accounts.bin"
DEFAULT_STORAGE = "zeroline-storage"
RECORD_SIZE = 16 + 67 + 64


def parse_accounts(raw: bytes) -> list[dict[str, object]]:
    if len(raw) % RECORD_SIZE != 0:
        raise ValueError(
            f"unexpected sdk_accounts.bin size {len(raw)} "
            f"(not a multiple of {RECORD_SIZE})"
        )
    accounts = []
    for index in range(len(raw) // RECORD_SIZE):
        record = raw[index * RECORD_SIZE : (index + 1) * RECORD_SIZE]
        username = record[:16].split(b"\x00", 1)[0].decode("utf-8", errors="replace")
        password_hash = record[16:83]
        token = record[83:147].decode("ascii", errors="replace")
        accounts.append(
            {
                "uid": index + 1,
                "username": username,
                "token": token,
                "password_hash": "zinni_bcrypt$" + password_hash.hex(),
            }
        )
    return accounts


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", default=DEFAULT_INPUT)
    parser.add_argument("--storage", default=DEFAULT_STORAGE)
    args = parser.parse_args(argv)
    try:
        accounts = parse_accounts(Path(args.input).read_bytes())
    except (OSError, ValueError) as exc:
        print(f"import_zinni_accounts: {exc}", file=sys.stderr)
        return 1
    store = Store.open(args.storage)
    try:
        for account in accounts:
            store.import_account(
                uid=int(account["uid"]),
                username=str(account["username"]),
                token=str(account["token"]),
                password_hash=str(account["password_hash"]),
            )
    finally:
        store.close()
    print(f"imported {len(accounts)} account(s) into {args.storage}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

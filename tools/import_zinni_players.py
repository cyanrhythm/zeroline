#!/usr/bin/env python3
"""把 zinni 的二进制玩家存档（players/<uid>.bin）导入 zeroline SQLite。"""
from __future__ import annotations

import argparse
import pathlib
import sys
from typing import Sequence

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server.game import templates
from server.game.bin_storage import BinStorageError, parse_zinni_storage
from server.game.zon import dump_player_json
from server.store.store import Store

DEFAULT_PLAYERS_DIR = "../convenantofdayat/zinni/zinni-storage/players"
DEFAULT_STORAGE = "zeroline-storage"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--players-dir", default=DEFAULT_PLAYERS_DIR)
    parser.add_argument("--storage", default=DEFAULT_STORAGE)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    players_dir = pathlib.Path(args.players_dir)
    if not players_dir.is_dir():
        print(f"import_zinni_players: no such dir: {players_dir}", file=sys.stderr)
        return 1
    templates.load_all()
    files = sorted(players_dir.glob("*.bin"))
    if not files:
        print(f"import_zinni_players: no .bin files in {players_dir}", file=sys.stderr)
        return 1
    store = Store.open(args.storage)
    imported = 0
    try:
        for path in files:
            try:
                uid = int(path.stem)
            except ValueError:
                print(f"skip non-numeric player file: {path.name}", file=sys.stderr)
                continue
            try:
                storage = parse_zinni_storage(path.read_bytes())
            except (OSError, BinStorageError) as exc:
                print(f"skip {path.name}: {exc}", file=sys.stderr)
                continue
            store.save_player_data(uid, dump_player_json(storage))
            imported += 1
            print(f"imported player uid={uid}: {len(storage.avatars)} avatars, "
                  f"{len(storage.weapons)} weapons, {len(storage.equipment)} equipment")
    finally:
        store.close()
    print(f"imported {imported} player(s) into {args.storage}")
    return 0 if imported else 1


if __name__ == "__main__":
    raise SystemExit(main())

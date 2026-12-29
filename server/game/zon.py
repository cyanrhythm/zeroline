"""玩家存档文本工具：JSON 可读格式与 zinni 二进制存档互转。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from server.game.bin_storage import (
    BinStorageError,
    parse_zinni_storage,
    serialize_zinni_storage,
)
from server.game.storage import Storage


def load_player_file(path: str | Path) -> Storage:
    """读取 zinni 二进制存档（.bin）或 JSON 存档（.json / .zon 文本为 JSON）。"""
    from server.game import templates

    templates.load_all()
    raw = Path(path).read_bytes()
    text_stripped = raw.lstrip()
    if text_stripped.startswith(b"{") or text_stripped.startswith(b"["):
        data = json.loads(raw.decode("utf-8"))
        return Storage.from_dict(data)
    return parse_zinni_storage(raw)


def dump_player_json(storage: Storage) -> str:
    return json.dumps(storage.to_dict(), ensure_ascii=False, indent=2) + "\n"


def dump_player_binary(storage: Storage) -> bytes:
    return serialize_zinni_storage(storage)


__all__ = [
    "BinStorageError",
    "dump_player_binary",
    "dump_player_json",
    "load_player_file",
]

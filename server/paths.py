"""zeroline 数据目录路径约定。"""
from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(__file__).resolve().parent / "data" / "generated"


def generated_path(*parts: str) -> Path:
    return DATA_DIR.joinpath(*parts)


__all__ = ["DATA_DIR", "PROJECT_ROOT", "generated_path"]

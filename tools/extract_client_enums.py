#!/usr/bin/env python3
"""从 CN 分支 src/client.zig 生成 server/client.py。"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Sequence

DEFAULT_INPUT = "server/data/upstream/src/client.zig"
DEFAULT_OUTPUT = "server/client.py"


def parse_enum(text: str, name: str) -> list[tuple[str, int]]:
    m = re.search(rf"pub const {name} = enum\([^)]*\)\s*\{{", text)
    if not m:
        raise ValueError(f"enum {name} not found")
    start = text.index("{", m.start())
    depth = 0
    body = ""
    for i in range(start, len(text)):
        ch = text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                body = text[start + 1 : i]
                break
    entries: list[tuple[str, int]] = []
    for em in re.finditer(r"^\s+(\w+)\s*=\s*(-?\d+),\s*$", body, re.M):
        entries.append((em.group(1), int(em.group(2))))
    return entries


def render(text: str) -> str:
    settings = dict(parse_enum(text, "SettingsType"))
    logic = parse_enum(text, "LogicButtonInputType")
    keyboard = parse_enum(text, "KeyboardKey")
    mouse = parse_enum(text, "MouseButton")
    lines = [
        '"""客户端输入枚举（由 tools/extract_client_enums.py 从 client.zig 生成）。"""',
        "from __future__ import annotations",
        "",
        f"SETTINGS_TYPE_KEYBOARD = {settings['keyboard']}",
        f"SETTINGS_TYPE_MOUSE = {settings['mouse']}",
        "",
        "SETTINGS_TYPE_NAMES = {",
        f"    SETTINGS_TYPE_KEYBOARD: 'keyboard',",
        f"    SETTINGS_TYPE_MOUSE: 'mouse',",
        "}",
        "",
        f"LOGIC_BUTTON_VALUES = frozenset({{{' '.join(f'{v},' for _, v in logic)}}})",
        f"KEYBOARD_KEY_VALUES = frozenset({{{' '.join(f'{v},' for _, v in keyboard)}}})",
        f"MOUSE_BUTTON_VALUES = frozenset({{{' '.join(f'{v},' for _, v in mouse)}}})",
        f"KEYBOARD_KEY_COUNT_MAX = {len(keyboard)}",
        f"MOUSE_BUTTON_COUNT_MAX = {len(mouse)}",
        "",
        "KEYMAP_COUNT_MAX = {",
        "    'keyboard': KEYBOARD_KEY_COUNT_MAX,",
        "    'mouse': MOUSE_BUTTON_COUNT_MAX,",
        "}",
        "",
        "",
        "def is_valid_key(settings_type: int, key: int) -> bool:",
        "    if settings_type == SETTINGS_TYPE_KEYBOARD:",
        "        return key in KEYBOARD_KEY_VALUES",
        "    if settings_type == SETTINGS_TYPE_MOUSE:",
        "        return key in MOUSE_BUTTON_VALUES",
        "    return False",
        "",
        "",
        "__all__ = [",
        "    'KEYBOARD_KEY_COUNT_MAX',",
        "    'KEYBOARD_KEY_VALUES',",
        "    'KEYMAP_COUNT_MAX',",
        "    'LOGIC_BUTTON_VALUES',",
        "    'MOUSE_BUTTON_COUNT_MAX',",
        "    'MOUSE_BUTTON_VALUES',",
        "    'SETTINGS_TYPE_KEYBOARD',",
        "    'SETTINGS_TYPE_MOUSE',",
        "    'SETTINGS_TYPE_NAMES',",
        "    'is_valid_key',",
        "]",
        "",
    ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", default=DEFAULT_INPUT)
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    try:
        text = Path(args.input).read_text(encoding="utf-8")
        output = render(text)
    except (OSError, ValueError) as exc:
        print(f"extract_client_enums: {exc}", file=sys.stderr)
        return 1
    Path(args.output).write_text(output, encoding="utf-8")
    print(f"wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


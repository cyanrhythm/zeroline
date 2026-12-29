#!/usr/bin/env python3
"""从上游 CN 分支的 src/protobuf/retcode.zig 生成 server/protocol/retcode.py。"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Sequence

DEFAULT_INPUT = "server/data/upstream/src/protobuf/retcode.zig"
DEFAULT_OUTPUT = "server/protocol/retcode.py"


def parse_retcodes(text: str) -> list[tuple[str, int]]:
    result: list[tuple[str, int]] = []
    for m in re.finditer(r"^\s+(RET_\w+)\s*=\s*(-?\d+),\s*$", text, re.M):
        result.append((m.group(1), int(m.group(2))))
    return result


def render_python(entries: list[tuple[str, int]], source: str) -> str:
    lines = [
        '"""错误码（由 tools/extract_retcode.py 从 CN 分支 retcode.zig 生成）。"""',
        "from __future__ import annotations",
        "",
        "from enum import IntEnum",
        "",
        "",
        "class Retcode(IntEnum):",
        f'    # source: {source}',
    ]
    for name, value in entries:
        lines.append(f"    {name} = {value}")
    lines.extend(
        [
            "",
            "",
            "__all__ = [\"Retcode\"]",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", default=DEFAULT_INPUT)
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    input_path = Path(args.input)
    try:
        text = input_path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"extract_retcode: failed to read {input_path}: {exc}", file=sys.stderr)
        return 1
    entries = parse_retcodes(text)
    if not entries:
        print("extract_retcode: no RET_* entries found", file=sys.stderr)
        return 1
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render_python(entries, str(input_path)), encoding="utf-8")
    print(f"wrote {output_path}: {len(entries)} retcodes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

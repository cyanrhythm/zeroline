#!/usr/bin/env python3
"""从 zinni 国服分支的 src/protobuf/generated.zig 提取 schema.json（P0）。

输入：generated.zig（origin/prod-3.4.0-cn）
输出：schema.json —— 消息字段/编号/类型、cmd_id、xor_by_field、
oneof_by_field、encoding_by_field、枚举。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Sequence

DEFAULT_INPUT = "server/data/upstream/src/protobuf/generated.zig"
DEFAULT_OUTPUT = "server/data/generated/schema.json"

IDENT_RE = r"[A-Za-z_][A-Za-z0-9_]*"
PRIMITIVE_INTS = {
    **{f"u{b}": (b, False) for b in (8, 16, 32, 64)},
    **{f"i{b}": (b, True) for b in (8, 16, 32, 64)},
}


class SchemaParseError(Exception):
    pass


def _split_top_level_args(text: str) -> list[str]:
    """按顶层逗号拆分 KeyValue(K, V) 的参数。"""
    args: list[str] = []
    depth = 0
    start = 0
    for i, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "," and depth == 0:
            args.append(text[start:i].strip())
            start = i + 1
    args.append(text[start:].strip())
    return [a for a in args if a]


def parse_type_str(text: str) -> tuple[dict[str, Any], bool, bool]:
    """把 Zig 字段类型解析为 (base_type, repeated, optional)。"""
    t = text.strip()
    optional = False
    if t.startswith("?"):
        optional = True
        t = t[1:].strip()

    repeated = False
    while t.startswith("[]const "):
        inner = t[len("[]const ") :].strip()
        if inner == "u8":
            return {"kind": "bytes"}, repeated, optional
        repeated = True
        t = inner
        if t.startswith("?"):
            raise SchemaParseError(f"unsupported type: {text!r}")

    if t == "bool":
        return {"kind": "bool"}, repeated, optional
    if t in ("f32", "f64"):
        return {"kind": "float", "bits": int(t[1:])}, repeated, optional
    if t in PRIMITIVE_INTS:
        bits, signed = PRIMITIVE_INTS[t]
        return {"kind": "int", "bits": bits, "signed": signed}, repeated, optional
    if t.startswith("KeyValue(") and t.endswith(")"):
        args = _split_top_level_args(t[len("KeyValue(") : -1])
        if len(args) != 2:
            raise SchemaParseError(f"bad KeyValue type: {text!r}")
        key_type, key_rep, key_opt = parse_type_str(args[0])
        val_type, val_rep, val_opt = parse_type_str(args[1])
        if key_rep or val_rep or key_opt or val_opt:
            raise SchemaParseError(f"unsupported KeyValue args: {text!r}")
        return {"kind": "key_value", "key": key_type, "value": val_type}, repeated, optional
    if re.fullmatch(IDENT_RE, t):
        return {"kind": "ref", "name": t}, repeated, optional
    raise SchemaParseError(f"unsupported type: {text!r}")


def _resolve_type(spec: dict[str, Any], messages: set[str], enums: set[str]) -> dict[str, Any]:
    kind = spec["kind"]
    if kind == "ref":
        name = spec["name"]
        if name in messages:
            return {"kind": "message", "name": name}
        if name in enums:
            return {"kind": "enum", "name": name}
        raise SchemaParseError(f"unresolved type reference: {name}")
    if kind == "key_value":
        return {
            "kind": "key_value",
            "key": _resolve_type(spec["key"], messages, enums),
            "value": _resolve_type(spec["value"], messages, enums),
        }
    return spec


def _extract_block(rest: str, marker: str, open_ch: str = "{", close_ch: str = "}") -> str | None:
    """从 rest 中取出 `... = struct { ... }` 类块的内部文本。"""
    pos = rest.find(marker)
    if pos < 0:
        return None
    start = rest.find(open_ch, pos)
    if start < 0:
        return None
    depth = 0
    for i in range(start, len(rest)):
        ch = rest[i]
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return rest[start + 1 : i]
    return None


def parse_enum(name: str, rest: str) -> dict[str, Any]:
    start = rest.find("{")
    if start < 0:
        raise SchemaParseError(f"failed to parse enum {name}")
    depth = 0
    body = None
    for i in range(start, len(rest)):
        if rest[i] == "{":
            depth += 1
        elif rest[i] == "}":
            depth -= 1
            if depth == 0:
                body = rest[start + 1 : i]
                break
    if body is None:
        raise SchemaParseError(f"failed to parse enum {name}")
    values: dict[str, int] = {}
    for line in body.splitlines():
        m = re.match(r"^\s+(@\"[^\"]+\"|[A-Za-z_]\w*)\s*=\s*(-?\d+),\s*$", line)
        if not m:
            continue
        field_name = m.group(1)
        if field_name.startswith('@"'):
            field_name = field_name[2:-1]
        values[field_name] = int(m.group(2))
    return {"values": values}


def parse_message(name: str, rest: str) -> tuple[dict[str, Any], list[tuple[str, str, str | None]]]:
    """返回 (message_schema, raw_fields)。

    raw_fields 元素为 (field_name, zig_type_str, oneof_group_or_None)，
    顺序与 Zig 声明顺序一致（oneof 组展开为各 variant）。
    """
    if not rest.startswith("struct {"):
        raise SchemaParseError(f"not a struct: {name}")

    cmd_m = re.search(r"pub const cmd_id: u16 = (\d+);", rest)
    cmd_id = int(cmd_m.group(1)) if cmd_m else None

    header = rest.split("pub const xor_by_field", 1)[0]

    xor_block = _extract_block(rest, "pub const xor_by_field = struct", "{", "}") or ""
    xors: dict[str, int] = {}
    for m in re.finditer(r'pub const @"([^"]+)":\s*\w+\s*=\s*(\d+);', xor_block):
        xors[m.group(1)] = int(m.group(2))

    oneof_block = _extract_block(rest, "pub const oneof_by_field = struct", "{", "}") or ""
    oneof_variant_to_group: dict[str, str] = {}
    for m in re.finditer(r'pub const @"([^"]+)":\s*"([^"]+)";', oneof_block):
        oneof_variant_to_group[m.group(1)] = m.group(2)

    fieldnum_block = _extract_block(rest, "pub const FieldNumber = enum(u29)", "{", "}") or ""
    numbers: dict[str, int] = {}
    for m in re.finditer(r'(?:"([^"]+)"|([A-Za-z_]\w*))\s*=\s*(\d+),', fieldnum_block):
        fname = m.group(1) or m.group(2)
        numbers[fname] = int(m.group(3))

    encoding_block = _extract_block(rest, "pub const encoding_by_field = struct", "{", "}") or ""
    encodings: dict[str, str] = {}
    for m in re.finditer(r'pub const @"([^"]+)":\s*Encoding\s*=\s*\.(normal|zig_zag);', encoding_block):
        encodings[m.group(1)] = m.group(2)

    raw_fields: list[tuple[str, str, str | None]] = []
    layout: list[dict[str, Any]] = []

    lines = header.splitlines()
    idx = 0
    while idx < len(lines):
        line = lines[idx]
        m = re.match(r'^\s+@"([^"]+)":\s*(.*?)\s*=\s*(.*),\s*$', line)
        union_m = re.match(r'^\s+@"([^"]+)":\s*\?union\(enum\)\s*\{\s*$', line)
        if union_m:
            group = union_m.group(1)
            variants: list[tuple[str, str]] = []
            idx += 1
            while idx < len(lines):
                vline = lines[idx]
                if re.match(r"^\s*\}\s*=\s*null,\s*$", vline):
                    break
                vm = re.match(r'^\s+@"([^"]+)":\s*(.+?),\s*$', vline)
                if vm:
                    variants.append((vm.group(1), vm.group(2).strip()))
                idx += 1
            layout.append({"oneof": group, "variants": [v[0] for v in variants]})
            for vname, vtype in variants:
                mapped_group = oneof_variant_to_group.get(vname, group)
                raw_fields.append((vname, vtype, mapped_group))
        elif m:
            fname, ftype = m.group(1), m.group(2).strip()
            raw_fields.append((fname, ftype, None))
            layout.append({"field": fname})
        idx += 1

    return {
        "cmd_id": cmd_id,
        "layout": layout,
        "_xor": xors,
        "_numbers": numbers,
        "_encodings": encodings,
    }, raw_fields


def parse_generated(source: str, *, source_label: str = "") -> dict[str, Any]:
    body_start = source.find("return struct {")
    if body_start < 0:
        raise SchemaParseError("failed to locate namespace struct")
    body = source[body_start + len("return struct {") :]
    parts = re.split(r"(?m)^        pub const (\w+) = ", body)
    raw_defs: dict[str, str] = {}
    names_in_order: list[str] = []
    for i in range(1, len(parts), 2):
        name = parts[i]
        if name in raw_defs:
            raise SchemaParseError(f"duplicated top-level definition: {name}")
        raw_defs[name] = parts[i + 1]
        names_in_order.append(name)

    messages_raw: dict[str, tuple[dict[str, Any], list[tuple[str, str, str | None]]]] = {}
    enums: dict[str, Any] = {}
    for name in names_in_order:
        rest = raw_defs[name]
        if rest.startswith("struct {"):
            messages_raw[name] = parse_message(name, rest)
        elif rest.startswith("enum(i32) {"):
            enums[name] = parse_enum(name, rest)
        else:
            raise SchemaParseError(f"unsupported top-level definition {name}: {rest[:40]!r}")

    message_names = set(messages_raw)
    enum_names = set(enums)

    messages: dict[str, Any] = {}
    total_fields = 0
    for name in names_in_order:
        if name not in messages_raw:
            continue
        meta, raw_fields = messages_raw[name]
        fields: list[dict[str, Any]] = []
        oneofs: dict[str, list[str]] = {}
        for fname, ftype, group in raw_fields:
            type_spec, repeated, optional = parse_type_str(ftype)
            type_spec = _resolve_type(type_spec, message_names, enum_names)
            if fname not in meta["_numbers"]:
                raise SchemaParseError(f"{name}.{fname}: missing FieldNumber")
            field = {
                "name": fname,
                "number": meta["_numbers"][fname],
                "type": type_spec,
                "repeated": repeated,
                "optional": optional or group is not None,
                "oneof": group,
                "xor": meta["_xor"].get(fname, 0),
                "encoding": meta["_encodings"].get(fname, "normal"),
            }
            fields.append(field)
            if group is not None:
                oneofs.setdefault(group, []).append(fname)
            total_fields += 1
        messages[name] = {
            "cmd_id": meta["cmd_id"],
            "fields": fields,
            "layout": meta["layout"],
            "oneofs": oneofs,
        }

    cmd_count = sum(1 for m in messages.values() if m["cmd_id"] is not None)
    return {
        "format": "zeroline.schema.v1",
        "meta": {
            "source": source_label,
            "message_count": len(messages),
            "enum_count": len(enums),
            "field_count": total_fields,
            "cmd_message_count": cmd_count,
        },
        "enums": enums,
        "messages": messages,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", default=DEFAULT_INPUT, help="path to generated.zig")
    parser.add_argument("--output", default=DEFAULT_OUTPUT, help="path to output schema.json")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    input_path = Path(args.input)
    output_path = Path(args.output)
    try:
        source = input_path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"extract_schema: failed to read {input_path}: {exc}", file=sys.stderr)
        return 1

    try:
        schema = parse_generated(source, source_label=str(input_path))
    except SchemaParseError as exc:
        print(f"extract_schema: {exc}", file=sys.stderr)
        return 1

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as f:
        json.dump(schema, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")

    meta = schema["meta"]
    print(
        f"wrote {output_path} ({output_path.stat().st_size} bytes): "
        f"{meta['message_count']} messages, {meta['enum_count']} enums, "
        f"{meta['field_count']} fields, {meta['cmd_message_count']} cmd messages"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""转换上游 CN 数据为 zeroline 运行时格式（P0）。

输入（由 docs/DATA_AND_ASSETS.md 的 git archive 流程导出到 server/data/upstream）：
  - assets/TemplateTb/*.bin（FlatBuffers 原始模板表）
  - assets/LevelWorld/bin/{ConfigFloor,ConfigGroup}.bin
  - assets/textmap.bin（已转换的文本表）
  - assets/encryption/*
  - build/convert-templatetb.zig（模板字段/fbs 元数据）
  - src/templates.zig（表访问名与 key 字段）

输出：
  server/data/generated/
    tables.json
    template_tb/<Name>TemplateTb.bin   (zinni 列式二进制格式)
    textmap.bin
    levelworld/ConfigFloor.bin, ConfigGroup.bin
    encryption/client_secret_key.txt, initial_vector.bin
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import struct
import sys
from pathlib import Path
from typing import Any, Sequence

DEFAULT_UPSTREAM = "server/data/upstream"
DEFAULT_OUTPUT = "server/data/generated"

# 这 3 张表由 zinni 较新的 OS 提交（DoubleElite/BossBattle）引入，CN 分支的
# convert-templatetb.zig / templates.zig 尚未包含；字段布局抄自 OS 分支。
_EXTRA_TEMPLATES: dict[str, dict[str, Any]] = {
    "DoubleEliteQuestTemplateTb": {
        "template": "DoubleEliteQuestTemplate",
        "fields": [
            {
                "name": "id",
                "type": {"kind": "int", "bits": 32, "signed": False},
                "fbs_index": 0,
                "fbs_kind": "fbs.Int(u32)",
                "size": 4,
                "align": 4,
            },
            {
                "name": "battle_event_id",
                "type": {"kind": "int", "bits": 32, "signed": False},
                "fbs_index": 17,
                "fbs_kind": "fbs.Int(u32)",
                "size": 4,
                "align": 4,
            },
        ],
    },
    "BossBattleDifficultyTemplateTb": {
        "template": "BossBattleDifficultyTemplate",
        "fields": [
            {
                "name": "id",
                "type": {"kind": "int", "bits": 32, "signed": False},
                "fbs_index": 0,
                "fbs_kind": "fbs.Int(u32)",
                "size": 4,
                "align": 4,
            },
            {
                "name": "battle_type",
                "type": {"kind": "int", "bits": 32, "signed": False},
                "fbs_index": 1,
                "fbs_kind": "fbs.Int(u32)",
                "size": 4,
                "align": 4,
            },
        ],
    },
    "BossBattleQuestTemplateTb": {
        "template": "BossBattleQuestTemplate",
        "fields": [
            {
                "name": "id",
                "type": {"kind": "int", "bits": 32, "signed": False},
                "fbs_index": 0,
                "fbs_kind": "fbs.Int(u32)",
                "size": 4,
                "align": 4,
            },
            {
                "name": "battle_event_id",
                "type": {"kind": "int", "bits": 32, "signed": False},
                "fbs_index": 2,
                "fbs_kind": "fbs.Int(u32)",
                "size": 4,
                "align": 4,
            },
        ],
    },
}

_EXTRA_ACCESSORS: list[dict[str, Any]] = [
    {
        "accessor": "DoubleEliteQuest",
        "file": "DoubleEliteQuestTemplateTb",
        "key_field": "id",
        "fields": [
            {"name": "id", "type": "u32"},
            {"name": "battle_event_id", "type": "u32"},
        ],
    },
    {
        "accessor": "BossBattleDifficulty",
        "file": "BossBattleDifficultyTemplateTb",
        "key_field": "id",
        "fields": [
            {"name": "id", "type": "u32"},
            {"name": "battle_type", "type": "u32"},
        ],
    },
    {
        "accessor": "BossBattleQuest",
        "file": "BossBattleQuestTemplateTb",
        "key_field": "id",
        "fields": [
            {"name": "id", "type": "u32"},
            {"name": "battle_event_id", "type": "u32"},
        ],
    },
]


class ConvertError(Exception):
    pass


# ---------------------------------------------------------------------------
# Zig metadata parsing
# ---------------------------------------------------------------------------


def _match_brace_block(text: str, open_pos: int) -> tuple[str, int]:
    """从 text[open_pos] 的 '{' 开始返回 (内部文本, 结束位置后一位)。"""
    if text[open_pos] != "{":
        raise ConvertError("expected '{'")
    depth = 0
    for i in range(open_pos, len(text)):
        ch = text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[open_pos + 1 : i], i + 1
    raise ConvertError("unbalanced braces")


def parse_type_name(text: str) -> dict[str, Any]:
    t = text.strip()
    m = re.fullmatch(r"\[(\d+)\](.+)", t)
    if m:
        return {
            "kind": "array",
            "length": int(m.group(1)),
            "element": parse_type_name(m.group(2)),
        }
    if t == "String":
        return {"kind": "string"}
    if t == "bool":
        return {"kind": "bool"}
    if t in ("u32", "i32"):
        return {"kind": "int", "bits": 32, "signed": t.startswith("i")}
    if t in ("u64", "i64"):
        return {"kind": "int", "bits": 64, "signed": t.startswith("i")}
    if t in ("u16", "i16"):
        return {"kind": "int", "bits": 16, "signed": t.startswith("i")}
    if t in ("u8", "i8"):
        return {"kind": "int", "bits": 8, "signed": t.startswith("i")}
    if re.fullmatch(r"[A-Za-z_]\w*", t):
        return {"kind": "struct", "name": t}
    raise ConvertError(f"unsupported template field type: {text!r}")


def type_size(desc: dict[str, Any]) -> int:
    kind = desc["kind"]
    if kind == "int":
        return desc["bits"] // 8
    if kind == "bool":
        return 1
    if kind == "string":
        return 4
    if kind == "array":
        return desc["length"] * type_size(desc["element"])
    if kind == "struct":
        return sum(type_size(f["type"]) for f in desc["_fields"])
    raise ConvertError(f"no size for {desc}")


def type_align(desc: dict[str, Any]) -> int:
    kind = desc["kind"]
    if kind == "int":
        return desc["bits"] // 8
    if kind == "bool":
        return 1
    if kind == "string":
        return 4
    if kind == "array":
        return type_align(desc["element"])
    if kind == "struct":
        return max((type_align(f["type"]) for f in desc["_fields"]), default=1)
    raise ConvertError(f"no alignment for {desc}")


def _strip_internal(desc: dict[str, Any]) -> dict[str, Any]:
    """去掉内部 _fields 键，生成 JSON 可序列化 type 描述。"""
    if desc["kind"] == "array":
        return {
            "kind": "array",
            "length": desc["length"],
            "element": _strip_internal(desc["element"]),
        }
    if desc["kind"] == "struct":
        return {"kind": "struct", "name": desc["name"]}
    return dict(desc)


def parse_converter_metadata(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")

    # 辅助 extern struct（如 Property { id: u32, value: i32 }）
    structs: dict[str, dict[str, Any]] = {}
    for m in re.finditer(r"(?m)^const (\w+) = extern struct \{", text):
        name = m.group(1)
        block, _ = _match_brace_block(text, text.index("{", m.start()))
        fields = []
        for fm in re.finditer(r"^\s+(\w+):\s*(.+?),\s*$", block, re.M):
            fields.append({"name": fm.group(1), "type": parse_type_name(fm.group(2))})
        structs[name] = {"name": name, "fields": fields}

    def resolve_structs(desc: dict[str, Any]) -> None:
        if desc["kind"] == "array":
            resolve_structs(desc["element"])
        elif desc["kind"] == "struct":
            if desc["name"] not in structs:
                raise ConvertError(f"unknown struct in template metadata: {desc['name']}")
            desc["_fields"] = [
                {"name": f["name"], "type": f["type"]} for f in structs[desc["name"]]["fields"]
            ]
            for f in desc["_fields"]:
                resolve_structs(f["type"])

    for struct in structs.values():
        for field in struct["fields"]:
            resolve_structs(field["type"])

    # template_tb_list
    list_m = re.search(r"const template_tb_list:.*?= &\.\{(.*?)\n\};", text, re.S)
    if not list_m:
        raise ConvertError("template_tb_list not found")
    file_to_template: list[tuple[str, str]] = []
    for m in re.finditer(r'\.\{\s*"([^"]+)"\s*,\s*(\w+)\s*\}', list_m.group(1)):
        file_to_template.append((m.group(1), m.group(2)))

    # 每个 Template 定义：输出字段 + Fbs 字段序
    templates: dict[str, dict[str, Any]] = {}
    for file_name, template_name in file_to_template:
        marker = f"const {template_name} = struct {{"
        pos = text.find(marker)
        if pos < 0:
            raise ConvertError(f"template definition not found: {template_name}")
        block, _ = _match_brace_block(text, text.index("{", pos))

        pre = block
        if "const array_defaults" in pre:
            pre = pre.split("const array_defaults", 1)[0]
        if "const Fbs" in pre:
            pre = pre.split("const Fbs", 1)[0]
        out_fields: list[dict[str, Any]] = []
        for fm in re.finditer(r"^\s{4}(\w+):\s*(.+?),\s*$", pre, re.M):
            out_fields.append({"name": fm.group(1), "type": parse_type_name(fm.group(2))})
        for field in out_fields:
            resolve_structs(field["type"])

        fbs_pos = block.find("const Fbs = struct {")
        if fbs_pos < 0:
            raise ConvertError(f"Fbs not found for {template_name}")
        fbs_block, _ = _match_brace_block(block, block.index("{", fbs_pos))
        fbs_fields: list[dict[str, Any]] = []
        for fm in re.finditer(r"^\s+(\w+):\s*(.+?),\s*$", fbs_block, re.M):
            fbs_fields.append({"name": fm.group(1), "kind": fm.group(2).strip()})

        fbs_index = {f["name"]: i for i, f in enumerate(fbs_fields)}
        for field in out_fields:
            if field["name"] not in fbs_index:
                raise ConvertError(
                    f"{template_name}.{field['name']} missing in Fbs fields"
                )
            field["fbs_index"] = fbs_index[field["name"]]
            field["fbs_kind"] = fbs_fields[field["fbs_index"]]["kind"]
            field["size"] = type_size(field["type"])
            field["align"] = type_align(field["type"])

        templates[file_name] = {
            "template": template_name,
            "fields": out_fields,
        }

    return {
        "structs": {
            name: {"fields": [{"name": f["name"], "type": _strip_internal(f["type"])} for f in s["fields"]]}
            for name, s in structs.items()
        },
        "templates": templates,
    }


def parse_templates_zig(path: Path) -> list[dict[str, str]]:
    """从 src/templates.zig 解析访问名 / 文件 / key 字段。"""
    text = path.read_text(encoding="utf-8")
    result: list[dict[str, str]] = []
    for m in re.finditer(r"(?m)^pub const (\w+) = struct \{", text):
        accessor = m.group(1)
        block, _ = _match_brace_block(text, text.index("{", m.start()))
        tm = re.search(
            r'TemplateTb\((\w+),\s*"([^"]+)",\s*\.(\w+)\)', block
        )
        if not tm:
            continue
        fields: list[dict[str, str]] = []
        for line in block.splitlines():
            fm = re.match(r"^    (\w+):\s*(.+?),\s*$", line)
            if fm and not line.strip().startswith("pub const"):
                fields.append({"name": fm.group(1), "type": fm.group(2)})
        result.append(
            {
                "accessor": accessor,
                "file": tm.group(2),
                "key_field": tm.group(3),
                "fields": fields,
            }
        )
    return result


# ---------------------------------------------------------------------------
# FlatBuffers table list reading
# ---------------------------------------------------------------------------


def _u16(data: bytes, off: int) -> int:
    return struct.unpack_from("<H", data, off)[0]


def _u32(data: bytes, off: int) -> int:
    return struct.unpack_from("<I", data, off)[0]


def _i32(data: bytes, off: int) -> int:
    return struct.unpack_from("<i", data, off)[0]


def _fbs_int_type(kind: str) -> tuple[int, bool]:
    m = re.fullmatch(r"fbs\.Int\((u|i)(\d+)\)", kind)
    if not m:
        raise ConvertError(f"not fbs.Int: {kind}")
    bits = int(m.group(2))
    return bits, m.group(1) == "i"


def _read_primitive(data: bytes, pos: int, desc: dict[str, Any]) -> Any:
    kind = desc["kind"]
    if kind == "int":
        bits = desc["bits"]
        fmt = {8: "b" if desc["signed"] else "B",
               16: "h" if desc["signed"] else "H",
               32: "i" if desc["signed"] else "I",
               64: "q" if desc["signed"] else "Q"}[bits]
        return struct.unpack_from("<" + fmt, data, pos)[0]
    if kind == "bool":
        return data[pos] != 0
    raise ConvertError(f"not primitive: {desc}")


def _read_struct(data: bytes, pos: int, desc: dict[str, Any]) -> bytes:
    """把结构体字段按顺序编码为列式字节（little-endian，无填充）。"""
    out = bytearray()
    cursor = pos
    for field in desc["_fields"]:
        fdesc = field["type"]
        if fdesc["kind"] in ("int", "bool"):
            size = type_size(fdesc)
            out += data[cursor : cursor + size]
            cursor += size
        else:
            raise ConvertError(f"unsupported struct field type: {fdesc}")
    return bytes(out)


def _read_fbs_field(
    data: bytes,
    table_base: int,
    offset: int,
    fbs_kind: str,
    field_meta: dict[str, Any],
) -> Any:
    """读取一个 fbs 字段，返回列式存储值（bytes 用于 struct/array 直接拼接）。"""
    ftype = field_meta["type"]
    if fbs_kind == "fbs.Discard":
        return None
    if fbs_kind.startswith("fbs.Int("):
        bits, signed = _fbs_int_type(fbs_kind)
        if offset == 0:
            return 0
        fmt = ("<i" if signed else "<I") if bits == 32 else ("<q" if signed else "<Q")
        return struct.unpack_from(fmt, data, table_base + offset)[0]
    if fbs_kind == "fbs.Bool":
        if offset == 0:
            return False
        return data[table_base + offset] != 0
    if fbs_kind == "fbs.String":
        if offset == 0:
            return b""
        payload_offset = _i32(data, table_base + offset)
        payload_pos = table_base + offset + payload_offset
        length = _u32(data, payload_pos)
        return data[payload_pos + 4 : payload_pos + 4 + length]
    if fbs_kind.startswith("fbs.IntArray("):
        length = ftype["length"]
        if offset == 0:
            return b"\x00" * length * 4
        payload_offset = _i32(data, table_base + offset)
        payload_pos = table_base + offset + payload_offset
        count = _u32(data, payload_pos)
        if count > length:
            raise ConvertError(f"IntArray count {count} exceeds length {length}")
        out = bytearray(b"\x00" * length * 4)
        for i in range(count):
            val = _u32(data, payload_pos + 4 + i * 4)
            struct.pack_into("<I", out, i * 4, val)
        return bytes(out)
    if fbs_kind.startswith("fbs.Struct("):
        elem_desc = ftype
        default = b"\x00" * type_size(elem_desc)
        if offset == 0:
            return default
        return _read_struct(data, table_base + offset, elem_desc)
    if fbs_kind.startswith("fbs.StructArray("):
        assert ftype["kind"] == "array"
        elem_desc = ftype["element"]
        length = ftype["length"]
        elem_size = type_size(elem_desc)
        if offset == 0:
            return b"\x00" * length * elem_size
        payload_offset = _i32(data, table_base + offset)
        payload_pos = table_base + offset + payload_offset
        count = _u32(data, payload_pos)
        if count > length:
            raise ConvertError(f"StructArray count {count} exceeds length {length}")
        out = bytearray(b"\x00" * length * elem_size)
        for i in range(count):
            item = _read_struct(data, payload_pos + 4 + i * elem_size, elem_desc)
            out[i * elem_size : (i + 1) * elem_size] = item
        return bytes(out)
    raise ConvertError(f"unsupported fbs kind: {fbs_kind}")


def _field_bytes(
    fbs_kind: str,
    field_meta: dict[str, Any],
    value: Any,
) -> bytes:
    ftype = field_meta["type"]
    if ftype["kind"] == "string":
        raise AssertionError("string handled separately")
    if fbs_kind.startswith("fbs.Int("):
        bits, signed = _fbs_int_type(fbs_kind)
        fmt = ("<i" if signed else "<I") if bits == 32 else ("<q" if signed else "<Q")
        return struct.pack(fmt, value)
    if fbs_kind == "fbs.Bool":
        return b"\x01" if value else b"\x00"
    if fbs_kind.startswith(("fbs.IntArray(", "fbs.Struct(", "fbs.StructArray(")):
        return bytes(value)
    raise ConvertError(f"cannot serialize fbs kind {fbs_kind}")


class StringTable:
    def __init__(self) -> None:
        self.interned: dict[bytes, int] = {}
        self.buf = bytearray()
        self.empty = 0xFFFFFFFF

    def put(self, raw: bytes) -> int:
        if len(raw) == 0:
            return self.empty
        existing = self.interned.get(raw)
        if existing is not None:
            return existing
        offset = len(self.buf)
        self.interned[raw] = offset
        self.buf += raw
        self.buf.append(0)
        return offset


def convert_template_table(
    raw_path: Path,
    meta: dict[str, Any],
) -> tuple[bytes, int]:
    data = raw_path.read_bytes()
    fields: list[dict[str, Any]] = meta["fields"]
    fbs_count = max(f["fbs_index"] for f in fields) + 1
    parsed = read_fbs_items_with_base(data, fbs_count)
    item_count = len(parsed)
    string_table = StringTable()
    columns = [bytearray() for _ in fields]
    for table_base, offsets in parsed:
        for field, col in zip(fields, columns):
            offset = offsets[field["fbs_index"]]
            value = _read_fbs_field(
                data, table_base, offset, field["fbs_kind"], field
            )
            ftype = field["type"]
            if ftype["kind"] == "string":
                col += struct.pack("<I", string_table.put(value))
            else:
                col += _field_bytes(field["fbs_kind"], field, value)

    return build_table_binary(fields, columns, item_count, string_table), item_count


def read_fbs_items_with_base(
    data: bytes,
    fbs_field_count: int,
) -> list[tuple[int, list[int]]]:
    root_offset = _i32(data, 0)
    root_vtable_offset = root_offset - _i32(data, root_offset)
    first_field_offset = _u16(data, root_vtable_offset + 2)
    item_count_offset = root_offset + first_field_offset
    item_count = _u32(data, item_count_offset)
    items_base = item_count_offset + 4
    result: list[tuple[int, list[int]]] = []
    for item_index in range(item_count):
        item_slot = items_base + item_index * 4
        item_offset = _u32(data, item_slot)
        table_base = item_slot + item_offset
        vtable_sub = _i32(data, table_base)
        vtable_base = table_base - vtable_sub
        vtable_size = _u16(data, vtable_base)
        offsets: list[int] = []
        for field_index in range(fbs_field_count):
            offset_pos = 4 + field_index * 2
            if offset_pos + 2 > vtable_size:
                offsets.append(0)
            else:
                offsets.append(_u16(data, vtable_base + offset_pos))
        result.append((table_base, offsets))
    return result


def build_table_binary(
    fields: list[dict[str, Any]],
    columns: list[bytearray],
    item_count: int,
    string_table: StringTable,
) -> bytes:
    header_len = 4 + 4 * len(fields)
    first_align = fields[0]["align"] if fields else 4
    data_start = (header_len + first_align - 1) // first_align * first_align
    offsets: list[int] = []
    position = 0
    for field, col in zip(fields, columns):
        offsets.append(position)
        position += len(col)
    out = bytearray()
    out += struct.pack("<I", item_count)
    for off in offsets:
        out += struct.pack("<I", off)
    out += b"\x00" * (data_start - len(out))
    for col in columns:
        out += col
    out += string_table.buf
    return bytes(out)


# ---------------------------------------------------------------------------
# main conversion
# ---------------------------------------------------------------------------


def convert(upstream_dir: str | Path, output_dir: str | Path) -> dict[str, Any]:
    upstream = Path(upstream_dir)
    output = Path(output_dir)

    converter_zig = upstream / "build" / "convert-templatetb.zig"
    templates_zig = upstream / "src" / "templates.zig"
    if not converter_zig.is_file():
        raise ConvertError(f"missing {converter_zig}")
    if not templates_zig.is_file():
        raise ConvertError(f"missing {templates_zig}")

    meta = parse_converter_metadata(converter_zig)
    accessors = parse_templates_zig(templates_zig)
    # 注入 CN 分支尚未包含的 3 张精英/Boss 模板表元数据
    for file_name, extra in _EXTRA_TEMPLATES.items():
        meta["templates"].setdefault(file_name, extra)
    existing_files = {acc["file"] for acc in accessors}
    for acc in _EXTRA_ACCESSORS:
        if acc["file"] not in existing_files:
            accessors.append(acc)

    out_tables = output / "template_tb"
    out_tables.mkdir(parents=True, exist_ok=True)
    (output / "levelworld").mkdir(parents=True, exist_ok=True)
    (output / "encryption").mkdir(parents=True, exist_ok=True)

    tables_meta: dict[str, Any] = {
        "structs": meta["structs"],
        "tables": {},
    }

    accessor_by_file: dict[str, list[dict[str, str]]] = {}
    for acc in accessors:
        accessor_by_file.setdefault(acc["file"], []).append(acc)

    converted = 0
    for file_name, tmpl_meta in meta["templates"].items():
        raw_path = upstream / "assets" / "TemplateTb" / f"{file_name}.bin"
        if not raw_path.is_file() and file_name in _EXTRA_TEMPLATES:
            # 回退：从相邻 zinni 的 OS 构建缓存里找这 3 张原始表
            for candidate in (
                Path(__file__).resolve().parents[1]
                / ".."
                / "convenantofdayat"
                / "zinni"
                / ".zig-cache"
                / "o"
            ).glob(f"*/assets/dist/TemplateTb/{file_name}.bin"):
                raw_path = candidate
                break
        if not raw_path.is_file():
            raise ConvertError(f"missing template input: {raw_path}")
        binary, count = convert_template_table(raw_path, tmpl_meta)
        (out_tables / f"{file_name}.bin").write_bytes(binary)
        converted += 1
        for acc in accessor_by_file.get(file_name, []):
            zfields = acc.get("fields", [])
            if len(zfields) != len(tmpl_meta["fields"]):
                raise ConvertError(
                    f"{acc['accessor']}: field count mismatch with converter "
                    f"({len(zfields)} vs {len(tmpl_meta['fields'])})"
                )
            names = [zf["name"] for zf in zfields]
            if acc["key_field"] not in names:
                raise ConvertError(
                    f"{acc['accessor']}: key field {acc['key_field']!r} not in fields"
                )
            tables_meta["tables"][acc["accessor"]] = {
                "file": f"template_tb/{file_name}.bin",
                "key_field": acc["key_field"],
                "fields": [
                    {
                        "name": zfields[i]["name"],
                        "type": _strip_internal(f["type"]),
                        "size": f["size"],
                    }
                    for i, f in enumerate(tmpl_meta["fields"])
                ],
            }

    # textmap：上游已转换为 zinni 列式格式，直接复制并补元数据
    textmap_src = upstream / "assets" / "textmap.bin"
    if not textmap_src.is_file():
        raise ConvertError(f"missing {textmap_src}")
    shutil.copyfile(textmap_src, output / "textmap.bin")
    for acc in accessor_by_file.get("assets/textmap.bin", []):
        tables_meta["tables"][acc["accessor"]] = {
            "file": "textmap.bin",
            "key_field": acc["key_field"],
            "fields": [
                {"name": "key", "type": {"kind": "string"}, "size": 4},
                {"name": "value", "type": {"kind": "string"}, "size": 4},
            ],
        }

    # LevelWorld 二进制直接复制
    for name in ("ConfigFloor.bin", "ConfigGroup.bin"):
        src = upstream / "assets" / "LevelWorld" / "bin" / name
        if not src.is_file():
            raise ConvertError(f"missing {src}")
        shutil.copyfile(src, output / "levelworld" / name)

    # 加密资产直接复制
    for name in ("client_secret_key.txt", "initial_vector.bin"):
        src = upstream / "assets" / "encryption" / name
        if not src.is_file():
            raise ConvertError(f"missing {src}")
        shutil.copyfile(src, output / "encryption" / name)

    (output / "tables.json").write_text(
        json.dumps(tables_meta, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8",
    )
    return {
        "templates_converted": converted,
        "tables_metadata": len(tables_meta["tables"]),
        "output": str(output),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--upstream", default=DEFAULT_UPSTREAM)
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        summary = convert(args.upstream, args.output)
    except ConvertError as exc:
        print(f"convert_assets: {exc}", file=sys.stderr)
        return 1
    print(
        f"wrote {summary['output']}: "
        f"{summary['templates_converted']} template tables, "
        f"{summary['tables_metadata']} table metadata entries"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

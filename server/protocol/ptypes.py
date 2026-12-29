"""动态 protobuf 编解码运行时（对应 zinni src/protobuf.zig）。

schema 来自 tools/extract_schema.py 生成的 server/data/generated/schema.json。
支持：
- 字段级 XOR 掩码（xor_by_field，仅整数）；
- 逐字段 zig-zag（encoding_by_field）；
- optional / repeated（含 packed 解码）/ KeyValue 映射项 / oneof；
- 枚举未知值回落 0、未知字段跳过（不保留）；
- 默认值省略，非 packed repeated 编码，与 zinni 的 wire 行为一致。
"""
from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any, Iterable, Mapping

DEFAULT_SCHEMA_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "generated" / "schema.json"
)


class DecodeError(Exception):
    pass


class EncodeError(Exception):
    pass


_RAW_SCHEMA: dict[str, Any] | None = None
_MESSAGES: dict[str, Any] = {}
_ENUMS: dict[str, dict[str, int]] = {}
_ENUM_VALUE_SETS: dict[str, frozenset[int]] = {}
_DESCRIPTOR_CACHE: dict[str, "_MessageDescriptor"] = {}
_CLASS_CACHE: dict[str, type["Message"]] = {}
_CMD_REQUEST_INDEX: dict[int, str] | None = None


class KeyValue:
    """对应 protobuf.zig 的 KeyValue(K, V)（wire 字段 1=key、2=value）。"""

    __slots__ = ("key", "value")

    def __init__(self, key: Any = None, value: Any = None) -> None:
        self.key = key
        self.value = value

    def __repr__(self) -> str:
        return f"KeyValue({self.key!r}, {self.value!r})"

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, KeyValue)
            and self.key == other.key
            and self.value == other.value
        )


class _Field:
    __slots__ = (
        "name",
        "number",
        "type",
        "repeated",
        "optional",
        "oneof",
        "xor",
        "encoding",
    )

    def __init__(self, raw: Mapping[str, Any]) -> None:
        self.name: str = raw["name"]
        self.number: int = raw["number"]
        self.type: dict[str, Any] = raw["type"]
        self.repeated: bool = bool(raw.get("repeated", False))
        self.optional: bool = bool(raw.get("optional", False))
        self.oneof: str | None = raw.get("oneof")
        self.xor: int = int(raw.get("xor", 0))
        self.encoding: str = raw.get("encoding", "normal")


class _MessageDescriptor:
    __slots__ = ("name", "cmd_id", "fields", "by_number", "layout", "oneofs")

    def __init__(self, name: str, raw: Mapping[str, Any]) -> None:
        self.name = name
        self.cmd_id: int | None = raw.get("cmd_id")
        self.fields: dict[str, _Field] = {
            f["name"]: _Field(f) for f in raw["fields"]
        }
        self.by_number: dict[int, _Field] = {
            f.number: f for f in self.fields.values()
        }
        self.layout: list[dict[str, Any]] = raw.get("layout", [])
        self.oneofs: dict[str, list[str]] = raw.get("oneofs", {})


def load_schema(path: str | Path | None = None) -> dict[str, Any]:
    """加载 schema.json 并重置类/描述符缓存。"""
    global _RAW_SCHEMA, _MESSAGES, _ENUMS, _ENUM_VALUE_SETS
    schema_path = Path(path) if path is not None else DEFAULT_SCHEMA_PATH
    try:
        raw = json.loads(schema_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise FileNotFoundError(
            f"schema not found at {schema_path}; run tools/extract_schema.py first"
        ) from exc
    _RAW_SCHEMA = raw
    _MESSAGES = raw["messages"]
    _ENUMS = {name: enum["values"] for name, enum in raw["enums"].items()}
    _ENUM_VALUE_SETS = {
        name: frozenset(values.values()) for name, values in _ENUMS.items()
    }
    _DESCRIPTOR_CACHE.clear()
    _CLASS_CACHE.clear()
    global _CMD_REQUEST_INDEX
    _CMD_REQUEST_INDEX = None
    return raw


def schema_loaded() -> bool:
    return _RAW_SCHEMA is not None


def _ensure_loaded() -> None:
    if _RAW_SCHEMA is None:
        load_schema()


def schema_meta() -> dict[str, Any]:
    _ensure_loaded()
    assert _RAW_SCHEMA is not None
    return dict(_RAW_SCHEMA.get("meta", {}))


def has_message(name: str) -> bool:
    _ensure_loaded()
    return name in _MESSAGES


def has_enum(name: str) -> bool:
    _ensure_loaded()
    return name in _ENUMS


def get_message_schema(name: str) -> dict[str, Any]:
    _ensure_loaded()
    try:
        return _MESSAGES[name]
    except KeyError:
        raise KeyError(f"unknown protobuf message: {name}") from None


def get_enum_values(name: str) -> dict[str, int]:
    _ensure_loaded()
    return dict(_ENUMS[name])


def get_cmd_id(name: str) -> int | None:
    _ensure_loaded()
    return _MESSAGES[name].get("cmd_id")


def request_message_name(cmd_id: int) -> str | None:
    """cmd_id -> 最可能的请求/通知消息名（优先 CsReq，其次 Notify）。"""
    global _CMD_REQUEST_INDEX
    _ensure_loaded()
    if _CMD_REQUEST_INDEX is None:
        index: dict[int, tuple[int, str]] = {}
        for name, meta in _MESSAGES.items():
            cmd = meta.get("cmd_id")
            if cmd is None:
                continue
            if name.endswith("CsReq"):
                score = 3
            elif name.endswith("Notify"):
                score = 2
            else:
                score = 1
            current = index.get(cmd)
            if current is None or score > current[0]:
                index[cmd] = (score, name)
        _CMD_REQUEST_INDEX = {cmd: name for cmd, (_score, name) in index.items()}
    return _CMD_REQUEST_INDEX.get(cmd_id)


def _descriptor(name: str) -> _MessageDescriptor:
    _ensure_loaded()
    desc = _DESCRIPTOR_CACHE.get(name)
    if desc is None:
        try:
            raw = _MESSAGES[name]
        except KeyError:
            raise KeyError(f"unknown protobuf message: {name}") from None
        desc = _MessageDescriptor(name, raw)
        _DESCRIPTOR_CACHE[name] = desc
    return desc


def _default_for_type(type_spec: Mapping[str, Any]) -> Any:
    kind = type_spec["kind"]
    if kind in ("int", "enum"):
        return 0
    if kind == "bool":
        return False
    if kind == "float":
        return 0.0
    if kind == "bytes":
        return b""
    if kind == "message":
        return None
    if kind == "key_value":
        return None
    raise EncodeError(f"unsupported type kind: {kind}")


def _default_for_field(field: _Field) -> Any:
    if field.repeated:
        return []
    if field.optional or field.oneof is not None:
        return None
    return _default_for_type(field.type)


class Message:
    """动态消息实例：字段通过属性访问（或 *_field 方法）。"""

    __slots__ = ("_values",)
    _descriptor: _MessageDescriptor

    def __init__(self, **kwargs: Any) -> None:
        desc = self._descriptor
        values: dict[str, Any] = {}
        for field in desc.fields.values():
            values[field.name] = _default_for_field(field)
        object.__setattr__(self, "_values", values)
        for key, value in kwargs.items():
            self.set_field(key, value)

    @property
    def type_name(self) -> str:
        return self._descriptor.name

    def get_field(self, name: str) -> Any:
        try:
            return self._values[name]
        except KeyError:
            raise AttributeError(name) from None

    def set_field(self, name: str, value: Any) -> None:
        if name not in self._descriptor.fields:
            raise AttributeError(f"{self.type_name} has no field {name!r}")
        self._values[name] = value

    def __getattr__(self, name: str) -> Any:
        try:
            return object.__getattribute__(self, "_values")[name]
        except KeyError:
            raise AttributeError(
                f"{type(self).__name__!r} object has no attribute {name!r}"
            ) from None

    def __setattr__(self, name: str, value: Any) -> None:
        if name == "_values":
            object.__setattr__(self, name, value)
            return
        values = object.__getattribute__(self, "_values")
        if name not in values:
            raise AttributeError(f"{self.type_name} has no field {name!r}")
        values[name] = value

    def __getitem__(self, name: str) -> Any:
        return self._values[name]

    def __setitem__(self, name: str, value: Any) -> None:
        if name not in self._values:
            raise KeyError(name)
        self._values[name] = value

    def __contains__(self, name: object) -> bool:
        return name in self._values

    def set_oneof(self, group: str, variant: str, value: Any) -> None:
        variants = self._descriptor.oneofs.get(group)
        if variants is None or variant not in variants:
            raise ValueError(f"unknown oneof {group}.{variant}")
        for other in variants:
            self._values[other] = None
        self._values[variant] = value

    def get_oneof(self, group: str) -> tuple[str, Any] | None:
        variants = self._descriptor.oneofs.get(group)
        if variants is None:
            raise ValueError(f"unknown oneof group: {group}")
        for variant in variants:
            value = self._values.get(variant)
            if value is not None:
                return variant, value
        return None

    def to_dict(self) -> dict[str, Any]:
        return {name: _to_plain(value) for name, value in self._values.items()}

    def encode(self) -> bytes:
        return encode(self)

    def __repr__(self) -> str:
        non_empty = {
            name: value
            for name, value in self._values.items()
            if value not in (None, 0, 0.0, False, b"") and value != []
        }
        return f"{self.type_name}({non_empty!r})"


def _to_plain(value: Any) -> Any:
    if isinstance(value, Message):
        return value.to_dict()
    if isinstance(value, KeyValue):
        return {"key": _to_plain(value.key), "value": _to_plain(value.value)}
    if isinstance(value, list):
        return [_to_plain(v) for v in value]
    if isinstance(value, bytes):
        return value
    return value


def message_class(name: str) -> type[Message]:
    _ensure_loaded()
    cls = _CLASS_CACHE.get(name)
    if cls is None:
        desc = _descriptor(name)
        cls = type(name, (Message,), {"_descriptor": desc, "__slots__": ()})
        _CLASS_CACHE[name] = cls
    return cls


def make(name: str, /, **fields: Any) -> Message:
    # 消息类型名使用仅位置参数，避免与字段名（如 QuickTeam.name）冲突
    return message_class(name)(**fields)


# ---------------------------------------------------------------------------
# varint / wire helpers
# ---------------------------------------------------------------------------


def _write_varint(value: int, out: bytearray) -> None:
    if value < 0:
        raise EncodeError(f"negative varint: {value}")
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return


def _encode_varint(value: int) -> bytes:
    out = bytearray()
    _write_varint(value, out)
    return bytes(out)


def _read_varint(data: memoryview, pos: int) -> tuple[int, int]:
    result = 0
    shift = 0
    while True:
        if pos >= len(data):
            raise DecodeError("truncated varint")
        byte = data[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            return result & 0xFFFFFFFFFFFFFFFF, pos
        shift += 7
        if shift >= 70:
            raise DecodeError("varint too long")


def _wire_type_of(type_spec: Mapping[str, Any]) -> int:
    kind = type_spec["kind"]
    if kind in ("int", "enum", "bool"):
        return 0
    if kind == "float":
        return 5 if type_spec["bits"] == 32 else 1
    if kind in ("bytes", "message", "key_value"):
        return 2
    raise EncodeError(f"unsupported type kind: {kind}")


def _skip_field(data: memoryview, pos: int, wire_type: int) -> int:
    if wire_type == 0:
        _, pos = _read_varint(data, pos)
        return pos
    if wire_type == 1:
        if pos + 8 > len(data):
            raise DecodeError("truncated fixed64")
        return pos + 8
    if wire_type == 2:
        length, pos = _read_varint(data, pos)
        if pos + length > len(data):
            raise DecodeError("truncated length-prefixed field")
        return pos + length
    if wire_type == 5:
        if pos + 4 > len(data):
            raise DecodeError("truncated fixed32")
        return pos + 4
    raise DecodeError(f"invalid wire type: {wire_type}")


# ---------------------------------------------------------------------------
# encoding
# ---------------------------------------------------------------------------


def _should_encode(type_spec: Mapping[str, Any], value: Any) -> bool:
    kind = type_spec["kind"]
    if kind == "bool":
        return bool(value)
    if kind in ("int", "enum"):
        return int(value) != 0
    if kind == "float":
        return float(value) != 0.0
    if kind == "bytes":
        return len(value) != 0
    if kind in ("message", "key_value"):
        return value is not None
    raise EncodeError(f"unsupported type kind: {kind}")


def _encode_int_payload(
    type_spec: Mapping[str, Any],
    value: Any,
    xor: int = 0,
    encoding: str = "normal",
) -> bytes:
    bits = int(type_spec["bits"])
    width_mask = (1 << bits) - 1
    raw = int(value) & width_mask
    if xor:
        raw ^= xor & width_mask
    if encoding == "zig_zag" and type_spec.get("signed"):
        signed = raw - (1 << bits) if raw >= (1 << (bits - 1)) else raw
        raw = ((signed << 1) ^ (signed >> (bits - 1))) & width_mask
    return _encode_varint(raw)


def _encode_scalar_payload(
    type_spec: Mapping[str, Any],
    value: Any,
    xor: int = 0,
    encoding: str = "normal",
) -> bytes:
    kind = type_spec["kind"]
    if kind == "bool":
        return b"\x01" if value else b"\x00"
    if kind == "int":
        return _encode_int_payload(type_spec, value, xor, encoding)
    if kind == "enum":
        # zinni: writeVarInt(i32, @backingInt(value))，不做 xor。
        return _encode_varint(int(value) & 0xFFFFFFFF)
    if kind == "float":
        if type_spec["bits"] == 32:
            return struct.pack("<f", float(value))
        return struct.pack("<d", float(value))
    raise EncodeError(f"not a scalar type: {kind}")


def _encode_message_body(
    desc: _MessageDescriptor,
    values: Mapping[str, Any],
    out: bytearray,
) -> None:
    def emit_field(field: _Field, value: Any) -> None:
        wire_type = _wire_type_of(field.type)
        wire_tag = (field.number << 3) | wire_type
        if field.repeated:
            if not value:
                return
            for item in value:
                _write_varint(wire_tag, out)
                _write_payload(field.type, item, field.xor, field.encoding, out)
        elif field.optional or field.oneof is not None:
            if value is None:
                return
            _write_varint(wire_tag, out)
            _write_payload(field.type, value, field.xor, field.encoding, out)
        else:
            if not _should_encode(field.type, value):
                return
            _write_varint(wire_tag, out)
            _write_payload(field.type, value, field.xor, field.encoding, out)

    for entry in desc.layout:
        if "field" in entry:
            field_name = entry["field"]
            emit_field(desc.fields[field_name], values.get(field_name))
        elif "oneof" in entry:
            group = entry["oneof"]
            for variant in entry.get("variants", []):
                value = values.get(variant)
                if value is not None:
                    emit_field(desc.fields[variant], value)
                    break


def _write_payload(
    type_spec: Mapping[str, Any],
    value: Any,
    xor: int,
    encoding: str,
    out: bytearray,
) -> None:
    kind = type_spec["kind"]
    if kind in ("bool", "int", "enum", "float"):
        out += _encode_scalar_payload(type_spec, value, xor, encoding)
        return
    if kind == "bytes":
        data = value.encode("utf-8") if isinstance(value, str) else bytes(value)
        _write_varint(len(data), out)
        out += data
        return
    if kind == "message":
        body = encode(value) if isinstance(value, Message) else encode_message(
            type_spec["name"], value
        )
        _write_varint(len(body), out)
        out += body
        return
    if kind == "key_value":
        body = _encode_key_value(type_spec, value)
        _write_varint(len(body), out)
        out += body
        return
    raise EncodeError(f"unsupported type kind: {kind}")


def _encode_key_value(type_spec: Mapping[str, Any], value: Any) -> bytes:
    if isinstance(value, KeyValue):
        key_value, val_value = value.key, value.value
    elif isinstance(value, Mapping):
        key_value = value.get("key")
        val_value = value.get("value")
    elif isinstance(value, (tuple, list)) and len(value) == 2:
        key_value, val_value = value[0], value[1]
    else:
        raise EncodeError(f"cannot encode KeyValue from {type(value).__name__}")

    out = bytearray()
    key_type = type_spec["key"]
    if key_value is not None and _should_encode(key_type, key_value):
        _write_varint((1 << 3) | _wire_type_of(key_type), out)
        _write_payload(key_type, key_value, 0, "normal", out)
    val_type = type_spec["value"]
    if val_value is not None and _should_encode(val_type, val_value):
        _write_varint((2 << 3) | _wire_type_of(val_type), out)
        _write_payload(val_type, val_value, 0, "normal", out)
    return bytes(out)


def encode_message(name: str, values: Any) -> bytes:
    """把 dict / Message 编码为指定消息的字节。"""
    desc = _descriptor(name)
    if isinstance(values, Message):
        mapping = values._values
    elif isinstance(values, Mapping):
        mapping = values
    else:
        raise EncodeError(f"unsupported message value: {type(values).__name__}")
    out = bytearray()
    _encode_message_body(desc, mapping, out)
    return bytes(out)


def encode(message: Message) -> bytes:
    if not isinstance(message, Message):
        type_name = getattr(message, "type_name", None)
        if isinstance(type_name, str):
            return encode_message(type_name, message)
        raise EncodeError("encode() expects a Message instance")
    out = bytearray()
    _encode_message_body(message._descriptor, message._values, out)
    return bytes(out)


# ---------------------------------------------------------------------------
# decoding
# ---------------------------------------------------------------------------


def _decode_int(
    type_spec: Mapping[str, Any],
    data: memoryview,
    pos: int,
    xor: int = 0,
) -> tuple[int, int]:
    raw, pos = _read_varint(data, pos)
    bits = int(type_spec["bits"])
    width_mask = (1 << bits) - 1
    if bits < 64:
        raw &= width_mask
    if xor:
        raw ^= xor & width_mask
    if type_spec.get("signed"):
        if raw >= (1 << (bits - 1)):
            raw -= 1 << bits
    return raw, pos


def _decode_enum(
    type_spec: Mapping[str, Any],
    data: memoryview,
    pos: int,
) -> tuple[int, int]:
    raw, pos = _read_varint(data, pos)
    raw &= 0xFFFFFFFF
    if raw >= 0x80000000:
        raw -= 1 << 32
    value_set = _ENUM_VALUE_SETS.get(type_spec["name"], frozenset())
    if raw not in value_set:
        raw = 0
    return raw, pos


def _decode_value_inline(
    type_spec: Mapping[str, Any],
    data: memoryview,
    pos: int,
    xor: int = 0,
) -> tuple[Any, int]:
    """解码非 repeated 的单个值（用于普通字段、KV、repeated 元素）。"""
    kind = type_spec["kind"]
    if kind == "bool":
        raw, pos = _read_varint(data, pos)
        return raw != 0, pos
    if kind == "int":
        return _decode_int(type_spec, data, pos, xor)
    if kind == "enum":
        return _decode_enum(type_spec, data, pos)
    if kind == "float":
        bits = int(type_spec["bits"])
        size = bits // 8
        if pos + size > len(data):
            raise DecodeError("truncated float")
        fmt = "<f" if bits == 32 else "<d"
        value = struct.unpack_from(fmt, data, pos)[0]
        return value, pos + size
    if kind == "bytes":
        length, pos = _read_varint(data, pos)
        if pos + length > len(data):
            raise DecodeError("truncated bytes")
        value = bytes(data[pos : pos + length])
        return value, pos + length
    if kind == "message":
        length, pos = _read_varint(data, pos)
        if pos + length > len(data):
            raise DecodeError("truncated message")
        cls = message_class(type_spec["name"])
        msg = cls()
        _decode_message_body(_descriptor(type_spec["name"]), msg._values, data[pos : pos + length])
        return msg, pos + length
    if kind == "key_value":
        length, pos = _read_varint(data, pos)
        if pos + length > len(data):
            raise DecodeError("truncated key_value")
        return _decode_key_value(type_spec, data[pos : pos + length]), pos + length
    raise DecodeError(f"unsupported type kind: {kind}")


def _decode_key_value(type_spec: Mapping[str, Any], data: memoryview) -> KeyValue:
    key_type = type_spec["key"]
    val_type = type_spec["value"]
    result = KeyValue(
        key=_default_for_type(key_type),
        value=_default_for_type(val_type),
    )
    pos = 0
    end = len(data)
    while pos < end:
        tag, pos = _read_varint(data, pos)
        field_number = tag >> 3
        wire_type = tag & 7
        if field_number == 1:
            result.key, pos = _decode_value_inline(key_type, data, pos)
        elif field_number == 2:
            result.value, pos = _decode_value_inline(val_type, data, pos)
        else:
            pos = _skip_field(data, pos, wire_type)
    return result


def _decode_repeated(
    field: _Field,
    values: dict[str, Any],
    data: memoryview,
    pos: int,
    wire_type: int,
) -> int:
    target = values[field.name]
    elem_type = field.type
    expected_wire_type = _wire_type_of(elem_type)

    if wire_type == 2 and expected_wire_type != 2:
        # packed scalars
        length, pos = _read_varint(data, pos)
        if pos + length > len(data):
            raise DecodeError("truncated packed field")
        end = pos + length
        while pos < end:
            value, pos = _decode_value_inline(elem_type, data, pos)
            target.append(value)
        if pos != end:
            raise DecodeError("packed field overrun")
        return pos

    if wire_type != expected_wire_type:
        # zinni 的 decodeValue 对 int/bool 忽略 wire type，但 bytes/struct 要求 length_prefixed。
        if expected_wire_type == 2:
            raise DecodeError("wire type invalid for repeated field")
    value, pos = _decode_value_inline(elem_type, data, pos)
    target.append(value)
    return pos


def _decode_message_body(
    desc: _MessageDescriptor,
    values: dict[str, Any],
    raw: memoryview,
) -> None:
    pos = 0
    end = len(raw)
    while pos < end:
        tag, pos = _read_varint(raw, pos)
        field_number = tag >> 3
        wire_type = tag & 7
        field = desc.by_number.get(field_number)
        if field is None:
            pos = _skip_field(raw, pos, wire_type)
            continue

        if field.repeated:
            pos = _decode_repeated(field, values, raw, pos, wire_type)
            continue

        if field.oneof is not None:
            for other in desc.oneofs.get(field.oneof, []):
                if other != field.name:
                    values[other] = None

        value, pos = _decode_value_inline(field.type, raw, pos, field.xor)
        values[field.name] = value


def decode_message(name: str, data: bytes | bytearray | memoryview) -> Message:
    _ensure_loaded()
    cls = message_class(name)
    msg = cls()
    _decode_message_body(_descriptor(name), msg._values, memoryview(bytes(data)))
    return msg


def decode(name: str | Message, data: bytes | bytearray | memoryview) -> Message:
    if isinstance(name, Message):
        name = name.type_name
    elif not isinstance(name, str):
        type_name = getattr(name, "__name__", None)
        if isinstance(type_name, str):
            name = type_name
        else:
            raise TypeError("decode() expects a message name or class")
    return decode_message(name, data)


# 兼容旧签名暗示：decode(type_name, data)
__all__ = [
    "DEFAULT_SCHEMA_PATH",
    "DecodeError",
    "EncodeError",
    "KeyValue",
    "Message",
    "decode",
    "decode_message",
    "encode",
    "encode_message",
    "get_cmd_id",
    "get_enum_values",
    "get_message_schema",
    "has_enum",
    "has_message",
    "load_schema",
    "make",
    "message_class",
    "schema_loaded",
    "schema_meta",
]

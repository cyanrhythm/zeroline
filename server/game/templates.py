"""模板表访问层（对应 zinni src/templates.zig）。

数据来自 server/data/generated/：
- tables.json：表访问名、key 字段、字段类型与结构体定义；
- template_tb/*.bin、textmap.bin：zinni 列式二进制格式：
  u32 count | u32 offsets[field_count] | padding | columns | string table
字符串列存 u32 字符串表偏移（0xFFFFFFFF = 空），其余字段按固定宽度连续存储。
"""
from __future__ import annotations

import json
import struct
from collections import namedtuple
from pathlib import Path
from typing import Any, Iterable, Mapping

from server.game.xxhash import xxh64_utf16le

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "generated"
_STRING_EMPTY = 0xFFFFFFFF


class TemplateDataError(Exception):
    pass


def _align_up(value: int, align: int) -> int:
    if align <= 1:
        return value
    return (value + align - 1) // align * align


def _type_size(desc: Mapping[str, Any], structs: Mapping[str, Any]) -> int:
    kind = desc["kind"]
    if kind == "int":
        return desc["bits"] // 8
    if kind == "bool":
        return 1
    if kind == "string":
        return 4
    if kind == "array":
        return desc["length"] * _type_size(desc["element"], structs)
    if kind == "struct":
        fields = structs[desc["name"]]["fields"]
        return sum(_type_size(f["type"], structs) for f in fields)
    raise TemplateDataError(f"unsupported field type: {desc}")


def _type_align(desc: Mapping[str, Any], structs: Mapping[str, Any]) -> int:
    kind = desc["kind"]
    if kind == "int":
        return desc["bits"] // 8
    if kind == "bool":
        return 1
    if kind == "string":
        return 4
    if kind == "array":
        return _type_align(desc["element"], structs)
    if kind == "struct":
        fields = structs[desc["name"]]["fields"]
        return max((_type_align(f["type"], structs) for f in fields), default=1)
    raise TemplateDataError(f"unsupported field type: {desc}")


class _Reader:
    """列式二进制表读取器（只读）。"""

    def __init__(
        self,
        name: str,
        raw: bytes,
        meta: Mapping[str, Any],
        structs: Mapping[str, Any],
    ) -> None:
        self.name = name
        self.meta = meta
        self.structs = structs
        self.raw = memoryview(raw)
        fields: list[dict[str, Any]] = list(meta["fields"])
        self.fields = fields
        self.field_names = [f["name"] for f in fields]
        if len(raw) < 4:
            raise TemplateDataError(f"{name}: file too short")
        self.count = struct.unpack_from("<I", raw, 0)[0]
        offsets_pos = 4
        self.offsets: list[int] = []
        for i in range(len(fields)):
            self.offsets.append(struct.unpack_from("<I", raw, offsets_pos + i * 4)[0])
        first_align = _type_align(fields[0]["type"], structs) if fields else 4
        header_len = 4 + 4 * len(fields)
        self.data_start = _align_up(header_len, first_align)

        last_field = fields[-1]
        last_off = self.offsets[-1]
        last_size = _type_size(last_field["type"], structs)
        self.string_table_start = self.data_start + last_off + last_size * self.count
        self._columns: dict[str, list[Any]] = {}
        self._key_index: dict[Any, int] | None = None
        self._row_cls: type | None = None

    def _string_at(self, offset: int) -> str:
        if offset == _STRING_EMPTY:
            return ""
        start = self.string_table_start + offset
        if start >= len(self.raw):
            raise TemplateDataError(
                f"{self.name}: string offset {offset} out of range"
            )
        end = start
        raw = self.raw
        while end < len(raw) and raw[end] != 0:
            end += 1
        return bytes(raw[start:end]).decode("utf-8", errors="replace")

    def _parse_struct(self, desc: Mapping[str, Any], raw: bytes, pos: int) -> Any:
        fields = self.structs[desc["name"]]["fields"]
        values: list[Any] = []
        cursor = pos
        for field in fields:
            ftype = field["type"]
            if ftype["kind"] == "int":
                size = ftype["bits"] // 8
                signed = ftype["signed"]
                fmt = {
                    (1, True): "<b", (1, False): "<B",
                    (2, True): "<h", (2, False): "<H",
                    (4, True): "<i", (4, False): "<I",
                    (8, True): "<q", (8, False): "<Q",
                }[(size, signed)]
                values.append(struct.unpack_from(fmt, raw, cursor)[0])
                cursor += size
            elif ftype["kind"] == "bool":
                values.append(raw[cursor] != 0)
                cursor += 1
            else:
                raise TemplateDataError(f"unsupported struct field type: {ftype}")
        row_cls = self._struct_row_cls(desc["name"])
        return row_cls(*values)

    def _struct_row_cls(self, struct_name: str) -> type:
        cache = getattr(self, "_struct_row_classes", None)
        if cache is None:
            cache = {}
            self._struct_row_classes = cache
        cls = cache.get(struct_name)
        if cls is None:
            fields = self.structs[struct_name]["fields"]
            cls = namedtuple(struct_name, [f["name"] for f in fields])
            cache[struct_name] = cls
        return cls

    def _parse_value(self, desc: Mapping[str, Any], raw: bytes, pos: int) -> Any:
        kind = desc["kind"]
        if kind == "int":
            size = desc["bits"] // 8
            signed = desc["signed"]
            fmt = {
                (1, True): "<b", (1, False): "<B",
                (2, True): "<h", (2, False): "<H",
                (4, True): "<i", (4, False): "<I",
                (8, True): "<q", (8, False): "<Q",
            }[(size, signed)]
            return struct.unpack_from(fmt, raw, pos)[0]
        if kind == "bool":
            return raw[pos] != 0
        if kind == "struct":
            return self._parse_struct(desc, raw, pos)
        if kind == "array":
            elem = desc["element"]
            size = _type_size(elem, self.structs)
            return tuple(
                self._parse_value(elem, raw, pos + i * size)
                for i in range(desc["length"])
            )
        raise TemplateDataError(f"unsupported field type: {desc}")

    def _column(self, field_name: str) -> list[Any]:
        cached = self._columns.get(field_name)
        if cached is not None:
            return cached
        field = next((f for f in self.fields if f["name"] == field_name), None)
        if field is None:
            raise KeyError(f"{self.name} has no field {field_name!r}")
        idx = self.fields.index(field)
        ftype = field["type"]
        count = self.count
        pos = self.data_start + self.offsets[idx]
        raw = self.raw
        if ftype["kind"] == "string":
            offsets = struct.unpack_from(f"<{count}I", raw, pos) if count else ()
            values = [self._string_at(o) for o in offsets]
        else:
            size = _type_size(ftype, self.structs)
            if count == 0:
                values = []
            elif ftype["kind"] == "bool":
                values = [raw[pos + i] != 0 for i in range(count)]
            elif ftype["kind"] == "int":
                size = ftype["bits"] // 8
                signed = ftype["signed"]
                fmt = {
                    (1, True): "b", (1, False): "B",
                    (2, True): "h", (2, False): "H",
                    (4, True): "i", (4, False): "I",
                    (8, True): "q", (8, False): "Q",
                }[(size, signed)]
                values = list(struct.unpack_from(f"<{count}{fmt}", raw, pos))
            else:
                values = [
                    self._parse_value(ftype, raw, pos + i * size)
                    for i in range(count)
                ]
        self._columns[field_name] = values
        return values

    def items(self, field_name: str) -> list[Any]:
        return self._column(field_name)

    # zinni 兼容别名
    def getIndexByKey(self, key: Any) -> int | None:
        return self.get_index_by_key(key)

    def getAtIndex(self, index: int) -> Any:
        return self.get_at_index(index)

    def getByKey(self, key: Any) -> Any | None:
        return self.get_by_key(key)

    def getString(self, value: Any) -> str:
        return self.get_string(value)

    def get_index_by_key(self, key: Any) -> int | None:
        if self._key_index is None:
            key_field = self.meta["key_field"]
            keys = self._column(key_field)
            index: dict[Any, int] = {}
            for i, k in enumerate(keys):
                if k not in index:
                    index[k] = i
            self._key_index = index
        return self._key_index.get(key)

    def _row_class(self) -> type:
        if self._row_cls is None:
            self._row_cls = namedtuple(f"{self.name}Row", self.field_names)
        return self._row_cls

    def get_at_index(self, index: int) -> Any:
        if not 0 <= index < self.count:
            raise IndexError(index)
        row_cls = self._row_class()
        return row_cls(*(self._column(name)[index] for name in self.field_names))

    def get_by_key(self, key: Any) -> Any | None:
        index = self.get_index_by_key(key)
        if index is None:
            return None
        return self.get_at_index(index)

    def get_string(self, value: Any) -> str:
        if isinstance(value, str):
            return value
        if isinstance(value, int):
            return self._string_at(value)
        return str(value)

    def iter_rows(self) -> Iterable[Any]:
        row_cls = self._row_class()
        columns = [self._column(name) for name in self.field_names]
        for i in range(self.count):
            yield row_cls(*(col[i] for col in columns))


class _Namespace:
    """对应 zinni 的 `pub const X = struct { pub const table: Table = ... }`。"""

    __slots__ = ("name", "table")

    def __init__(self, name: str, table: _Reader) -> None:
        self.name = name
        self.table = table

    def __repr__(self) -> str:
        return f"<templates.{self.name} count={self.table.count}>"


_TABLES: dict[str, _Namespace] = {}
_TEXT_MAP: dict[str, str] | None = None
_LOADED_DATA_DIR: Path | None = None

_ACCESSOR_NAMES: tuple[str, ...] = (
    "AvatarBase",
    "AvatarBattle",
    "AvatarLevelAdvance",
    "AvatarPassiveSkill",
    "AvatarSpecialAwaken",
    "AvatarSkinBase",
    "AvatarForm",
    "BuddyBase",
    "UnlockConfig",
    "Weapon",
    "WeaponLevel",
    "WeaponStar",
    "Equipment",
    "EquipmentLevel",
    "EquipmentSuit",
    "TeleportConfig",
    "UrbanAreaMap",
    "UrbanAreaMapGroup",
    "SectionConfig",
    "MainCityObject",
    "MainCityDefaultObject",
    "NpcTransform",
    "ZoneInfo",
    "LayerInfo",
    "BattleEventConfig",
    "PlayTypeMapping",
    "HadalZoneQuest",
    "ActivityBattleQuest",
    "DoubleEliteQuest",
    "BossBattleDifficulty",
    "BossBattleQuest",
    "BigScenePortal",
    "CameraStickers",
    "PhotoAvatarSpecialGesture",
    "PhotoFiltersCfg",
    "PhotoFrame",
    "Text",
)


def load_all(data_dir: str | Path | None = None) -> dict[str, _Namespace]:
    """加载全部模板表（并暴露为模块属性）。"""
    global _TEXT_MAP, _LOADED_DATA_DIR
    base = Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR
    tables_json = base / "tables.json"
    try:
        meta = json.loads(tables_json.read_text(encoding="utf-8"))
    except OSError as exc:
        raise FileNotFoundError(
            f"tables metadata not found at {tables_json}; "
            "run tools/convert_assets.py first"
        ) from exc
    structs = meta["structs"]
    _TABLES.clear()
    for accessor, tmeta in meta["tables"].items():
        raw = (base / tmeta["file"]).read_bytes()
        table = _Reader(accessor, raw, tmeta, structs)
        ns = _Namespace(accessor, table)
        _TABLES[accessor] = ns
        globals()[accessor] = ns
    _TEXT_MAP = None
    _LOADED_DATA_DIR = base
    return dict(_TABLES)


def ensure_loaded() -> None:
    if not _TABLES:
        load_all()


def table(name: str) -> _Reader:
    ensure_loaded()
    return _TABLES[name].table


def text_map() -> dict[str, str]:
    global _TEXT_MAP
    ensure_loaded()
    if _TEXT_MAP is None:
        if "Text" not in _TABLES:
            _TEXT_MAP = {}
        else:
            t = _TABLES["Text"].table
            _TEXT_MAP = dict(zip(t.items("key"), t.items("value")))
    return _TEXT_MAP


def __getattr__(name: str) -> Any:
    if name in _ACCESSOR_NAMES:
        ensure_loaded()
        return _TABLES[name]
    raise AttributeError(name)


# ---------------------------------------------------------------------------
# zinni templates.zig 中的复合查询辅助函数
# ---------------------------------------------------------------------------


def avatar_level_advance_get_by_id_and_rank(avatar_id: int, rank: int) -> Any | None:
    t = table("AvatarLevelAdvance")
    for i, (a_id, r) in enumerate(zip(t.items("avatar_id"), t.items("id"))):
        if a_id == avatar_id and r == rank:
            return t.get_at_index(i)
    return None


def avatar_passive_skill_get_by_avatar_id_and_level(avatar_id: int, level: int) -> Any | None:
    return table("AvatarPassiveSkill").get_by_key(avatar_id * 1000 + level)


def avatar_special_awaken_is_available_for_avatar(avatar_id: int) -> bool:
    return avatar_id in set(table("AvatarSpecialAwaken").items("avatar_id"))


def avatar_special_awaken_get_by_avatar_id_and_index(avatar_id: int, index: int) -> Any | None:
    t = table("AvatarSpecialAwaken")
    for i, (a_id, idx) in enumerate(zip(t.items("avatar_id"), t.items("index"))):
        if a_id == avatar_id and idx == index:
            return t.get_at_index(i)
    return None


def weapon_level_get_by_weapon_id_and_level(weapon_id: int, level: int) -> Any | None:
    rarity = (weapon_id // 1000) % 10
    t = table("WeaponLevel")
    for i, (r, lv) in enumerate(zip(t.items("rarity"), t.items("level"))):
        if r == rarity and lv == level:
            return t.get_at_index(i)
    return None


def weapon_star_get_by_weapon_id_and_star(weapon_id: int, star: int) -> Any | None:
    rarity = (weapon_id // 1000) % 10
    t = table("WeaponStar")
    for i, (r, st) in enumerate(zip(t.items("rarity"), t.items("star"))):
        if r == rarity and st == star:
            return t.get_at_index(i)
    return None


def equipment_level_get_by_equipment_id_and_level(equipment_id: int, level: int) -> Any | None:
    rarity = (equipment_id // 10) % 10
    t = table("EquipmentLevel")
    for i, (r, lv) in enumerate(zip(t.items("rarity"), t.items("level"))):
        if r == rarity and lv == level:
            return t.get_at_index(i)
    return None


def zone_info_get(zone_id: int, layer_index: int, sub_layer_index: int) -> Any | None:
    t = table("ZoneInfo")
    for i, (z, li, sli) in enumerate(
        zip(
            t.items("id"),
            t.items("layer_index"),
            t.items("sub_layer_index"),
        )
    ):
        if z == zone_id and li == layer_index and sli == sub_layer_index:
            return t.get_at_index(i)
    return None


def zone_info_is_free_training(zone_info: Any) -> bool:
    return zone_info.entrance_id == 901


def play_type_mapping_get_by_local_play_type(lpt: int) -> Any | None:
    t = table("PlayTypeMapping")
    for i, value in enumerate(t.items("local_play_type")):
        if value == lpt:
            return t.get_at_index(i)
    return None


def hadal_zone_quest_get_by_layer_id(layer_id: int) -> Any | None:
    t = table("HadalZoneQuest")
    for i, value in enumerate(t.items("layer_id")):
        if value == layer_id:
            return t.get_at_index(i)
    return None


def npc_transform_get_index_by_name(name: str) -> int | None:
    if not name:
        return None
    return table("NpcTransform").get_index_by_key(xxh64_utf16le(name))


def section_config_is_valid_section(section_id: int) -> bool:
    t = table("SectionConfig")
    row = t.get_by_key(section_id)
    if row is None:
        return False
    return row.display_name != ""


__all__ = [
    "DEFAULT_DATA_DIR",
    "TemplateDataError",
    "ensure_loaded",
    "load_all",
    "table",
    "text_map",
]

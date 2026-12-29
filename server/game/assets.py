"""关卡/群组数据访问（对应 zinni src/assets.zig）。"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "generated"
_DEFAULT_TABLES: tuple["FloorTable", "GroupTable"] | None = None


class AssetDataError(Exception):
    pass


@dataclass(frozen=True)
class Floor:
    id: int
    scene_config_id: int
    group_id_list: tuple[int, ...]
    md5: str


@dataclass(frozen=True)
class Position:
    x: int
    y: int
    z: int
    euler_y: int


@dataclass(frozen=True)
class Group:
    id: int
    monster_config_ids: tuple[int, ...]
    monster_ids: tuple[int, ...]
    monster_positions: tuple[Position, ...]
    monster_id_types: tuple[int, ...]
    gadget_ids: tuple[int, ...]
    gadget_config_ids: tuple[int, ...]
    gadget_positions: tuple[Position, ...]
    gadget_types: tuple[int, ...]


@dataclass(frozen=True)
class GroupMetadata:
    vo_group_type: int
    group_usage: int
    battle_region_areas: tuple[tuple[int, int, int, int], ...]


@dataclass(frozen=True)
class _Slice:
    offset: int
    length: int


def _slice_at(buf: bytes, pos: int) -> _Slice:
    return _Slice(*struct.unpack_from("<II", buf, pos))


class FloorTable:
    HEADER = struct.Struct("<5I")
    METADATA = struct.Struct("<I4I")

    def __init__(self, raw: bytes) -> None:
        self.raw = raw
        (
            self.floor_count,
            ids_offset,
            metadata_offset,
            group_ids_offset,
            strings_offset,
        ) = self.HEADER.unpack_from(raw, 0)
        self.ids = struct.unpack_from(f"<{self.floor_count}I", raw, ids_offset) if self.floor_count else ()
        self.metadata_offset = metadata_offset
        self.group_ids_offset = group_ids_offset
        self.strings_offset = strings_offset
        self._index: dict[int, int] = {}
        for i, floor_id in enumerate(self.ids):
            self._index.setdefault(floor_id, i)

    def get(self, floor_id: int) -> Floor | None:
        index = self._index.get(floor_id)
        if index is None:
            return None
        meta_pos = self.metadata_offset + index * self.METADATA.size
        scene_config_id, group_off, group_len, md5_off, md5_len = self.METADATA.unpack_from(
            self.raw, meta_pos
        )
        group_ids = (
            struct.unpack_from(
                f"<{group_len}I",
                self.raw,
                self.group_ids_offset + group_off * 4,
            )
            if group_len
            else ()
        )
        md5 = self.raw[self.strings_offset + md5_off : self.strings_offset + md5_off + md5_len]
        return Floor(
            id=floor_id,
            scene_config_id=scene_config_id,
            group_id_list=tuple(group_ids),
            md5=md5.decode("utf-8", errors="replace"),
        )


class GroupTable:
    HEADER = struct.Struct("<14I")
    METADATA = struct.Struct("<IIIIII")  # 2 u32 + 3 slices (each 2 u32)
    POSITION = struct.Struct("<4i")
    POLYGON = struct.Struct("<4i")

    def __init__(self, raw: bytes) -> None:
        self.raw = raw
        (
            self.group_count,
            group_id_offset,
            self.group_metadata_offset,
            battle_region_areas_offset,
            self.monster_count,
            self.monster_config_ids_offset,
            self.monster_ids_offset,
            self.monster_positions_offset,
            self.gadget_count,
            self.gadget_ids_offset,
            self.gadget_config_ids_offset,
            self.gadget_positions_offset,
            self.gadget_types_offset,
            self.monster_id_types_offset,
        ) = self.HEADER.unpack_from(raw, 0)
        self.group_ids = (
            struct.unpack_from(f"<{self.group_count}I", raw, group_id_offset)
            if self.group_count
            else ()
        )
        self.battle_region_areas_offset = battle_region_areas_offset
        self._index: dict[int, int] = {}
        for i, group_id in enumerate(self.group_ids):
            self._index.setdefault(group_id, i)

    def _slices(self, index: int) -> tuple[int, _Slice, _Slice, _Slice]:
        pos = self.group_metadata_offset + index * self.METADATA.size
        # 结构体布局：vo_group_type u32, group_usage u32,
        # gadgets Slice, monsters Slice, battle_region_areas Slice
        vo_type, usage, go, gl, mo, ml, bo, bl = struct.unpack_from("<8I", self.raw, pos)
        return (
            vo_type,
            _Slice(go, gl),
            _Slice(mo, ml),
            _Slice(bo, bl),
        )

    def get_group_metadata(self, group_id: int) -> GroupMetadata | None:
        index = self._index.get(group_id)
        if index is None:
            return None
        vo_type, _gadgets, _monsters, battle = self._slices(index)
        pos = self.battle_region_areas_offset + battle.offset * self.POLYGON.size
        areas = tuple(
            self.POLYGON.unpack_from(self.raw, pos + i * self.POLYGON.size)
            for i in range(battle.length)
        )
        # group_usage 在 vo_type 之后
        usage = struct.unpack_from("<I", self.raw, self.group_metadata_offset + index * self.METADATA.size + 4)[0]
        return GroupMetadata(
            vo_group_type=vo_type,
            group_usage=usage,
            battle_region_areas=areas,
        )

    def get_group_by_id(self, group_id: int) -> Group | None:
        index = self._index.get(group_id)
        if index is None:
            return None
        _vo, gadgets, monsters, _battle = self._slices(index)

        def take_u32(offset: int, sl: _Slice) -> tuple[int, ...]:
            if not sl.length:
                return ()
            return struct.unpack_from(f"<{sl.length}I", self.raw, offset + sl.offset * 4)

        def take_i32(offset: int, sl: _Slice) -> tuple[int, ...]:
            if not sl.length:
                return ()
            return struct.unpack_from(f"<{sl.length}i", self.raw, offset + sl.offset * 4)

        def take_positions(offset: int, sl: _Slice) -> tuple[Position, ...]:
            base = offset + sl.offset * self.POSITION.size
            return tuple(
                Position(*self.POSITION.unpack_from(self.raw, base + i * self.POSITION.size))
                for i in range(sl.length)
            )

        def take_bytes(offset: int, sl: _Slice) -> tuple[int, ...]:
            base = offset + sl.offset
            return tuple(self.raw[base : base + sl.length])

        monster_config_ids = take_u32(self.monster_config_ids_offset, monsters)
        monster_ids = take_i32(self.monster_ids_offset, monsters)
        monster_positions = take_positions(self.monster_positions_offset, monsters)
        monster_id_types = take_bytes(self.monster_id_types_offset, monsters)
        gadget_ids = take_i32(self.gadget_ids_offset, gadgets)
        gadget_config_ids = take_u32(self.gadget_config_ids_offset, gadgets)
        gadget_positions = take_positions(self.gadget_positions_offset, gadgets)
        gadget_types = take_bytes(self.gadget_types_offset, gadgets)
        return Group(
            id=group_id,
            monster_config_ids=monster_config_ids,
            monster_ids=monster_ids,
            monster_positions=monster_positions,
            monster_id_types=monster_id_types,
            gadget_ids=gadget_ids,
            gadget_config_ids=gadget_config_ids,
            gadget_positions=gadget_positions,
            gadget_types=gadget_types,
        )


def load_tables(data_dir: str | Path | None = None) -> tuple[FloorTable, GroupTable]:
    global _DEFAULT_TABLES
    if data_dir is None and _DEFAULT_TABLES is not None:
        return _DEFAULT_TABLES
    base = Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR
    floor_path = base / "levelworld" / "ConfigFloor.bin"
    group_path = base / "levelworld" / "ConfigGroup.bin"
    try:
        floor_raw = floor_path.read_bytes()
        group_raw = group_path.read_bytes()
    except OSError as exc:
        raise FileNotFoundError(
            f"levelworld data missing under {base}; run tools/convert_assets.py first"
        ) from exc
    tables = FloorTable(floor_raw), GroupTable(group_raw)
    if data_dir is None:
        _DEFAULT_TABLES = tables
    return tables


def floor_table() -> FloorTable:
    return load_tables()[0]


def group_table() -> GroupTable:
    return load_tables()[1]


__all__ = [
    "AssetDataError",
    "DEFAULT_DATA_DIR",
    "Floor",
    "FloorTable",
    "Group",
    "GroupMetadata",
    "GroupTable",
    "Position",
    "floor_table",
    "group_table",
    "load_tables",
]

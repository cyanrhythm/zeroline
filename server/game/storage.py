"""玩家存档模型（对应 zinni src/Player/Storage.zig）。

布局与 zinni 的 Storage 保持语义一致；持久化暂用 JSON（SQLite players 表），
zinni 二进制存档（version 15）作为 P4 导入/导出目标。
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

from server.game import templates
from server.game.item_config import DEFAULT_MATERIAL_STOCK

CURRENT_FILE_VERSION = 15


@dataclass
class AvatarStorage:
    id: int
    rank: int = 6
    level: int = 60
    favorite: bool = False
    mindscape_unlocked: int = 6
    mindscape_switches: list[bool] = field(
        default_factory=lambda: [False, False, False, True, True, True]
    )
    show_weapon_status: str = "locked"
    awake: int = 0  # 0 = none
    awake_enabled: bool = False
    dressed_skin_id: int = 0
    form_index: int = 0
    weapon_uid: int | None = None
    dressed_equipment: list[int | None] = field(default_factory=lambda: [None] * 6)
    skill_levels: list[int] = field(
        default_factory=lambda: [12, 12, 12, 12, 12, 7, 12]
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "rank": self.rank,
            "level": self.level,
            "favorite": self.favorite,
            "mindscape_unlocked": self.mindscape_unlocked,
            "mindscape_switches": list(self.mindscape_switches),
            "show_weapon_status": self.show_weapon_status,
            "awake": self.awake,
            "awake_enabled": self.awake_enabled,
            "dressed_skin_id": self.dressed_skin_id,
            "form_index": self.form_index,
            "weapon_uid": self.weapon_uid,
            "dressed_equipment": list(self.dressed_equipment),
            "skill_levels": list(self.skill_levels),
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "AvatarStorage":
        return cls(
            id=int(raw["id"]),
            rank=int(raw.get("rank", 6)),
            level=int(raw.get("level", 60)),
            favorite=bool(raw.get("favorite", False)),
            mindscape_unlocked=int(raw.get("mindscape_unlocked", 6)),
            mindscape_switches=list(
                raw.get("mindscape_switches", [False, False, False, True, True, True])
            ),
            show_weapon_status=str(raw.get("show_weapon_status", "locked")),
            awake=int(raw.get("awake", 0)),
            awake_enabled=bool(raw.get("awake_enabled", False)),
            dressed_skin_id=int(raw.get("dressed_skin_id", 0)),
            form_index=int(raw.get("form_index", 0)),
            weapon_uid=(
                None if raw.get("weapon_uid") is None else int(raw["weapon_uid"])
            ),
            dressed_equipment=[
                None if v is None else int(v)
                for v in raw.get("dressed_equipment", [None] * 6)
            ],
            skill_levels=[
                int(v)
                for v in raw.get(
                    "skill_levels", [12, 12, 12, 12, 12, 7, 12]
                )
            ],
        )


@dataclass
class WeaponStorage:
    uid: int
    id: int
    refine: int = 5

    def to_dict(self) -> dict[str, Any]:
        return {"uid": self.uid, "id": self.id, "refine": self.refine}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "WeaponStorage":
        return cls(
            uid=int(raw["uid"]),
            id=int(raw["id"]),
            refine=int(raw.get("refine", 5)),
        )


@dataclass(frozen=True)
class EquipProperty:
    key: int
    base: int
    add: int

    def to_dict(self) -> dict[str, int]:
        return {"key": self.key, "base": self.base, "add": self.add}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "EquipProperty":
        return cls(
            key=int(raw["key"]),
            base=int(raw["base"]),
            add=int(raw["add"]),
        )


@dataclass
class EquipmentStorage:
    uid: int
    id: int
    main_property: EquipProperty
    sub_properties: list[EquipProperty | None] = field(
        default_factory=lambda: [None, None, None, None]
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "uid": self.uid,
            "id": self.id,
            "main_property": self.main_property.to_dict(),
            "sub_properties": [
                None if p is None else p.to_dict() for p in self.sub_properties
            ],
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "EquipmentStorage":
        subs = raw.get("sub_properties", [None, None, None, None])
        return cls(
            uid=int(raw["uid"]),
            id=int(raw["id"]),
            main_property=EquipProperty.from_dict(raw["main_property"]),
            sub_properties=[
                None if p is None else EquipProperty.from_dict(p) for p in subs
            ],
        )


@dataclass
class MainCityStorage:
    section: int = 2


@dataclass
class RoleStorage:
    avatar: int = 2011  # wise
    control_avatar: int = 2011
    control_guise_avatar: int = 1601


@dataclass
class TimeStorage:
    day: int = 5  # friday
    period: int = 0  # morning


@dataclass
class BigSceneStorage:
    cur_floor_id: int | None = None
    position: list[int] = field(default_factory=lambda: [0, 0, 0])
    rotation: list[int] = field(default_factory=lambda: [0, 0, 0])
    lineup_avatars: list[int | None] = field(default_factory=lambda: [None, None, None])


@dataclass
class QuickTeamAvatarStorage:
    avatar_id: int = 0
    field8: int = 0

    def to_dict(self) -> dict[str, int]:
        return {"avatar_id": self.avatar_id, "field8": self.field8}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "QuickTeamAvatarStorage":
        return cls(
            avatar_id=int(raw.get("avatar_id", 0)),
            field8=int(raw.get("field8", 0)),
        )


@dataclass
class QuickTeamStorage:
    slot: int = 0
    name: str = ""
    avatars: list[QuickTeamAvatarStorage] = field(default_factory=list)
    buddies: list[int] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "slot": self.slot,
            "name": self.name,
            "avatars": [a.to_dict() for a in self.avatars],
            "buddies": list(self.buddies),
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "QuickTeamStorage":
        return cls(
            slot=int(raw.get("slot", 0)),
            name=str(raw.get("name", "")),
            avatars=[
                QuickTeamAvatarStorage.from_dict(a)
                for a in raw.get("avatars", [])
            ],
            buddies=[int(b) for b in raw.get("buddies", [])],
        )


QUICK_TEAM_COUNT = 6


def default_quick_teams() -> list[QuickTeamStorage]:
    teams = [
        QuickTeamStorage(slot=slot, name=f"编队 {slot + 1}")
        for slot in range(QUICK_TEAM_COUNT)
    ]
    # 默认给编队 1 放上初始三人组，其余编队留空由玩家配置
    teams[0].avatars = [
        QuickTeamAvatarStorage(avatar_id=1011),
        QuickTeamAvatarStorage(avatar_id=1021),
        QuickTeamAvatarStorage(avatar_id=1031),
    ]
    return teams


class Storage:
    def __init__(self) -> None:
        self.avatars: list[AvatarStorage] = []
        self.weapons: list[WeaponStorage] = []
        self.weapon_uid_counter: int = 0
        self.equipment: list[EquipmentStorage] = []
        self.equipment_uid_counter: int = 0
        self.main_city = MainCityStorage()
        base_table = templates.AvatarBase.table
        if base_table.get_by_key(1681) is not None:
            default_guise = 1681
        elif base_table.get_by_key(1671) is not None:
            default_guise = 1671
        else:
            default_guise = 2011
        self.role = RoleStorage(control_guise_avatar=default_guise)
        self.time = TimeStorage()
        self.big_scene = BigSceneStorage()
        self.keymaps: dict[str, list[list[int]]] = {"keyboard": [], "mouse": []}
        self.global_flags: dict[str, bool] = {"camera_master_mode": False}
        self.quick_teams: list[QuickTeamStorage] = default_quick_teams()
        self.post_girl_show_ids: list[int] = [3510055]
        self.post_girl_random_toggle: bool = False
        self.materials: dict[int, int] = dict(DEFAULT_MATERIAL_STOCK)

    # ------------------------------------------------------------------ defaults
    @classmethod
    def init_defaults(cls) -> "Storage":
        storage = cls()
        base = templates.AvatarBase.table
        ids = base.items("id")
        unlockable = base.items("unlockable")
        for av_id, can_unlock in zip(ids, unlockable):
            if avatar_id_from_int(av_id) is None:
                continue
            storage.avatars.append(
                AvatarStorage(
                    id=av_id,
                    rank=6,
                    level=60,
                    favorite=False,
                    mindscape_unlocked=6,
                    mindscape_switches=[False, False, False, True, True, True],
                    show_weapon_status="locked",
                    awake=0,
                    awake_enabled=False,
                    dressed_skin_id=0,
                    form_index=0,
                    weapon_uid=None,
                    dressed_equipment=[None] * 6,
                )
            )
        for weapon_id in templates.Weapon.table.items("id"):
            storage.add_weapon(weapon_id, 5)
        from server.game.recommended_loadout import apply_recommended_loadout

        apply_recommended_loadout(storage)
        return storage

    # ------------------------------------------------------------------ helpers
    def get_avatar_index_by_id(self, avatar_id: int) -> int | None:
        for i, avatar in enumerate(self.avatars):
            if avatar.id == avatar_id:
                return i
        return None

    def get_or_add_avatar(self, avatar: AvatarStorage) -> tuple[bool, int]:
        index = self.get_avatar_index_by_id(avatar.id)
        if index is not None:
            return True, index
        if len(self.avatars) >= templates.AvatarBase.table.count:
            raise RuntimeError("avatar storage full")
        self.avatars.append(avatar)
        return False, len(self.avatars) - 1

    def get_avatar_index_by_weapon_uid(self, weapon_uid: int) -> int | None:
        for i, avatar in enumerate(self.avatars):
            if avatar.weapon_uid == weapon_uid:
                return i
        return None

    def get_avatar_index_by_equipment_uid(
        self, equipment_uid: int
    ) -> tuple[int, int] | None:
        for i, avatar in enumerate(self.avatars):
            for slot, uid in enumerate(avatar.dressed_equipment):
                if uid == equipment_uid:
                    return i, slot
        return None

    def add_weapon(self, weapon_id: int, refine: int = 5) -> int:
        self.weapon_uid_counter += 1
        uid = self.weapon_uid_counter
        self.weapons.append(WeaponStorage(uid=uid, id=weapon_id, refine=refine))
        return uid

    def get_weapon_index_by_uid(self, uid: int) -> int | None:
        for i, weapon in enumerate(self.weapons):
            if weapon.uid == uid:
                return i
        return None

    def add_equipment(self, equipment: EquipmentStorage) -> int:
        self.equipment_uid_counter += 1
        uid = self.equipment_uid_counter
        equipment.uid = uid
        self.equipment.append(equipment)
        return uid

    def get_equipment_index_by_uid(self, uid: int) -> int | None:
        for i, equipment in enumerate(self.equipment):
            if equipment.uid == uid:
                return i
        return None

    # ------------------------------------------------------------------ JSON
    def to_dict(self) -> dict[str, Any]:
        return {
            "version": CURRENT_FILE_VERSION,
            "avatars": [a.to_dict() for a in self.avatars],
            "weapons": [w.to_dict() for w in self.weapons],
            "weapon_uid_counter": self.weapon_uid_counter,
            "equipment": [e.to_dict() for e in self.equipment],
            "equipment_uid_counter": self.equipment_uid_counter,
            "main_city": {"section": self.main_city.section},
            "role": {
                "avatar": self.role.avatar,
                "control_avatar": self.role.control_avatar,
                "control_guise_avatar": self.role.control_guise_avatar,
            },
            "time": {"day": self.time.day, "period": self.time.period},
            "big_scene": {
                "cur_floor_id": self.big_scene.cur_floor_id,
                "position": list(self.big_scene.position),
                "rotation": list(self.big_scene.rotation),
                "lineup_avatars": list(self.big_scene.lineup_avatars),
            },
            "keymaps": {
                "keyboard": [list(x) for x in self.keymaps.get("keyboard", [])],
                "mouse": [list(x) for x in self.keymaps.get("mouse", [])],
            },
            "global_flags": dict(self.global_flags),
            "quick_teams": [t.to_dict() for t in self.quick_teams],
            "post_girl": {
                "show_ids": list(self.post_girl_show_ids),
                "random_toggle": self.post_girl_random_toggle,
            },
            "materials": {
                str(item_id): int(count)
                for item_id, count in sorted(self.materials.items())
                if int(count) > 0
            },
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Storage":
        storage = cls()
        storage.avatars = [AvatarStorage.from_dict(a) for a in raw.get("avatars", [])]
        storage.weapons = [WeaponStorage.from_dict(w) for w in raw.get("weapons", [])]
        storage.weapon_uid_counter = int(raw.get("weapon_uid_counter", 0))
        storage.equipment = [
            EquipmentStorage.from_dict(e) for e in raw.get("equipment", [])
        ]
        storage.equipment_uid_counter = int(raw.get("equipment_uid_counter", 0))
        mc = raw.get("main_city", {})
        storage.main_city.section = int(mc.get("section", 2))
        role = raw.get("role", {})
        storage.role.avatar = int(role.get("avatar", 2011))
        storage.role.control_avatar = int(role.get("control_avatar", 2011))
        storage.role.control_guise_avatar = int(role.get("control_guise_avatar", 1601))
        t = raw.get("time", {})
        storage.time.day = int(t.get("day", 5))
        storage.time.period = int(t.get("period", 0))
        bs = raw.get("big_scene", {})
        storage.big_scene.cur_floor_id = (
            None if bs.get("cur_floor_id") is None else int(bs["cur_floor_id"])
        )
        storage.big_scene.position = [int(v) for v in bs.get("position", [0, 0, 0])]
        storage.big_scene.rotation = [int(v) for v in bs.get("rotation", [0, 0, 0])]
        storage.big_scene.lineup_avatars = [
            None if v is None else int(v)
            for v in bs.get("lineup_avatars", [None, None, None])
        ]
        km = raw.get("keymaps", {})
        storage.keymaps = {
            "keyboard": [[int(v) for v in e] for e in km.get("keyboard", [])],
            "mouse": [[int(v) for v in e] for e in km.get("mouse", [])],
        }
        storage.global_flags = {
            "camera_master_mode": bool(
                raw.get("global_flags", {}).get("camera_master_mode", False)
            )
        }
        if raw.get("quick_teams") is not None:
            storage.quick_teams = [
                QuickTeamStorage.from_dict(t) for t in raw.get("quick_teams", [])
            ]
        post_girl = raw.get("post_girl", {})
        show_ids = [
            int(v) for v in post_girl.get("show_ids", [3510055])
        ]
        storage.post_girl_show_ids = show_ids or [3510055]
        storage.post_girl_random_toggle = bool(
            post_girl.get("random_toggle", False)
        )
        if raw.get("materials") is None:
            storage.materials = dict(DEFAULT_MATERIAL_STOCK)
        else:
            storage.materials = {
                int(item_id): int(count)
                for item_id, count in raw.get("materials", {}).items()
                if int(count) > 0
            }
        return storage

    def load_from_file(self, path: str) -> None:
        from pathlib import Path

        from server.game.bin_storage import parse_zinni_storage

        parsed = parse_zinni_storage(Path(path).read_bytes())
        self.__dict__.update(parsed.__dict__)

    def save_to_file(self, path: str) -> None:
        from pathlib import Path

        from server.game.bin_storage import serialize_zinni_storage

        Path(path).write_bytes(serialize_zinni_storage(self))


def avatar_id_from_int(avatar_id: int) -> int | None:
    try:
        table = templates.AvatarBase.table
    except FileNotFoundError:
        return avatar_id
    row = table.get_by_key(avatar_id)
    if row is not None and row.unlockable:
        return avatar_id
    return None


def weapon_id_from_int(weapon_id: int) -> int | None:
    return weapon_id if templates.Weapon.table.get_by_key(weapon_id) is not None else None


def equipment_id_from_int(equipment_id: int) -> int | None:
    return (
        equipment_id
        if templates.Equipment.table.get_by_key(equipment_id) is not None
        else None
    )


def section_from_int(section_int: int) -> int | None:
    return section_int if templates.section_config_is_valid_section(section_int) else None


def role_guise_from_int(value: int) -> int | None:
    if value in (2011, 2021):
        return value
    if avatar_id_from_int(value) is None:
        return None
    return value


# ---------------------------------------------------------------------------
# addRandomEquipment
# ---------------------------------------------------------------------------

MAIN_PROPERTIES_PER_SLOT: tuple[tuple[EquipProperty, ...], ...] = (
    (EquipProperty(11103, 550, 1),),
    (EquipProperty(12103, 79, 1),),
    (EquipProperty(13103, 46, 1),),
    (
        EquipProperty(11102, 750, 1),
        EquipProperty(12102, 750, 1),
        EquipProperty(13102, 1200, 1),
        EquipProperty(31203, 23, 1),
        EquipProperty(21103, 1200, 1),
        EquipProperty(20103, 600, 1),
    ),
    (
        EquipProperty(11102, 750, 1),
        EquipProperty(12102, 750, 1),
        EquipProperty(13102, 1200, 1),
        EquipProperty(23103, 600, 1),
        EquipProperty(31503, 750, 1),
        EquipProperty(31603, 750, 1),
        EquipProperty(31703, 750, 1),
        EquipProperty(31803, 750, 1),
        EquipProperty(31903, 750, 1),
        EquipProperty(32303, 750, 1),
    ),
    (
        EquipProperty(11102, 750, 1),
        EquipProperty(12102, 750, 1),
        EquipProperty(13102, 1200, 1),
        EquipProperty(31402, 750, 1),
        EquipProperty(30502, 1500, 1),
        EquipProperty(12202, 450, 1),
    ),
)

RAND_PROPERTIES: tuple[EquipProperty, ...] = (
    EquipProperty(11103, 112, 1),
    EquipProperty(11102, 300, 1),
    EquipProperty(12103, 19, 1),
    EquipProperty(12102, 300, 1),
    EquipProperty(13103, 15, 1),
    EquipProperty(13102, 480, 1),
    EquipProperty(23203, 9, 1),
    EquipProperty(31203, 9, 1),
    EquipProperty(21103, 480, 1),
    EquipProperty(20103, 240, 1),
)


def add_random_equipment(storage: Storage, rng: random.Random, count: int) -> None:
    suit_ids = templates.EquipmentSuit.table.items("id")
    for _ in range(count):
        slot = rng.randrange(6) + 1
        suit_id = suit_ids[rng.randrange(len(suit_ids))]
        equip_id = suit_id + 40 + slot
        if equipment_id_from_int(equip_id) is None:
            continue
        main_choices = MAIN_PROPERTIES_PER_SLOT[slot - 1]
        main_property = main_choices[rng.randrange(len(main_choices))]

        selection = list(RAND_PROPERTIES)
        for i, prop in enumerate(selection):
            if prop.key == main_property.key:
                selection[i] = selection[-1]
                selection.pop()
                break

        rand_add_budget = 5
        rand_add = [0, 0, 0, 0]
        for i in range(3):
            if rand_add_budget > 0:
                v = rng.randrange(rand_add_budget + 1)
                rand_add[i] = v
                rand_add_budget = max(0, rand_add_budget - v)
        rand_add[3] = rand_add_budget

        sub_properties: list[EquipProperty | None] = []
        for i in range(4):
            to_select = rng.randrange(len(selection))
            chosen = selection[to_select]
            selection[to_select] = selection[-1]
            selection.pop()
            sub_properties.append(
                EquipProperty(chosen.key, chosen.base, chosen.add + rand_add[i])
            )
        storage.add_equipment(
            EquipmentStorage(
                uid=0,
                id=equip_id,
                main_property=main_property,
                sub_properties=sub_properties,
            )
        )


__all__ = [
    "AvatarStorage",
    "BigSceneStorage",
    "CURRENT_FILE_VERSION",
    "EquipProperty",
    "EquipmentStorage",
    "MainCityStorage",
    "RAND_PROPERTIES",
    "RoleStorage",
    "Storage",
    "TimeStorage",
    "WeaponStorage",
    "add_random_equipment",
    "avatar_id_from_int",
    "equipment_id_from_int",
    "role_guise_from_int",
    "section_from_int",
    "weapon_id_from_int",
]

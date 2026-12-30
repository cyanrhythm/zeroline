"""默认存档推荐配装：角色专武 + 推荐驱动盘（套装/主词条/副词条）。"""
from __future__ import annotations

from typing import Any

from server.game import templates
from server.game.equipment_recommend_config import (
    DEFAULT_RECOMMENDATION,
    RECOMMENDATIONS,
)
from server.game.storage import (
    MAIN_PROPERTIES_PER_SLOT,
    RAND_PROPERTIES,
    EquipProperty,
    EquipmentStorage,
    Storage,
)

_RAND_BY_KEY = {prop.key: prop for prop in RAND_PROPERTIES}
_RAND_ORDER = [prop.key for prop in RAND_PROPERTIES]
_MAIN_BY_SLOT = [
    {prop.key: prop for prop in slot_props}
    for slot_props in MAIN_PROPERTIES_PER_SLOT
]


def equip_signature_weapons(storage: Storage) -> int:
    """按 WeaponTemplate.avatar_id 给角色装上专属音擎，返回装备数量。"""
    weapon_uid_by_avatar: dict[int, int] = {}
    for weapon in storage.weapons:
        template = templates.Weapon.table.get_by_key(weapon.id)
        if template is None or not template.avatar_id:
            continue
        weapon_uid_by_avatar.setdefault(int(template.avatar_id), int(weapon.uid))

    equipped = 0
    for avatar in storage.avatars:
        weapon_uid = weapon_uid_by_avatar.get(int(avatar.id))
        if weapon_uid is None:
            continue
        avatar.weapon_uid = weapon_uid
        if avatar.show_weapon_status == "locked":
            avatar.show_weapon_status = "unlocked_disabled"
        equipped += 1
    return equipped


def _pick_main_property(rec: dict[str, Any], slot: int) -> EquipProperty:
    allowed = _MAIN_BY_SLOT[slot - 1]
    slot_lists = {4: "slot4", 5: "slot5", 6: "slot6"}
    scalars = rec.get("scalar_main") or []
    scalar_slot_indices = {4: 0, 5: 1, 6: 2}

    for key in rec.get(slot_lists[slot]) or []:
        prop = allowed.get(int(key))
        if prop is not None:
            return prop

    first = scalar_slot_indices[slot]
    for index in [first, *range(first + 1, len(scalars)), *range(0, first)]:
        if index < len(scalars):
            prop = allowed.get(int(scalars[index]))
            if prop is not None:
                return prop

    return next(iter(allowed.values()))


def _recommended_substat_pool(rec: dict[str, Any]) -> list[int]:
    substats = [int(key) for key in (rec.get("substats") or [])]
    keys = set(substats)
    if keys & {20103, 21103}:
        pool = [20103, 21103, 12102, 12103, 11102]
    elif keys & {31203, 31402} or keys & {30502}:
        pool = [12102, 31203, 11102, 12103, 20103, 21103]
    elif keys & {11102, 11103}:
        pool = [11102, 11103, 20103, 21103, 12102]
    elif keys & {13102, 13103}:
        pool = [13102, 13103, 20103, 21103, 12102]
    else:
        pool = [12102, 20103, 21103, 12103, 11102]

    ordered: list[int] = []
    for key in substats:
        if key in _RAND_BY_KEY and key not in ordered:
            ordered.append(key)
    for key in pool:
        if key in _RAND_BY_KEY and key not in ordered:
            ordered.append(key)
    for key in _RAND_ORDER:
        if key not in ordered:
            ordered.append(key)
    return ordered


def _pick_substats(rec: dict[str, Any], main_key: int) -> list[EquipProperty]:
    candidates = [
        key
        for key in _recommended_substat_pool(rec)
        if key != main_key
    ][:4]
    adds = (4, 3, 1, 1)
    return [
        EquipProperty(key, _RAND_BY_KEY[key].base, adds[index])
        for index, key in enumerate(candidates)
    ]


def build_recommended_equipment(
    storage: Storage,
) -> int:
    """为所有角色生成并装备 6 件推荐驱动盘，返回生成的驱动盘数量。"""
    created = 0
    for avatar in storage.avatars:
        rec = RECOMMENDATIONS.get(int(avatar.id), DEFAULT_RECOMMENDATION)
        four_piece = int(rec["four_piece"])
        two_piece = int(rec["two_piece"])
        suits = [four_piece] * 4 + [two_piece] * 2

        dressed: list[int] = []
        for slot in range(1, 7):
            equip_id = suits[slot - 1] + 40 + slot
            if templates.Equipment.table.get_by_key(equip_id) is None:
                raise RuntimeError(
                    f"invalid recommended equipment id {equip_id} "
                    f"for avatar {avatar.id} slot {slot}"
                )
            if slot <= 3:
                allowed = _MAIN_BY_SLOT[slot - 1]
                main_property = next(iter(allowed.values()))
            else:
                main_property = _pick_main_property(rec, slot)
            equipment = EquipmentStorage(
                uid=0,
                id=equip_id,
                main_property=EquipProperty(
                    main_property.key,
                    main_property.base,
                    main_property.add,
                ),
                sub_properties=_pick_substats(rec, main_property.key),
            )
            uid = storage.add_equipment(equipment)
            dressed.append(uid)
            created += 1
        avatar.dressed_equipment = dressed
    return created


def apply_recommended_loadout(storage: Storage) -> tuple[int, int]:
    """应用默认推荐配装（专武 + 推荐驱动盘）。"""
    weapons = equip_signature_weapons(storage)
    equipment = build_recommended_equipment(storage)
    return weapons, equipment


__all__ = [
    "apply_recommended_loadout",
    "build_recommended_equipment",
    "equip_signature_weapons",
]

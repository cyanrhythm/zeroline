"""战斗属性计算（对应 zinni src/battle.zig）。"""
from __future__ import annotations

import math
from typing import Any

from server.game import templates

RATE_DIV = 10_000
RUPTURE_WEAPON_TYPE = 6

# 对应 battle.Property 枚举（名字 → 数值），顺序与声明一致
PROPERTY_VALUES: tuple[tuple[str, int], ...] = (
    ("None", 0),
    ("Hp", 1),
    ("HpMax", 111),
    ("SpMax", 115),
    ("RpMax", 119),
    ("EpMax", 120),
    ("Atk", 121),
    ("BreakStun", 122),
    ("SkipDefAtk", 123),
    ("Def", 131),
    ("Crit", 201),
    ("CritDmg", 211),
    ("SharpCriticalDamage", 213),
    ("Pen", 231),
    ("PenValue", 232),
    ("SpRecover", 305),
    ("AddedDamageRatio", 307),
    ("ElementMystery", 312),
    ("ElementAbnormalPower", 314),
    ("AddedDamageRatioPhysics", 315),
    ("AddedDamageRatioFire", 316),
    ("AddedDamageRatioIce", 317),
    ("AddedDamageRatioElec", 318),
    ("AddedDamageRatioEther", 319),
    ("RpRecover", 320),
    ("SkipDefDamageRatio", 322),
    ("AddedDamageRatioWind", 323),
    ("EpRecover", 324),
    ("HpMaxBattle", 1111),
    ("AtkBattle", 1121),
    ("BreakStunBattle", 1122),
    ("SkipDefAtkBattle", 1123),
    ("DefBattle", 1131),
    ("CritBattle", 1201),
    ("CritDmgBattle", 1211),
    ("SharpCriticalDamageBattle", 1213),
    ("PenRatioBattle", 1231),
    ("PenDeltaBattle", 1232),
    ("SpRecoverBattle", 1305),
    ("AddedDamageRatioBattle", 1307),
    ("ElementMysteryBattle", 1312),
    ("ElementAbnormalPowerBattle", 1314),
    ("AddedDamageRatioPhysicsBattle", 1315),
    ("AddedDamageRatioFireBattle", 1316),
    ("AddedDamageRatioIceBattle", 1317),
    ("AddedDamageRatioElecBattle", 1318),
    ("AddedDamageRatioEtherBattle", 1319),
    ("RpRecoverBattle", 1320),
    ("SkipDefDamageRatioBattle", 1322),
    ("AddedDamageRatioWindBattle", 1323),
    ("EpRecoverBattle", 1324),
    ("HpMaxBase", 11101),
    ("SpMaxBase", 11501),
    ("RpMaxBase", 11901),
    ("EpMaxBase", 12001),
    ("AtkBase", 12101),
    ("BreakStunBase", 12201),
    ("SkipDefAtkBase", 12301),
    ("DefBase", 13101),
    ("CritBase", 20101),
    ("CritDmgBase", 21101),
    ("SharpCriticalDamageBase", 21301),
    ("PenBase", 23101),
    ("PenValueBase", 23201),
    ("SpRecoverBase", 30501),
    ("ElementMysteryBase", 31201),
    ("ElementAbnormalPowerBase", 31401),
    ("RpRecoverBase", 32001),
    ("EpRecoverBase", 32401),
    ("HpMaxRatio", 11102),
    ("AtkRatio", 12102),
    ("BreakStunRatio", 12202),
    ("DefRatio", 13102),
    ("SpRecoverRatio", 30502),
    ("ElementAbnormalPowerRatio", 31402),
    ("RpRecoverRatio", 32002),
    ("EpRecoverRatio", 32402),
    ("HpMaxDelta", 11103),
    ("SpMaxDelta", 11503),
    ("RpMaxDelta", 11903),
    ("EpMaxDelta", 12003),
    ("AtkDelta", 12103),
    ("BreakStunDelta", 12203),
    ("SkipDefAtkDelta", 12303),
    ("DefDelta", 13103),
    ("CritDelta", 20103),
    ("CritDmgDelta", 21103),
    ("SharpCriticalDamageDelta", 21303),
    ("PenDelta", 23103),
    ("PenValueDelta", 23203),
    ("SpRecoverDelta", 30503),
    ("ElementMysteryDelta", 31203),
    ("ElementAbnormalPowerDelta", 31403),
    ("RpRecoverDelta", 32003),
    ("EpRecoverDelta", 32403),
    ("AddedDamageRatio1", 30701),
    ("AddedDamageRatio3", 30703),
    ("AddedDamageRatioPhysics1", 31501),
    ("AddedDamageRatioPhysics3", 31503),
    ("AddedDamageRatioFire1", 31601),
    ("AddedDamageRatioFire3", 31603),
    ("AddedDamageRatioIce1", 31701),
    ("AddedDamageRatioIce3", 31703),
    ("AddedDamageRatioElec1", 31801),
    ("AddedDamageRatioElec3", 31803),
    ("AddedDamageRatioEther1", 31901),
    ("AddedDamageRatioEther3", 31903),
    ("SkipDefDamageRatio1", 32201),
    ("SkipDefDamageRatio3", 32203),
    ("AddedDamageRatioWind1", 32301),
    ("AddedDamageRatioWind3", 32303),
)

P = {name: value for name, value in PROPERTY_VALUES}
PROPERTY_IDS = frozenset(P.values())


class PropertyMap:
    def __init__(self) -> None:
        self.values: dict[int, int] = {}

    def get(self, prop: int) -> int:
        return self.values.get(prop, 0)

    def set(self, prop: int, value: int) -> None:
        self.values[prop] = value

    def add(self, prop: int, value: int) -> None:
        self.values[prop] = self.values.get(prop, 0) + value


class AvatarInit:
    def __init__(self, avatar: Any, weapon_maybe: Any, equipment: list[Any]) -> None:
        self.avatar = avatar
        self.weapon_maybe = weapon_maybe
        self.equipment = equipment


CORE_SKILL_SPECIALS: tuple[tuple[int, int, int, tuple[int, ...]], ...] = (
    (1051, P["SkipDefAtk"], P["HpMax"], (10,) * 7),
    (1121, P["Atk"], P["Def"], (40, 46, 52, 60, 66, 72, 80)),
    (1371, P["SkipDefAtk"], P["HpMax"], (10,) * 7),
    (1441, P["SkipDefAtk"], P["HpMax"], (10,) * 7),
    (1471, P["SkipDefAtk"], P["HpMax"], (10,) * 7),
    (1531, P["SkipDefAtk"], P["HpMax"], (10,) * 7),
    (1601, P["Crit"], P["CritDmg"], (35,) * 7),
    (1611, P["Crit"], P["CritDmg"], (35,) * 7),
    # Hugie - 10% HP -> SheerForce（来自 zinni OS 最新提交）
    (1691, P["SkipDefAtk"], P["HpMax"], (10,) * 7),
)


def _trunc_div(a: float, b: float) -> int:
    return int(a / b)


def _add_properties(map_: PropertyMap, props: list[Any] | tuple[Any, ...]) -> None:
    for prop in props or ():
        if prop is None:
            continue
        pid = int(prop.id) if hasattr(prop, "id") else int(prop[0])
        val = int(prop.value) if hasattr(prop, "value") else int(prop[1])
        if pid == 0:
            continue
        if pid in PROPERTY_IDS:
            map_.add(pid, val)


def _apply_core_skill_special(map_: PropertyMap, avatar_id: int, skill_level: int) -> None:
    for special_avatar_id, bonus_prop, scale_prop, ratio in CORE_SKILL_SPECIALS:
        if avatar_id == special_avatar_id:
            add = (map_.get(scale_prop) * ratio[skill_level]) // 100
            map_.add(bonus_prop, add)
            break


def _set_final(
    map_: PropertyMap,
    prop: int,
    base_prop: int,
    ratio_prop: int | None,
    delta_prop: int,
) -> None:
    base = map_.get(base_prop)
    delta = map_.get(delta_prop)
    ratio = float(map_.get(ratio_prop)) if ratio_prop is not None else 0.0
    base_scaled = float(base) * ratio / RATE_DIV
    if prop == P["HpMax"]:
        base_scaled = math.ceil(base_scaled)
    map_.set(prop, base + int(base_scaled) + delta)


def _populate_final_properties(map_: PropertyMap) -> None:
    entries = (
        ("HpMax", "HpMaxBase", "HpMaxRatio", "HpMaxDelta"),
        ("SpMax", "SpMaxBase", None, "SpMaxDelta"),
        ("RpMax", "RpMaxBase", None, "RpMaxDelta"),
        ("EpMax", "EpMaxBase", None, "EpMaxDelta"),
        ("Atk", "AtkBase", "AtkRatio", "AtkDelta"),
        ("BreakStun", "BreakStunBase", "BreakStunRatio", "BreakStunDelta"),
        ("SkipDefAtk", "SkipDefAtkBase", None, "SkipDefAtkDelta"),
        ("Def", "DefBase", "DefRatio", "DefDelta"),
        ("Crit", "CritBase", None, "CritDelta"),
        ("CritDmg", "CritDmgBase", None, "CritDmgDelta"),
        (
            "SharpCriticalDamage",
            "SharpCriticalDamageBase",
            None,
            "SharpCriticalDamageDelta",
        ),
        ("Pen", "PenBase", None, "PenDelta"),
        ("PenValue", "PenValueBase", None, "PenValueDelta"),
        ("SpRecover", "SpRecoverBase", "SpRecoverRatio", "SpRecoverDelta"),
        ("RpRecover", "RpRecoverBase", "RpRecoverRatio", "RpRecoverDelta"),
        ("EpRecover", "EpRecoverBase", "EpRecoverRatio", "EpRecoverDelta"),
        ("ElementMystery", "ElementMysteryBase", None, "ElementMysteryDelta"),
        (
            "ElementAbnormalPower",
            "ElementAbnormalPowerBase",
            "ElementAbnormalPowerRatio",
            "ElementAbnormalPowerDelta",
        ),
        ("AddedDamageRatio", "AddedDamageRatio1", None, "AddedDamageRatio3"),
        (
            "AddedDamageRatioPhysics",
            "AddedDamageRatioPhysics1",
            None,
            "AddedDamageRatioPhysics3",
        ),
        (
            "AddedDamageRatioFire",
            "AddedDamageRatioFire1",
            None,
            "AddedDamageRatioFire3",
        ),
        (
            "AddedDamageRatioIce",
            "AddedDamageRatioIce1",
            None,
            "AddedDamageRatioIce3",
        ),
        (
            "AddedDamageRatioElec",
            "AddedDamageRatioElec1",
            None,
            "AddedDamageRatioElec3",
        ),
        (
            "AddedDamageRatioEther",
            "AddedDamageRatioEther1",
            None,
            "AddedDamageRatioEther3",
        ),
        (
            "SkipDefDamageRatio",
            "SkipDefDamageRatio1",
            None,
            "SkipDefDamageRatio3",
        ),
        (
            "AddedDamageRatioWind",
            "AddedDamageRatioWind1",
            None,
            "AddedDamageRatioWind3",
        ),
    )
    for prop, base, ratio, delta in entries:
        _set_final(
            map_,
            P[prop],
            P[base],
            P[ratio] if ratio is not None else None,
            P[delta],
        )


def _populate_battle_properties(map_: PropertyMap) -> None:
    pairs = (
        ("HpMaxBattle", "HpMax"),
        ("AtkBattle", "Atk"),
        ("BreakStunBattle", "BreakStun"),
        ("SkipDefAtkBattle", "SkipDefAtk"),
        ("DefBattle", "Def"),
        ("CritBattle", "Crit"),
        ("CritDmgBattle", "CritDmg"),
        ("SharpCriticalDamageBattle", "SharpCriticalDamage"),
        ("SpRecoverBattle", "SpRecover"),
        ("ElementMysteryBattle", "ElementMystery"),
        ("ElementAbnormalPowerBattle", "ElementAbnormalPower"),
        ("AddedDamageRatioBattle", "AddedDamageRatio"),
        ("AddedDamageRatioPhysicsBattle", "AddedDamageRatioPhysics"),
        ("AddedDamageRatioFireBattle", "AddedDamageRatioFire"),
        ("AddedDamageRatioIceBattle", "AddedDamageRatioIce"),
        ("AddedDamageRatioElecBattle", "AddedDamageRatioElec"),
        ("AddedDamageRatioEtherBattle", "AddedDamageRatioEther"),
        ("RpRecoverBattle", "RpRecover"),
        ("SkipDefDamageRatioBattle", "SkipDefDamageRatio"),
        ("AddedDamageRatioWindBattle", "AddedDamageRatioWind"),
        ("EpRecoverBattle", "EpRecover"),
    )
    for dst, src in pairs:
        map_.set(P[dst], map_.get(P[src]))
    map_.add(P["PenRatioBattle"], map_.get(P["Pen"]))
    map_.add(P["PenDeltaBattle"], map_.get(P["PenValue"]))


def make_avatar_properties(map_: PropertyMap, init: AvatarInit) -> None:
    avatar_data = init.avatar
    avatar_id = avatar_data.id
    battle_row = templates.AvatarBattle.table.get_by_key(avatar_id)
    advance_row = templates.avatar_level_advance_get_by_id_and_rank(
        avatar_id, avatar_data.rank
    )
    passive_row = templates.avatar_passive_skill_get_by_avatar_id_and_level(avatar_id, 6)
    if battle_row is None or advance_row is None or passive_row is None:
        raise ValueError(f"missing avatar templates for {avatar_id}")

    level_minus_one = float(avatar_data.level - 1)

    def grow(base: int, growth: int) -> int:
        add = int(level_minus_one * float(growth) / RATE_DIV)
        return base + add

    map_.set(
        P["HpMaxBase"],
        grow(battle_row.hp_max, battle_row.health_growth) + advance_row.hp_max,
    )
    map_.set(
        P["DefBase"],
        grow(battle_row.defence, battle_row.defence_growth) + advance_row.defence,
    )
    map_.set(
        P["AtkBase"],
        grow(battle_row.attack, battle_row.attack_growth) + advance_row.attack,
    )
    map_.set(P["BreakStunBase"], battle_row.break_stun)
    map_.set(P["CritBase"], battle_row.crit)
    map_.set(P["CritDmgBase"], battle_row.crit_damage)
    map_.set(P["SharpCriticalDamageBase"], battle_row.sharp_critical_damage)
    map_.set(P["SpMaxBase"], battle_row.sp_bar_point)
    map_.set(P["SpRecoverBase"], battle_row.sp_recover)
    map_.set(P["ElementMysteryBase"], battle_row.element_mystery)
    map_.set(P["ElementAbnormalPowerBase"], battle_row.element_abnormal_power)
    map_.set(P["RpMax"], battle_row.rp_max)
    map_.set(P["RpRecoverBase"], battle_row.rp_recover)
    map_.set(P["EpMax"], battle_row.ep_max)
    map_.set(P["EpRecoverBase"], battle_row.ep_recover)
    _add_properties(map_, passive_row.properties)

    weapon = init.weapon_maybe
    if weapon is not None:
        base_t = templates.Weapon.table.get_by_key(weapon.id)
        level_t = templates.weapon_level_get_by_weapon_id_and_level(weapon.id, 60)
        star_t = templates.weapon_star_get_by_weapon_id_and_star(weapon.id, 5)
        if base_t is not None and level_t is not None and star_t is not None:
            level_rate = float(level_t.rate)
            star_base_rate = float(star_t.base_rate)
            star_rand_rate = float(star_t.rand_rate)
            base_unscaled = float(base_t.base_property.value)
            base_scaled = int(
                base_unscaled * (RATE_DIV + level_rate + star_base_rate) / RATE_DIV
            )
            rand_unscaled = float(base_t.rand_property.value)
            rand_scaled = int(
                rand_unscaled + (rand_unscaled * star_rand_rate) / RATE_DIV
            )
            _add_properties(
                map_,
                (
                    (base_t.base_property.id, base_scaled),
                    (base_t.rand_property.id, rand_scaled),
                ),
            )

    suit_counts: dict[int, int] = {}
    for equipment in init.equipment or ():
        if equipment is None:
            continue
        suit_id = (equipment.id // 100) * 100
        suit_counts[suit_id] = suit_counts.get(suit_id, 0) + 1
        level_t = templates.equipment_level_get_by_equipment_id_and_level(
            equipment.id, 15
        )
        enhance_rate = float(level_t.enhance_rate) if level_t is not None else 0.0
        main_unscaled = float(equipment.main_property.base)
        main_value = int(main_unscaled + (main_unscaled * enhance_rate / RATE_DIV))
        _add_properties(
            map_,
            ((equipment.main_property.key, main_value),),
        )
        for sub in equipment.sub_properties:
            if sub is None:
                continue
            value_unscaled = float(sub.base)
            multiplier = float(sub.add)
            _add_properties(
                map_,
                ((sub.key, int(value_unscaled * multiplier)),),
            )
    for suit_id, times in suit_counts.items():
        template = templates.EquipmentSuit.table.get_by_key(suit_id)
        if template is None:
            continue
        if template.primary_condition > times:
            continue
        _add_properties(map_, template.primary_suit_properties)

    _populate_final_properties(map_)
    _apply_core_skill_special(map_, avatar_id, 6)
    if battle_row.weapon_type == RUPTURE_WEAPON_TYPE:
        map_.add(P["SkipDefAtk"], (map_.get(P["Atk"]) * 30) // 100)
    _populate_battle_properties(map_)
    map_.add(P["Hp"], map_.get(P["HpMax"]))


__all__ = ["AvatarInit", "P", "PROPERTY_IDS", "PROPERTY_VALUES", "PropertyMap", "make_avatar_properties"]

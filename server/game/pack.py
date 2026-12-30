"""同步/响应打包（对应 zinni src/protobuf/pack.zig）。"""
from __future__ import annotations

from typing import Any

from server.game import battle, templates
from server.protocol import features, ptypes

AVATAR_SHOW_WEAPON_LOCKED = 0
AVATAR_SHOW_WEAPON_SHOW = 1
AVATAR_SHOW_WEAPON_HIDE = 2

TEAM_SOURCE_NORMAL = 1
TEAM_STATE_DEFAULT = 1
TEAM_OP_NONE = 0
TEAM_OP_REPLACE_TEAM = 3


def _skills_list(levels: list[int] | tuple[int, ...] = (12, 12, 12, 12, 12, 7, 12)) -> list[ptypes.Message]:
    return [
        ptypes.make("AvatarSkillLevel", skill_type=skill_type, level=level)
        for skill_type, level in enumerate(levels)
    ]


def avatar_info(avatar: Any) -> ptypes.Message:
    dressed = [
        ptypes.make("DressedEquip", equip_uid=uid, index=int(equip_type))
        for equip_type, uid in sorted(avatar.dressed_equipment.items())
    ]
    if avatar.weapon_show == "locked":
        show_weapon = AVATAR_SHOW_WEAPON_LOCKED
    elif avatar.weapon_show == "unlocked_show":
        show_weapon = AVATAR_SHOW_WEAPON_SHOW
    else:
        show_weapon = AVATAR_SHOW_WEAPON_HIDE

    awake_id = 0
    if avatar.awake_index_maybe is not None:
        template = templates.avatar_special_awaken_get_by_avatar_id_and_index(
            avatar.id, int(avatar.awake_index_maybe)
        )
        if template is not None:
            awake_id = template.id

    return ptypes.make(
        "AvatarInfo",
        id=avatar.id,
        level=avatar.level,
        rank=avatar.rank,
        is_favorite=avatar.favorite,
        cur_weapon_uid=avatar.weapon_uid_maybe or 0,
        unlocked_talent_num=avatar.unlocked_talent_num,
        mindscape_tab_state=list(avatar.mindscape_tab),
        skill_type_level=_skills_list(getattr(avatar, "skill_levels", (12, 12, 12, 12, 12, 7, 12))),
        passive_skill_level=6,
        dressed_equip_list=dressed,
        show_weapon_type=show_weapon,
        is_awake_available=templates.avatar_special_awaken_is_available_for_avatar(
            avatar.id
        ),
        is_awake_enabled=avatar.awake_enabled,
        awake_id=awake_id,
        avatar_skin_id=avatar.skin_id_maybe or 0,
        cur_form_id=avatar.form_id_maybe or 0,
    )


def weapon_info(kv: Any) -> ptypes.Message:
    return ptypes.make(
        "WeaponInfo",
        uid=kv.uid,
        id=kv.weapon.id,
        level=60,
        star=5,
        refine_level=kv.weapon.refine,
    )


def _equip_property_message(prop: Any) -> ptypes.Message:
    return ptypes.make(
        "EquipProperty",
        key=prop.key,
        base_value=prop.base,
        add_value=prop.add,
    )


def equip_info(kv: Any) -> ptypes.Message:
    subs = [
        _equip_property_message(prop)
        for prop in kv.equipment.sub_properties
        if prop is not None
    ]
    return ptypes.make(
        "EquipInfo",
        uid=kv.uid,
        id=kv.equipment.id,
        level=15,
        star=5,
        propertys=[_equip_property_message(kv.equipment.main_property)],
        sub_propertys=subs,
    )


def self_basic_info(player: Any) -> ptypes.Message:
    role = player.storage.role
    return ptypes.make(
        "SelfBasicInfo",
        nick_name="xeondev",
        level=60,
        name_change_times=1,
        world_level=5,
        avatar_id=role.avatar,
        combat_avatar_id=role.avatar,
        control_avatar_id=role.control_avatar,
        control_guise_avatar_id=player.get_control_guise_avatar_id(),
    )


def _hall_fields(player: Any) -> dict[str, Any]:
    storage = player.storage
    section_id = int(storage.main_city.section)
    fields: dict[str, Any] = {
        "section_id": section_id,
        "control_avatar_id": int(storage.role.control_avatar),
        "control_guise_avatar_id": int(storage.role.control_guise_avatar),
    }
    time = player.get_main_city_time()
    if features.hall_time:
        fields["day_of_week"] = time.day
        fields["scene_time_in_minutes"] = time.period_minutes()
    if features.hall_npcs:
        npcs: list[ptypes.Message] = []
        object_table = templates.MainCityObject.table
        transform_table = templates.NpcTransform.table
        for tag in templates.MainCityDefaultObject.table.items("tag"):
            index = object_table.get_index_by_key(tag)
            if index is None:
                continue
            transform_name = object_table.items("create_position")[index]
            transform_index = templates.npc_transform_get_index_by_name(transform_name)
            if transform_index is None:
                continue
            object_section_id = transform_table.items("section_id")[transform_index]
            if object_section_id != section_id:
                continue
            default_interact_ids = object_table.items("default_interact_ids")[index]
            interacts = []
            if default_interact_ids and default_interact_ids[0] != 0:
                interact_id = int(default_interact_ids[0])
                interacts.append(
                    ptypes.KeyValue(
                        key=interact_id,
                        value=ptypes.make(
                            "InteractInfo",
                            tag_id=int(tag),
                            interact_target_list=[2],
                            scale_x=1.0,
                            scale_y=1.0,
                            scale_z=1.0,
                            scale_w=1.0,
                            scale_r=1.0,
                        ),
                    )
                )
            npcs.append(
                ptypes.make(
                    "NpcInfo",
                    npc_id=int(tag),
                    is_active=True,
                    interacts_info=interacts,
                )
            )
        fields["npc_list"] = npcs
    return fields


def scene_data_for_hall(player: Any) -> ptypes.Message:
    return ptypes.make(
        "SceneData",
        scene_type=1,
        hall_scene_data=ptypes.make("HallSceneData", **_hall_fields(player)),
    )


def hall_refresh(player: Any) -> ptypes.Message:
    return ptypes.make(
        "HallRefreshScNotify",
        **_hall_fields(player),
        force_refresh=True,
    )


def avatar_unit_info(avatar_id: int, property_map: battle.PropertyMap) -> ptypes.Message:
    properties = [
        ptypes.KeyValue(key=prop_value, value=property_map.get(prop_value))
        for _name, prop_value in battle.PROPERTY_VALUES
    ]
    return ptypes.make(
        "AvatarUnitInfo",
        avatar_id=avatar_id,
        properties=properties,
    )


def hadal_entrance(
    entrance_id: int,
    entrance_type: int,
    zone_id: int,
    begin_timestamp: int,
    end_timestamp: int,
) -> ptypes.Message:
    zone_table = templates.ZoneInfo.table
    layers = [
        ptypes.make("LayerRecord", layer_index=int(layer_index), status=4)
        for template_id, layer_index in zip(
            zone_table.items("id"), zone_table.items("layer_index")
        )
        if template_id == zone_id
    ]
    return ptypes.make(
        "HadalEntranceInfo",
        entrance_type=entrance_type,
        entrance_id=entrance_id,
        state=3,
        cur_zone_record=ptypes.make(
            "ZoneRecord",
            zone_id=zone_id,
            begin_timestamp=begin_timestamp,
            end_timestamp=end_timestamp,
            layer_record_list=layers,
        ),
    )


def buddy_list() -> list[ptypes.Message]:
    buddy_skills = [
        ptypes.make("BuddySkillLevel", skill_type=2, level=8),
        ptypes.make("BuddySkillLevel", skill_type=3, level=5),
        ptypes.make("BuddySkillLevel", skill_type=4, level=8),
        ptypes.make("BuddySkillLevel", skill_type=5, level=8),
    ]
    result = []
    table = templates.BuddyBase.table
    for buddy_id, team_type, ability_id in zip(
        table.items("id"), table.items("team_type"), table.items("ability_id")
    ):
        if team_type != 1 and ability_id == 0:
            continue
        result.append(
            ptypes.make(
                "BuddyInfo",
                id=buddy_id,
                level=60,
                rank=6,
                star=5,
                skill_type_level=[
                    ptypes.make("BuddySkillLevel", skill_type=s.skill_type, level=s.level)
                    for s in buddy_skills
                ],
            )
        )
    return result


def dungeon_package(player: Any) -> ptypes.Message:
    return ptypes.make(
        "DungeonPackageInfo",
        avatar_list=[avatar_info(a) for a in player.avatars()],
        weapon_list=[weapon_info(w) for w in player.weapons()],
        equip_list=[equip_info(e) for e in player.equipment()],
        buddy_list=buddy_list(),
    )


def _member_data(member: Any, id_field: str) -> ptypes.Message:
    return ptypes.make(
        "BattleRecordMemberData",
        **{
            id_field: member.template_id,
            "damage": member.damage,
            "stun": member.stun,
            "element_abnormal_accumulation": member.element_abnormal_accumulation,
            "recover": member.recover,
            "shield": member.shield,
        },
    )


def battle_data_record(key: int, summary: Any) -> ptypes.KeyValue:
    avatar_members = [_member_data(m, "avatar_id") for m in summary.avatars]
    buddy = summary.buddy()
    record = ptypes.make(
        "BattleDataRecord",
        avatar_member_list=avatar_members,
        buddy_member_data=_member_data(buddy, "buddy_id") if buddy is not None else None,
    )
    return ptypes.KeyValue(key=key, value=record)


def big_scene_avatar_info_minimal(
    avatar_id: int,
    hp_percentage: int,
    operation: int,
) -> ptypes.Message:
    return ptypes.make(
        "BigSceneAvatarInfo",
        avatar_id=avatar_id,
        source=TEAM_SOURCE_NORMAL,
        cur_state=TEAM_STATE_DEFAULT,
        cur_hp=hp_percentage,
        operation=operation,
        unit=None,
    )


def big_scene_avatar_info(
    avatar_id: int,
    hp_percentage: int,
    operation: int,
    property_map: battle.PropertyMap,
) -> ptypes.Message:
    return ptypes.make(
        "BigSceneAvatarInfo",
        avatar_id=avatar_id,
        source=TEAM_SOURCE_NORMAL,
        cur_state=TEAM_STATE_DEFAULT,
        cur_hp=hp_percentage,
        operation=operation,
        unit=avatar_unit_info(avatar_id, property_map),
    )


def quick_team_message(team: Any) -> ptypes.Message:
    return ptypes.make(
        "QuickTeam",
        slot=int(team.slot),
        name=str(team.name).encode("utf-8"),
        avatar_list=[
            ptypes.make(
                "QuickTeamAvatar",
                avatar_id=int(avatar.avatar_id),
                MEMHCKFCMOI=int(avatar.field8),
            )
            for avatar in team.avatars
        ],
        buddy_list=[
            ptypes.make("QuickTeamBuddy", buddy_id=int(buddy))
            for buddy in team.buddies
        ],
    )


def quick_team_data(storage: Any) -> ptypes.Message:
    return ptypes.make(
        "QuickTeamData",
        quick_team_list=[
            quick_team_message(team) for team in storage.quick_teams
        ],
    )


__all__ = [
    "TEAM_OP_NONE",
    "TEAM_OP_REPLACE_TEAM",
    "avatar_info",
    "avatar_unit_info",
    "battle_data_record",
    "big_scene_avatar_info",
    "big_scene_avatar_info_minimal",
    "buddy_list",
    "dungeon_package",
    "equip_info",
    "hall_refresh",
    "hadal_entrance",
    "scene_data_for_hall",
    "self_basic_info",
    "quick_team_data",
    "quick_team_message",
    "weapon_info",
]

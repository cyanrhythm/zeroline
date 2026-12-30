"""角色/武器/驱动盘/皮肤/形态 handler（对应 zinni src/commands/avatar.zig）。"""
from __future__ import annotations

from server.game import pack, templates
from server.protocol import ptypes
from server.protocol.retcode import Retcode

PLANNED_HANDLERS: tuple[str, ...] = (
    "GetAvatarDataCsReq",
    "PKPOKHFEBCC",
    "MCDIFEHBNJF",
    "FDKBNMCLCAP",
    "AvatarFavoriteCsReq",
    "WeaponDressCsReq",
    "WeaponUnDressCsReq",
    "EquipmentDressCsReq",
    "EquipmentUnDressCsReq",
    "EquipmentSuitDressCsReq",
    "AvatarSkinDressCsReq",
    "AvatarSkinUnDressCsReq",
    "AvatarSetFormCsReq",
)


def GetAvatarDataCsReq(session) -> None:
    player = session.player
    session.respond(
        ptypes.make(
            "GetAvatarDataScRsp",
            avatar_list=[pack.avatar_info(a) for a in player.avatars()],
        )
    )


def AvatarFavoriteCsReq(session) -> None:
    request = session.decode_body()
    player = session.player
    avatar = player.get_avatar_by_id(request.avatar_id)
    if avatar is None:
        return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    avatar.favorite = bool(request.is_favorite)
    player.update_avatar(avatar)
    session.success()


def WeaponDressCsReq(session) -> None:
    request = session.decode_body()
    player = session.player
    weapon = player.get_weapon_by_uid(request.weapon_uid)
    if weapon is None:
        return session.fail(Retcode.RET_ITEM_NOT_FOUND)
    avatar_to_dress = player.get_avatar_by_id(request.avatar_id)
    if avatar_to_dress is None:
        return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    previous_owner = player.get_avatar_with_weapon_uid(request.weapon_uid)
    if previous_owner is not None:
        previous_owner.weapon_uid_maybe = None
        player.update_avatar(previous_owner)
    avatar_to_dress.weapon_uid_maybe = request.weapon_uid
    if avatar_to_dress.weapon_show == "locked":
        weapon_template = templates.Weapon.table.get_by_key(weapon.id)
        if weapon_template is not None and weapon_template.avatar_id == avatar_to_dress.id:
            avatar_to_dress.weapon_show = "unlocked_show"
    player.update_avatar(avatar_to_dress)
    session.success()


def WeaponUnDressCsReq(session) -> None:
    request = session.decode_body()
    player = session.player
    avatar_to_undress = player.get_avatar_by_id(request.avatar_id)
    if avatar_to_undress is None:
        return session.fail(Retcode.RET_AVATAR_NO_WEAPON)
    avatar_to_undress.weapon_uid_maybe = None
    player.update_avatar(avatar_to_undress)
    session.success()


def _valid_equipment_type(value: int) -> int | None:
    return value if 1 <= int(value) <= 6 else None


def EquipmentDressCsReq(session) -> None:
    request = session.decode_body()
    player = session.player
    dress_type = _valid_equipment_type(request.dress_index)
    if dress_type is None:
        return session.fail(Retcode.RET_AVATAR_INVALID_DRESS_INDEX)
    if not player.has_equipment_with_uid(request.equip_uid):
        return session.fail(Retcode.RET_ITEM_NOT_FOUND)
    avatar_to_dress = player.get_avatar_by_id(request.avatar_id)
    if avatar_to_dress is None:
        return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    previous = player.get_avatar_with_equipment_uid(request.equip_uid)
    if previous is not None:
        prev_type, previous_owner = previous
        previous_owner.dressed_equipment.pop(prev_type, None)
        player.update_avatar(previous_owner)
    avatar_to_dress.dressed_equipment[dress_type] = request.equip_uid
    player.update_avatar(avatar_to_dress)
    session.success()


def EquipmentUnDressCsReq(session) -> None:
    request = session.decode_body()
    player = session.player
    avatar_to_undress = player.get_avatar_by_id(request.avatar_id)
    if avatar_to_undress is None:
        return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    for undress_index in request.undress_index_list:
        if not avatar_to_undress.dressed_equipment:
            return session.fail(Retcode.RET_AVATAR_INVALID_DRESS_INDEX)
        equip_type = _valid_equipment_type(undress_index)
        if equip_type is None:
            return session.fail(Retcode.RET_AVATAR_INVALID_DRESS_INDEX)
        if equip_type not in avatar_to_undress.dressed_equipment:
            return session.fail(Retcode.RET_AVATAR_DRESS_INDEX_NOT_EQUIPPED)
        del avatar_to_undress.dressed_equipment[equip_type]
    player.update_avatar(avatar_to_undress)
    session.success()


def EquipmentSuitDressCsReq(session) -> None:
    request = session.decode_body()
    player = session.player
    avatar_to_dress = player.get_avatar_by_id(request.avatar_id)
    if avatar_to_dress is None:
        return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    for dress_param in request.param_list:
        equip_type = _valid_equipment_type(dress_param.dress_index)
        if equip_type is None:
            return session.fail(Retcode.RET_AVATAR_INVALID_DRESS_INDEX)
        if not player.has_equipment_with_uid(dress_param.equip_uid):
            return session.fail(Retcode.RET_ITEM_NOT_FOUND)
        if equip_type in avatar_to_dress.dressed_equipment:
            return session.fail(Retcode.RET_AVATAR_INVALID_DRESS_INDEX)
        avatar_to_dress.dressed_equipment[equip_type] = dress_param.equip_uid
    player.update_avatar(avatar_to_dress)
    session.success()


def AvatarSkinDressCsReq(session) -> None:
    request = session.decode_body()
    player = session.player
    avatar_to_dress = player.get_avatar_by_id(request.avatar_id)
    if avatar_to_dress is None:
        return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    skin_template = templates.AvatarSkinBase.table.get_by_key(request.avatar_skin_id)
    if skin_template is None:
        return session.fail(Retcode.RET_ITEM_NOT_FOUND)
    if skin_template.avatar_id != request.avatar_id:
        return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    avatar_to_dress.skin_id_maybe = request.avatar_skin_id
    player.update_avatar(avatar_to_dress)
    session.success()


def AvatarSkinUnDressCsReq(session) -> None:
    request = session.decode_body()
    player = session.player
    avatar_to_undress = player.get_avatar_by_id(request.avatar_id)
    if avatar_to_undress is None:
        return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    avatar_to_undress.skin_id_maybe = None
    player.update_avatar(avatar_to_undress)
    session.success()


def AvatarSetFormCsReq(session) -> None:
    request = session.decode_body()
    player = session.player
    avatar = player.get_avatar_by_id(request.avatar_id)
    if avatar is None:
        return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    form_template = templates.AvatarForm.table.get_by_key(request.form_id)
    if form_template is None:
        return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    if form_template.avatar_id != request.avatar_id:
        return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    avatar.form_id_maybe = request.form_id
    player.update_avatar(avatar)
    session.success()


def PKPOKHFEBCC(session) -> None:
    """角色升级（cmd 568，客户端当前命名为 PKPOKHFEBCC）。"""
    request = session.decode_body()
    player = session.player
    avatar = player.get_avatar_by_id(int(request.avatar_id))
    if avatar is None:
        return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    target_level = int(request.BHIKBOKENCC)
    if target_level <= avatar.level:
        return session.fail(Retcode.RET_AVATAR_LEVEL_NOT_ENOUGH)
    if target_level > avatar.rank * 10 or target_level > 60:
        return session.fail(Retcode.RET_AVATAR_MAX_LEVEL_LIMIT)
    materials: dict[int, int] = {}
    for kv in request.GBJOEANDLLI:
        item_id = int(kv.key)
        count = int(kv.value)
        if item_id <= 0 or count <= 0:
            return session.fail(Retcode.RET_ITEM_NOT_FOUND)
        materials[item_id] = materials.get(item_id, 0) + count
    if not materials:
        return session.fail(Retcode.RET_ITEM_NOT_FOUND)
    for item_id, count in materials.items():
        if player.get_material_count(item_id) < count:
            return session.fail(Retcode.RET_ITEM_NOT_FOUND)
    for item_id, count in materials.items():
        player.consume_material(item_id, count)
    avatar.level = target_level
    player.update_avatar(avatar)
    session.success()


def MCDIFEHBNJF(session) -> None:
    """角色职级晋升/突破（cmd 7299，客户端当前命名为 MCDIFEHBNJF）。"""
    request = session.decode_body()
    player = session.player
    avatar = player.get_avatar_by_id(int(request.avatar_id))
    if avatar is None:
        return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    target_rank = int(request.OJLFPPBMNHH)
    if target_rank != avatar.rank + 1:
        return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    if avatar.rank >= 6 or target_rank > 6:
        return session.fail(Retcode.RET_AVATAR_MAX_RANK_LIMIT)
    if avatar.level < avatar.rank * 10:
        return session.fail(Retcode.RET_AVATAR_LEVEL_NOT_ENOUGH)
    avatar.rank = target_rank
    player.update_avatar(avatar)
    session.success()


def FDKBNMCLCAP(session) -> None:
    """角色技能升级（cmd 9971，客户端当前命名为 FDKBNMCLCAP）。"""
    request = session.decode_body()
    player = session.player
    avatar = player.get_avatar_by_id(int(request.avatar_id))
    if avatar is None:
        return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    skill_type = int(request.skill_type)
    if not 0 <= skill_type < 7:
        return session.fail(Retcode.RET_AVATAR_UNKNOWN_SKILL)
    max_level = 7 if skill_type == 5 else 12
    if avatar.skill_levels[skill_type] >= max_level:
        return session.fail(Retcode.RET_AVATAR_SKILL_MAX_LEVEL_LIMIT)
    levels = list(avatar.skill_levels)
    levels[skill_type] += 1
    avatar.skill_levels = levels
    player.update_avatar(avatar)
    session.respond(
        ptypes.make(
            "JOLDMJFLPHG",
            skill_type=skill_type,
            retcode=0,
        )
    )


HANDLERS = {
    "GetAvatarDataCsReq": GetAvatarDataCsReq,
    "AvatarFavoriteCsReq": AvatarFavoriteCsReq,
    "WeaponDressCsReq": WeaponDressCsReq,
    "WeaponUnDressCsReq": WeaponUnDressCsReq,
    "EquipmentDressCsReq": EquipmentDressCsReq,
    "EquipmentUnDressCsReq": EquipmentUnDressCsReq,
    "EquipmentSuitDressCsReq": EquipmentSuitDressCsReq,
    "AvatarSkinDressCsReq": AvatarSkinDressCsReq,
    "AvatarSkinUnDressCsReq": AvatarSkinUnDressCsReq,
    "AvatarSetFormCsReq": AvatarSetFormCsReq,
    "PKPOKHFEBCC": PKPOKHFEBCC,
    "MCDIFEHBNJF": MCDIFEHBNJF,
    "FDKBNMCLCAP": FDKBNMCLCAP,
}

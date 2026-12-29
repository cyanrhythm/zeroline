"""系统设置/杂项数据/拍照相机 handler（对应 zinni src/commands/misc.zig）。"""
from __future__ import annotations

import logging

from server import client
from server.game import pack, templates
from server.game.post_girl_config import POST_GIRL_IDS
from server.game.storage import (
    QUICK_TEAM_COUNT,
    QuickTeamAvatarStorage,
    QuickTeamStorage,
)
from server.protocol import features, ptypes
from server.protocol.retcode import Retcode

_log = logging.getLogger("zeroline.commands")

PLANNED_HANDLERS: tuple[str, ...] = (
    "VideoGetInfoCsReq",
    "GetSystemSettingsCsReq",
    "GetMiscDataCsReq",
    "ModSystemSettingsCsReq",
    "CameraMasterModeToggleCsReq",
    "QuickTeamEditCsReq",
    "QuickTeamModNameCsReq",
    "HCLMJNBMIAJ",
)


def VideoGetInfoCsReq(session) -> None:
    session.respond(ptypes.make("VideoGetInfoScRsp"))


def GetSystemSettingsCsReq(session) -> None:
    request = session.decode_body()
    player = session.player
    keymap_types = (client.SETTINGS_TYPE_KEYBOARD, client.SETTINGS_TYPE_MOUSE)
    input_settings_map = []
    for settings_type in keymap_types:
        keymap = player.get_keymap_by_type(settings_type)
        input_key_map = [
            ptypes.KeyValue(key=int(entry[0]), value=int(entry[1]))
            for entry in keymap
        ]
        input_settings_map.append(
            ptypes.KeyValue(
                key=settings_type,
                value=ptypes.make("InputSettings", input_key_map=input_key_map),
            )
        )
    session.respond(
        ptypes.make(
            "GetSystemSettingsScRsp",
            type=request.type,
            system_settings=ptypes.make(
                "SystemSettings", input_settings_map=input_settings_map
            ),
        )
    )


def GetMiscDataCsReq(session) -> None:
    player = session.player
    guidance_base = int(player.storage.role.control_guise_avatar)
    guise_avatar_id = player._guise_to_avatar_id(guidance_base)
    if guise_avatar_id is not None:
        avatar = player.get_avatar_by_id(guise_avatar_id)
        guise_skin_id = (avatar.skin_id_maybe or 0) if avatar is not None else 0
    else:
        guise_skin_id = 0

    misc_data = ptypes.make(
        "MiscData",
        unlock=ptypes.make(
            "UnlockInfo",
            unlocked_list=list(templates.UnlockConfig.table.items("id")),
        ),
        teleport=ptypes.make(
            "TeleportUnlockInfo",
            unlocked_list=list(templates.TeleportConfig.table.items("id")),
        ),
        post_girl=ptypes.make(
            "PostGirlInfo",
            show_post_girl_id_list=list(player.storage.post_girl_show_ids)
            or [3510055],
            post_girl_random_toggle=bool(player.storage.post_girl_random_toggle),
            post_girl_item_list=[
                ptypes.make("PostGirlItem", id=int(post_girl_id))
                for post_girl_id in POST_GIRL_IDS
            ],
        ),
        business_card=ptypes.make("BusinessCardData"),
        player_accessory=ptypes.make(
            "PlayerAccessoryData",
            control_guise_avatar_id=player.get_control_guise_avatar_id(),
            control_guise_avatar_skin_id=guise_skin_id,
        ),
        quick_team=pack.quick_team_data(player.storage),
    )

    if features.photo_camera_data:
        photo_camera = ptypes.make(
            "PhotoCameraData",
            master_mode=player.is_camera_master_mode_enabled(),
        )
        if features.camera_stickers:
            photo_camera.camera_stickers = [
                ptypes.make("CameraStickersInfo", id=int(i), is_unlocked=True)
                for i in templates.CameraStickers.table.items("id")
            ]
        if features.photo_frame:
            photo_camera.photo_frame = [
                ptypes.make("PhotoFrameInfo", id=int(i), is_unlocked=True)
                for i in templates.PhotoFrame.table.items("id")
            ]
        if features.avatar_special_gesture:
            photo_camera.avatar_special_gesture = [
                ptypes.make("AvatarSpecialGestureInfo", id=int(i), is_unlocked=True)
                for i in templates.PhotoAvatarSpecialGesture.table.items("id")
            ]
        if features.photo_filters:
            photo_camera.photo_filters = [
                ptypes.make("PhotoFiltersInfo", id=int(i), is_unlocked=True)
                for i in templates.PhotoFiltersCfg.table.items("id")
            ]
        misc_data.photo_camera = photo_camera

    session.respond(ptypes.make("GetMiscDataScRsp", data=misc_data))


def HCLMJNBMIAJ(session) -> None:
    """动态壁纸切换/随机播放设置（cmd 9946）。"""
    request = session.decode_body()
    player = session.player
    show_ids = [int(v) for v in request.IFCPHJEEBON]
    if (
        not show_ids
        or len(show_ids) > 5
        or any(post_girl_id not in POST_GIRL_IDS for post_girl_id in show_ids)
    ):
        return session.fail(Retcode.RET_INVALID_REQUEST_DATA)
    player.storage.post_girl_show_ids = show_ids
    player.storage.post_girl_random_toggle = bool(
        request.post_girl_random_toggle
    )
    player.needs_save = True
    session.notify(
        ptypes.make(
            "PlayerSyncScNotify",
            misc=ptypes.make(
                "MiscSync",
                post_girl=ptypes.make(
                    "PostGirlSync",
                    show_post_girl_id_list=show_ids,
                    post_girl_random_toggle=bool(
                        request.post_girl_random_toggle
                    ),
                ),
            ),
        )
    )
    session.success()


def ModSystemSettingsCsReq(session) -> None:
    request = session.decode_body()
    player = session.player
    input_settings = request.input_settings
    if input_settings is not None:
        settings_type = request.type
        if settings_type in (
            client.SETTINGS_TYPE_KEYBOARD,
            client.SETTINGS_TYPE_MOUSE,
        ):
            entries: list[list[int]] = []
            seen_inputs: set[int] = set()
            seen_keys: set[int] = set()
            for kv in input_settings.input_key_map:
                if kv.value == -1:
                    continue
                input_int = int(kv.key)
                key_int = int(kv.value)
                if input_int not in client.LOGIC_BUTTON_VALUES:
                    return session.fail(Retcode.RET_INVALID_REQUEST_DATA)
                if not client.is_valid_key(settings_type, key_int):
                    return session.fail(Retcode.RET_INVALID_REQUEST_DATA)
                if input_int in seen_inputs or key_int in seen_keys:
                    return session.fail(Retcode.RET_INVALID_REQUEST_DATA)
                seen_inputs.add(input_int)
                seen_keys.add(key_int)
                entries.append([input_int, key_int])
            player.update_keymap(settings_type, entries)
    session.success()


def CameraMasterModeToggleCsReq(session) -> None:
    request = session.decode_body()
    session.player.toggle_camera_master_mode(bool(request.master_mode))
    session.success()


MAX_QUICK_TEAM_AVATARS = 3
MAX_QUICK_TEAM_BUDDIES = 1


def _mark_quick_team_sync(player) -> None:
    player.sync.needs_player_sync_notify = True
    player.sync.quick_team_sync = True


def _validate_quick_team_avatars(player, avatars) -> list[QuickTeamAvatarStorage] | None:
    if len(avatars) > MAX_QUICK_TEAM_AVATARS:
        return None
    result: list[QuickTeamAvatarStorage] = []
    seen: set[int] = set()
    for avatar in avatars:
        avatar_id = int(avatar.avatar_id)
        if avatar_id <= 0 or avatar_id in seen:
            return None
        if not player.has_avatar_with_id(avatar_id):
            return None
        seen.add(avatar_id)
        result.append(
            QuickTeamAvatarStorage(
                avatar_id=avatar_id,
                field8=int(getattr(avatar, "MEMHCKFCMOI", 0)),
            )
        )
    return result


def _apply_quick_team_edit(player, incoming_team) -> bool:
    slot = int(incoming_team.slot)
    if not 0 <= slot < QUICK_TEAM_COUNT:
        return False
    try:
        name = incoming_team.name
        if isinstance(name, bytes):
            name = name.decode("utf-8")
        name = str(name).rstrip("\x00")
    except UnicodeDecodeError:
        return False
    if len(name.encode("utf-8")) > 64:
        return False
    avatars = _validate_quick_team_avatars(player, incoming_team.avatar_list)
    if avatars is None:
        return False
    buddies = [int(b.buddy_id) for b in incoming_team.buddy_list]
    if len(buddies) > MAX_QUICK_TEAM_BUDDIES:
        return False
    for buddy_id in buddies:
        if buddy_id <= 0 or templates.BuddyBase.table.get_by_key(buddy_id) is None:
            return False
    target = None
    for team in player.storage.quick_teams:
        if team.slot == slot:
            target = team
            break
    if target is None:
        target = QuickTeamStorage(slot=slot)
        player.storage.quick_teams.append(target)
    target.name = name
    target.avatars = avatars
    target.buddies = buddies
    player.storage.quick_teams.sort(key=lambda t: t.slot)
    player.needs_save = True
    return True


def QuickTeamEditCsReq(session) -> None:
    request = session.decode_body()
    player = session.player
    quick_team = request.quick_team
    if quick_team is None:
        return session.fail(Retcode.RET_INVALID_REQUEST_DATA)
    teams = list(quick_team.quick_team_list)
    _log.debug(
        "QuickTeamEditCsReq: %s",
        [
            (
                int(t.slot),
                t.name,
                [int(a.avatar_id) for a in t.avatar_list],
                [int(b.buddy_id) for b in t.buddy_list],
            )
            for t in teams
        ],
    )
    if not teams:
        return session.fail(Retcode.RET_INVALID_REQUEST_DATA)
    for team in teams:
        if not _apply_quick_team_edit(player, team):
            return session.fail(Retcode.RET_INVALID_REQUEST_DATA)
    _mark_quick_team_sync(player)
    session.success()


def QuickTeamModNameCsReq(session) -> None:
    request = session.decode_body()
    player = session.player
    slot = int(request.slot)
    try:
        name = request.name
        if isinstance(name, bytes):
            name = name.decode("utf-8")
        name = str(name).rstrip("\x00")
    except UnicodeDecodeError:
        return session.fail(Retcode.RET_INVALID_REQUEST_DATA)
    if not 0 <= slot < QUICK_TEAM_COUNT or len(name.encode("utf-8")) > 64:
        return session.fail(Retcode.RET_INVALID_REQUEST_DATA)
    for team in player.storage.quick_teams:
        if team.slot == slot:
            team.name = name
            player.needs_save = True
            _mark_quick_team_sync(player)
            return session.success()
    return session.fail(Retcode.RET_INVALID_REQUEST_DATA)


HANDLERS = {
    "VideoGetInfoCsReq": VideoGetInfoCsReq,
    "GetSystemSettingsCsReq": GetSystemSettingsCsReq,
    "GetMiscDataCsReq": GetMiscDataCsReq,
    "ModSystemSettingsCsReq": ModSystemSettingsCsReq,
    "CameraMasterModeToggleCsReq": CameraMasterModeToggleCsReq,
    "QuickTeamEditCsReq": QuickTeamEditCsReq,
    "QuickTeamModNameCsReq": QuickTeamModNameCsReq,
    "HCLMJNBMIAJ": HCLMJNBMIAJ,
}

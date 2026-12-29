"""登录与基础信息 handler（对应 zinni src/commands/player.zig）。"""
from __future__ import annotations

from server.protocol import ptypes
from server.protocol.retcode import Retcode
from server.game import templates
from server.game.player import is_main_avatar

PLANNED_HANDLERS: tuple[str, ...] = (
    "PlayerLoginCsReq",
    "GetSelfBasicInfoCsReq",
    "GetServerTimestampCsReq",
    "KeepAliveNotify",
    "ModAvatarCsReq",
)


def _self_basic_info(player) -> ptypes.Message:
    role = player.storage.role
    return ptypes.make(
        "SelfBasicInfo",
        nick_name="xeondev",
        level=1,
        name_change_times=1,
        world_level=5,
        avatar_id=role.avatar,
        combat_avatar_id=role.avatar,
        control_avatar_id=role.control_avatar,
        control_guise_avatar_id=player.get_control_guise_avatar_id(),
    )


def PlayerLoginCsReq(session) -> None:
    session.respond(ptypes.make("PlayerLoginScRsp"))


def GetSelfBasicInfoCsReq(session) -> None:
    session.respond(
        ptypes.make(
            "GetSelfBasicInfoScRsp",
            self_basic_info=_self_basic_info(session.player),
        )
    )


def GetServerTimestampCsReq(session) -> None:
    session.respond(
        ptypes.make(
            "GetServerTimestampScRsp",
            timestamp=session.time_ms,
            utc_offset=3,
        )
    )


def KeepAliveNotify(session) -> None:
    return None


def ModAvatarCsReq(session) -> None:
    request = session.decode_body()
    player = session.player
    guise_id = int(request.control_guise_avatar_id)
    form = templates.AvatarForm.table.get_by_key(guise_id)
    avatar_id = int(form.avatar_id) if form is not None else guise_id
    if not is_main_avatar(avatar_id) and not player.has_avatar_with_id(avatar_id):
        return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    player.update_control_guise_avatar(avatar_id)
    session.success()


HANDLERS = {
    "PlayerLoginCsReq": PlayerLoginCsReq,
    "GetSelfBasicInfoCsReq": GetSelfBasicInfoCsReq,
    "GetServerTimestampCsReq": GetServerTimestampCsReq,
    "KeepAliveNotify": KeepAliveNotify,
    "ModAvatarCsReq": ModAvatarCsReq,
}

"""大世界队伍/楼层/回溯点/实体移动 handler（对应 zinni src/commands/big_scene.zig）。"""
from __future__ import annotations

from server.game import assets, battle, pack
from server.game.player import BigSceneTeam
from server.protocol import ptypes
from server.protocol.retcode import Retcode

PLANNED_HANDLERS: tuple[str, ...] = (
    "GetBigSceneDataCsReq",
    "BigSceneTeamReplaceCsReq",
    "EnterFloorCsReq",
    "EnterFloorDoneCsReq",
    "ActiveRollbackPointCsReq",
    "SceneEntityMoveCsReq",
)


def GetBigSceneDataCsReq(session) -> None:
    player = session.player
    scene_avatar_list = [
        pack.big_scene_avatar_info_minimal(avatar.id, 100, pack.TEAM_OP_NONE)
        for avatar in player.avatars()
    ]
    team_avatar_list = []
    team = player.get_big_scene_team()
    for avatar_id in team.lineup_avatar_list:
        if avatar_id is None:
            continue
        avatar_init = player.get_battle_avatar_init_by_id(avatar_id)
        if avatar_init is None:
            continue
        prop_map = battle.PropertyMap()
        battle.make_avatar_properties(prop_map, avatar_init)
        team_avatar_list.append(
            pack.big_scene_avatar_info(
                avatar_id, 100, pack.TEAM_OP_NONE, prop_map
            )
        )
    session.respond(
        ptypes.make(
            "GetBigSceneDataScRsp",
            big_scene_team=ptypes.make(
                "BigSceneTeamData",
                scene_avatar_list=scene_avatar_list,
                cur_scene_avatar_list=team_avatar_list,
            ),
        )
    )


def BigSceneTeamReplaceCsReq(session) -> None:
    request = session.decode_body()
    player = session.player
    new_team = BigSceneTeam()
    for avatar_id in request.new_team_avatar_id_list:
        if not player.has_avatar_with_id(avatar_id):
            return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
        if not new_team.add_avatar_id(int(avatar_id)):
            return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    player.replace_big_scene_team(new_team)
    session.success()


def EnterFloorCsReq(session) -> None:
    request = session.decode_body()
    if assets.floor_table().get(request.floor_id) is None:
        return session.fail(Retcode.RET_SCENE_NOT_FOUND)
    rollback_point = request.rollback_point
    if rollback_point is None:
        return session.fail(Retcode.RET_INVALID_REQUEST_DATA)
    pos = rollback_point.position
    rot = rollback_point.rotation
    if pos is None or rot is None:
        return session.fail(Retcode.RET_INVALID_REQUEST_DATA)
    session.player.enter_big_scene_floor(
        request.floor_id,
        [pos.x, pos.y, pos.z],
        [rot.x, rot.y, rot.z],
    )
    session.success()


def EnterFloorDoneCsReq(session) -> None:
    if not session.player.start_big_scene_logic():
        return session.fail(Retcode.RET_SCENE_NOT_RIGHT)
    session.success()


def ActiveRollbackPointCsReq(session) -> None:
    request = session.decode_body()
    rbp = request.rollback_point
    if rbp is None:
        return session.fail(Retcode.RET_INVALID_REQUEST_DATA)
    pos = rbp.position
    rot = rbp.rotation
    if pos is None or rot is None:
        return session.fail(Retcode.RET_INVALID_REQUEST_DATA)
    session.player.update_rollback_point(
        [pos.x, pos.y, pos.z], [rot.x, rot.y, rot.z]
    )
    session.success()


def SceneEntityMoveCsReq(session) -> None:
    request = session.decode_body()
    player = session.player
    master_entity_id = player.get_master_view_object_entity_id()
    if master_entity_id is None:
        return session.fail(Retcode.RET_SCENE_NOT_RIGHT)

    motions = []
    if request.entity_motion is not None:
        motions.append(request.entity_motion)
    motions.extend(request.motion_list)
    for motion in motions:
        pos = motion.position
        if pos is None:
            return session.fail(Retcode.RET_INVALID_REQUEST_DATA)
        if motion.entity_id == master_entity_id:
            if not player.update_big_scene_position([pos.x, pos.y, pos.z]):
                return session.fail(Retcode.RET_SCENE_NOT_RIGHT)
    session.success()


HANDLERS = {
    "GetBigSceneDataCsReq": GetBigSceneDataCsReq,
    "BigSceneTeamReplaceCsReq": BigSceneTeamReplaceCsReq,
    "EnterFloorCsReq": EnterFloorCsReq,
    "EnterFloorDoneCsReq": EnterFloorDoneCsReq,
    "ActiveRollbackPointCsReq": ActiveRollbackPointCsReq,
    "SceneEntityMoveCsReq": SceneEntityMoveCsReq,
}

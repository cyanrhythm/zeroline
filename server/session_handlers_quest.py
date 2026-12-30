"""任务/空洞/档案/战斗信息与结算 handler（对应 zinni src/commands/quest.zig）。"""
from __future__ import annotations

from server.game import battle, pack, templates
from server.game.quest_config import QUESTS_BY_TYPE
from server.game.temporaries import HadalBattle, HadalOptions, Member, Summary
from server.protocol import ptypes
from server.protocol.retcode import Retcode

PLANNED_HANDLERS: tuple[str, ...] = (
    "GetQuestDataCsReq",
    "GetHollowDataCsReq",
    "GetArchiveDataCsReq",
    "GetBattleInfoCsReq",
    "StartTrainingQuestCsReq",
    "BeginBossBattleCsReq",
    "BeginHadalBattleCsReq",
    "RebeginHadalBattleCsReq",
    "HadalStatEndRoomCsReq",
    "EndBattleCsReq",
)

HADAL_SCENE_BY_GROUP = {
    101: 6100100,
    102: 6100200,
    201: 6200100,
    202: 6100200,
    301: 6200100,
    1001: 6900100,
    1002: 6900100,
}
HADAL_ZONE_FREE_TRAINING_SCENE_ID = 6900404
HADAL_ZONE_IMPACT_SCENE_ID = 6201050
ASSISTING_BUDDY_ID = 50001
BUDDY_TEAM_FIGHTING = 2
BUDDY_TEAM_ASSISTING = 3


def GetQuestDataCsReq(session) -> None:
    request = session.decode_body()
    main_quest_ids = list(QUESTS_BY_TYPE.get(1, ()))
    main_quests = [
        ptypes.make("QuestInfo", id=int(quest_id), state=2)
        for quest_id in main_quest_ids
    ]
    double_elite_quests = [
        ptypes.make("QuestInfo", id=int(quest_id))
        for quest_id in templates.DoubleEliteQuest.table.items("id")
    ]
    boss_battle_quests = [
        ptypes.make("QuestInfo", id=int(quest_id))
        for quest_id in templates.BossBattleQuest.table.items("id")
    ]
    session.respond(
        ptypes.make(
            "GetQuestDataScRsp",
            quest_type=request.quest_type,
            quest_data=ptypes.make(
                "QuestData",
                quest_collection_list=[
                    ptypes.make(
                        "QuestCollection",
                        quest_type=1,
                        finished_quest_id_list=main_quest_ids,
                        quest_list=main_quests,
                    ),
                    ptypes.make(
                        "QuestCollection",
                        quest_type=15,
                        quest_list=double_elite_quests,
                    ),
                    ptypes.make(
                        "QuestCollection",
                        quest_type=16,
                        quest_list=boss_battle_quests,
                    ),
                ],
            ),
        )
    )


def GetHollowDataCsReq(session) -> None:
    session.respond(
        ptypes.make("GetHollowDataScRsp", hollow_data=ptypes.make("HollowData"))
    )


def GetArchiveDataCsReq(session) -> None:
    avatar_ids = [
        int(avatar_id)
        for avatar_id in templates.AvatarBase.table.items("id")
    ]
    entries = [
        ptypes.make(
            "ECDEBOCBJNN",
            AMJCEMFLHEO=int(avatar_id),
            BBOIGFGOPCN=True,
        )
        for avatar_id in avatar_ids
    ]
    session.respond(
        ptypes.make(
            "GetArchiveDataScRsp",
            archive_data=ptypes.make(
                "ArchiveData",
                AIBMDNPHHAN=avatar_ids,
                NNKFDLFLABE=avatar_ids,
                NAKCMLALLGE=avatar_ids,
                OBPCIAJJGJB=entries,
            ),
        )
    )


def GetBattleInfoCsReq(session) -> None:
    """NIDMEFIFIPN（OS 名 GetBattleInfoCsReq，来自 zinni 最新 OS 提交）。"""
    progress_list = [
        ptypes.make("HEMHDCIOHBK", quest_id=int(quest_id), MDLICMPAFBO=True)
        for quest_id in templates.DoubleEliteQuest.table.items("id")
    ]
    double_elite_difficulties: list[int] = []
    boss_difficulties: list[int] = []
    difficulty_table = templates.BossBattleDifficulty.table
    for difficulty_id, battle_type in zip(
        difficulty_table.items("id"), difficulty_table.items("battle_type")
    ):
        if battle_type == 1:  # boss
            boss_difficulties.append(int(difficulty_id))
        elif battle_type == 3:  # double_elite
            double_elite_difficulties.append(int(difficulty_id))
    double_elite = ptypes.make(
        "AHBNGEKDNPJ",
        OMODIINODAH=(
            double_elite_difficulties[-1] if double_elite_difficulties else 0
        ),
        ILHONMNCAAK=progress_list,
        FLOOMMILBCO=double_elite_difficulties,
    )
    boss = ptypes.make(
        "CEKKOKDOHLN",
        BJICMEODLJH=boss_difficulties[-1] if boss_difficulties else 0,
        FLOOMMILBCO=boss_difficulties,
    )
    battle_info = ptypes.make(
        "LIMAOOMFHIM",
        GCOIAONPMIB=boss,
        NOBIEGFHILM=double_elite,
    )
    session.respond(
        ptypes.make(
            "JCPINAGJBAO",
            LHPBBPIMAIP=ptypes.make("CLLENHCMIKF", LHPBBPIMAIP=battle_info),
        )
    )


def BeginBossBattleCsReq(session) -> None:
    """EONBJEGFGAA（OS 名 BeginBossBattleCsReq，来自 zinni 最新 OS 提交）。"""
    request = session.decode_body()
    player = session.player
    avatar_id_list = list(request.avatar_id_list)
    if len(avatar_id_list) > 3:
        return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    dungeon_package = pack.dungeon_package(player)
    avatar_unit_list = _build_avatar_unit_list(player, [avatar_id_list])
    if avatar_unit_list is None:
        return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    double_elite_dungeon = None
    boss_battle_dungeon = None
    quest_type = 0
    quest_id = int(request.quest_id)
    level = int(request.level)
    boss_template = templates.BossBattleQuest.table.get_by_key(quest_id)
    if boss_template is not None:
        boss_battle_dungeon = ptypes.make("DPJOJHDPDMH", FMPGNBMDONI=level)
        quest_type = 16
        scene_id = int(boss_template.battle_event_id)
    else:
        double_template = templates.DoubleEliteQuest.table.get_by_key(quest_id)
        if double_template is not None:
            double_elite_dungeon = ptypes.make("EANGDLDELDO", FMPGNBMDONI=level)
            quest_type = 15
            scene_id = int(double_template.battle_event_id)
        else:
            return session.fail(Retcode.RET_INVALID_REQUEST_DATA)
    battle_event = templates.BattleEventConfig.table.get_by_key(scene_id)
    if battle_event is None:
        return session.fail(Retcode.RET_SCENE_NOT_FOUND)
    local_play_type = int(battle_event.local_play_type)
    play_type = templates.play_type_mapping_get_by_local_play_type(local_play_type)
    if play_type is None:
        return session.fail(Retcode.RET_SCENE_NOT_RIGHT)
    dungeon_fields: dict[str, object] = {
        "quest_id": quest_id,
        "quest_type": quest_type,
        "dungeon_package_info": dungeon_package,
        "avatar_list": avatar_unit_list,
    }
    if double_elite_dungeon is not None:
        dungeon_fields["IHGGAPGEOMN"] = double_elite_dungeon
    if boss_battle_dungeon is not None:
        dungeon_fields["JKIONKHOMPI"] = boss_battle_dungeon
    session.notify(
        ptypes.make(
            "EnterSceneScNotify",
            scene=ptypes.make(
                "SceneData",
                scene_type=3,
                scene_id=scene_id,
                local_play_type=local_play_type,
                play_type_id=int(play_type.id),
                fight_scene_data=ptypes.make(
                    "FightSceneData",
                    scene_reward=ptypes.make("SceneRewardInfo"),
                    scene_perform=ptypes.make("ScenePerformInfo"),
                ),
            ),
            dungeon=ptypes.make("DungeonInfo", **dungeon_fields),
        )
    )
    session.success()


def _training_override_get_quest_id(override) -> int:
    if override.revision == "v2.3":
        base = 12680000
    else:
        base = 12810000
    return base + int(override.stage_index or 0)


def StartTrainingQuestCsReq(session) -> None:
    request = session.decode_body()
    player = session.player
    avatar_id_list = list(request.avatar_id_list)
    if len(avatar_id_list) > 3:
        return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    dungeon_package = pack.dungeon_package(player)
    avatar_unit_list = _build_avatar_unit_list(player, [avatar_id_list])
    if avatar_unit_list is None:
        return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    override = session.config.training_override
    if override.kind == "combat_pause":
        quest_type = 20
        quest_id = _training_override_get_quest_id(override)
        quest_template = templates.ActivityBattleQuest.table.get_by_key(quest_id)
        if quest_template is None:
            return session.fail(Retcode.RET_QUEST_NOT_FOUND)
        scene_id = int(quest_template.battle_event_id)
        battle_event = templates.BattleEventConfig.table.get_by_key(scene_id)
        if battle_event is None:
            return session.fail(Retcode.RET_SCENE_NOT_FOUND)
        local_play_type = int(battle_event.local_play_type)
    else:
        quest_type = 0
        quest_id = int(request.quest_id)
        scene_id = 19800014
        local_play_type = 290
    play_type = templates.play_type_mapping_get_by_local_play_type(local_play_type)
    if play_type is None:
        return session.fail(Retcode.RET_SCENE_NOT_RIGHT)
    session.notify(
        ptypes.make(
            "EnterSceneScNotify",
            scene=ptypes.make(
                "SceneData",
                scene_type=3,
                scene_id=scene_id,
                local_play_type=local_play_type,
                play_type_id=int(play_type.id),
                fight_scene_data=ptypes.make(
                    "FightSceneData",
                    scene_reward=ptypes.make("SceneRewardInfo"),
                    scene_perform=ptypes.make("ScenePerformInfo"),
                ),
            ),
            dungeon=ptypes.make(
                "DungeonInfo",
                quest_id=quest_id,
                quest_type=quest_type,
                dungeon_package_info=dungeon_package,
                avatar_list=avatar_unit_list,
            ),
        )
    )
    session.success()


def BeginHadalBattleCsReq(session) -> None:
    request = session.decode_body()
    player = session.player
    first_list = list(request.first_room_avatar_id_list)
    second_list = list(request.second_room_avatar_id_list)
    if len(first_list) > 3 or len(second_list) > 3:
        return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    if not first_list and not second_list:
        return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    zone_info = templates.zone_info_get(
        request.zone_id, request.layer_index, request.sub_layer_index
    )
    if zone_info is None:
        return session.fail(Retcode.RET_QUEST_NOT_FOUND)
    if templates.zone_info_is_free_training(zone_info):
        scene_id = HADAL_ZONE_FREE_TRAINING_SCENE_ID
    elif request.sub_layer_index != 0:
        scene_id = HADAL_ZONE_IMPACT_SCENE_ID + request.sub_layer_index
    elif zone_info.group_id in HADAL_SCENE_BY_GROUP:
        scene_id = HADAL_SCENE_BY_GROUP[zone_info.group_id] + request.layer_index
    else:
        return session.fail(Retcode.RET_QUEST_NOT_FOUND)

    battle_event = templates.BattleEventConfig.table.get_by_key(scene_id)
    if battle_event is None:
        return session.fail(Retcode.RET_SCENE_NOT_FOUND)
    play_type = templates.play_type_mapping_get_by_local_play_type(
        battle_event.local_play_type
    )
    if play_type is None:
        return session.fail(Retcode.RET_SCENE_NOT_RIGHT)
    hadal_zone_quest = templates.hadal_zone_quest_get_by_layer_id(scene_id)
    if hadal_zone_quest is None:
        return session.fail(Retcode.RET_SCENE_NOT_RIGHT)

    options = HadalOptions(
        zone_id=int(request.zone_id),
        layer_index=int(request.layer_index),
        sub_layer_index=int(request.sub_layer_index),
        layer_id=int(zone_info.layer_id),
        layer_item_id=int(request.layer_item_id),
        first_room_avatar_id_list=first_list,
        second_room_avatar_id_list=second_list,
        first_room_buddy_id=int(request.first_room_buddy_id),
        second_room_buddy_id=int(request.second_room_buddy_id),
        scene_id=scene_id,
        quest_id=int(hadal_zone_quest.id),
        play_type_id=int(play_type.id),
    )
    avatar_unit_list = _build_avatar_unit_list(player, [first_list, second_list])
    if avatar_unit_list is None:
        return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    _notify_enter_hadal_scene(session, avatar_unit_list, options)
    player.temp.cur_battle = HadalBattle(options)
    session.respond(ptypes.make("BeginHadalBattleScRsp"))


def RebeginHadalBattleCsReq(session) -> None:
    player = session.player
    cur_battle = player.temp.cur_battle
    if cur_battle is None:
        return session.fail(Retcode.RET_DUNGEON_NO_RETRY)
    options = cur_battle.options
    avatar_unit_list = _build_avatar_unit_list(
        player,
        [options.first_room_avatar_id_list, options.second_room_avatar_id_list],
    )
    if avatar_unit_list is None:
        return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    _notify_enter_hadal_scene(session, avatar_unit_list, options)
    player.temp.cur_battle = HadalBattle(options)
    session.success()


def _member_from_record(record, id_attr: str) -> Member:
    return Member(
        template_id=int(getattr(record, id_attr)),
        damage=int(record.damage),
        stun=int(record.stun),
        element_abnormal_accumulation=int(record.element_abnormal_accumulation),
        recover=int(record.recover),
        shield=int(record.shield),
    )


def HadalStatEndRoomCsReq(session) -> None:
    request = session.decode_body()
    result = request.result
    if result is None:
        return session.fail(Retcode.RET_INVALID_REQUEST_DATA)
    record = result.battle_data_record
    if record is None:
        return session.fail(Retcode.RET_INVALID_REQUEST_DATA)
    cur_battle = session.player.temp.cur_battle
    if cur_battle is None:
        return session.fail(Retcode.RET_DUNGEON_NOT_FOUND)
    summary = Summary()
    buddy = record.buddy_member_data
    if buddy is not None and buddy.buddy_id != 0:
        summary.buddy_maybe = Member(
            template_id=int(buddy.buddy_id),
            damage=int(buddy.damage),
            stun=int(buddy.stun),
            element_abnormal_accumulation=int(buddy.element_abnormal_accumulation),
            recover=int(buddy.recover),
            shield=int(buddy.shield),
        )
    for member in record.avatar_member_list:
        if not summary.append_avatar(_member_from_record(member, "avatar_id")):
            return session.fail(Retcode.RET_AVATAR_PARAM_ERROR)
    if not cur_battle.append_room_summary(summary):
        return session.fail(Retcode.RET_SCENE_NOT_RIGHT)
    session.success()


def EndBattleCsReq(session) -> None:
    request = session.decode_body()
    result = request.fight_result
    if result is None:
        return session.fail(Retcode.RET_INVALID_REQUEST_DATA)
    player = session.player
    cur_battle = player.temp.cur_battle
    if cur_battle is not None:
        options = cur_battle.options
        layer_info = templates.LayerInfo.table.get_by_key(options.layer_id)
        if layer_info is None:
            return session.fail(Retcode.RET_SCENE_NOT_RIGHT)
        record_pack = []
        for room_index, summary in enumerate(cur_battle.room_summaries()):
            room_ids = layer_info.room_ids
            if room_index >= len(room_ids) or room_ids[room_index] == 0:
                return session.fail(Retcode.RET_SCENE_NOT_RIGHT)
            record_pack.append(
                pack.battle_data_record(int(room_ids[room_index]), summary)
            )
        contributions = []
        for avatar_list in (
            options.first_room_avatar_id_list,
            options.second_room_avatar_id_list,
        ):
            for avatar_id in avatar_list:
                contributions.append(
                    ptypes.make(
                        "AvatarContributionInfo",
                        avatar_id=avatar_id,
                        contribution=1337,
                    )
                )
        session.notify(
            ptypes.make(
                "DungeonQuestFinishedScNotify",
                quest_id=options.quest_id,
                rank=4 if result.result > 0 else 0,
                result=result.result,
                avatar_contribution_list=contributions,
                dungeon_summary=ptypes.make(
                    "DungeonSummary",
                    hadal_summary=ptypes.make(
                        "HadalSummary",
                        battle_data_record_map=record_pack,
                    ),
                ),
            )
        )
    session.respond(
        ptypes.make(
            "EndBattleScRsp",
            fight_settle=ptypes.make("FightSettle"),
        )
    )


def _build_avatar_unit_list(player, avatar_id_vec: list[list[int]]):
    result = []
    for avatar_id_list in avatar_id_vec:
        for avatar_id in avatar_id_list:
            avatar_init = player.get_battle_avatar_init_by_id(avatar_id)
            if avatar_init is None:
                return None
            prop_map = battle.PropertyMap()
            battle.make_avatar_properties(prop_map, avatar_init)
            result.append(pack.avatar_unit_info(int(avatar_id), prop_map))
    return result


def _notify_enter_hadal_scene(session, avatar_unit_list, options: HadalOptions) -> None:
    player = session.player
    dungeon_package = pack.dungeon_package(player)
    buddy_units = [
        ptypes.make(
            "BuddyUnitInfo",
            buddy_id=ASSISTING_BUDDY_ID,
            type=BUDDY_TEAM_ASSISTING,
        )
    ]
    for buddy_id in (options.first_room_buddy_id, options.second_room_buddy_id):
        if buddy_id != 0:
            buddy_units.append(
                ptypes.make(
                    "BuddyUnitInfo",
                    buddy_id=buddy_id,
                    type=BUDDY_TEAM_FIGHTING,
                )
            )
    play_type = templates.PlayTypeMapping.table.get_by_key(options.play_type_id)
    if play_type is None:
        return
    session.notify(
        ptypes.make(
            "EnterSceneScNotify",
            scene=ptypes.make(
                "SceneData",
                scene_type=9,
                scene_id=options.scene_id,
                local_play_type=int(play_type.local_play_type),
                play_type_id=int(play_type.id),
                hadal_zone_scene_data=ptypes.make(
                    "HadalZoneSceneData",
                    zone_id=options.zone_id,
                    layer_index=options.layer_index,
                    layer_item_id=options.layer_item_id,
                    sub_layer_index=options.sub_layer_index,
                    first_room_avatar_id_list=list(options.first_room_avatar_id_list),
                    second_room_avatar_id_list=list(options.second_room_avatar_id_list),
                    first_room_buddy_id=options.first_room_buddy_id,
                    second_room_buddy_id=options.second_room_buddy_id,
                ),
            ),
            dungeon=ptypes.make(
                "DungeonInfo",
                quest_id=options.quest_id,
                quest_type=13,
                dungeon_package_info=dungeon_package,
                avatar_list=avatar_unit_list,
                buddy_list=buddy_units,
            ),
        )
    )


HANDLERS = {
    "GetQuestDataCsReq": GetQuestDataCsReq,
    "GetHollowDataCsReq": GetHollowDataCsReq,
    "GetArchiveDataCsReq": GetArchiveDataCsReq,
    "NIDMEFIFIPN": GetBattleInfoCsReq,
    "StartTrainingQuestCsReq": StartTrainingQuestCsReq,
    "EONBJEGFGAA": BeginBossBattleCsReq,
    "BeginHadalBattleCsReq": BeginHadalBattleCsReq,
    "RebeginHadalBattleCsReq": RebeginHadalBattleCsReq,
    "HadalStatEndRoomCsReq": HadalStatEndRoomCsReq,
    "EndBattleCsReq": EndBattleCsReq,
}

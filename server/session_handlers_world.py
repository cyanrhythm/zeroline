"""世界/主城分区/交互 handler（对应 zinni src/commands/world.zig）。"""
from __future__ import annotations

from server.game import storage
from server.protocol import ptypes
from server.protocol.retcode import Retcode

PLANNED_HANDLERS: tuple[str, ...] = (
    "EnterWorldCsReq",
    "EnterSectionCompleteCsReq",
    "LeaveCurSceneCsReq",
    "EnterSectionCsReq",
    "ModMainCityTimeCsReq",
    "InteractWithUnitCsReq",
    "SectionRefreshCsReq",
)

INTERACT_OPEN_UI = 5
INTERACT_SWITCH_SECTION = 6
INTERACT_SHOW_TIP = 8
INTERACT_SHOW_TELEPORT_UI = 81

UI_PAGES: dict[int, tuple[int, str]] = {
    15001405: (1141, "UIMusicPlayerPageController"),
    10000009: (1161, "UIYorozuyaPage"),
    10000010: (1191, "UIMainStoryPage"),
    10000013: (1011, "UIRamenStorePageController"),
    10000024: (1021, "UICafePageController"),
    15000602: (1022, "UICafePageController"),
    10000028: (1031, "UIBangbooModGaragePageController"),
    15000301: (1061, "UINewsStandPageController"),
    15000302: (1062, "UINewsStandPageController"),
    15000401: (1071, "UITrendyStorePageController"),
    15001103: (2002, "UIBattlePortal_HadalZonePageController"),
    15001111: (2016, "UIBattlePortal_HadalZoneV2PageController"),
    15001106: (2010, "UIMainCityTelescopePageController"),
    15001108: (2014, "UIDoubleElitePageController"),
    15001109: (2012, "UIVRBossBattlePageController"),
}

SECTION_SWITCHES: dict[int, tuple[int, str]] = {
    10000001: (2, "Workshop_PlayerPos_FromStreet"),
    10000002: (3, "Garage_PlayerPos_FromStreet"),
    10000003: (1, "Street_PlayerPos_FromWorkshop"),
    10000004: (3, "Garage_PlayerPos_FromWorkshop"),
    10000005: (1, "Street_PlayerPos_FromGarage"),
    10000006: (2, "Workshop_PlayerPos_FromGarage"),
    10000016: (3, "Garage_PlayerPos_FromStreet2"),
    10000017: (1, "Street_PlayerPos_FromGarage2"),
    15001702: (103, "FortuneHIA_PlayerPos_Default"),
    15001303: (101, "FortuneSquare_PlayerPos_ToHIA01"),
}

TELEPORT_UI_INTERACTS = frozenset((10000021,))


def EnterWorldCsReq(session) -> None:
    session.player.enter_last_scene()
    session.respond(ptypes.make("EnterWorldScRsp"))


def EnterSectionCompleteCsReq(session) -> None:
    session.respond(ptypes.make("EnterSectionCompleteScRsp"))


def LeaveCurSceneCsReq(session) -> None:
    session.player.enter_last_scene()
    session.success()


def EnterSectionCsReq(session) -> None:
    request = session.decode_body()
    section = storage.section_from_int(request.section_id)
    if section is None:
        return session.fail(Retcode.RET_SCENE_NOT_FOUND)
    session.player.enter_main_city_section(section)
    session.success()


def ModMainCityTimeCsReq(session) -> None:
    request = session.decode_body()
    period_map = {1: 0, 2: 1, 3: 2, 4: 3}
    next_period = period_map.get(request.time_period)
    if next_period is None:
        return session.fail(Retcode.RET_INVALID_REQUEST_DATA)
    time = session.player.get_main_city_time()
    if time.fast_forward_to_period(next_period):
        session.player.update_main_city_time(time)
        session.success()
    else:
        session.fail(Retcode.RET_FORBID_MOD_TIME)


def _encode_action(message: ptypes.Message) -> bytes:
    return ptypes.encode(message)


def InteractWithUnitCsReq(session) -> None:
    request = session.decode_body()
    interact_id = int(request.interact_id)
    if interact_id in UI_PAGES:
        store_id, name = UI_PAGES[interact_id]
        action = ptypes.make(
            "ActionInfo",
            action_type=INTERACT_OPEN_UI,
            body=_encode_action(
                ptypes.make("ActionOpenUi", ui=name, store_template_id=store_id)
            ),
        )
    elif interact_id in SECTION_SWITCHES:
        section_id, transform = SECTION_SWITCHES[interact_id]
        action = ptypes.make(
            "ActionInfo",
            action_type=INTERACT_SWITCH_SECTION,
            body=_encode_action(
                ptypes.make(
                    "ActionSwitchSection",
                    section=section_id,
                    transform_id=transform,
                )
            ),
        )
    elif interact_id in TELEPORT_UI_INTERACTS:
        action = ptypes.make(
            "ActionInfo",
            action_type=INTERACT_SHOW_TELEPORT_UI,
            body=_encode_action(ptypes.make("ActionShowTeleportUi")),
        )
    else:
        action = ptypes.make(
            "ActionInfo",
            action_type=INTERACT_SHOW_TIP,
            body=_encode_action(ptypes.make("ConfigShowTip", tip_id=999200027)),
        )
    session.notify(
        ptypes.make(
            "SectionEventScNotify",
            section_id=int(session.player.storage.main_city.section),
            action_list=[action],
        )
    )
    session.success()


def SectionRefreshCsReq(session) -> None:
    session.respond(ptypes.make("SectionRefreshScRsp"))


HANDLERS = {
    "EnterWorldCsReq": EnterWorldCsReq,
    "EnterSectionCompleteCsReq": EnterSectionCompleteCsReq,
    "LeaveCurSceneCsReq": LeaveCurSceneCsReq,
    "EnterSectionCsReq": EnterSectionCsReq,
    "ModMainCityTimeCsReq": ModMainCityTimeCsReq,
    "InteractWithUnitCsReq": InteractWithUnitCsReq,
    "SectionRefreshCsReq": SectionRefreshCsReq,
}

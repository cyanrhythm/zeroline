"""危局强袭战/式舆防卫战 handler（对应 zinni src/commands/hadal_zone.zig）。"""
from __future__ import annotations

from server.game import pack, templates
from server.protocol import ptypes

PLANNED_HANDLERS: tuple[str, ...] = ("GetHadalZoneDataCsReq",)

ENTRANCE_IDS = {
    "hadal_zone_scheduled_1": 1,
    "hadal_zone_stable": 2,
    "hadal_zone_defensive": 3,
    "hadal_zone_ambush": 4,
    "boss_challenge_trial_1": 9,
    "boss_challenge_trial_2": 10,
    "boss_challenge_trial_3": 11,
    "hadal_zone_scheduled_2": 13,
    "hadal_zone_scheduled_3": 14,
    "boss_challenge_adversity_1": 16,
    "boss_challenge_adversity_2": 17,
    "boss_challenge_adversity_3": 18,
    "boss_challenge_adversity_4": 19,
    "free_training": 901,
}

STABLE_ENTRANCES = frozenset(("hadal_zone_stable", "hadal_zone_defensive"))


def GetHadalZoneDataCsReq(session) -> None:
    now_seconds = session.time_ms // 1000
    entrance_list = []
    entrance_set: set[str] = set()
    for zone in session.config.hadal_zones:
        if zone.entrance in entrance_set:
            continue
        if templates.ZoneInfo.table.get_by_key(zone.id) is None:
            continue
        entrance_set.add(zone.entrance)
        entrance_id = ENTRANCE_IDS.get(zone.entrance)
        if entrance_id is None:
            continue
        if zone.entrance in STABLE_ENTRANCES:
            entrance_type = 1
            begin_timestamp = 0
            end_timestamp = 0
        else:
            entrance_type = 2
            begin_timestamp = now_seconds - 3600 * 24
            end_timestamp = now_seconds + 3600 * 24
        entrance_list.append(
            pack.hadal_entrance(
                entrance_id=entrance_id,
                entrance_type=entrance_type,
                zone_id=zone.id,
                begin_timestamp=begin_timestamp,
                end_timestamp=end_timestamp,
            )
        )
    session.respond(
        ptypes.make("GetHadalZoneDataScRsp", hadal_entrance_list=entrance_list)
    )


HANDLERS = {"GetHadalZoneDataCsReq": GetHadalZoneDataCsReq}

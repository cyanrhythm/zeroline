"""地图/传送点/楼层组查询 handler（对应 zinni src/commands/map.zig）。"""
from __future__ import annotations

from server.game import assets, templates
from server.protocol import ptypes

PLANNED_HANDLERS: tuple[str, ...] = (
    "GetAreaMapDataCsReq",
    "GetNewAreaPortalListCsReq",
    "GetFloorBlockedGroupListCsReq",
    "GetFloorActiveGroupListCsReq",
    "GetFloorGroupMemberListCsReq",
)

GADGET_TYPE_PORTAL = 1


def GetAreaMapDataCsReq(session) -> None:
    groups = []
    for group_id in templates.UrbanAreaMapGroup.table.items("id"):
        groups.append(
            ptypes.make(
                "AreaGroupInfo",
                group_id=int(group_id),
                area_progress=99,
                is_unlocked=True,
            )
        )
    for area_id in templates.BigScenePortal.table.items("area_id"):
        groups.append(
            ptypes.make(
                "AreaGroupInfo",
                group_id=int(area_id),
                area_progress=99,
                is_unlocked=True,
            )
        )
    streets = []
    for area_id in templates.UrbanAreaMap.table.items("id"):
        streets.append(
            ptypes.make(
                "AreaStreetInfo",
                area_id=int(area_id),
                area_progress=99,
                is_unlocked=True,
                is_area_pop_show=True,
                is_urban_area_show=True,
                is_3d_area_show=True,
            )
        )
    for area_id in templates.BigScenePortal.table.items("area_id"):
        streets.append(
            ptypes.make(
                "AreaStreetInfo",
                area_id=int(area_id),
                area_progress=99,
                is_unlocked=True,
                is_area_pop_show=True,
                is_urban_area_show=True,
                is_3d_area_show=True,
            )
        )
    session.respond(
        ptypes.make(
            "GetAreaMapDataScRsp",
            data=ptypes.make("AreaMapData", group=groups, street=streets),
        )
    )


def GetNewAreaPortalListCsReq(session) -> None:
    session.respond(ptypes.make("GetNewAreaPortalListScRsp"))


def GetFloorBlockedGroupListCsReq(session) -> None:
    session.respond(ptypes.make("GetFloorBlockedGroupListScRsp"))


def GetFloorActiveGroupListCsReq(session) -> None:
    request = session.decode_body()
    floor = assets.floor_table().get(request.floor_id)
    if floor is None:
        return session.respond(ptypes.make("GetFloorActiveGroupListScRsp"))
    session.respond(
        ptypes.make(
            "GetFloorActiveGroupListScRsp",
            group_id_list=list(floor.group_id_list),
        )
    )


def GetFloorGroupMemberListCsReq(session) -> None:
    request = session.decode_body()
    floor = assets.floor_table().get(request.floor_id)
    if floor is None:
        return session.respond(ptypes.make("GetFloorGroupMemberListScRsp"))
    members = []
    group_table = assets.group_table()
    for group_id in floor.group_id_list:
        group = group_table.get_group_by_id(group_id)
        if group is None:
            continue
        for gadget_type, config_id in zip(
            group.gadget_types, group.gadget_config_ids
        ):
            if gadget_type == GADGET_TYPE_PORTAL:
                members.append(
                    ptypes.make(
                        "GroupMemberId",
                        group_id=group_id,
                        config_id=config_id,
                    )
                )
    session.respond(
        ptypes.make(
            "GetFloorGroupMemberListScRsp",
            active_group_member_list=members,
        )
    )


HANDLERS = {
    "GetAreaMapDataCsReq": GetAreaMapDataCsReq,
    "GetNewAreaPortalListCsReq": GetNewAreaPortalListCsReq,
    "GetFloorBlockedGroupListCsReq": GetFloorBlockedGroupListCsReq,
    "GetFloorActiveGroupListCsReq": GetFloorActiveGroupListCsReq,
    "GetFloorGroupMemberListCsReq": GetFloorGroupMemberListCsReq,
}

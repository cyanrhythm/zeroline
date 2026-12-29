"""邦布数据 handler（对应 zinni src/commands/buddy.zig）。"""
from __future__ import annotations

from server.game import pack
from server.protocol import ptypes

PLANNED_HANDLERS: tuple[str, ...] = ("GetBuddyDataCsReq",)


def GetBuddyDataCsReq(session) -> None:
    session.respond(
        ptypes.make("GetBuddyDataScRsp", buddy_list=pack.buddy_list())
    )


HANDLERS = {"GetBuddyDataCsReq": GetBuddyDataCsReq}

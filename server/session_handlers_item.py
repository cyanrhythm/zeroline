"""武器/驱动盘/物品数据查询 handler（对应 zinni src/commands/item.zig）。"""
from __future__ import annotations

from server.game import pack, templates
from server.protocol import ptypes

PLANNED_HANDLERS: tuple[str, ...] = (
    "GetWeaponDataCsReq",
    "GetEquipDataCsReq",
    "GetItemDataCsReq",
    "GetWishlistDataCsReq",
)


def GetWeaponDataCsReq(session) -> None:
    player = session.player
    session.respond(
        ptypes.make(
            "GetWeaponDataScRsp",
            weapon_list=[pack.weapon_info(w) for w in player.weapons()],
        )
    )


def GetEquipDataCsReq(session) -> None:
    player = session.player
    session.respond(
        ptypes.make(
            "GetEquipDataScRsp",
            equip_list=[pack.equip_info(e) for e in player.equipment()],
        )
    )


def GetItemDataCsReq(session) -> None:
    player = session.player
    materials = [
        ptypes.make("MaterialInfo", id=int(item_id), count=int(count))
        for item_id, count in sorted(player.storage.materials.items())
        if int(count) > 0
    ]
    known_ids = {int(item_id) for item_id, _ in player.storage.materials.items()}
    materials.extend(
        ptypes.make("MaterialInfo", id=int(skin_id), count=1)
        for skin_id in templates.AvatarSkinBase.table.items("id")
        if int(skin_id) not in known_ids
    )
    session.respond(ptypes.make("GetItemDataScRsp", material_list=materials))


def GetWishlistDataCsReq(session) -> None:
    session.respond(ptypes.make("GetWishlistDataScRsp"))


HANDLERS = {
    "GetWeaponDataCsReq": GetWeaponDataCsReq,
    "GetEquipDataCsReq": GetEquipDataCsReq,
    "GetItemDataCsReq": GetItemDataCsReq,
    "GetWishlistDataCsReq": GetWishlistDataCsReq,
}

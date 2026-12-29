"""合作者档案 / 信赖数据 handler（3.4 动态壁纸/信赖界面，真机新增）。"""
from __future__ import annotations

from server.game.partner_config import PARTNER_CONFIG
from server.protocol import ptypes

PLANNED_HANDLERS: tuple[str, ...] = ("LBGOIPAONLJ",)


def build_partner_archive_data(player) -> ptypes.Message:
    entries = []
    for cfg in PARTNER_CONFIG:
        partner_id = int(cfg["partner_id"])
        max_level = int(cfg["max_level"])
        avatar_ids = list(cfg.get("avatar_ids") or [])
        avatar_id = int(avatar_ids[0]) if avatar_ids else 0
        # 所有可解锁角色默认满信赖；动态壁纸/信赖界面依赖 level 与解锁标志
        entries.append(
            ptypes.make(
                "MOHJGNLIFOI",
                PKEDIHMACBI=avatar_id,
                DINPGLAAHJA=partner_id,
                HOGADBHNDJB=True,
                level=max_level,
                FPBMLFEEDOK=True,
            )
        )
    return ptypes.make("BJGPDNKBJFC", EFELKPFEBKH=entries)


def partner_archive_message(player) -> ptypes.Message:
    return ptypes.make(
        "DECIHMJDOMI",
        LGDCFGHMFDL=build_partner_archive_data(player),
    )


def GetPartnerArchiveDataCsReq(session) -> None:
    """LBGOIPAONLJ（cmd 2360）：返回 DECIHMJDOMI（cmd 4439）合作者档案数据。"""
    session.respond(partner_archive_message(session.player))


HANDLERS = {
    "LBGOIPAONLJ": GetPartnerArchiveDataCsReq,
}

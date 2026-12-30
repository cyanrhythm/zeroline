from __future__ import annotations

import base64
import json
import pathlib
import socket
import sys
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server import gateway
from server.config import Config
from server.game import templates
from server.game.item_config import DEFAULT_MATERIAL_STOCK
from server.game.post_girl_config import POST_GIRL_IDS
from server.protocol import crypto, ptypes, wire
from server.protocol.retcode import Retcode
from server.store.store import Store


def _build_cmd_name_index() -> dict[int, str]:
    index: dict[int, str] = {}
    scores: dict[int, int] = {}
    ptypes.load_schema()
    for name, meta in ptypes._RAW_SCHEMA["messages"].items():
        cmd = meta.get("cmd_id")
        if cmd is None:
            continue
        if name == "DummyScRsp":
            score = 10
        elif name.endswith("ScRsp"):
            score = 5
        elif name.endswith("Notify"):
            score = 4
        elif name.endswith("CsReq"):
            score = 3
        else:
            score = 1
        if cmd not in index or score > scores.get(cmd, 0):
            index[cmd] = name
            scores[cmd] = score
    return index


class HandlerClient:
    def __init__(self, host: str, port: int, account) -> None:
        self.host = host
        self.port = port
        self.account = account
        self.initial_vector = gateway._load_initial_vector()
        self._cmd_names = _build_cmd_name_index()
        self.packet_id = 0
        self.sock = socket.create_connection((host, port), timeout=10)
        self.reader = self.sock.makefile("rb")
        self.vector = b""
        self._handshake()

    def close(self) -> None:
        try:
            self.reader.close()
        finally:
            self.sock.close()

    def _decode_frame_name(self, frame, vector: bytes):
        head = ptypes.decode("PacketHead", frame.head)
        plain = bytes(wire.xor_bytes(frame.body, vector))
        name = self._cmd_names.get(frame.cmd_id)
        if name is None:
            raise AssertionError(f"unknown response cmd {frame.cmd_id}")
        return head, ptypes.decode(name, plain), name

    def _handshake(self) -> None:
        client_key = b"\x44" * 8
        req = ptypes.make(
            "PlayerGetTokenCsReq",
            account_uid=str(self.account.uid).encode(),
            token=self.account.token.encode(),
            client_rand_key=base64.b64encode(crypto.encrypt_for_server(client_key)),
        )
        head = ptypes.encode(ptypes.make("PacketHead"))
        body = bytearray(ptypes.encode(req))
        wire.xor_body(body, self.initial_vector)
        self.sock.sendall(
            wire.encode_frame(
                ptypes.get_cmd_id("PlayerGetTokenCsReq"), head, bytes(body)
            )
        )
        frame = wire.receive_frame(self.reader)
        head_msg, rsp, name = self._decode_frame_name(frame, self.initial_vector)
        assert name == "PlayerGetTokenScRsp" and rsp.uid == self.account.uid
        server_key = self.server_rand_key
        self.vector = crypto.get_decrypt_vector(
            crypto.derive_rand_key(client_key, server_key)
        )

    def send(self, request: ptypes.Message) -> tuple[ptypes.Message, list[tuple[str, ptypes.Message]]]:
        self.packet_id += 1
        pid = self.packet_id
        cmd_id = ptypes.get_cmd_id(request.type_name)
        assert cmd_id is not None
        head = ptypes.make("PacketHead", packet_id=pid)
        body = bytearray(ptypes.encode(request))
        if body:
            wire.xor_body(body, self.vector)
        self.sock.sendall(
            wire.encode_frame(cmd_id, ptypes.encode(head), bytes(body))
        )
        notifications: list[tuple[str, ptypes.Message]] = []
        while True:
            frame = wire.receive_frame(self.reader)
            head_msg, msg, name = self._decode_frame_name(frame, self.vector)
            if head_msg.ack_packet_id == pid:
                return msg, notifications
            notifications.append((name, msg))

    def call(
        self, name: str, /, **fields
    ) -> tuple[ptypes.Message, list[tuple[str, ptypes.Message]]]:
        return self.send(
            ptypes.make(name, **fields) if fields else ptypes.make(name)
        )


class HandlersFlowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        templates.load_all()
        cls._tmp = tempfile.TemporaryDirectory()
        cls.store = Store.open(cls._tmp.name)
        cls.account = cls.store.login_or_create("handleruser", "pw")
        assert cls.account is not None
        cls.config = Config.load(ROOT / "config.json")
        cls._orig_random = gateway._random_bytes
        cls.server_rand_key = b"\x55" * 8
        gateway._random_bytes = lambda n: cls.server_rand_key
        cls.server = gateway.GatewayServer(cls.config, "127.0.0.1:0", cls.store)
        cls.server.start()
        cls.host, cls.port = cls.server.address
        HandlerClient.server_rand_key = cls.server_rand_key

    @classmethod
    def tearDownClass(cls) -> None:
        gateway._random_bytes = cls._orig_random
        cls.server.shutdown()
        cls.store.close()
        cls._tmp.cleanup()

    def test_full_command_flow(self) -> None:
        client = HandlerClient(self.host, self.port, self.account)
        try:
            self._run_flow(client)
        finally:
            client.close()

    def _run_flow(self, client: HandlerClient) -> None:
        # 登录与基础信息
        rsp, _ = client.call("PlayerLoginCsReq")
        self.assertEqual(rsp.type_name, "PlayerLoginScRsp")
        self.assertEqual(rsp.retcode, 0)

        rsp, _ = client.call("GetSelfBasicInfoCsReq")
        info = rsp.self_basic_info
        self.assertEqual(info.nick_name, b"xeondev")
        self.assertEqual(info.level, 60)
        self.assertEqual(info.control_avatar_id, 2011)

        # 角色
        rsp, _ = client.call("GetAvatarDataCsReq")
        self.assertEqual(len(rsp.avatar_list), 66)
        by_id = {a.id: a for a in rsp.avatar_list}
        anby = by_id[1011]
        self.assertEqual(anby.level, 60)
        self.assertEqual(anby.rank, 6)
        self.assertEqual(anby.passive_skill_level, 6)
        self.assertEqual(len(anby.skill_type_level), 7)
        self.assertEqual(anby.skill_type_level[5].level, 7)
        self.assertEqual(anby.skill_type_level[0].level, 12)
        self.assertEqual(list(anby.mindscape_tab_state), [False, False, False, True, True, True])
        self.assertEqual(len(anby.dressed_equip_list), 6)
        self.assertGreater(anby.cur_weapon_uid, 0)

        rsp, _ = client.call("AvatarFavoriteCsReq", avatar_id=1011, is_favorite=True)
        self.assertEqual(rsp.retcode, 0)
        rsp, _ = client.call("GetAvatarDataCsReq")
        self.assertTrue({a.id: a.is_favorite for a in rsp.avatar_list}[1011])
        rsp, _ = client.call("AvatarFavoriteCsReq", avatar_id=999999, is_favorite=True)
        self.assertEqual(rsp.retcode, Retcode.RET_AVATAR_PARAM_ERROR)

        # 武器 / 驱动盘 / 物品
        rsp, _ = client.call("GetWeaponDataCsReq")
        self.assertEqual(len(rsp.weapon_list), 106)
        self.assertEqual(rsp.weapon_list[0].level, 60)
        self.assertEqual(rsp.weapon_list[0].refine_level, 5)

        rsp, _ = client.call("GetEquipDataCsReq")
        self.assertEqual(len(rsp.equip_list), 396)
        equip0 = rsp.equip_list[0]
        equip1 = rsp.equip_list[1]
        self.assertEqual(len(equip0.propertys), 1)
        self.assertLessEqual(len(equip0.sub_propertys), 4)
        self.assertGreater(equip0.uid, 0)

        # 武器穿脱
        rsp, _ = client.call("GetWeaponDataCsReq")
        weapon_uid = rsp.weapon_list[0].uid
        rsp, _ = client.call(
            "WeaponDressCsReq", weapon_uid=weapon_uid, avatar_id=1011
        )
        self.assertEqual(rsp.retcode, 0)
        rsp, _ = client.call("GetAvatarDataCsReq")
        anby = {a.id: a for a in rsp.avatar_list}[1011]
        self.assertEqual(anby.cur_weapon_uid, weapon_uid)
        rsp, _ = client.call("WeaponUnDressCsReq", avatar_id=1011)
        self.assertEqual(rsp.retcode, 0)
        rsp, _ = client.call("GetAvatarDataCsReq")
        anby = {a.id: a for a in rsp.avatar_list}[1011]
        self.assertEqual(anby.cur_weapon_uid, 0)

        # 驱动盘穿脱（默认已装备 6 件推荐驱动盘）
        rsp, _ = client.call(
            "EquipmentUnDressCsReq", avatar_id=1011, undress_index_list=[1]
        )
        self.assertEqual(rsp.retcode, 0)
        rsp, _ = client.call(
            "EquipmentDressCsReq",
            equip_uid=equip0.uid,
            dress_index=1,
            avatar_id=1011,
        )
        self.assertEqual(rsp.retcode, 0)
        rsp, _ = client.call("GetAvatarDataCsReq")
        anby = {a.id: a for a in rsp.avatar_list}[1011]
        self.assertEqual(
            {
                e.index: e.equip_uid
                for e in anby.dressed_equip_list
            }[1],
            equip0.uid,
        )
        self.assertEqual(len(anby.dressed_equip_list), 6)
        rsp, _ = client.call(
            "EquipmentUnDressCsReq", avatar_id=1011, undress_index_list=[1]
        )
        self.assertEqual(rsp.retcode, 0)
        rsp, _ = client.call(
            "EquipmentUnDressCsReq", avatar_id=1011, undress_index_list=[2]
        )
        self.assertEqual(rsp.retcode, 0)
        rsp, _ = client.call(
            "EquipmentSuitDressCsReq",
            avatar_id=1011,
            param_list=[
                ptypes.make(
                    "EquipmentDressParam", dress_index=2, equip_uid=equip1.uid
                )
            ],
        )
        self.assertEqual(rsp.retcode, 0)
        rsp, _ = client.call(
            "EquipmentSuitDressCsReq",
            avatar_id=1011,
            param_list=[
                ptypes.make(
                    "EquipmentDressParam", dress_index=2, equip_uid=equip1.uid
                )
            ],
        )
        self.assertEqual(rsp.retcode, Retcode.RET_AVATAR_INVALID_DRESS_INDEX)
        rsp, _ = client.call(
            "EquipmentUnDressCsReq", avatar_id=1011, undress_index_list=[2]
        )
        self.assertEqual(rsp.retcode, 0)

        # 皮肤与形态
        rsp, _ = client.call(
            "AvatarSkinDressCsReq", avatar_id=1011, avatar_skin_id=3110110
        )
        self.assertEqual(rsp.retcode, 0)
        rsp, _ = client.call("GetAvatarDataCsReq")
        anby = {a.id: a for a in rsp.avatar_list}[1011]
        self.assertEqual(anby.avatar_skin_id, 3110110)
        rsp, _ = client.call("AvatarSkinUnDressCsReq", avatar_id=1011)
        self.assertEqual(rsp.retcode, 0)
        rsp, _ = client.call(
            "AvatarSetFormCsReq", avatar_id=1601, form_id=1602
        )
        self.assertEqual(rsp.retcode, 0)
        rsp, _ = client.call("GetAvatarDataCsReq")
        sun = {a.id: a for a in rsp.avatar_list}[1601]
        self.assertEqual(sun.cur_form_id, 1602)
        # 恢复默认 control guise（1601）的默认形态，避免影响后续杂项数据断言
        rsp, _ = client.call(
            "AvatarSetFormCsReq", avatar_id=1601, form_id=1601
        )
        self.assertEqual(rsp.retcode, 0)
        rsp, _ = client.call(
            "AvatarSetFormCsReq", avatar_id=1011, form_id=1602
        )
        self.assertEqual(rsp.retcode, Retcode.RET_AVATAR_PARAM_ERROR)

        rsp, _ = client.call("GetItemDataCsReq")
        self.assertGreaterEqual(
            len(rsp.material_list),
            len(DEFAULT_MATERIAL_STOCK) + templates.AvatarSkinBase.table.count,
        )
        self.assertEqual(rsp.material_list[0].id, 1)
        self.assertEqual(
            rsp.material_list[0].count, DEFAULT_MATERIAL_STOCK[1]
        )

        # 系统设置
        rsp, _ = client.call("GetSystemSettingsCsReq", type=4)
        self.assertEqual(len(rsp.system_settings.input_settings_map), 2)
        self.assertEqual(rsp.type, 4)
        self.assertEqual(rsp.system_settings.input_settings_map[0].key, 4)
        self.assertEqual(rsp.system_settings.input_settings_map[1].key, 5)

        input_settings = ptypes.make(
            "InputSettings",
            input_key_map=[
                ptypes.KeyValue(key=0, value=1),
                ptypes.KeyValue(key=1, value=-1),
            ],
        )
        rsp, _ = client.call(
            "ModSystemSettingsCsReq", type=4, input_settings=input_settings
        )
        self.assertEqual(rsp.retcode, 0)
        rsp, _ = client.call("GetSystemSettingsCsReq", type=4)
        kb_map = rsp.system_settings.input_settings_map[0].value.input_key_map
        self.assertEqual(len(kb_map), 1)
        self.assertEqual((kb_map[0].key, kb_map[0].value), (0, 1))
        # 重复 key 拒绝
        bad_settings = ptypes.make(
            "InputSettings",
            input_key_map=[
                ptypes.KeyValue(key=0, value=1),
                ptypes.KeyValue(key=0, value=2),
            ],
        )
        rsp, _ = client.call(
            "ModSystemSettingsCsReq", type=4, input_settings=bad_settings
        )
        self.assertEqual(rsp.retcode, Retcode.RET_INVALID_REQUEST_DATA)

        # 杂项数据与相机
        rsp, _ = client.call("GetMiscDataCsReq")
        misc = rsp.data
        self.assertIsNotNone(misc)
        self.assertEqual(len(misc.unlock.unlocked_list), templates.UnlockConfig.table.count)
        self.assertEqual(len(misc.teleport.unlocked_list), templates.TeleportConfig.table.count)
        self.assertEqual(misc.player_accessory.control_guise_avatar_id, 1681)
        self.assertFalse(misc.photo_camera.master_mode)
        self.assertTrue(len(misc.photo_camera.camera_stickers) > 0)
        # 动态壁纸：PostGirl 全量已解锁，并可切换保存
        self.assertEqual(
            [item.id for item in misc.post_girl.post_girl_item_list],
            list(POST_GIRL_IDS),
        )
        self.assertEqual(misc.post_girl.show_post_girl_id_list, [3510055])
        rsp, notifications = client.call(
            "HCLMJNBMIAJ",
            IFCPHJEEBON=[3510064],
            post_girl_random_toggle=True,
        )
        self.assertEqual(rsp.retcode, 0)
        sync_notifies = [m for n, m in notifications if n == "PlayerSyncScNotify"]
        self.assertTrue(sync_notifies)
        self.assertEqual(
            list(sync_notifies[-1].misc.post_girl.show_post_girl_id_list),
            [3510064],
        )
        self.assertTrue(sync_notifies[-1].misc.post_girl.post_girl_random_toggle)
        rsp, _ = client.call("GetMiscDataCsReq")
        self.assertEqual(rsp.data.post_girl.show_post_girl_id_list, [3510064])
        self.assertTrue(rsp.data.post_girl.post_girl_random_toggle)
        rsp, _ = client.call(
            "HCLMJNBMIAJ",
            IFCPHJEEBON=[999999],
            post_girl_random_toggle=False,
        )
        self.assertEqual(rsp.retcode, Retcode.RET_INVALID_REQUEST_DATA)
        quick_teams = misc.quick_team.quick_team_list
        self.assertEqual(len(quick_teams), 6)
        self.assertEqual(
            [(t.slot, t.name) for t in quick_teams],
            [(i, f"编队 {i + 1}".encode("utf-8")) for i in range(6)],
        )
        self.assertEqual(
            [a.avatar_id for a in quick_teams[0].avatar_list],
            [1011, 1021, 1031],
        )
        # 编队编辑 / 改名
        rsp, notifications = client.call(
            "QuickTeamEditCsReq",
            quick_team=ptypes.make(
                "QuickTeamData",
                quick_team_list=[
                    ptypes.make(
                        "QuickTeam",
                        slot=1,
                        name="测试编队".encode("utf-8"),
                        avatar_list=[
                            ptypes.make("QuickTeamAvatar", avatar_id=1601),
                            ptypes.make("QuickTeamAvatar", avatar_id=1011),
                        ],
                    )
                ],
            ),
        )
        self.assertEqual(rsp.retcode, 0)
        sync_notifies = [m for n, m in notifications if n == "PlayerSyncScNotify"]
        self.assertTrue(sync_notifies)
        synced_slots = {
            t.slot: t
            for t in sync_notifies[-1].misc.quick_team.quick_team_list
        }
        self.assertEqual(synced_slots[1].name, "测试编队".encode("utf-8"))
        self.assertEqual(
            [a.avatar_id for a in synced_slots[1].avatar_list], [1601, 1011]
        )
        rsp, _ = client.call("GetMiscDataCsReq")
        teams_now = {t.slot: t for t in rsp.data.quick_team.quick_team_list}
        self.assertEqual(teams_now[1].name, "测试编队".encode("utf-8"))
        rsp, _ = client.call(
            "QuickTeamEditCsReq",
            quick_team=ptypes.make(
                "QuickTeamData",
                quick_team_list=[
                    ptypes.make(
                        "QuickTeam",
                        slot=2,
                        name="重复".encode("utf-8"),
                        avatar_list=[
                            ptypes.make("QuickTeamAvatar", avatar_id=1011),
                            ptypes.make("QuickTeamAvatar", avatar_id=1011),
                        ],
                    )
                ],
            ),
        )
        self.assertEqual(rsp.retcode, Retcode.RET_INVALID_REQUEST_DATA)
        rsp, notifications = client.call(
            "QuickTeamModNameCsReq", slot=0, name="一队"
        )
        self.assertEqual(rsp.retcode, 0)
        rsp, _ = client.call("GetMiscDataCsReq")
        teams_now = {t.slot: t for t in rsp.data.quick_team.quick_team_list}
        self.assertEqual(teams_now[0].name, "一队".encode("utf-8"))

        rsp, notifications = client.call(
            "CameraMasterModeToggleCsReq", master_mode=True
        )
        self.assertEqual(rsp.retcode, 0)
        sync = [m for n, m in notifications if n == "PlayerSyncScNotify"]
        self.assertTrue(sync)
        self.assertTrue(sync[0].misc.photo_camera.master_mode)
        rsp, _ = client.call("GetMiscDataCsReq")
        self.assertTrue(rsp.data.photo_camera.master_mode)

        # 任务 / 地图 / 区域
        rsp, _ = client.call("GetQuestDataCsReq", quest_type=3)
        self.assertEqual(rsp.retcode, 0)
        self.assertEqual(rsp.quest_type, 3)
        self.assertIsNotNone(rsp.quest_data)
        collections = {
            c.quest_type: c.quest_list for c in rsp.quest_data.quest_collection_list
        }
        self.assertEqual(len(collections[15]), templates.DoubleEliteQuest.table.count)
        self.assertEqual(len(collections[16]), templates.BossBattleQuest.table.count)
        self.assertEqual(
            collections[15][0].id, templates.DoubleEliteQuest.table.items("id")[0]
        )
        self.assertEqual(
            collections[16][0].id, templates.BossBattleQuest.table.items("id")[0]
        )
        # GetBattleInfo（CN 名 NIDMEFIFIPN）
        rsp, _ = client.send(ptypes.make("NIDMEFIFIPN"))
        self.assertEqual(rsp.type_name, "JCPINAGJBAO")
        self.assertEqual(rsp.retcode, 0)
        battle_info = rsp.LHPBBPIMAIP.LHPBBPIMAIP
        double_elite_info = battle_info.NOBIEGFHILM
        boss_info = battle_info.GCOIAONPMIB
        difficulty_table = templates.BossBattleDifficulty.table
        expected_double = [
            int(d)
            for d, t in zip(
                difficulty_table.items("id"), difficulty_table.items("battle_type")
            )
            if t == 3
        ]
        expected_boss = [
            int(d)
            for d, t in zip(
                difficulty_table.items("id"), difficulty_table.items("battle_type")
            )
            if t == 1
        ]
        self.assertEqual(list(double_elite_info.FLOOMMILBCO), expected_double)
        self.assertEqual(double_elite_info.OMODIINODAH, expected_double[-1])
        self.assertEqual(list(boss_info.FLOOMMILBCO), expected_boss)
        self.assertEqual(boss_info.BJICMEODLJH, expected_boss[-1])
        self.assertEqual(
            len(double_elite_info.ILHONMNCAAK), templates.DoubleEliteQuest.table.count
        )
        self.assertTrue(double_elite_info.ILHONMNCAAK[0].MDLICMPAFBO)
        self.assertEqual(
            double_elite_info.ILHONMNCAAK[0].quest_id,
            templates.DoubleEliteQuest.table.items("id")[0],
        )
        rsp, _ = client.call("GetHollowDataCsReq")
        self.assertEqual(rsp.retcode, 0)
        self.assertIsNotNone(rsp.hollow_data)
        rsp, _ = client.call("GetArchiveDataCsReq")
        self.assertEqual(rsp.retcode, 0)
        self.assertIsNotNone(rsp.archive_data)

        rsp, _ = client.call("GetAreaMapDataCsReq")
        self.assertEqual(rsp.retcode, 0)
        self.assertTrue(rsp.data.group)
        self.assertTrue(rsp.data.street)
        rsp, _ = client.call("GetNewAreaPortalListCsReq")
        self.assertEqual(rsp.retcode, 0)
        rsp, _ = client.call("GetFloorBlockedGroupListCsReq")
        self.assertEqual(rsp.retcode, 0)
        rsp, _ = client.call("GetFloorActiveGroupListCsReq", floor_id=113002)
        self.assertEqual(rsp.retcode, 0)
        self.assertEqual(list(rsp.group_id_list)[:3], [113000002, 113000003, 113000004])
        rsp, _ = client.call("GetFloorGroupMemberListCsReq", floor_id=113002)
        self.assertEqual(rsp.retcode, 0)

        # 危局 / 邦布
        rsp, _ = client.call("GetHadalZoneDataCsReq")
        self.assertEqual(rsp.retcode, 0)
        self.assertEqual(len(rsp.hadal_entrance_list), 6)
        entrances = {e.entrance_id: e for e in rsp.hadal_entrance_list}
        self.assertEqual(entrances[2].entrance_type, 1)  # stable
        self.assertEqual(entrances[2].cur_zone_record.begin_timestamp, 0)
        self.assertEqual(entrances[1].entrance_type, 2)  # scheduled_1
        now = int(time.time())
        self.assertLess(abs(entrances[1].cur_zone_record.end_timestamp - now), 86400 + 120)

        rsp, _ = client.call("GetBuddyDataCsReq")
        self.assertEqual(rsp.retcode, 0)
        self.assertTrue(rsp.buddy_list)
        self.assertEqual(rsp.buddy_list[0].level, 60)
        self.assertEqual(len(rsp.buddy_list[0].skill_type_level), 4)

        # 世界与主城
        rsp, notifications = client.call("EnterWorldCsReq")
        self.assertEqual(rsp.retcode, 0)
        scene_ntf = [m for n, m in notifications if n == "EnterSceneScNotify"]
        self.assertTrue(scene_ntf)
        hall = scene_ntf[-1].scene.hall_scene_data
        self.assertEqual(hall.section_id, 2)
        self.assertTrue(hall.npc_list)
        self.assertEqual(hall.day_of_week, 5)

        rsp, notifications = client.call("ModMainCityTimeCsReq", time_period=2)
        self.assertEqual(rsp.retcode, 0)
        hall_ntf = [m for n, m in notifications if n == "HallRefreshScNotify"]
        self.assertTrue(hall_ntf)
        self.assertTrue(hall_ntf[-1].force_refresh)
        self.assertEqual(hall_ntf[-1].scene_time_in_minutes, 720)
        rsp, _ = client.call("ModMainCityTimeCsReq", time_period=2)
        self.assertEqual(rsp.retcode, Retcode.RET_FORBID_MOD_TIME)
        rsp, _ = client.call("ModMainCityTimeCsReq", time_period=9)
        self.assertEqual(rsp.retcode, Retcode.RET_INVALID_REQUEST_DATA)

        rsp, notifications = client.call("InteractWithUnitCsReq", interact_id=10000009)
        self.assertEqual(rsp.retcode, 0)
        section_ntf = [m for n, m in notifications if n == "SectionEventScNotify"]
        self.assertTrue(section_ntf)
        action = section_ntf[-1].action_list[0]
        self.assertEqual(action.action_type, 5)
        open_ui = ptypes.decode("ActionOpenUi", action.body)
        self.assertEqual(open_ui.ui, b"UIYorozuyaPage")
        self.assertEqual(open_ui.store_template_id, 1161)
        rsp, notifications = client.call("InteractWithUnitCsReq", interact_id=15001108)
        self.assertEqual(rsp.retcode, 0)
        section_ntf = [m for n, m in notifications if n == "SectionEventScNotify"]
        action = section_ntf[-1].action_list[0]
        self.assertEqual(action.action_type, 5)
        open_ui = ptypes.decode("ActionOpenUi", action.body)
        self.assertEqual(open_ui.ui, b"UIDoubleElitePageController")
        self.assertEqual(open_ui.store_template_id, 2014)

        # ModAvatar
        rsp, notifications = client.call(
            "ModAvatarCsReq", control_guise_avatar_id=1011
        )
        self.assertEqual(rsp.retcode, 0)
        sync = [m for n, m in notifications if n == "PlayerSyncScNotify"]
        self.assertTrue(sync)
        self.assertEqual(sync[0].misc.player_accessory.control_guise_avatar_id, 1011)
        rsp, _ = client.call("GetSelfBasicInfoCsReq")
        self.assertEqual(rsp.self_basic_info.control_guise_avatar_id, 1011)
        rsp, _ = client.call("ModAvatarCsReq", control_guise_avatar_id=999999)
        self.assertEqual(rsp.retcode, Retcode.RET_AVATAR_PARAM_ERROR)

        # 主城分区
        rsp, notifications = client.call("EnterSectionCsReq", section_id=3)
        self.assertEqual(rsp.retcode, 0)
        scene_ntf = [m for n, m in notifications if n == "EnterSceneScNotify"]
        self.assertTrue(scene_ntf)
        self.assertEqual(scene_ntf[-1].scene.hall_scene_data.section_id, 3)
        rsp, _ = client.call("EnterSectionCsReq", section_id=99999)
        self.assertEqual(rsp.retcode, Retcode.RET_SCENE_NOT_FOUND)
        rsp, _ = client.call("SectionRefreshCsReq")
        self.assertEqual(rsp.retcode, 0)
        rsp, _ = client.call("EnterSectionCompleteCsReq")
        self.assertEqual(rsp.retcode, 0)
        rsp, _ = client.call("LeaveCurSceneCsReq")
        self.assertEqual(rsp.retcode, 0)

        # 大世界队伍
        rsp, _ = client.call("GetBigSceneDataCsReq")
        self.assertEqual(rsp.retcode, 0)
        self.assertEqual(len(rsp.big_scene_team.scene_avatar_list), 66)
        self.assertEqual(len(rsp.big_scene_team.cur_scene_avatar_list), 0)

        rsp, notifications = client.call(
            "BigSceneTeamReplaceCsReq", new_team_avatar_id_list=[1011, 1021]
        )
        self.assertEqual(rsp.retcode, 0)
        sync = [m for n, m in notifications if n == "PlayerSyncScNotify"]
        self.assertTrue(sync)
        self.assertTrue(sync[0].big_scene.is_team_replaced)
        self.assertEqual(len(sync[0].big_scene.cur_scene_avatar_list), 2)
        self.assertEqual(len(sync[0].big_scene.cur_scene_avatar_list[0].unit.properties), 111)

        rsp, _ = client.call(
            "BigSceneTeamReplaceCsReq", new_team_avatar_id_list=[1011, 1011]
        )
        self.assertEqual(rsp.retcode, Retcode.RET_AVATAR_PARAM_ERROR)
        rsp, _ = client.call("GetBigSceneDataCsReq")
        self.assertEqual(len(rsp.big_scene_team.cur_scene_avatar_list), 2)

        # 进入大世界楼层
        rollback = ptypes.make(
            "RollbackPointInfo",
            position=ptypes.make("Vector3", x=1000, y=2000, z=3000),
            rotation=ptypes.make("Vector3"),
        )
        rsp, notifications = client.call(
            "EnterFloorCsReq", floor_id=113002, rollback_point=rollback
        )
        self.assertEqual(rsp.retcode, 0)
        floor_ntf = [m for n, m in notifications if n == "EnterFloorScNotify"]
        self.assertTrue(floor_ntf)
        self.assertEqual(floor_ntf[-1].floor_id, 113002)
        self.assertEqual(floor_ntf[-1].scene_id, 1130)
        self.assertEqual(floor_ntf[-1].control_entity.get_oneof("entity")[0], "Avatar")
        self.assertEqual(floor_ntf[-1].control_entity.get_oneof("entity")[1].avatar_id, 1011)

        rsp, notifications = client.call("EnterFloorDoneCsReq")
        self.assertEqual(rsp.retcode, 0)
        ntf_names = [n for n, _ in notifications]
        self.assertIn("SceneEntityAppearScNotify", ntf_names)

        master_id = (1 << 24) | 1
        motion = ptypes.make(
            "EntityMotionInfo",
            entity_id=master_id,
            position=ptypes.make("Vector3", x=1100, y=2000, z=3000),
        )
        rsp, _ = client.call("SceneEntityMoveCsReq", entity_motion=motion)
        self.assertEqual(rsp.retcode, 0)
        rsp, _ = client.call(
            "ActiveRollbackPointCsReq", rollback_point=rollback
        )
        self.assertEqual(rsp.retcode, 0)
        rsp, _ = client.call("EnterFloorCsReq", floor_id=999999999, rollback_point=rollback)
        self.assertEqual(rsp.retcode, Retcode.RET_SCENE_NOT_FOUND)

        # 训练场
        rsp, notifications = client.call(
            "StartTrainingQuestCsReq",
            avatar_id_list=[1011, 1021],
            quest_id=123,
        )
        self.assertEqual(rsp.retcode, 0)
        scene_ntf = [m for n, m in notifications if n == "EnterSceneScNotify"]
        self.assertTrue(scene_ntf)
        training_scene = scene_ntf[-1]
        self.assertEqual(training_scene.scene.scene_type, 3)
        self.assertEqual(training_scene.scene.scene_id, 71000026)
        self.assertEqual(training_scene.dungeon.quest_type, 20)
        self.assertEqual(training_scene.dungeon.quest_id, 12810006)
        pkg = training_scene.dungeon.dungeon_package_info
        self.assertEqual(len(pkg.avatar_list), 66)
        self.assertEqual(len(pkg.weapon_list), 106)
        self.assertEqual(len(pkg.equip_list), 396)
        self.assertEqual(len(training_scene.dungeon.avatar_list), 2)
        rsp, _ = client.call(
            "StartTrainingQuestCsReq",
            avatar_id_list=[1011, 1021, 1031, 1041],
        )
        self.assertEqual(rsp.retcode, Retcode.RET_AVATAR_PARAM_ERROR)

        # 双精英 / Boss 战（BeginBossBattleCsReq，CN 名 EONBJEGFGAA）
        double_quest_id = int(templates.DoubleEliteQuest.table.items("id")[0])
        rsp, notifications = client.send(
            ptypes.make(
                "EONBJEGFGAA",
                avatar_id_list=[1011],
                quest_id=double_quest_id,
                level=2,
            )
        )
        self.assertEqual(rsp.retcode, 0)
        scene_ntf = [m for n, m in notifications if n == "EnterSceneScNotify"]
        self.assertTrue(scene_ntf)
        elite_scene = scene_ntf[-1]
        self.assertEqual(elite_scene.scene.scene_type, 3)
        self.assertEqual(elite_scene.dungeon.quest_type, 15)
        self.assertEqual(elite_scene.dungeon.quest_id, double_quest_id)
        self.assertEqual(
            elite_scene.dungeon.get_field("IHGGAPGEOMN").FMPGNBMDONI, 2
        )
        self.assertIsNone(elite_scene.dungeon.get_field("JKIONKHOMPI"))
        boss_quest_id = int(templates.BossBattleQuest.table.items("id")[0])
        rsp, notifications = client.send(
            ptypes.make(
                "EONBJEGFGAA",
                avatar_id_list=[1011, 1021],
                quest_id=boss_quest_id,
                level=5,
            )
        )
        self.assertEqual(rsp.retcode, 0)
        scene_ntf = [m for n, m in notifications if n == "EnterSceneScNotify"]
        self.assertTrue(scene_ntf)
        boss_scene = scene_ntf[-1]
        self.assertEqual(boss_scene.dungeon.quest_type, 16)
        self.assertEqual(boss_scene.dungeon.get_field("JKIONKHOMPI").FMPGNBMDONI, 5)
        self.assertIsNone(boss_scene.dungeon.get_field("IHGGAPGEOMN"))
        rsp, _ = client.send(
            ptypes.make(
                "EONBJEGFGAA", avatar_id_list=[1011], quest_id=1, level=1
            )
        )
        self.assertEqual(rsp.retcode, Retcode.RET_INVALID_REQUEST_DATA)

        # 危局强袭战
        rsp, notifications = client.call(
            "BeginHadalBattleCsReq",
            zone_id=61001,
            layer_index=1,
            sub_layer_index=0,
            first_room_avatar_id_list=[1011, 1021],
            second_room_avatar_id_list=[1031],
        )
        self.assertEqual(rsp.retcode, 0)
        scene_ntf = [m for n, m in notifications if n == "EnterSceneScNotify"]
        self.assertTrue(scene_ntf)
        hadal_ntf = scene_ntf[-1]
        self.assertEqual(hadal_ntf.scene.scene_type, 9)
        self.assertEqual(hadal_ntf.scene.scene_id, 6100101)
        self.assertEqual(hadal_ntf.scene.hadal_zone_scene_data.zone_id, 61001)
        self.assertEqual(hadal_ntf.dungeon.quest_type, 13)
        self.assertEqual(hadal_ntf.dungeon.quest_id, 1227000001)
        self.assertEqual(len(hadal_ntf.dungeon.avatar_list), 3)
        self.assertEqual(len(hadal_ntf.dungeon.buddy_list), 1)
        self.assertEqual(hadal_ntf.dungeon.buddy_list[0].type, 3)

        rsp, notifications = client.call("RebeginHadalBattleCsReq")
        self.assertEqual(rsp.retcode, 0)
        self.assertTrue([m for n, m in notifications if n == "EnterSceneScNotify"])

        record = ptypes.make(
            "BattleDataRecord",
            avatar_member_list=[
                ptypes.make(
                    "BattleRecordMemberData",
                    avatar_id=1011,
                    damage=1000,
                    stun=100,
                    element_abnormal_accumulation=50,
                    recover=10,
                    shield=20,
                )
            ],
            buddy_member_data=ptypes.make(
                "BattleRecordMemberData", buddy_id=50001, damage=10
            ),
        )
        rsp, _ = client.call(
            "HadalStatEndRoomCsReq",
            result=ptypes.make("FightResult", battle_data_record=record),
        )
        self.assertEqual(rsp.retcode, 0)

        layer = templates.LayerInfo.table.get_by_key(6100101)
        self.assertIsNotNone(layer)
        rsp, notifications = client.call(
            "EndBattleCsReq",
            fight_result=ptypes.make("FightResult", result=1),
        )
        self.assertEqual(rsp.retcode, 0)
        self.assertIsNotNone(rsp.fight_settle)
        finish_ntf = [
            m for n, m in notifications if n == "DungeonQuestFinishedScNotify"
        ]
        self.assertTrue(finish_ntf)
        finished = finish_ntf[-1]
        self.assertEqual(finished.quest_id, 1227000001)
        self.assertEqual(finished.rank, 4)
        self.assertEqual(len(finished.avatar_contribution_list), 3)
        summary = finished.dungeon_summary.hadal_summary
        self.assertEqual(len(summary.battle_data_record_map), 1)
        self.assertEqual(summary.battle_data_record_map[0].key, layer.room_ids[0])
        self.assertEqual(
            summary.battle_data_record_map[0].value.avatar_member_list[0].avatar_id,
            1011,
        )

        # 数据已落盘
        saved = self.store.load_player_data(self.account.uid)
        self.assertIsNotNone(saved)
        payload = json.loads(saved)
        self.assertEqual(len(payload["avatars"]), 66)
        saved_anby = next(a for a in payload["avatars"] if a["id"] == 1011)
        self.assertTrue(saved_anby["favorite"])

    def test_reconnect_restores_state(self) -> None:
        # 接续上一个测试写入的存档，重新握手后验证持久化状态
        client = HandlerClient(self.host, self.port, self.account)
        try:
            rsp, _ = client.call("GetAvatarDataCsReq")
            by_id = {a.id: a for a in rsp.avatar_list}
            self.assertTrue(by_id[1011].is_favorite)
            rsp, _ = client.call("GetMiscDataCsReq")
            self.assertTrue(rsp.data.photo_camera.master_mode)
            rsp, _ = client.call("GetBigSceneDataCsReq")
            self.assertEqual(len(rsp.big_scene_team.cur_scene_avatar_list), 2)
            rsp, _ = client.call("GetSelfBasicInfoCsReq")
            self.assertEqual(rsp.self_basic_info.control_guise_avatar_id, 1011)
            # 主城分类与时间（进入 3，下午）
            rsp, _ = client.call("GetServerTimestampCsReq")
            self.assertEqual(rsp.utc_offset, 3)
        finally:
            client.close()


if __name__ == "__main__":
    unittest.main()

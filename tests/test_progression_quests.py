from __future__ import annotations

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server.game import templates
from server.game.equipment_recommend_config import RECOMMENDATIONS
from server.game.item_config import DEFAULT_MATERIAL_STOCK
from server.game.player import Player
from server.game.quest_config import QUESTS_BY_TYPE
from server.game.storage import MAIN_PROPERTIES_PER_SLOT, RAND_PROPERTIES, Storage
from server.protocol import ptypes
from server.protocol.retcode import Retcode
from server import session_handlers_avatar as avatar_handlers
from server import session_handlers_quest as quest_handlers


class FakeSession:
    def __init__(self, player: Player, request: ptypes.Message | None = None) -> None:
        self.player = player
        self.request = request
        self.response: object = None

    def decode_body(self):
        return self.request

    def success(self) -> None:
        self.response = ("ok", 0)

    def fail(self, retcode: int) -> None:
        self.response = ("fail", int(retcode))

    def respond(self, message: ptypes.Message) -> None:
        self.response = message


class DefaultLoadoutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        templates.load_all()

    def test_default_loadout_equips_signature_weapons_and_recommended_drives(self) -> None:
        storage = Storage.init_defaults()
        self.assertEqual(len(storage.avatars), 66)
        self.assertEqual(len(storage.equipment), 66 * 6)

        equipped_weapons = [a for a in storage.avatars if a.weapon_uid is not None]
        self.assertEqual(len(equipped_weapons), 65)
        for avatar in equipped_weapons:
            self.assertEqual(avatar.show_weapon_status, "unlocked_disabled")
            weapon = storage.weapons[avatar.weapon_uid - 1]
            template = templates.Weapon.table.get_by_key(weapon.id)
            self.assertIsNotNone(template)
            self.assertEqual(template.avatar_id, avatar.id)

        equipment_by_uid = {e.uid: e for e in storage.equipment}
        for avatar in storage.avatars:
            self.assertEqual(len(avatar.dressed_equipment), 6)
            self.assertTrue(all(uid is not None for uid in avatar.dressed_equipment))
            pieces = [equipment_by_uid[uid] for uid in avatar.dressed_equipment]
            rec = RECOMMENDATIONS.get(avatar.id, RECOMMENDATIONS[1000])
            suits = [(piece.id // 100) * 100 for piece in pieces]
            self.assertEqual(suits[:4], [rec["four_piece"]] * 4)
            self.assertEqual(suits[4:], [rec["two_piece"]] * 2)
            # 主词条必须来自对应槽位的合法主词条表
            for slot, piece in enumerate(pieces, 1):
                allowed = {p.key for p in MAIN_PROPERTIES_PER_SLOT[slot - 1]}
                self.assertIn(piece.main_property.key, allowed)
            # 副词条不能与主词条重复，且全部是有效副词条
            random_keys = {p.key for p in RAND_PROPERTIES}
            for piece in pieces:
                sub_keys = [sub.key for sub in piece.sub_properties if sub is not None]
                self.assertEqual(len(sub_keys), 4)
                self.assertNotIn(piece.main_property.key, sub_keys)
                self.assertTrue(set(sub_keys) <= random_keys)

        # 背包材料库存与技能等级默认值
        self.assertEqual(storage.materials[300001], DEFAULT_MATERIAL_STOCK[300001])
        self.assertEqual(storage.materials[10], 9999999)
        self.assertEqual(storage.avatars[0].skill_levels, [12, 12, 12, 12, 12, 7, 12])

        # JSON 往返保留配装/材料/技能
        restored = Storage.from_dict(storage.to_dict())
        self.assertEqual(restored.to_dict(), storage.to_dict())


class ProgressionHandlerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        templates.load_all()

    def _player_with_kafka(self) -> Player:
        storage = Storage.init_defaults()
        for avatar in storage.avatars:
            if avatar.id == 1651:
                avatar.rank = 5
                avatar.level = 45
                avatar.skill_levels[0] = 1
        return Player(storage)

    def test_avatar_level_up_consumes_materials(self) -> None:
        player = self._player_with_kafka()
        before = player.get_material_count(300001)
        request = ptypes.make(
            "PKPOKHFEBCC",
            BHIKBOKENCC=50,
            avatar_id=1651,
            GBJOEANDLLI=[ptypes.KeyValue(key=300001, value=1275)],
        )
        session = FakeSession(player, request)
        avatar_handlers.PKPOKHFEBCC(session)
        self.assertEqual(session.response, ("ok", 0))
        self.assertEqual(player.get_avatar_by_id(1651).level, 50)
        self.assertEqual(player.get_material_count(300001), before - 1275)

    def test_avatar_rank_up_and_skill_upgrade(self) -> None:
        player = self._player_with_kafka()
        for avatar in player.storage.avatars:
            if avatar.id == 1651:
                avatar.level = 50
        rank_req = ptypes.make(
            "MCDIFEHBNJF",
            OJLFPPBMNHH=6,
            LCMIGEJDHGB=False,
            avatar_id=1651,
        )
        rank_session = FakeSession(player, rank_req)
        avatar_handlers.MCDIFEHBNJF(rank_session)
        self.assertEqual(rank_session.response, ("ok", 0))
        self.assertEqual(player.get_avatar_by_id(1651).rank, 6)

        skill_req = ptypes.make(
            "FDKBNMCLCAP",
            avatar_id=1651,
            LCMIGEJDHGB=False,
            skill_type=0,
        )
        skill_session = FakeSession(player, skill_req)
        avatar_handlers.FDKBNMCLCAP(skill_session)
        self.assertEqual(skill_session.response.type_name, "JOLDMJFLPHG")
        self.assertEqual(skill_session.response.retcode, 0)
        self.assertEqual(player.get_avatar_by_id(1651).skill_levels[0], 2)

    def test_invalid_avatar_returns_error(self) -> None:
        player = self._player_with_kafka()
        request = ptypes.make(
            "PKPOKHFEBCC",
            BHIKBOKENCC=50,
            avatar_id=999999,
            GBJOEANDLLI=[],
        )
        session = FakeSession(player, request)
        avatar_handlers.PKPOKHFEBCC(session)
        self.assertEqual(
            session.response,
            ("fail", Retcode.RET_AVATAR_PARAM_ERROR),
        )


class QuestArchiveHandlerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        templates.load_all()

    def test_get_archive_data_contains_avatars(self) -> None:
        player = Player(Storage.init_defaults())
        session = FakeSession(player)
        quest_handlers.GetArchiveDataCsReq(session)
        rsp = session.response
        self.assertEqual(rsp.type_name, "GetArchiveDataScRsp")
        archive = rsp.archive_data
        self.assertIn(1011, archive.AIBMDNPHHAN)
        self.assertTrue(any(e.AMJCEMFLHEO == 1011 for e in archive.OBPCIAJJGJB))

    def test_get_quest_data_contains_main_story_and_battle_collections(self) -> None:
        player = Player(Storage.init_defaults())
        request = ptypes.make("GetQuestDataCsReq", quest_type=0)
        session = FakeSession(player, request)
        quest_handlers.GetQuestDataCsReq(session)
        rsp = session.response
        collections = {
            c.quest_type: c for c in rsp.quest_data.quest_collection_list
        }
        self.assertIn(1, collections)
        self.assertIn(15, collections)
        self.assertIn(16, collections)
        self.assertEqual(
            [q.id for q in collections[1].quest_list],
            list(QUESTS_BY_TYPE[1]),
        )
        self.assertEqual(
            list(collections[1].finished_quest_id_list),
            list(QUESTS_BY_TYPE[1]),
        )


if __name__ == "__main__":
    unittest.main()

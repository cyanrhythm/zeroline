from __future__ import annotations

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server.game import assets, templates


class TemplatesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        templates.load_all()

    def test_tables_loaded(self) -> None:
        self.assertEqual(templates.AvatarBase.table.count, 125)
        self.assertEqual(templates.AvatarBattle.table.count, 234)
        self.assertEqual(templates.AvatarLevelAdvance.table.count, 402)
        self.assertEqual(templates.EquipmentSuit.table.count, 32)
        self.assertEqual(templates.Text.table.count, 720)
        self.assertEqual(templates.DoubleEliteQuest.table.count, 16)
        self.assertEqual(templates.BossBattleDifficulty.table.count, 13)
        self.assertEqual(templates.BossBattleQuest.table.count, 90)

    def test_rows_and_strings(self) -> None:
        row = templates.AvatarBase.table.get_by_key(1011)
        self.assertIsNotNone(row)
        self.assertEqual(row.code_name, "Avatar_Female_Size02_Anbi_En")
        self.assertEqual(row.audio_event_replace_param, "anbi")
        self.assertTrue(row.unlockable)
        weapon = templates.Weapon.table.get_by_key(12001)
        self.assertEqual(weapon.weapon_name, "Weapon_B_Common_01")
        self.assertEqual((weapon.base_property.id, weapon.base_property.value), (12101, 32))
        suit = templates.EquipmentSuit.table.get_by_key(31000)
        self.assertEqual(suit.primary_suit_properties[0].id, 20103)
        self.assertEqual(suit.primary_suit_properties[1].id, 0)

    def test_helpers(self) -> None:
        adv = templates.avatar_level_advance_get_by_id_and_rank(1011, 1)
        self.assertIsNotNone(adv)
        self.assertEqual(adv.avatar_id, 1011)
        skill = templates.avatar_passive_skill_get_by_avatar_id_and_level(1011, 1)
        self.assertIsNotNone(skill)
        self.assertEqual(skill.id, 1011001)
        awaken_ids = templates.AvatarSpecialAwaken.table.items("avatar_id")
        self.assertTrue(awaken_ids)
        self.assertTrue(templates.avatar_special_awaken_is_available_for_avatar(awaken_ids[0]))
        self.assertFalse(templates.avatar_special_awaken_is_available_for_avatar(0))
        self.assertEqual(len(templates.AvatarForm.table.items("name")), 5)
        zone = templates.zone_info_get(*self._first_zone_key())
        self.assertIsNotNone(zone)

    def _first_zone_key(self) -> tuple[int, int, int]:
        t = templates.ZoneInfo.table
        return (t.items("id")[0], t.items("layer_index")[0], t.items("sub_layer_index")[0])

    def test_text_map(self) -> None:
        textmap = templates.text_map()
        self.assertEqual(len(textmap), 720)
        self.assertEqual(
            textmap.get("Avatar_Female_Size02_Anbi_En"),
            "Anby",
        )


class AssetsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.floors, cls.groups = assets.load_tables()

    def test_counts(self) -> None:
        self.assertEqual(self.floors.floor_count, 222)
        self.assertEqual(self.groups.group_count, 6288)

    def test_floor_and_groups(self) -> None:
        floor = self.floors.get(113002)
        self.assertIsNotNone(floor)
        self.assertEqual(floor.scene_config_id, 1130)
        self.assertEqual(list(floor.group_id_list)[:3], [113000002, 113000003, 113000004])
        self.assertTrue(floor.md5.startswith("02a2fe5d"))
        group = self.groups.get_group_by_id(100100002)
        self.assertIsNotNone(group)
        self.assertEqual(len(group.monster_ids), 1)
        self.assertEqual(len(group.monster_positions), 1)
        meta = self.groups.get_group_metadata(100100002)
        self.assertEqual(len(meta.battle_region_areas), 4)
        self.assertIsNone(self.groups.get_group_by_id(999999999))


if __name__ == "__main__":
    unittest.main()

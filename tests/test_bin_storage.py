from __future__ import annotations

import io
import json
import pathlib
import random
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server.game import templates
from server.game.bin_storage import parse_zinni_storage, serialize_zinni_storage
from server.game.storage import (
    EquipmentStorage,
    EquipProperty,
    Storage,
    add_random_equipment,
)
from server.game.zon import dump_player_binary, dump_player_json, load_player_file
from server.zeroline_server import main as cli_main


class BinStorageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        templates.load_all()

    def _sample_storage(self) -> Storage:
        storage = Storage.init_defaults()
        add_random_equipment(storage, random.Random(1234), 20)
        weapon_uid = storage.weapons[0].uid
        equip_uid = storage.equipment[0].uid
        avatar = storage.avatars[0]
        avatar.rank = 5
        avatar.level = 50
        avatar.favorite = True
        avatar.mindscape_unlocked = 3
        avatar.mindscape_switches = [False, False, False, True, False, False]
        avatar.show_weapon_status = "unlocked_enabled"
        avatar.awake = 5
        avatar.awake_enabled = True
        avatar.dressed_skin_id = 3110110
        avatar.form_index = 1
        avatar.weapon_uid = weapon_uid
        avatar.dressed_equipment = [equip_uid, None, None, None, None, None]
        storage.main_city.section = 1
        storage.role.avatar = 1601
        storage.role.control_avatar = 1601
        storage.role.control_guise_avatar = 1681
        storage.time.day = 2
        storage.time.period = 3
        storage.big_scene.cur_floor_id = 113002
        storage.big_scene.position = [-10, 20, 30]
        storage.big_scene.rotation = [1, -2, 3]
        storage.big_scene.lineup_avatars = [1011, None, 1601]
        storage.keymaps = {
            "keyboard": [[0, 65], [1, 66]],
            "mouse": [[0, 1]],
        }
        storage.global_flags = {"camera_master_mode": True}
        return storage

    def test_roundtrip(self) -> None:
        storage = self._sample_storage()
        raw = serialize_zinni_storage(storage)
        parsed = parse_zinni_storage(raw)
        self.assertEqual(parsed.to_dict(), storage.to_dict())
        # 配置文件接口写/读一致
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "player.bin"
            storage.save_to_file(str(path))
            loaded = Storage()
            loaded.load_from_file(str(path))
            self.assertEqual(loaded.to_dict(), storage.to_dict())
            self.assertEqual(path.read_bytes(), raw)

    def test_invalid_inputs(self) -> None:
        with self.assertRaises(Exception):
            parse_zinni_storage(b"short")
        bad_version = bytearray(serialize_zinni_storage(self._sample_storage()))
        bad_version[0] = 99
        with self.assertRaises(Exception):
            parse_zinni_storage(bytes(bad_version))
        storage = self._sample_storage()
        storage.avatars[0].rank = 9
        with self.assertRaises(Exception):
            serialize_zinni_storage(storage)

    def test_load_existing_zinni_player_if_present(self) -> None:
        path = (
            ROOT.parent
            / "convenantofdayat"
            / "zinni"
            / "zinni-storage"
            / "players"
            / "1.bin"
        )
        if not path.is_file():
            self.skipTest("zinni player save not present")
        storage = parse_zinni_storage(path.read_bytes())
        self.assertGreater(len(storage.avatars), 0)
        self.assertGreater(len(storage.weapons), 0)
        self.assertEqual(len(storage.equipment), 500)
        self.assertEqual(storage.weapon_uid_counter, len(storage.weapons))
        self.assertEqual(storage.equipment_uid_counter, 500)
        raw = serialize_zinni_storage(storage)
        # 与 zinni 生成的原始二进制逐字节一致
        self.assertEqual(raw, path.read_bytes())
        self.assertEqual(parse_zinni_storage(raw).to_dict(), storage.to_dict())

    def test_cli_print_and_pack_roundtrip(self) -> None:
        storage = self._sample_storage()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = pathlib.Path(tmp)
            json_in = tmp_path / "in.json"
            json_in.write_text(dump_player_json(storage), encoding="utf-8")
            bin_path = tmp_path / "player.bin"
            out = io.StringIO()
            with redirect_stdout(out):
                code = cli_main(
                    ["pack-player", str(json_in), f"--output={bin_path}"]
                )
            self.assertEqual(code, 0)
            self.assertTrue(bin_path.is_file())
            self.assertEqual(parse_zinni_storage(bin_path.read_bytes()).to_dict(), storage.to_dict())
            json_out = tmp_path / "out.json"
            out = io.StringIO()
            with redirect_stdout(out):
                code = cli_main(
                    ["print-player", str(bin_path), f"--output={json_out}"]
                )
            self.assertEqual(code, 0)
            loaded = Storage.from_dict(json.loads(json_out.read_text(encoding="utf-8")))
            self.assertEqual(loaded.to_dict(), storage.to_dict())
            self.assertEqual(
                load_player_file(json_out).to_dict(),
                storage.to_dict(),
            )
            self.assertEqual(
                dump_player_binary(storage),
                bin_path.read_bytes(),
            )
        # 缺少输入时报错
        self.assertEqual(cli_main(["pack-player"]), 1)


if __name__ == "__main__":
    unittest.main()

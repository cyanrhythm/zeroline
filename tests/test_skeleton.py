from __future__ import annotations

import io
import pathlib
import sys
import unittest
from contextlib import redirect_stdout

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server import __version__
from server.config import Config
from server.protocol import wire
from server.zeroline_server import main as cli_main


class SkeletonTest(unittest.TestCase):
    def test_default_config_loads(self) -> None:
        config = Config.load(ROOT / "config.json")
        self.assertEqual(config.version.tag, "CNPRODWin3.4.0")
        self.assertIn("autopatchcn.juequling.com", config.version.game_res.base_url)
        self.assertEqual(config.training_override.kind, "combat_pause")
        self.assertEqual(config.training_override.revision, "v3.1")
        self.assertIsNone(config.version.audio_overlay)
        self.assertEqual(len(config.hadal_zones), 6)

    def test_config_missing_raises(self) -> None:
        with self.assertRaises(Exception):
            Config.load(ROOT / "does-not-exist.json")

    def test_wire_constants(self) -> None:
        self.assertEqual(wire.HEADER_OVERHEAD, 12)
        self.assertEqual(wire.TAIL_OVERHEAD, 4)
        self.assertEqual(wire.HEAD_MAGIC.hex(), "01234567")
        self.assertEqual(wire.TAIL_MAGIC.hex(), "89abcdef")

    def test_cli_version(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli_main(["version"])
        self.assertEqual(code, 0)
        self.assertIn(__version__, out.getvalue())

    def test_cli_print_player_requires_input(self) -> None:
        code = cli_main(["print-player"])
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()

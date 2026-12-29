from __future__ import annotations

import io
import json
import pathlib
import random
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server.config import Config
from server.game import templates
from server.game.bin_storage import serialize_zinni_storage
from server.game.storage import Storage, add_random_equipment
from server.http_server import HttpServer
from server.store.store import Store
from tools import diff_zinni, import_zinni_players

QUERY_DISPATCH = (
    "/query_dispatch?version=CNPRODWin3.4.0&language=2"
    "&channel_id=1&sub_channel_id=1&platform=3"
)


class ToolsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        templates.load_all()

    def test_diff_zinni_default_and_fixture(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = pathlib.Path(tmp.name)
        stores = [Store.open(str(base / "s1")), Store.open(str(base / "s2"))]
        self.addCleanup(lambda: [s.close() for s in stores])
        config = Config.load(ROOT / "config.json")
        servers = [
            HttpServer(
                config,
                "127.0.0.1:0",
                stores[0],
                public_url_prefix="http://127.0.0.1:12401",
                gateway_address="127.0.0.1:20501",
            ),
            HttpServer(
                config,
                "127.0.0.1:0",
                stores[1],
                public_url_prefix="http://127.0.0.1:12402",
                gateway_address="127.0.0.1:20501",
            ),
        ]
        for server in servers:
            server.start()
        self.addCleanup(lambda: [s.shutdown() for s in servers])
        url1 = f"http://{servers[0].address[0]}:{servers[0].address[1]}"
        url2 = f"http://{servers[1].address[0]}:{servers[1].address[1]}"

        out = io.StringIO()
        with redirect_stdout(out):
            code = diff_zinni.main(["--zinni-http", url1, "--zeroline-http", url2])
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn("[OK] query_dispatch", out.getvalue())
        self.assertIn("[OK] loadConfig", out.getvalue())
        self.assertIn("[OK] query_gateway", out.getvalue())

        fixture = base / "fixture.json"
        fixture.write_text(
            json.dumps(
                {
                    "requests": [
                        {
                            "name": "dispatch_raw",
                            "method": "GET",
                            "path": QUERY_DISPATCH,
                            "ignore": [],
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        out = io.StringIO()
        with redirect_stdout(out):
            code = diff_zinni.main(
                [
                    "--zinni-http",
                    url1,
                    "--zeroline-http",
                    url2,
                    f"--fixture={fixture}",
                ]
            )
        self.assertEqual(code, 1)
        self.assertIn("[DIFF] dispatch_raw", out.getvalue())
        self.assertIn("dispatch_url", out.getvalue())

        fixture_ignore = base / "fixture_ignore.json"
        fixture_ignore.write_text(
            json.dumps(
                {
                    "requests": [
                        {
                            "name": "dispatch_ignored",
                            "method": "GET",
                            "path": QUERY_DISPATCH,
                            "ignore": ["region_list.*.dispatch_url"],
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        out = io.StringIO()
        with redirect_stdout(out):
            code = diff_zinni.main(
                [
                    "--zinni-http",
                    url1,
                    "--zeroline-http",
                    url2,
                    f"--fixture={fixture_ignore}",
                ]
            )
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn("[OK] dispatch_ignored", out.getvalue())

        # 坏 fixture
        bad_fixture = base / "bad.json"
        bad_fixture.write_text("{}", encoding="utf-8")
        err = io.StringIO()
        with redirect_stderr(err):
            code = diff_zinni.main([f"--fixture={bad_fixture}"])
        self.assertEqual(code, 2)

    def test_import_zinni_players(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = pathlib.Path(tmp.name)
        players_dir = base / "players"
        players_dir.mkdir()
        storage = Storage.init_defaults()
        add_random_equipment(storage, random.Random(42), 5)
        (players_dir / "1.bin").write_bytes(serialize_zinni_storage(storage))
        (players_dir / "junk.bin").write_bytes(b"not a save")
        storage_dir = base / "zeroline-storage"
        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = import_zinni_players.main(
                [
                    f"--players-dir={players_dir}",
                    f"--storage={storage_dir}",
                ]
            )
        self.assertEqual(code, 0, err.getvalue())
        store = Store.open(str(storage_dir))
        self.addCleanup(store.close)
        raw = store.load_player_data(1)
        self.assertIsNotNone(raw)
        assert raw is not None
        self.assertEqual(json.loads(raw), storage.to_dict())
        self.assertIsNone(store.load_player_data(2))
        self.assertIn("junk.bin", err.getvalue())


if __name__ == "__main__":
    unittest.main()

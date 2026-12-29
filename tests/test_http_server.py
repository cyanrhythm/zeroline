from __future__ import annotations

import base64
import http.client
import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server.config import Config
from server.http_server import HttpServer, _compact_json, _hotfix_dict
from server.protocol import crypto
from server.store.store import Store


class HttpServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.store = Store.open(cls._tmp.name)
        cls.config = Config.load(ROOT / "config.json")
        cls.server = HttpServer(
            cls.config,
            "127.0.0.1:0",
            cls.store,
            public_url_prefix="http://127.0.0.1:12401",
            gateway_address="127.0.0.1:20501",
        )
        cls.server.start()
        cls.host, cls.port = cls.server.address

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.store.close()
        cls._tmp.cleanup()

    def request(self, method: str, path: str, body: bytes | None = None, headers: dict[str, str] | None = None):
        conn = http.client.HTTPConnection(self.host, self.port, timeout=5)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            data = resp.read()
            return resp.status, dict(resp.getheaders()), data
        finally:
            conn.close()

    def post_json(self, path: str, obj: dict):
        body = json.dumps(obj).encode("utf-8")
        return self.request("POST", path, body, {"Content-Type": "application/json"})

    def test_query_dispatch(self) -> None:
        status, headers, data = self.request(
            "GET", "/query_dispatch?version=CNPRODWin3.4.0"
        )
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Content-Type"), "application/json")
        obj = json.loads(data)
        self.assertEqual(obj["retcode"], 0)
        region = obj["region_list"][0]
        self.assertEqual(region["name"], "cecilia")
        self.assertEqual(region["title"], "Cecilia")
        self.assertEqual(
            region["dispatch_url"], "http://127.0.0.1:12401/query_gateway"
        )
        status, _, data = self.request("GET", "/query_dispatch?version=wrong")
        self.assertEqual(status, 200)
        obj = json.loads(data)
        self.assertEqual(obj["retcode"], 72)
        self.assertIn("CNPRODWin3.4.0", obj["msg"])

    def test_query_gateway(self) -> None:
        status, _, data = self.request(
            "GET", "/query_gateway?version=CNPRODWin3.4.0"
        )
        self.assertEqual(status, 200)
        obj = json.loads(data)
        content = base64.b64decode(obj["content"])
        self.assertEqual(len(content) % 128, 0)
        self.assertGreater(len(content), 0)
        # 签名可复现：用相同明文重新计算
        hotfix = _hotfix_dict(self.config)
        plaintext = _compact_json(
            {
                "retcode": 0,
                "region_name": "cecilia",
                "title": "Cecilia",
                "gateway": {"ip": "127.0.0.1", "port": 20501},
                "cdn_conf_ext": hotfix,
                "client_secret_key": self.server._client_secret_key,
                "region_ext": {"func_switch": {"isKcp": 0}},
            }
        ).encode("utf-8")
        self.assertEqual(len(content), len(crypto.encrypt_all(plaintext)))
        self.assertEqual(
            obj["sign"],
            base64.b64encode(crypto.sign_rsa_block(plaintext)).decode("ascii"),
        )
        status, _, data = self.request("GET", "/query_gateway?version=0")
        self.assertEqual(json.loads(data)["retcode"], 72)

    def test_load_config_and_head(self) -> None:
        status, _, data = self.request("GET", "/nap_global/mdk/shield/api/loadConfig")
        self.assertEqual(status, 200)
        obj = json.loads(data)
        self.assertEqual(obj["data"]["game_key"], "nap_cn")
        status, headers, data = self.request(
            "HEAD", "/nap_global/mdk/shield/api/loadConfig"
        )
        self.assertEqual(status, 200)
        self.assertEqual(data, b"")
        self.assertGreater(int(headers["Content-Length"]), 0)

    def test_login_verify_combo(self) -> None:
        acct_b64 = base64.b64encode(crypto.encrypt_for_server(b"tester")).decode()
        pwd_b64 = base64.b64encode(crypto.encrypt_for_server(b"secret123")).decode()
        status, _, data = self.post_json(
            "/nap_global/account/ma-passport/api/appLoginByPassword",
            {"account": acct_b64, "password": pwd_b64},
        )
        self.assertEqual(status, 200)
        obj = json.loads(data)
        self.assertEqual(obj["retcode"], 0)
        token = obj["data"]["token"]["token"]
        self.assertEqual(len(token), 64)
        uid = int(obj["data"]["user_info"]["aid"])
        self.assertEqual(obj["data"]["user_info"]["mid"], str(uid))
        self.assertEqual(obj["data"]["user_info"]["email"], "tester")

        # 同账号再次登录复用 token / uid
        status, _, data = self.post_json(
            "/nap_global/account/ma-passport/api/appLoginByPassword",
            {"account": acct_b64, "password": pwd_b64},
        )
        obj2 = json.loads(data)
        self.assertEqual(obj2["data"]["token"]["token"], token)
        self.assertEqual(int(obj2["data"]["user_info"]["aid"]), uid)

        # 错误密码 -> 400
        bad_pwd = base64.b64encode(crypto.encrypt_for_server(b"wrong")).decode()
        status, _, data = self.post_json(
            "/nap_global/account/ma-passport/api/appLoginByPassword",
            {"account": acct_b64, "password": bad_pwd},
        )
        self.assertEqual(status, 400)
        self.assertEqual(data, b"")

        # verifySToken
        status, _, data = self.post_json(
            "/nap_global/account/ma-passport/token/verifySToken",
            {"mid": str(uid), "stoken": token},
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["retcode"], 0)
        status, _, _ = self.post_json(
            "/nap_global/account/ma-passport/token/verifySToken",
            {"mid": str(uid), "stoken": "bad"},
        )
        self.assertEqual(status, 400)

        # combo granter
        status, _, data = self.post_json(
            "/nap_global/combo/granter/login/v2/login",
            {"data": json.dumps({"uid": str(uid), "token": token})},
        )
        self.assertEqual(status, 200)
        obj = json.loads(data)
        self.assertEqual(obj["data"]["combo_id"], str(uid))
        self.assertEqual(obj["data"]["combo_token"], token)
        self.assertFalse(obj["data"]["heartbeat"])

    def test_not_found(self) -> None:
        status, _, data = self.request("GET", "/unknown")
        self.assertEqual(status, 404)
        self.assertEqual(data, b"")
        status, _, data = self.request("GET", "/game_res/anything")
        self.assertEqual(status, 404)

    def test_gm_api(self) -> None:
        status, headers, data = self.request("GET", "/gm")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers.get("Content-Type", ""))
        self.assertIn(b"zeroline GM", data)
        status, _, data = self.request("GET", "/api/gm/status")
        self.assertEqual(status, 200)
        obj = json.loads(data)
        self.assertTrue(obj["ok"])
        self.assertEqual(obj["version"], "CNPRODWin3.4.0")

        account = self.store.login_or_create("gmuser", "pw")
        assert account is not None
        self.store.save_player_data(
            account.uid,
            json.dumps(
                {
                    "avatars": [1, 2],
                    "weapons": [1],
                    "equipment": [1, 2, 3],
                    "main_city": {"section": 2},
                    "time": {"day": 5, "period": 1},
                    "big_scene": {
                        "cur_floor_id": None,
                        "lineup_avatars": [1011, None, None],
                    },
                }
            ),
        )
        status, _, data = self.request("GET", "/api/gm/accounts")
        accounts = json.loads(data)["accounts"]
        self.assertTrue(any(a["username"] == "gmuser" for a in accounts))
        status, _, data = self.request("GET", "/api/gm/players")
        players = json.loads(data)["players"]
        summary = next(p for p in players if p["uid"] == account.uid)
        self.assertEqual(summary["avatars"], 2)
        self.assertEqual(summary["equipment"], 3)
        self.assertEqual(summary["section"], 2)
        status, _, data = self.request("GET", f"/api/gm/players/{account.uid}")
        self.assertEqual(status, 200)
        detail = json.loads(data)
        self.assertEqual(detail["data"]["main_city"]["section"], 2)
        # 非 POST reset -> 405
        status, _, _ = self.request("GET", f"/api/gm/players/{account.uid}/reset")
        self.assertEqual(status, 405)
        status, _, data = self.request("POST", f"/api/gm/players/{account.uid}/reset")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(data)["deleted"])
        status, _, _ = self.request("GET", f"/api/gm/players/{account.uid}")
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()

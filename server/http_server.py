"""HTTP 服务：dispatch / SDK 登录 / game_res overlay（对应 zinni src/main.zig）。"""
from __future__ import annotations

import base64
import http.server
import json
import logging
import re
import threading
import urllib.parse
from typing import Any

from server import sdk
from server.config import Config
from server.net_util import parse_host_port
from server.paths import generated_path
from server.protocol import crypto
from server.store.store import Account, Store

HTTP_DEFAULT_ADDRESS = "127.0.0.1:12401"

QUERY_DISPATCH_PATH = "/query_dispatch"
QUERY_GATEWAY_PATH = "/query_gateway"
SHIELD_LOAD_CONFIG_PATH = "/nap_global/mdk/shield/api/loadConfig"
LOGIN_BY_PASSWORD_PATH = "/nap_global/account/ma-passport/api/appLoginByPassword"
VERIFY_STOKEN_PATH = "/nap_global/account/ma-passport/token/verifySToken"
COMBO_GRANTER_PATH = "/nap_global/combo/granter/login/v2/login"
GAME_RES_PREFIX = "/game_res"
GM_HTML_PATH = "/gm"
GM_API_STATUS_PATH = "/api/gm/status"
GM_API_ACCOUNTS_PATH = "/api/gm/accounts"
GM_API_PLAYERS_PATH = "/api/gm/players"

_log = logging.getLogger("zeroline.http")


def _compact_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _hotfix_dict(config: Config) -> dict[str, Any]:
    v = config.version
    return {
        "design_data": {
            "base_url": v.design_data.base_url,
            "data_revision": v.design_data.data_revision,
            "md5_files": v.design_data.md5_files,
        },
        "game_res": {
            "audio_revision": v.game_res.audio_revision,
            "base_url": v.game_res.base_url,
            "branch": v.game_res.branch,
            "md5_files": v.game_res.md5_files,
            "res_revision": v.game_res.res_revision,
        },
        "silence_data": {
            "base_url": v.silence_data.base_url,
            "md5_files": v.silence_data.md5_files,
            "silence_revision": v.silence_data.silence_revision,
        },
    }


def _url_path_after_three_slashes(url: str) -> str:
    result = url
    for _ in range(3):
        if "/" not in result:
            break
        result = result.split("/", 1)[1]
    return result


def _apply_audio_overlay(
    config: Config,
    hotfix: dict[str, Any],
    public_url_prefix: str,
) -> None:
    overlay = config.version.audio_overlay
    if overlay is None:
        return
    try:
        entries = json.loads(hotfix["game_res"]["md5_files"])
        for entry in entries:
            if entry.get("fileName") == "audio_version":
                entry["fileSize"] = overlay.audio_version_size
                entry["fileMD5"] = overlay.audio_version_md5
        hotfix["game_res"]["md5_files"] = _compact_json(entries)
    except (ValueError, TypeError, KeyError) as exc:
        _log.warning("couldn't apply hotfix overlay: %s", exc)
    path = _url_path_after_three_slashes(hotfix["game_res"]["base_url"])
    hotfix["game_res"]["base_url"] = f"{public_url_prefix.rstrip('/')}/{path}"


def build_query_dispatch_response(config: Config, public_url_prefix: str) -> str:
    dispatch_url = public_url_prefix.rstrip("/") + "/query_gateway"
    return _compact_json(
        {
            "retcode": 0,
            "region_list": [
                {
                    "retcode": 0,
                    "name": config.region_name,
                    "title": config.region_title,
                    "dispatch_url": dispatch_url,
                    "game_biz": "nap_global",
                    "area": 2,
                    "env": 2,
                }
            ],
        }
    )


def build_query_gateway_response(
    config: Config,
    public_url_prefix: str,
    gateway_host: str,
    gateway_port: int,
    client_secret_key: str,
) -> str:
    hotfix = _hotfix_dict(config)
    _apply_audio_overlay(config, hotfix, public_url_prefix)
    data_obj = {
        "retcode": 0,
        "region_name": config.region_name,
        "title": config.region_title,
        "gateway": {"ip": gateway_host, "port": int(gateway_port)},
        "cdn_conf_ext": hotfix,
        "client_secret_key": client_secret_key,
        "region_ext": {"func_switch": {"isKcp": 0}},
    }
    data = _compact_json(data_obj)
    data_bytes = data.encode("utf-8")
    content = base64.b64encode(crypto.encrypt_all(data_bytes)).decode("ascii")
    sign = base64.b64encode(crypto.sign_rsa_block(data_bytes)).decode("ascii")
    return _compact_json({"content": content, "sign": sign})


def build_fallback_response(config: Config) -> str:
    message = (
        "Your game version is not supported.\n"
        f"Supported version: {config.version.tag}"
    )
    return _compact_json({"retcode": 72, "msg": message})


def _login_success_response(account: Account) -> str:
    uid = str(account.uid)
    return _compact_json(
        {
            "retcode": 0,
            "message": "OK",
            "data": {
                "token": {"token_type": 1, "token": account.token},
                "user_info": {
                    "aid": uid,
                    "mid": uid,
                    "account_name": "",
                    "email": account.username,
                    "is_email_verify": 0,
                    "area_code": "**",
                    "mobile": "",
                    "safe_area_code": "",
                    "safe_mobile": "",
                    "realname": "",
                    "identity_code": "",
                    "rebind_area_code": "",
                    "rebind_mobile": "",
                    "rebind_mobile_time": "228",
                    "links": [],
                    "country": "RU",
                    "password_time": "1337",
                    "is_adult": 0,
                    "unmasked_email": "",
                    "unmasked_email_type": 0,
                },
                "ext_user_info": {"guardian_email": "", "birth": "0"},
                "reactivate_action_ticket": "",
                "bind_email_action_ticket": "",
            },
        }
    )


class HttpServer:
    """ThreadingHTTPServer 封装；start() 后台运行，serve_forever() 阻塞运行。"""

    def __init__(
        self,
        config: Config,
        address: str = HTTP_DEFAULT_ADDRESS,
        store: Store | None = None,
        *,
        public_url_prefix: str = "http://127.0.0.1:12401",
        gateway_address: str = "127.0.0.1:20501",
    ) -> None:
        self.config = config
        self.host, self.port = parse_host_port(address)
        if store is None:
            raise ValueError("HttpServer requires a Store")
        self.store = store
        self.public_url_prefix = public_url_prefix.rstrip("/")
        self.gateway_host, self.gateway_port = parse_host_port(gateway_address)
        self._audio_overlay_redirects = config.version.audio_overlay is not None
        self._client_secret_key = generated_path(
            "encryption", "client_secret_key.txt"
        ).read_text(encoding="utf-8")
        self._dispatch_response = build_query_dispatch_response(
            config, self.public_url_prefix
        )
        self._gateway_response = build_query_gateway_response(
            config,
            self.public_url_prefix,
            self.gateway_host,
            self.gateway_port,
            self._client_secret_key,
        )
        self._fallback_response = build_fallback_response(config)
        self.httpd: http.server.ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def address(self) -> tuple[str, int]:
        if self.httpd is not None:
            host, port = self.httpd.server_address[:2]
            return str(host), int(port)
        return self.host, self.port

    def _create_httpd(self) -> None:
        if self.httpd is not None:
            return
        server_ref = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, fmt: str, *args: Any) -> None:
                _log.debug("%s - %s", self.address_string(), fmt % args)

            def do_GET(self) -> None:
                server_ref._handle_request(self, "GET")

            def do_HEAD(self) -> None:
                server_ref._handle_request(self, "HEAD")

            def do_POST(self) -> None:
                server_ref._handle_request(self, "POST")

        class ThreadingServer(http.server.ThreadingHTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        self.httpd = ThreadingServer((self.host, self.port), Handler)

    def serve_forever(self) -> None:
        self._create_httpd()
        assert self.httpd is not None
        self.httpd.serve_forever()

    def start(self) -> None:
        self._create_httpd()
        assert self.httpd is not None
        self._thread = threading.Thread(
            target=self.httpd.serve_forever, name="zeroline-http", daemon=True
        )
        self._thread.start()

    def shutdown(self) -> None:
        if self.httpd is not None:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    # ------------------------------------------------------------------ routing

    def _send(
        self,
        req: http.server.BaseHTTPRequestHandler,
        status: int,
        body: bytes,
        content_type: str = "application/json",
    ) -> None:
        req.send_response(status)
        req.send_header("Connection", "Keep-Alive")
        req.send_header("Content-Type", content_type)
        req.send_header("Content-Length", str(len(body)))
        req.end_headers()
        if req.command != "HEAD" and body:
            req.wfile.write(body)

    def _send_text(self, req: http.server.BaseHTTPRequestHandler, text: str, status: int = 200) -> None:
        self._send(req, status, text.encode("utf-8"))

    def _send_empty(self, req: http.server.BaseHTTPRequestHandler, status: int) -> None:
        self._send(req, status, b"")

    def _send_redirect(self, req: http.server.BaseHTTPRequestHandler, location: str) -> None:
        req.send_response(301)
        req.send_header("Connection", "Keep-Alive")
        req.send_header("Location", location)
        req.send_header("Content-Length", "0")
        req.end_headers()

    def _handle_request(self, req: http.server.BaseHTTPRequestHandler, method: str) -> None:
        try:
            split = urllib.parse.urlsplit(req.path)
            path = split.path
            query = urllib.parse.parse_qs(split.query, keep_blank_values=True)
            body = b""
            if method == "POST":
                length_text = req.headers.get("Content-Length")
                if length_text is not None:
                    try:
                        length = int(length_text)
                    except ValueError:
                        self._send_empty(req, 400)
                        return
                    body = req.rfile.read(length) if length > 0 else b""
            self._route(req, method, path, query, body)
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception:
            _log.exception("failed to serve %s", req.path)
            try:
                self._send_empty(req, 500)
            except OSError:
                pass

    def _route(
        self,
        req: http.server.BaseHTTPRequestHandler,
        method: str,
        path: str,
        query: dict[str, list[str]],
        body: bytes,
    ) -> None:
        if path in (QUERY_DISPATCH_PATH, QUERY_GATEWAY_PATH):
            version = (query.get("version") or [""])[0]
            if version == self.config.version.tag:
                text = (
                    self._dispatch_response
                    if path == QUERY_DISPATCH_PATH
                    else self._gateway_response
                )
            else:
                text = self._fallback_response
            self._send_text(req, text)
            return
        if path == SHIELD_LOAD_CONFIG_PATH:
            self._send_text(req, sdk.SHIELD_CONFIG_JSON)
            return
        if path == LOGIN_BY_PASSWORD_PATH:
            self._handle_login_by_password(req, body)
            return
        if path == VERIFY_STOKEN_PATH:
            self._handle_verify_stoken(req, body)
            return
        if path == COMBO_GRANTER_PATH:
            self._handle_combo_granter(req, body)
            return
        if path.startswith(GAME_RES_PREFIX):
            self._handle_game_res(req, path)
            return
        if path == GM_HTML_PATH:
            self._send(req, 200, _GM_HTML.encode("utf-8"), "text/html; charset=utf-8")
            return
        if path == GM_API_STATUS_PATH:
            self._send_text(
                req,
                _compact_json(
                    {
                        "ok": True,
                        "version": self.config.version.tag,
                        "region": self.config.region_name,
                        "accounts": len(self.store.list_accounts()),
                        "players": len(self.store.list_player_summaries()),
                    }
                ),
            )
            return
        if path == GM_API_ACCOUNTS_PATH:
            accounts = [
                {"uid": a.uid, "username": a.username, "token_len": len(a.token)}
                for a in self.store.list_accounts()
            ]
            self._send_text(req, _compact_json({"accounts": accounts}))
            return
        if path == GM_API_PLAYERS_PATH:
            self._send_text(
                req,
                _compact_json({"players": self.store.list_player_summaries()}),
            )
            return
        match = re.fullmatch(r"/api/gm/players/(\d+)(/reset)?", path)
        if match:
            uid = int(match.group(1))
            if match.group(2):
                if method != "POST":
                    self._send_empty(req, 405)
                    return
                deleted = self.store.delete_player_data(uid)
                self._send_text(
                    req,
                    _compact_json({"ok": True, "deleted": deleted, "uid": uid}),
                )
                return
            detail = self.store.get_player_detail(uid)
            if detail is None:
                self._send_empty(req, 404)
                return
            self._send_text(req, _compact_json(detail))
            return
        self._send_empty(req, 404)

    @staticmethod
    def _parse_json(body: bytes) -> dict[str, Any] | None:
        try:
            value = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        return value if isinstance(value, dict) else None

    def _handle_login_by_password(self, req: http.server.BaseHTTPRequestHandler, body: bytes) -> None:
        request = self._parse_json(body)
        if request is None:
            self._send_empty(req, 400)
            return
        account_plain = crypto.decrypt_base64_block(request.get("account", ""))
        password_plain = crypto.decrypt_base64_block(request.get("password", ""))
        if account_plain is None or password_plain is None:
            _log.debug(
                "loginByPassword decrypt failed: account_ok=%s password_ok=%s",
                account_plain is not None,
                password_plain is not None,
            )
            self._send_empty(req, 400)
            return
        try:
            username = account_plain.decode("utf-8")
            password = password_plain.decode("utf-8")
        except UnicodeDecodeError:
            self._send_empty(req, 400)
            return
        _log.debug(
            "loginByPassword request: username=%r password_len=%d",
            username,
            len(password),
        )
        if not self.store.valid_username(username):
            self._send_empty(req, 400)
            return
        account = self.store.login_or_create(username, password)
        if account is None:
            _log.debug("loginByPassword rejected for username=%r", username)
            self._send_empty(req, 400)
            return
        _log.debug("loginByPassword ok: uid=%d", account.uid)
        self._send_text(req, _login_success_response(account))

    def _handle_verify_stoken(self, req: http.server.BaseHTTPRequestHandler, body: bytes) -> None:
        request = self._parse_json(body)
        if request is None:
            self._send_empty(req, 400)
            return
        try:
            uid = int(request.get("mid", ""))
        except (TypeError, ValueError):
            self._send_empty(req, 400)
            return
        stoken = request.get("stoken", "")
        if not isinstance(stoken, str):
            self._send_empty(req, 400)
            return
        account = self.store.verify_token(uid, stoken)
        if account is None:
            _log.debug("verifySToken failed: mid=%r stoken_len=%d", request.get("mid"), len(stoken))
            self._send_empty(req, 400)
            return
        _log.debug("verifySToken ok: uid=%d", uid)
        self._send_text(req, _login_success_response(account))

    def _handle_combo_granter(self, req: http.server.BaseHTTPRequestHandler, body: bytes) -> None:
        request = self._parse_json(body)
        if request is None or not isinstance(request.get("data"), str):
            self._send_empty(req, 400)
            return
        try:
            data = json.loads(request["data"])
        except json.JSONDecodeError:
            self._send_empty(req, 400)
            return
        if not isinstance(data, dict):
            self._send_empty(req, 400)
            return
        uid = str(data.get("uid", ""))
        token = str(data.get("token", ""))
        self._send_text(
            req,
            _compact_json(
                {
                    "retcode": 0,
                    "message": "OK",
                    "data": {
                        "account_type": 1,
                        "combo_id": uid,
                        "combo_token": token,
                        "data": {"guest": False},
                        "heartbeat": False,
                        "open_id": uid,
                    },
                }
            ),
        )

    def _handle_game_res(self, req: http.server.BaseHTTPRequestHandler, path: str) -> None:
        overlay = self.config.version.audio_overlay
        if overlay is None:
            self._send_empty(req, 404)
            return
        if path.endswith("/audio_version"):
            location = (
                f"{overlay.upstream_url_overlay}/{overlay.last_revision_overlayed}/"
                f"{overlay.directory_overlayed}/audio_version"
            )
            self._send_redirect(req, location)
            return
        if "Audio/" in path:
            audio_index = path.index("Audio/")
            file_path = path[audio_index:]
            rev_marker = path.find("output_")
            if rev_marker < 0:
                self._send_empty(req, 400)
                return
            remainder = path[rev_marker:]
            request_revision = remainder.split("/", 1)[0]
            if request_revision == overlay.base_revision_original:
                revision = overlay.base_revision_overlayed
            elif request_revision == overlay.last_revision_original:
                revision = overlay.last_revision_overlayed
            else:
                revision = request_revision
            location = (
                f"{overlay.upstream_url_overlay}/{revision}/"
                f"{overlay.directory_overlayed}/{file_path}"
            )
            self._send_redirect(req, location)
            return
        self._send_redirect(req, f"{overlay.upstream_url_prefix_original}{path}")


__all__ = [
    "COMBO_GRANTER_PATH",
    "ENDPOINTS",
    "GAME_RES_PREFIX",
    "HTTP_DEFAULT_ADDRESS",
    "HttpServer",
    "LOGIN_BY_PASSWORD_PATH",
    "QUERY_DISPATCH_PATH",
    "QUERY_GATEWAY_PATH",
    "SHIELD_LOAD_CONFIG_PATH",
    "VERIFY_STOKEN_PATH",
    "build_fallback_response",
    "build_query_dispatch_response",
    "build_query_gateway_response",
]

_GM_HTML = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>zeroline GM</title>
<style>
body{font-family:system-ui,"Segoe UI",sans-serif;background:#111417;color:#e6e6e6;margin:0;padding:24px}
h1{font-size:20px;margin:0 0 16px} h2{font-size:15px;margin:20px 0 8px;color:#9ad}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{border:1px solid #2a2f35;padding:6px 8px;text-align:left}
th{background:#1b2025;color:#9ad} button{background:#2b3a46;color:#dff;border:1px solid #3f5a6b;padding:4px 10px;border-radius:4px;cursor:pointer}
button:hover{background:#36505f} .muted{color:#8a949c;font-size:12px} pre{background:#161b20;padding:10px;border-radius:6px;overflow:auto;max-height:360px}
</style></head><body>
<h1>zeroline GM</h1>
<div class="muted" id="status">加载中...</div>
<h2>账号</h2><table id="accounts"><thead><tr><th>uid</th><th>username</th><th>token 长度</th></tr></thead><tbody></tbody></table>
<h2>玩家存档</h2><table id="players"><thead><tr><th>uid</th><th>角色</th><th>武器</th><th>驱动盘</th><th>主城分区</th><th>时间</th><th>楼层</th><th>队伍</th><th>更新时间</th><th>操作</th></tr></thead><tbody></tbody></table>
<h2>存档详情</h2><pre id="detail">点击“详情”查看</pre>
<script>
async function j(u,o){const r=await fetch(u,o);return r.ok?r.json():null}
async function load(){
 const s=await j('/api/gm/status');
 document.getElementById('status').textContent=s?`版本 ${s.version} · 区域 ${s.region} · 账号 ${s.accounts} · 玩家 ${s.players}`:'加载失败';
 const a=await j('/api/gm/accounts');
 document.querySelector('#accounts tbody').innerHTML=(a? a.accounts:[]).map(x=>`<tr><td>${x.uid}</td><td>${x.username}</td><td>${x.token_len}</td></tr>`).join('');
 const p=await j('/api/gm/players');
 document.querySelector('#players tbody').innerHTML=(p? p.players:[]).map(x=>`<tr><td>${x.uid}</td><td>${x.avatars??'-'}</td><td>${x.weapons??'-'}</td><td>${x.equipment??'-'}</td><td>${x.section??'-'}</td><td>${x.day??'-'}/${x.period??'-'}</td><td>${x.cur_floor_id??'-'}</td><td>${JSON.stringify(x.lineup??null)}</td><td>${x.updated_at??'-'}</td><td><button onclick="detail(${x.uid})">详情</button> <button onclick="reset(${x.uid})">重置存档</button></td></tr>`).join('');
}
async function detail(uid){const d=await j('/api/gm/players/'+uid);document.getElementById('detail').textContent=d?JSON.stringify(d.data,null,2):'不存在'}
async function reset(uid){if(!confirm('确认重置玩家 '+uid+' 的存档？下次登录将重新初始化。'))return;await fetch('/api/gm/players/'+uid+'/reset',{method:'POST'});load()}
load();
</script></body></html>
"""

ENDPOINTS: tuple[str, ...] = (
    QUERY_DISPATCH_PATH,
    QUERY_GATEWAY_PATH,
    SHIELD_LOAD_CONFIG_PATH,
    LOGIN_BY_PASSWORD_PATH,
    VERIFY_STOKEN_PATH,
    COMBO_GRANTER_PATH,
)

"""SQLite 持久层（账号 + 玩家数据）。"""

import json
import hashlib
import hmac
import secrets
import sqlite3
import string
import threading
import time
from dataclasses import dataclass
from pathlib import Path

DB_FILENAME = "zeroline.db"

_PBKDF2_ITERATIONS = 120_000
_SALT_BYTES = 16


@dataclass(frozen=True)
class Account:
    uid: int
    username: str
    token: str


def _validate_username(username: str) -> bool:
    if not 1 <= len(username) <= 15:
        return False
    return all(ch.isascii() and (ch.isalnum() or ch == "_") for ch in username)


def _hash_password(password: str) -> str:
    salt = secrets.token_bytes(_SALT_BYTES)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS
    )
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def _verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, iterations_text, salt_hex, digest_hex = encoded.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iterations_text)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except (ValueError, TypeError):
        return False
    actual = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, iterations
    )
    return hmac.compare_digest(actual, expected)


def _new_token() -> str:
    alphabet = string.ascii_lowercase
    return "".join(secrets.choice(alphabet) for _ in range(64))


class Store:
    """线程安全的 SQLite 存储入口；默认 <storage>/zeroline.db。"""

    DB_FILENAME = DB_FILENAME

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self.db_path), check_same_thread=False, timeout=30.0
        )
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._migrate()

    @classmethod
    def open(cls, storage_path: str | Path) -> "Store":
        path = Path(storage_path)
        path.mkdir(parents=True, exist_ok=True)
        return cls(path / cls.DB_FILENAME)

    def _migrate(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS accounts (
                uid INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                token TEXT NOT NULL,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS players (
                uid INTEGER PRIMARY KEY,
                data TEXT NOT NULL,
                updated_at INTEGER NOT NULL
            );
            """
        )
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    @staticmethod
    def valid_username(username: str) -> bool:
        return _validate_username(username)

    def login_or_create(self, username: str, password: str) -> Account | None:
        """校验或创建账号；密码错误返回 None。"""
        if not _validate_username(username):
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT uid, username, password_hash, token FROM accounts WHERE username = ?",
                (username,),
            ).fetchone()
            if row is not None:
                stored_hash = row["password_hash"]
                if stored_hash.startswith("zinni_"):
                    # 从 zinni 导入的账号（bcrypt 哈希不可直接校验）：
                    # 首次密码登录时以当前密码重设哈希，保留原 uid/token。
                    new_hash = _hash_password(password)
                    self._conn.execute(
                        "UPDATE accounts SET password_hash = ? WHERE uid = ?",
                        (new_hash, row["uid"]),
                    )
                    self._conn.commit()
                elif not _verify_password(password, stored_hash):
                    return None
                return Account(uid=row["uid"], username=row["username"], token=row["token"])
            token = _new_token()
            password_hash = _hash_password(password)
            now = int(time.time())
            try:
                cur = self._conn.execute(
                    "INSERT INTO accounts (username, password_hash, token, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    (username, password_hash, token, now),
                )
                self._conn.commit()
                uid = int(cur.lastrowid)
            except sqlite3.IntegrityError:
                self._conn.rollback()
                return self.login_or_create(username, password)
            return Account(uid=uid, username=username, token=token)

    def get_account(self, uid: int) -> Account | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT uid, username, token FROM accounts WHERE uid = ?", (uid,)
            ).fetchone()
            if row is None:
                return None
            return Account(uid=row["uid"], username=row["username"], token=row["token"])

    def get_account_by_username(self, username: str) -> Account | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT uid, username, token FROM accounts WHERE username = ?",
                (username,),
            ).fetchone()
            if row is None:
                return None
            return Account(uid=row["uid"], username=row["username"], token=row["token"])

    def verify_token(self, uid: int, token: str | bytes) -> Account | None:
        if isinstance(token, bytes):
            try:
                token = token.decode("utf-8")
            except UnicodeDecodeError:
                return None
        account = self.get_account(uid)
        if account is None:
            return None
        return account if hmac.compare_digest(account.token, token) else None

    def import_account(
        self,
        uid: int,
        username: str,
        token: str,
        password_hash: str = "zinni_imported",
    ) -> Account:
        """导入外部账号（如 zinni sdk_accounts.bin），保留 uid 与 token。"""
        with self._lock:
            now = int(time.time())
            existing = self._conn.execute(
                "SELECT uid FROM accounts WHERE uid = ?", (uid,)
            ).fetchone()
            if existing is not None:
                self._conn.execute(
                    "UPDATE accounts SET username = ?, password_hash = ?, token = ? "
                    "WHERE uid = ?",
                    (username, password_hash, token, uid),
                )
            else:
                # 若用户名被其他 uid 占用，先重命名冲突项
                self._conn.execute(
                    "UPDATE accounts SET username = ? WHERE username = ?",
                    (f"{username}__imported_{uid}", username),
                )
                self._conn.execute(
                    "INSERT INTO accounts (uid, username, password_hash, token, created_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (uid, username, password_hash, token, now),
                )
            self._conn.commit()
        return Account(uid=uid, username=username, token=token)

    # 玩家数据暂以 JSON 文本存储（P1 后期替换/扩展为完整 Storage 模型）
    def load_player_data(self, uid: int) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT data FROM players WHERE uid = ?", (uid,)
            ).fetchone()
            return None if row is None else row["data"]

    def save_player_data(self, uid: int, data: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO players (uid, data, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(uid) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at",
                (uid, data, int(time.time())),
            )
            self._conn.commit()

    def list_accounts(self) -> list[Account]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT uid, username, token FROM accounts ORDER BY uid"
            ).fetchall()
            return [
                Account(uid=row["uid"], username=row["username"], token=row["token"])
                for row in rows
            ]

    def list_player_summaries(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT uid, data, updated_at FROM players ORDER BY uid"
            ).fetchall()
        result = []
        for row in rows:
            summary: dict = {"uid": row["uid"], "updated_at": row["updated_at"]}
            try:
                data = json.loads(row["data"])
                summary.update(
                    {
                        "avatars": len(data.get("avatars", [])),
                        "weapons": len(data.get("weapons", [])),
                        "equipment": len(data.get("equipment", [])),
                        "section": data.get("main_city", {}).get("section"),
                        "day": data.get("time", {}).get("day"),
                        "period": data.get("time", {}).get("period"),
                        "cur_floor_id": data.get("big_scene", {}).get("cur_floor_id"),
                        "lineup": data.get("big_scene", {}).get("lineup_avatars"),
                    }
                )
            except (ValueError, TypeError):
                summary["error"] = "invalid stored json"
            result.append(summary)
        return result

    def get_player_detail(self, uid: int) -> dict | None:
        raw = self.load_player_data(uid)
        if raw is None:
            return None
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        return {"uid": uid, "data": data, "raw_size": len(raw)}

    def delete_player_data(self, uid: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM players WHERE uid = ?", (uid,))
            self._conn.commit()
            return cur.rowcount > 0


__all__ = ["Account", "DB_FILENAME", "Store"]

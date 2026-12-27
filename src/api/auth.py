"""Authentication, sessions, CSRF and roles.

``PasswordFileProvider`` checks e-mail + password against a users file with argon2 hashes.
Swap it for an OIDC provider by implementing ``AuthProvider`` and setting ``AUTH_PROVIDER``.
Sessions are server-side (SQLite); the browser only holds a random id in an HttpOnly cookie.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sqlite3
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Literal, Protocol

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request

from src.api.config import get_settings
from src.api.storage import data_path

# compliance, risk and it each sign one leg of Gate 2; viewer only reads. None of them ranks
# as an analyst, so they gain no upload, run or decision rights.
Role = Literal["analyst", "approver", "admin", "compliance", "risk", "it", "viewer"]
ROLE_RANK = {
    "viewer": 0,
    "compliance": 0,
    "risk": 0,
    "it": 0,
    "analyst": 1,
    "approver": 2,
    "admin": 3,
}
SESSION_COOKIE = "cc_session"
CSRF_COOKIE = "cc_csrf"
CSRF_HEADER = "x-csrf-token"

_hasher = PasswordHasher()
_DUMMY_HASH = _hasher.hash("dummy-password-for-timing")


@dataclass(frozen=True)
class User:
    id: str
    email: str
    name: str
    role: Role

    def can(self, need: Role) -> bool:
        if self.role == "admin":
            return True
        if need == "approver":
            return self.role == "approver"
        return ROLE_RANK[self.role] >= ROLE_RANK[need]


class AuthProvider(Protocol):
    def authenticate(self, email: str, password: str) -> User | None: ...
    def get(self, user_id: str) -> User | None: ...


class PasswordFileProvider:
    """users.json: {"users": [{"id","email","name","role","password_hash"}]}"""

    def __init__(self) -> None:
        self._cache: tuple[float, dict[str, dict]] | None = None

    def _users(self) -> dict[str, dict]:
        path = get_settings().resolved_users_file
        try:
            mtime = path.stat().st_mtime
        except OSError:
            return {}
        if self._cache and self._cache[0] == mtime:
            return self._cache[1]
        data = json.loads(path.read_text(encoding="utf-8"))
        users = {u["email"].strip().lower(): u for u in data.get("users", [])}
        self._cache = (mtime, users)
        return users

    @staticmethod
    def _to_user(u: dict) -> User:
        role = u.get("role", "analyst")
        if role not in ROLE_RANK:
            role = "analyst"
        return User(id=u["id"], email=u["email"], name=u.get("name") or u["email"], role=role)

    def authenticate(self, email: str, password: str) -> User | None:
        from src.db.connection import is_postgres
        if is_postgres():
            from src.db.stores import get_stores
            u = get_stores().auth.get_user_by_email(email)
        else:
            u = self._users().get(email.strip().lower())
        try:
            if u is None:
                _hasher.verify(_DUMMY_HASH, password + "x")  # constant-ish timing
                return None
            _hasher.verify(u["password_hash"], password)
        except (VerificationError, InvalidHashError):
            return None
        return self._to_user(u)

    def get(self, user_id: str) -> User | None:
        from src.db.connection import is_postgres
        if is_postgres():
            from src.db.stores import get_stores
            u = get_stores().auth.get_user_by_id(user_id)
            return self._to_user(u) if u else None
        for u in self._users().values():
            if u["id"] == user_id:
                return self._to_user(u)
        return None


PROVIDER: AuthProvider = PasswordFileProvider()


def hash_password(pw: str) -> str:
    return _hasher.hash(pw)


# --------------------------------------------------------------------------- sessions

_db_lock = threading.Lock()
_secret_cache: str | None = None


def _secret() -> str:
    global _secret_cache
    s = get_settings().session_secret
    if s:
        return s
    if _secret_cache is None:
        _secret_cache = secrets.token_hex(32)
    return _secret_cache


def _db() -> sqlite3.Connection:
    p = data_path("sessions.sqlite3")
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p, timeout=5, check_same_thread=False)
    con.execute(
        "CREATE TABLE IF NOT EXISTS sessions (sid_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, "
        "csrf TEXT NOT NULL, created REAL NOT NULL, expires REAL NOT NULL)"
    )
    return con


def _h(sid: str) -> str:
    return hmac.new(_secret().encode(), sid.encode(), hashlib.sha256).hexdigest()


def create_session(user: User) -> tuple[str, str]:
    sid = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(24)
    ttl = get_settings().session_ttl_minutes * 60
    now = time.time()
    from src.db.connection import is_postgres
    if is_postgres():
        from src.db.stores import get_stores
        get_stores().auth.create_session(_h(sid), user.id, csrf, now, now + ttl)
        return sid, csrf
    with _db_lock:
        con = _db()
        con.execute("DELETE FROM sessions WHERE expires < ?", (now,))
        con.execute(
            "INSERT INTO sessions VALUES (?,?,?,?,?)",
            (_h(sid), user.id, csrf, now, now + ttl),
        )
        con.commit()
        con.close()
    return sid, csrf


def drop_session(sid: str | None) -> None:
    if not sid:
        return
    from src.db.connection import is_postgres
    if is_postgres():
        from src.db.stores import get_stores
        get_stores().auth.delete_session(_h(sid))
        return
    with _db_lock:
        con = _db()
        con.execute("DELETE FROM sessions WHERE sid_hash = ?", (_h(sid),))
        con.commit()
        con.close()


def _lookup(sid: str) -> tuple[str, str] | None:
    from src.db.connection import is_postgres
    if is_postgres():
        from src.db.stores import get_stores
        row = get_stores().auth.get_session(_h(sid))
    else:
        with _db_lock:
            con = _db()
            row = con.execute(
                "SELECT user_id, csrf, expires FROM sessions WHERE sid_hash = ?", (_h(sid),)
            ).fetchone()
            con.close()
    if not row or row[2] < time.time():
        return None
    return row[0], row[1]


@dataclass(frozen=True)
class SessionCtx:
    user: User
    csrf: str


def current_session(request: Request) -> SessionCtx:
    sid = request.cookies.get(SESSION_COOKIE)
    found = _lookup(sid) if sid else None
    if not found:
        raise HTTPException(401, detail={"code": "signed_out", "message": "Please sign in."})
    user = PROVIDER.get(found[0])
    if user is None:
        raise HTTPException(401, detail={"code": "signed_out", "message": "Please sign in."})
    request.state.user_id = user.id
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        sent = request.headers.get(CSRF_HEADER, "")
        if not sent or not hmac.compare_digest(sent, found[1]):
            raise HTTPException(
                403,
                detail={"code": "csrf", "message": "Your session check failed. Refresh the page."},
            )
    return SessionCtx(user=user, csrf=found[1])


def require(role: Role):
    def _dep(ctx: SessionCtx = Depends(current_session)) -> SessionCtx:  # noqa: B008 (FastAPI dependency)
        if not ctx.user.can(role):
            raise HTTPException(
                403, detail={"code": "forbidden", "message": "Your role does not allow this."}
            )
        return ctx

    return _dep


# --------------------------------------------------------------------------- rate limiting


class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, per_minute: int) -> bool:
        now = time.time()
        with self._lock:
            q = self._hits[key]
            while q and q[0] < now - 60:
                q.popleft()
            if len(q) >= per_minute:
                return False
            q.append(now)
            return True


LIMITER = RateLimiter()


_USER_NAMES_TTL_S = 60.0
_user_names_cache: tuple[float, dict[str, str]] | None = None
_user_names_lock = threading.Lock()


def user_names() -> dict[str, str]:
    """Each account's name by its id, to show a person instead of an id."""
    global _user_names_cache
    from src.db.connection import is_postgres

    if is_postgres():
        now = time.monotonic()
        with _user_names_lock:
            if _user_names_cache and (now - _user_names_cache[0]) < _USER_NAMES_TTL_S:
                return dict(_user_names_cache[1])
        out: dict[str, str] = {}
        try:
            from src.db.stores import get_stores

            for u in get_stores().auth.list_users():
                out[u["id"]] = u.get("name") or u["email"]
        except Exception:
            return dict(_user_names_cache[1]) if _user_names_cache else {}
        with _user_names_lock:
            _user_names_cache = (now, out)
        return dict(out)

    out = {}
    try:
        data = json.loads(get_settings().resolved_users_file.read_text(encoding="utf-8"))
        for u in data.get("users", []):
            out[u["id"]] = u.get("name") or u["email"]
    except (OSError, json.JSONDecodeError, KeyError):
        pass
    return out

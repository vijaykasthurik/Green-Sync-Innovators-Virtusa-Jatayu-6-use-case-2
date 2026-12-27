"""File / SQLite storage backends wrapping today's existing modules verbatim."""

from __future__ import annotations

import json
import math
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from src.api import audit_reader
from src.api.config import get_settings
from src.api.storage import ChainedLog, RunPaths, data_path, lock_for, read_json, write_json_atomic
from src.audit.c6 import AuditEvent, AuditLog


class FileRunStore:
    def get_job(self, run_id: str) -> dict[str, Any] | None:
        try:
            return read_json(RunPaths(run_id).job)
        except ValueError:
            return None

    def save_job(self, job: dict[str, Any]) -> None:
        write_json_atomic(RunPaths(job["run_id"]).job, job)

    def list_jobs(self) -> list[dict[str, Any]]:
        root = get_settings().runs_dir
        if not root.is_dir():
            return []
        out: list[dict[str, Any]] = []
        for d in root.iterdir():
            if d.is_dir() and d.name.startswith("r-"):
                j = read_json(d / "job.json")
                if j:
                    out.append(j)
        out.sort(key=lambda j: j.get("created_at", ""), reverse=True)
        return out

    def list_non_terminal_jobs(self) -> list[dict[str, Any]]:
        non_terminal = {"queued", "starting", "running"}
        return [j for j in self.list_jobs() if j.get("status") in non_terminal]

    def get_artifact(self, run_id: str) -> dict[str, Any] | None:
        try:
            p = RunPaths(run_id).artifact
            return json.loads(p.read_text(encoding="utf-8"))
        except (ValueError, OSError, json.JSONDecodeError):
            return None

    def put_artifact(self, run_id: str, artifact: dict[str, Any]) -> None:
        write_json_atomic(RunPaths(run_id).artifact, artifact)

    def read_events(self, run_id: str, after: int = 0) -> list[dict[str, Any]]:
        path = RunPaths(run_id).events
        if not path.exists():
            return []
        out: list[dict[str, Any]] = []
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    break
                if ev.get("seq", 0) > after:
                    out.append(ev)
        return out

    def append_events(
        self,
        job: dict[str, Any],
        events: list[dict[str, Any]],
        ts: list[str] | None = None,
    ) -> None:
        if not events:
            return
        from datetime import UTC, datetime

        paths = RunPaths(job["run_id"])
        with lock_for(f"events:{job['run_id']}"):
            seq = int(job.get("events_seq", 0))
            lines = []
            for i, ev in enumerate(events):
                seq += 1
                rec = {
                    "seq": seq,
                    "ts": (ts[i] if ts else None) or datetime.now(UTC).isoformat(),
                    **ev,
                }
                lines.append(json.dumps(rec, default=str))
            paths.root.mkdir(parents=True, exist_ok=True)
            with paths.events.open("a", encoding="utf-8") as fh:
                fh.write("\n".join(lines) + "\n")
            job["events_seq"] = seq


class FileAuditStore:
    """Wraps a run's SQLite C6 AuditLog."""

    def __init__(self, db_path: Path | None = None) -> None:
        self._db_path = db_path

    def _resolve_db(self, trace_id: str | None = None) -> Path | None:
        if self._db_path is not None:
            return self._db_path
        if trace_id and trace_id.startswith("r-"):
            try:
                return RunPaths(trace_id).audit_db()
            except ValueError:
                return None
        return None

    def append(self, event: AuditEvent) -> str:
        db = self._resolve_db(event.trace_id)
        if db is None:
            raise ValueError("FileAuditStore requires db_path")
        log = AuditLog(db_path=db)
        try:
            return log.append(event)
        finally:
            log.close()

    def list_events(
        self, trace_id: str | None = None, after_seq: int = 0, limit: int = 1_000_000
    ) -> list[dict[str, Any]]:
        db = self._resolve_db(trace_id)
        if db is None or not db.is_file():
            return []
        return audit_reader.read_events(db, after_seq=after_seq, limit=limit)

    def verify_chain(self, trace_id: str | None = None) -> dict[str, Any]:
        db = self._resolve_db(trace_id)
        if db is None or not db.is_file():
            return {
                "verified": False,
                "event_count": 0,
                "break_at_seq": None,
                "break_reason": "Audit database missing.",
            }
        return audit_reader.verify(db)


class FileAuthStore:
    """Wraps users.json, sessions.sqlite3, and user_actions.jsonl."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cache: tuple[float, dict[str, dict[str, Any]]] | None = None

    def _users(self) -> dict[str, dict[str, Any]]:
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

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        return self._users().get(email.strip().lower())

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        for u in self._users().values():
            if u.get("id") == user_id:
                return u
        return None

    def list_users(self) -> list[dict[str, Any]]:
        path = get_settings().resolved_users_file
        if not path.is_file():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        return list(data.get("users", []))

    def create_user(self, user: dict[str, Any]) -> dict[str, Any]:
        email = str(user.get("email", "")).strip().lower()
        if not email:
            raise ValueError("email is required")
        with self._lock:
            path = get_settings().resolved_users_file
            data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"users": []}
            users = list(data.get("users", []))
            if any(str(u.get("email", "")).strip().lower() == email for u in users):
                raise ValueError(f"user already exists: {user['email']}")
            users.append(dict(user))
            data["users"] = users
            write_json_atomic(path, data)
            self._cache = None
        return dict(user)

    def update_password(self, email: str, password_hash: str) -> dict[str, Any] | None:
        key = email.strip().lower()
        with self._lock:
            path = get_settings().resolved_users_file
            if not path.is_file():
                return None
            data = json.loads(path.read_text(encoding="utf-8"))
            users = list(data.get("users", []))
            updated: dict[str, Any] | None = None
            for u in users:
                if str(u.get("email", "")).strip().lower() == key:
                    u["password_hash"] = password_hash
                    updated = dict(u)
                    break
            if updated is None:
                return None
            data["users"] = users
            write_json_atomic(path, data)
            self._cache = None
        return updated

    def _db(self) -> sqlite3.Connection:
        p = data_path("sessions.sqlite3")
        p.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(p, timeout=5, check_same_thread=False)
        con.execute(
            "CREATE TABLE IF NOT EXISTS sessions (sid_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, "  # noqa: E501
            "csrf TEXT NOT NULL, created REAL NOT NULL, expires REAL NOT NULL)"
        )
        return con

    def create_session(
        self, sid_hash: str, user_id: str, csrf: str, created: float, expires: float
    ) -> None:
        with self._lock:
            con = self._db()
            con.execute("DELETE FROM sessions WHERE expires < ?", (time.time(),))
            con.execute(
                "INSERT INTO sessions VALUES (?,?,?,?,?)",
                (sid_hash, user_id, csrf, created, expires),
            )
            con.commit()
            con.close()

    def get_session(self, sid_hash: str) -> tuple[str, str, float] | None:
        with self._lock:
            con = self._db()
            row = con.execute(
                "SELECT user_id, csrf, expires FROM sessions WHERE sid_hash = ?", (sid_hash,)
            ).fetchone()
            con.close()
        return (row[0], row[1], float(row[2])) if row else None

    def delete_session(self, sid_hash: str) -> None:
        with self._lock:
            con = self._db()
            con.execute("DELETE FROM sessions WHERE sid_hash = ?", (sid_hash,))
            con.commit()
            con.close()

    def delete_user_sessions(self, user_id: str) -> int:
        with self._lock:
            con = self._db()
            cur = con.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
            con.commit()
            deleted = int(cur.rowcount or 0)
            con.close()
        return deleted

    def append_user_action(self, record: dict[str, Any]) -> dict[str, Any]:
        return ChainedLog(data_path("user_actions.jsonl")).append(record)

    def list_user_actions(self, run_id: str | None = None) -> list[dict[str, Any]]:
        rows = list(ChainedLog(data_path("user_actions.jsonl")).iter_raw())
        if run_id is None:
            return rows
        return [r for r in rows if r.get("run_id") == run_id]


class FileEmbeddingStore:
    """In-memory cosine fallback backed by an optional JSON cache dict."""

    def __init__(self) -> None:
        self._items: dict[tuple[str, str, str, str], dict[str, Any]] = {}

    def get_cached(self, text_hash: str, model_alias: str) -> list[float] | None:
        for (_, _, th, ma), rec in self._items.items():
            if th == text_hash and ma == model_alias:
                return rec["embedding"]
        return None

    def upsert(
        self,
        source_type: str,
        source_id: str,
        text_hash: str,
        embedding: list[float],
        model_alias: str,
    ) -> None:
        self._items[(source_type, source_id, text_hash, model_alias)] = {
            "source_type": source_type,
            "source_id": source_id,
            "text_hash": text_hash,
            "embedding": list(embedding),
            "model_alias": model_alias,
        }

    def search_cosine(
        self,
        query_vec: list[float],
        *,
        model_alias: str,
        source_type: str | None = None,
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        qn = math.sqrt(sum(x * x for x in query_vec)) or 1.0
        scored: list[dict[str, Any]] = []
        for rec in self._items.values():
            if rec["model_alias"] != model_alias:
                continue
            if source_type and rec["source_type"] != source_type:
                continue
            v = rec["embedding"]
            vn = math.sqrt(sum(x * x for x in v)) or 1.0
            sim = sum(a * b for a, b in zip(query_vec, v, strict=False)) / (qn * vn)
            scored.append({**rec, "score": float(sim)})
        scored.sort(key=lambda r: r["score"], reverse=True)
        return scored[:top_k]

import hashlib
import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from config.settings import settings
from src.audit.alias import alias_names


class AuditEvent(BaseModel):
    trace_id: str
    span_id: str | None = None
    actor: str  # e.g. "A1", "C1", "human:compliance", "watchdog"
    action: str  # e.g. "extract", "grounding_check", "decision_1"
    outcome: str  # e.g. "ok", "rejected", "escalated", "accepted"
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def _compute_hash(prev_hash: str, event: AuditEvent) -> str:
    body = {
        "prev_event_hash": prev_hash,
        "trace_id": event.trace_id,
        "span_id": event.span_id,
        "actor": event.actor,
        "action": event.action,
        "outcome": event.outcome,
        "payload": event.payload,
        "created_at": event.created_at.isoformat(),
    }
    return hashlib.sha256(_canonical_json(body).encode("utf-8")).hexdigest()


def _sqlite_path_from_url(url: str) -> str:
    if url.startswith("sqlite:///"):
        return url[len("sqlite:///") :]
    return url


class AuditLog:
    """Append-only, SHA-256 hash-chained C6 audit log.

    Note on SQLite vs Postgres: SQLite does not support per-user GRANT/REVOKE
    UPDATE/DELETE privileges. We enforce append-only at the database layer via
    BEFORE UPDATE and BEFORE DELETE triggers (RAISE(ABORT, ...)). In production
    Postgres, this is complemented by revoking UPDATE and DELETE on the table.
    """

    GENESIS_HASH = "GENESIS"

    def __init__(self, db_path: str | Path | None = None) -> None:
        raw_path = (
            str(db_path) if db_path is not None else _sqlite_path_from_url(settings.database_url)
        )
        if raw_path != ":memory:":
            Path(raw_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(raw_path, check_same_thread=False)
        self._lock = threading.Lock()
        self._init_schema()

    def _init_schema(self) -> None:
        cur = self._conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS audit_events (
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                trace_id TEXT NOT NULL,
                span_id TEXT,
                actor TEXT NOT NULL,
                action TEXT NOT NULL,
                outcome TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                prev_event_hash TEXT NOT NULL,
                event_hash TEXT NOT NULL
            );

            CREATE TRIGGER IF NOT EXISTS trg_audit_no_update
            BEFORE UPDATE ON audit_events
            BEGIN
                SELECT RAISE(ABORT, 'C6 audit_events is append-only: UPDATE forbidden');
            END;

            CREATE TRIGGER IF NOT EXISTS trg_audit_no_delete
            BEFORE DELETE ON audit_events
            BEGIN
                SELECT RAISE(ABORT, 'C6 audit_events is append-only: DELETE forbidden');
            END;
            """
        )
        self._conn.commit()

    def append(self, event: AuditEvent) -> str:
        """Append an event chained to the previous event's hash. Returns this event's hash."""
        # Names are replaced before hashing, so the chain covers exactly what is stored.
        event = event.model_copy(update={"payload": alias_names(event.payload)})
        with self._lock:
            cur = self._conn.cursor()
            row = cur.execute(
                "SELECT event_hash FROM audit_events ORDER BY seq DESC LIMIT 1"
            ).fetchone()
            prev_hash = row[0] if row else self.GENESIS_HASH
            event_hash = _compute_hash(prev_hash, event)

            cur.execute(
                """
                INSERT INTO audit_events (
                    trace_id, span_id, actor, action, outcome,
                    payload_json, created_at, prev_event_hash, event_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.trace_id,
                    event.span_id,
                    event.actor,
                    event.action,
                    event.outcome,
                    _canonical_json(event.payload),
                    event.created_at.isoformat(),
                    prev_hash,
                    event_hash,
                ),
            )
            self._conn.commit()
            return event_hash

    def list_events(self, trace_id: str | None = None) -> list[dict[str, Any]]:
        cur = self._conn.cursor()
        if trace_id:
            rows = cur.execute(
                "SELECT seq, trace_id, span_id, actor, action, outcome, payload_json, "
                "created_at, prev_event_hash, event_hash "
                "FROM audit_events WHERE trace_id = ? ORDER BY seq ASC",
                (trace_id,),
            ).fetchall()
        else:
            rows = cur.execute(
                "SELECT seq, trace_id, span_id, actor, action, outcome, payload_json, "
                "created_at, prev_event_hash, event_hash "
                "FROM audit_events ORDER BY seq ASC"
            ).fetchall()
        return [
            {
                "seq": r[0],
                "trace_id": r[1],
                "span_id": r[2],
                "actor": r[3],
                "action": r[4],
                "outcome": r[5],
                "payload": json.loads(r[6]),
                "created_at": r[7],
                "prev_event_hash": r[8],
                "event_hash": r[9],
            }
            for r in rows
        ]

    def verify_chain(self) -> bool:
        """Verify every event's hash and prev_event_hash linkage from genesis."""
        cur = self._conn.cursor()
        rows = cur.execute(
            "SELECT seq, trace_id, span_id, actor, action, outcome, payload_json, "
            "created_at, prev_event_hash, event_hash "
            "FROM audit_events ORDER BY seq ASC"
        ).fetchall()

        expected_prev = self.GENESIS_HASH
        for r in rows:
            if r[8] != expected_prev:
                return False
            try:
                payload = json.loads(r[6])
                created_at = datetime.fromisoformat(r[7])
            except Exception:
                return False
            ev = AuditEvent(
                trace_id=r[1],
                span_id=r[2],
                actor=r[3],
                action=r[4],
                outcome=r[5],
                payload=payload,
                created_at=created_at,
            )
            recomputed = _compute_hash(expected_prev, ev)
            if recomputed != r[9]:
                return False
            expected_prev = r[9]
        return True

    def close(self) -> None:
        self._conn.close()

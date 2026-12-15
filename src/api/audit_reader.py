"""Read-only access to a run's C6 audit database (written by the backend worker)."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from src.audit.c6 import AuditEvent, AuditLog, _compute_hash

_COLS = (
    "seq, trace_id, span_id, actor, action, outcome, payload_json, created_at, "
    "prev_event_hash, event_hash"
)


def _connect_ro(db: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True, timeout=5)


def read_events(db: Path, after_seq: int = 0, limit: int = 5000) -> list[dict[str, Any]]:
    try:
        con = _connect_ro(db)
    except sqlite3.Error:
        return []
    try:
        rows = con.execute(
            f"SELECT {_COLS} FROM audit_events WHERE seq > ? ORDER BY seq ASC LIMIT ?",
            (after_seq, limit),
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        con.close()
    out = []
    for r in rows:
        try:
            payload = json.loads(r[6])
        except json.JSONDecodeError:
            payload = {}
        out.append(
            {
                "seq": r[0],
                "trace_id": r[1],
                "span_id": r[2],
                "actor": r[3],
                "action": r[4],
                "outcome": r[5],
                "payload": payload,
                "created_at": r[7],
                "prev_event_hash": r[8],
                "event_hash": r[9],
            }
        )
    return out


def verify(db: Path) -> dict[str, Any]:
    """Verify with the backend's own ``AuditLog.verify_chain``; locate the break if it fails.

    The break point is found by recomputing each row with the backend's own ``_compute_hash``.
    """
    log = AuditLog(db_path=db)
    try:
        ok = log.verify_chain()
    finally:
        log.close()
    events = read_events(db, 0, limit=1_000_000)
    result: dict[str, Any] = {
        "verified": ok,
        "event_count": len(events),
        "break_at_seq": None,
        "break_reason": None,
    }
    if ok:
        return result
    expected_prev = AuditLog.GENESIS_HASH
    for e in events:
        if e["prev_event_hash"] != expected_prev:
            result["break_at_seq"] = e["seq"]
            result["break_reason"] = "This entry does not point to the entry before it."
            return result
        ev = AuditEvent(
            trace_id=e["trace_id"],
            span_id=e["span_id"],
            actor=e["actor"],
            action=e["action"],
            outcome=e["outcome"],
            payload=e["payload"],
            created_at=datetime.fromisoformat(e["created_at"]),
        )
        if _compute_hash(expected_prev, ev) != e["event_hash"]:
            result["break_at_seq"] = e["seq"]
            result["break_reason"] = "This entry's content does not match its seal."
            return result
        expected_prev = e["event_hash"]
    return result

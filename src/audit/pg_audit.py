"""Postgres-backed C6 AuditLog sharing the ``audit_events`` table (per-trace hash chains)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from src.audit.alias import alias_names
from src.audit.c6 import AuditEvent, AuditLog, _canonical_json, _compute_hash
from src.db.connection import connect_postgres_with_retry, is_postgres, normalize_pg_url
from src.db.stores.pg_backend import PgAuditStore


def _append_on_con(con: Any, event: AuditEvent) -> str:
    """Append an event onto an already-open Postgres transaction connection."""
    event = event.model_copy(update={"payload": alias_names(event.payload)})
    con.execute(
        "SELECT pg_advisory_xact_lock(hashtext(%s))",
        (f"audit_events:{event.trace_id}",),
    )
    row = con.execute(
        "SELECT event_hash, COALESCE(chain_seq, 0) FROM audit_events "
        "WHERE trace_id = %s ORDER BY seq DESC LIMIT 1",
        (event.trace_id,),
    ).fetchone()
    if isinstance(row, dict):
        prev_hash = row["event_hash"]
        next_chain_seq = int(row["coalesce"]) + 1
    else:
        prev_hash = row[0] if row else AuditLog.GENESIS_HASH
        next_chain_seq = (int(row[1]) + 1) if row else 1
    event_hash = _compute_hash(prev_hash, event)
    con.execute(
        """
        INSERT INTO audit_events (
          trace_id, span_id, actor, action, outcome,
          payload_json, created_at, prev_event_hash, event_hash, chain_seq
        ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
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
            next_chain_seq,
        ),
    )
    return event_hash


class PgAuditLog(AuditLog):
    """Drop-in Postgres replacement for ``AuditLog`` scoped to one ``trace_id``."""

    def __init__(self, url: str, trace_id: str | None = None) -> None:
        self._url = normalize_pg_url(url)
        self._trace_id = trace_id
        self._store = PgAuditStore(self._url)

    def append(self, event: AuditEvent) -> str:
        return self._store.append(event)

    def list_events(self, trace_id: str | None = None) -> list[dict[str, Any]]:
        tid = trace_id if trace_id is not None else self._trace_id
        return self._store.list_events(trace_id=tid)

    def verify_chain(self) -> bool:
        if self._trace_id is not None:
            return bool(self._store.verify_chain(trace_id=self._trace_id)["verified"])
        with connect_postgres_with_retry(self._url) as con:
            rows = con.execute("SELECT DISTINCT trace_id FROM audit_events ORDER BY 1").fetchall()
            tids = [r[0] for r in rows]
        return all(bool(self._store.verify_chain(trace_id=t)["verified"]) for t in tids)

    def close(self) -> None:
        return None


def open_audit_log(db_path: str | Path, *, trace_id: str | None = None) -> AuditLog:
    """Return ``PgAuditLog`` when ``DATABASE_URL`` is Postgres, otherwise SQLite ``AuditLog``."""
    raw = os.environ.get("DATABASE_URL", "")
    if is_postgres(raw):
        return PgAuditLog(raw, trace_id=trace_id)
    return AuditLog(db_path=db_path)


def _row_payload(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw)
    except Exception:
        return {}

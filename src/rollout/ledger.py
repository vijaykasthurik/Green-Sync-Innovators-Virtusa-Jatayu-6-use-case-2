"""One append-only database for everything between a draft and a live rule.

It extends the existing C6 ``AuditLog`` rather than adding a second kind of audit. Each record
is written on the audit log's own connection, so the record and its audit event commit
together or not at all. The rule's status and share are NOT here: those belong to the rule store.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.audit.c6 import AuditEvent, AuditLog

_SCHEMA_VERSION = 1  # raise when _TABLES changes
_TABLES = {
    "scorings": """
        id INTEGER PRIMARY KEY AUTOINCREMENT, rule_id TEXT NOT NULL, version INTEGER NOT NULL,
        body TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL""",
    "gate2_signatures": """
        id INTEGER PRIMARY KEY AUTOINCREMENT, rule_id TEXT NOT NULL, version INTEGER NOT NULL,
        leg TEXT NOT NULL CHECK (leg IN ('compliance','risk','it')),
        decision TEXT NOT NULL CHECK (decision IN ('approve','reject')),
        reason TEXT NOT NULL, destination TEXT
          CHECK (destination IS NULL OR destination IN ('authoring','extraction','closed')),
        actor TEXT NOT NULL, actor_name TEXT NOT NULL, signed_at TEXT NOT NULL,
        UNIQUE (rule_id, version, leg), UNIQUE (rule_id, version, actor)""",
    "shadow_evaluations": """
        id INTEGER PRIMARY KEY AUTOINCREMENT, rule_id TEXT NOT NULL, version INTEGER NOT NULL,
        live_version INTEGER NOT NULL, application_id TEXT NOT NULL,
        live_effect TEXT NOT NULL, shadow_effect TEXT NOT NULL, reason TEXT NOT NULL,
        in_band INTEGER NOT NULL, application TEXT NOT NULL, evaluated_at TEXT NOT NULL""",
    "served_decisions": """
        id INTEGER PRIMARY KEY AUTOINCREMENT, rule_id TEXT NOT NULL, version INTEGER NOT NULL,
        live_version INTEGER NOT NULL, subject TEXT NOT NULL, outcome TEXT NOT NULL,
        effect TEXT NOT NULL, other_version INTEGER, other_effect TEXT,
        application TEXT NOT NULL, decided_at TEXT NOT NULL""",
}


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def trace_of(rule_id: str) -> str:
    return f"rule:{rule_id}"


class Ledger(AuditLog):
    def __init__(self, db_path: str | Path) -> None:
        super().__init__(db_path)
        self.db_path = str(db_path)
        self._lock = threading.RLock()
        self._conn.execute("PRAGMA busy_timeout = 5000")
        if self._conn.execute("PRAGMA user_version").fetchone()[0] < _SCHEMA_VERSION:
            self._create_tables()

    def _create_tables(self) -> None:
        for name, columns in _TABLES.items():
            self._conn.execute(f"CREATE TABLE IF NOT EXISTS {name} ({columns})")
            for op in ("UPDATE", "DELETE"):
                self._conn.execute(
                    f"CREATE TRIGGER IF NOT EXISTS {name}_no_{op.lower()} BEFORE {op} ON {name} "
                    f"BEGIN SELECT RAISE(ABORT, '{name} is append-only'); END"
                )
        self._conn.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")
        self._conn.commit()

    def write(
        self,
        event: AuditEvent,
        table: str | None = None,
        row: dict[str, Any] | None = None,
        *,
        check: Callable[[], None] | None = None,
    ) -> None:
        """Append an audit event, and optionally one row, in a single transaction.

        The write lock is taken first, so ``check`` (and the audit log's read of the previous
        hash) sees a state nobody else can change before the commit.
        """
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                if check:
                    check()
                if table is not None and row is not None:
                    self._insert(table, row)
                self.append(event)  # commits
            except BaseException:
                self._conn.rollback()
                raise

    def record(self, table: str, row: dict[str, Any]) -> None:
        """Insert one traffic row. Traffic is not an action by a person, so it is not audited."""
        with self._lock:
            try:
                self._insert(table, row)
                self._conn.commit()
            except BaseException:
                self._conn.rollback()
                raise

    def _insert(self, table: str, row: dict[str, Any]) -> None:
        if table not in _TABLES:
            raise ValueError(f"Unknown table: {table}")
        names, marks = ", ".join(row), ", ".join("?" * len(row))
        self._conn.execute(f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(row.values()))

    def rows(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self._lock:
            cur = self._conn.execute(sql, params)
            names = [c[0] for c in cur.description]
            return [dict(zip(names, r, strict=True)) for r in cur.fetchall()]

    def count(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        with self._lock:
            return int(self._conn.execute(sql, params).fetchone()[0] or 0)


def event(
    rule_id: str, version: int, action: str, outcome: str, actor: str, **payload: Any
) -> AuditEvent:
    return AuditEvent(
        trace_id=trace_of(rule_id),
        span_id=f"{rule_id}@{version}",
        actor=actor,
        action=action,
        outcome=outcome,
        payload=payload,
    )


def dumps(value: Any) -> str:
    return json.dumps(value, sort_keys=True, default=str)

"""Issue store reusing src.api.storage.ChainedLog for append-only hash-chained evidence.

Nothing in this package ever triggers a rollback automatically. A critical issue
only sets ``armed=True`` on the admin read view and makes ``has_open_critical``
return ``(True, issue_id)``.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.api.storage import ChainedLog
from src.audit.c6 import AuditEvent, AuditLog
from src.issues.models import (
    ACTION_TO_STATUS,
    Issue,
    IssueAction,
    IssueCreate,
    IssueStatus,
)


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


_ARMED_STATUSES = ("open", "acknowledged", "held")


def _is_armed(severity: str, status: str) -> bool:
    return severity == "critical" and status in _ARMED_STATUSES


class IssueStore:
    """SQLite issue projection backed by an append-only ``ChainedLog`` JSONL ledger."""

    def __init__(
        self,
        db_path: str | Path,
        log_path: str | Path | None = None,
        audit_log: AuditLog | None = None,
        trace_id: str = "issues",
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        resolved_log = (
            Path(log_path) if log_path is not None else self.db_path.with_suffix(".jsonl")
        )
        self._chain = ChainedLog(resolved_log)
        self._audit_log = audit_log
        self._trace_id = trace_id
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._init_schema()

    @property
    def log_path(self) -> Path:
        return self._chain.path

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS issues (
                issue_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                rule_id TEXT NOT NULL,
                rule_version INTEGER NOT NULL,
                stage INTEGER NOT NULL,
                severity TEXT NOT NULL CHECK (severity IN ('low','medium','high','critical')),
                description TEXT NOT NULL,
                status TEXT NOT NULL
                    CHECK (status IN ('open','acknowledged','held','resolved','rolled_back')),
                reported_at TEXT NOT NULL,
                actioned_by TEXT,
                actioned_at TEXT,
                action_reason TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_issues_rule ON issues (rule_id, rule_version, status);
            """
        )
        self._conn.commit()

    def _next_issue_id(self) -> str:
        row = self._conn.execute("SELECT COUNT(*) FROM issues").fetchone()
        seq = (row[0] if row else 0) + 1
        return f"ISS-{seq:04d}"

    def _row_to_issue(self, r: tuple[Any, ...]) -> Issue:
        return Issue(
            issue_id=r[0],
            user_id=r[1],
            rule_id=r[2],
            rule_version=r[3],
            stage=r[4],
            severity=r[5],
            description=r[6],
            status=r[7],
            reported_at=r[8],
            actioned_by=r[9],
            actioned_at=r[10],
            action_reason=r[11],
            armed=_is_armed(r[5], r[7]),
        )

    def _emit_audit(self, actor: str, action: str, outcome: str, payload: dict[str, Any]) -> None:
        if self._audit_log is None:
            return
        self._audit_log.append(
            AuditEvent(
                trace_id=self._trace_id,
                actor=actor,
                action=action,
                outcome=outcome,
                payload=payload,
            )
        )

    def report(self, data: IssueCreate) -> Issue:
        """Record a newly reported issue bound to rule_id, rule_version, and stage."""
        issue_id = self._next_issue_id()
        reported_at = _now_iso()
        event_payload: dict[str, Any] = {
            "event": "issue.reported",
            "issue_id": issue_id,
            "user_id": data.user_id,
            "rule_id": data.rule_id,
            "rule_version": data.rule_version,
            "stage": data.stage,
            "severity": data.severity,
            "description": data.description,
            "status": "open",
            "reported_at": reported_at,
            "armed": data.severity == "critical",
        }
        # Append-only hash-chained evidence record (reuses src.api.storage.ChainedLog).
        self._chain.append(event_payload)
        self._conn.execute(
            """
            INSERT INTO issues (
                issue_id, user_id, rule_id, rule_version, stage,
                severity, description, status, reported_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?)
            """,
            (
                issue_id,
                data.user_id,
                data.rule_id,
                data.rule_version,
                data.stage,
                data.severity,
                data.description,
                reported_at,
            ),
        )
        self._conn.commit()
        self._emit_audit(
            actor=f"user:{data.user_id}",
            action="issue.reported",
            outcome="armed" if data.severity == "critical" else "open",
            payload=event_payload,
        )
        issue = self.get(issue_id)
        assert issue is not None
        return issue

    def get(self, issue_id: str) -> Issue | None:
        row = self._conn.execute(
            """
            SELECT issue_id, user_id, rule_id, rule_version, stage,
                   severity, description, status, reported_at,
                   actioned_by, actioned_at, action_reason
            FROM issues WHERE issue_id = ?
            """,
            (issue_id,),
        ).fetchone()
        return self._row_to_issue(row) if row is not None else None

    def list(self, status: IssueStatus | None = None) -> list[Issue]:
        if status is not None:
            rows = self._conn.execute(
                """
                SELECT issue_id, user_id, rule_id, rule_version, stage,
                       severity, description, status, reported_at,
                       actioned_by, actioned_at, action_reason
                FROM issues WHERE status = ?
                ORDER BY
                    CASE
                        WHEN severity = 'critical' AND status IN ('open', 'acknowledged', 'held')
                        THEN 0 ELSE 1
                    END,
                    reported_at DESC,
                    issue_id DESC
                """,
                (status,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                """
                SELECT issue_id, user_id, rule_id, rule_version, stage,
                       severity, description, status, reported_at,
                       actioned_by, actioned_at, action_reason
                FROM issues
                ORDER BY
                    CASE
                        WHEN severity = 'critical' AND status IN ('open', 'acknowledged', 'held')
                        THEN 0 ELSE 1
                    END,
                    reported_at DESC,
                    issue_id DESC
                """
            ).fetchall()
        return [self._row_to_issue(r) for r in rows]

    def record_action(
        self,
        issue_id: str,
        *,
        action: IssueAction,
        reason: str,
        actor: str,
    ) -> Issue:
        """Record an admin action (acknowledge, hold, resolve, roll_back) on an existing issue.

        Note: this records the action on the issue ledger only. Calling Sudharsan's
        rollback endpoint for ``action == 'roll_back'`` is the caller/router's job.
        """
        existing = self.get(issue_id)
        if existing is None:
            raise KeyError(f"Issue {issue_id!r} not found")
        new_status = ACTION_TO_STATUS[action]
        actioned_at = _now_iso()
        event_payload: dict[str, Any] = {
            "event": "issue.actioned",
            "issue_id": issue_id,
            "rule_id": existing.rule_id,
            "rule_version": existing.rule_version,
            "stage": existing.stage,
            "action": action,
            "new_status": new_status,
            "reason": reason,
            "actor": actor,
            "actioned_at": actioned_at,
        }
        self._chain.append(event_payload)
        self._conn.execute(
            """
            UPDATE issues
            SET status = ?, actioned_by = ?, actioned_at = ?, action_reason = ?
            WHERE issue_id = ?
            """,
            (new_status, actor, actioned_at, reason, issue_id),
        )
        self._conn.commit()
        self._emit_audit(
            actor=actor,
            action="issue.actioned",
            outcome=new_status,
            payload=event_payload,
        )
        updated = self.get(issue_id)
        assert updated is not None
        return updated

    def find_open_critical(self, rule_id: str, version: int) -> tuple[bool, str | None]:
        """Return ``(True, issue_id)`` if an armed critical issue exists for rule_id/version."""
        row = self._conn.execute(
            """
            SELECT issue_id FROM issues
            WHERE rule_id = ? AND rule_version = ?
              AND severity = 'critical'
              AND status IN ('open', 'acknowledged', 'held')
            ORDER BY reported_at ASC, issue_id ASC
            LIMIT 1
            """,
            (rule_id, version),
        ).fetchone()
        if row is not None:
            return True, str(row[0])
        return False, None

    def verify_chain(self) -> tuple[bool, int | None]:
        """Verify the append-only ChainedLog hash chain. Returns ``(ok, broken_index)``."""
        return self._chain.verify()

    def iter_events(self) -> list[dict[str, Any]]:
        """Return all raw hash-chained issue events in append order."""
        return list(self._chain.iter_raw())

    def close(self) -> None:
        self._conn.close()


_default_store: IssueStore | None = None


def set_default_store(store: IssueStore | None) -> None:
    """Register or clear the module-level IssueStore used by ``has_open_critical``."""
    global _default_store
    _default_store = store


def get_default_store() -> IssueStore | None:
    return _default_store


def has_open_critical(
    rule_id: str,
    version: int,
    *,
    store: IssueStore | None = None,
) -> tuple[bool, str | None]:
    """Returns (blocked, issue_id).

    Published signature consumed by Sudharsan's rollout gate.
    When no store is configured yet, returns ``(False, None)``.
    """
    active = store if store is not None else _default_store
    if active is None:
        return False, None
    return active.find_open_critical(rule_id, version)


def list_open_issues_summary(
    *,
    store: IssueStore | None = None,
) -> list[dict[str, Any]]:
    """Return open issues in the summary shape consumed by ``src/api/admin.py``.

    Raises ``RuntimeError`` when no issue store is initialised so the admin
    dashboard reports ``value: null`` with a reason instead of a misleading
    empty list.
    """
    active = store if store is not None else _default_store
    if active is None:
        raise RuntimeError("issue store is not initialised")
    return [
        {
            "issue_id": item.issue_id,
            "user_id": item.user_id,
            "rule_id": item.rule_id,
            "rule_version": item.rule_version,
            "stage": item.stage,
            "severity": item.severity,
            "description": item.description,
            "status": item.status,
            "reported_at": item.reported_at,
            "armed": item.armed,
        }
        for item in active.list()
        if item.status in _ARMED_STATUSES
    ]

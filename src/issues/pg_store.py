"""Postgres-backed IssueStore using existing ``issues`` and ``issues_chain`` tables."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from src.api.storage import ChainedLog, _canon
from src.audit.c6 import AuditEvent, AuditLog
from src.db.connection import connect_postgres_with_retry, is_postgres, normalize_pg_url
from src.issues.models import (
    ACTION_TO_STATUS,
    Issue,
    IssueAction,
    IssueCreate,
    IssueStatus,
)
from src.issues.store import IssueStore, _is_armed, _now_iso


def _append_chain(con: Any, ts: str, payload: dict[str, Any]) -> tuple[str, str]:
    row = con.execute("SELECT hash FROM issues_chain ORDER BY seq DESC LIMIT 1").fetchone()
    prev = str(row[0]) if row else ChainedLog.GENESIS
    body = {**payload, "prev_hash": prev}
    h = hashlib.sha256(_canon(body).encode("utf-8")).hexdigest()
    con.execute(
        "INSERT INTO issues_chain (ts, payload, prev_hash, hash) VALUES (%s, %s::jsonb, %s, %s)",
        (ts, json.dumps(payload, default=str), prev, h),
    )
    return prev, h


def verify_pg_issues_chain(url: str) -> tuple[bool, int | None]:
    """Verify the Postgres ``issues_chain`` hash chain; returns ``(ok, broken_index)``."""
    target = normalize_pg_url(url)
    with connect_postgres_with_retry(target) as con:
        rows = con.execute(
            "SELECT payload, prev_hash, hash FROM issues_chain ORDER BY seq ASC"
        ).fetchall()
    prev = ChainedLog.GENESIS
    for idx, (raw_payload, prev_hash, cur_hash) in enumerate(rows):
        payload = raw_payload if isinstance(raw_payload, dict) else json.loads(raw_payload)
        if prev_hash != prev:
            return False, idx
        body = {**payload, "prev_hash": prev_hash}
        if hashlib.sha256(_canon(body).encode("utf-8")).hexdigest() != cur_hash:
            return False, idx
        prev = str(cur_hash)
    return True, None


def count_pg_issues_chain(url: str) -> int:
    with connect_postgres_with_retry(normalize_pg_url(url)) as con:
        return int(con.execute("SELECT COUNT(*) FROM issues_chain").fetchone()[0] or 0)


class PgIssueStore(IssueStore):
    """Drop-in Postgres replacement for ``IssueStore`` backed by ``issues`` + ``issues_chain``."""

    def __init__(
        self,
        url: str,
        audit_log: AuditLog | None = None,
        trace_id: str = "issues",
    ) -> None:
        self._url = normalize_pg_url(url)
        self.db_path = Path("postgres://issues")
        self._audit_log = audit_log
        self._trace_id = trace_id

    @property
    def log_path(self) -> Path:
        return Path("postgres://issues_chain")

    def _next_issue_id_on(self, con: Any) -> str:
        row = con.execute(
            "SELECT COALESCE(MAX(CAST(SUBSTRING(issue_id FROM 5) AS INTEGER)), 0) "
            "FROM issues WHERE issue_id ~ '^ISS-[0-9]+$'"
        ).fetchone()
        seq = int(row[0] if row else 0) + 1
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
        reported_at = _now_iso()
        with connect_postgres_with_retry(self._url) as con:
            try:
                con.execute("SELECT pg_advisory_xact_lock(hashtext('issues_chain'))")
                issue_id = self._next_issue_id_on(con)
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
                _append_chain(con, reported_at, event_payload)
                con.execute(
                    """
                    INSERT INTO issues (
                        issue_id, user_id, rule_id, rule_version, stage,
                        severity, description, status, reported_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, 'open', %s)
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
                con.commit()
            except BaseException:
                con.rollback()
                raise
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
        with connect_postgres_with_retry(self._url) as con:
            row = con.execute(
                """
                SELECT issue_id, user_id, rule_id, rule_version, stage,
                       severity, description, status, reported_at,
                       actioned_by, actioned_at, action_reason
                FROM issues WHERE issue_id = %s
                """,
                (issue_id,),
            ).fetchone()
        return self._row_to_issue(row) if row is not None else None

    def list(self, status: IssueStatus | None = None) -> list[Issue]:
        order = """
            ORDER BY
                CASE
                    WHEN severity = 'critical' AND status IN ('open', 'acknowledged', 'held')
                    THEN 0 ELSE 1
                END,
                reported_at DESC,
                issue_id DESC
        """
        with connect_postgres_with_retry(self._url) as con:
            if status is not None:
                rows = con.execute(
                    "SELECT issue_id, user_id, rule_id, rule_version, stage, "
                    "severity, description, status, reported_at, "
                    "actioned_by, actioned_at, action_reason "
                    f"FROM issues WHERE status = %s {order}",
                    (status,),
                ).fetchall()
            else:
                rows = con.execute(
                    "SELECT issue_id, user_id, rule_id, rule_version, stage, "
                    "severity, description, status, reported_at, "
                    "actioned_by, actioned_at, action_reason "
                    f"FROM issues {order}"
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
        new_status = ACTION_TO_STATUS[action]
        actioned_at = _now_iso()
        with connect_postgres_with_retry(self._url) as con:
            try:
                con.execute("SELECT pg_advisory_xact_lock(hashtext('issues_chain'))")
                row = con.execute(
                    "SELECT rule_id, rule_version, stage FROM issues WHERE issue_id = %s",
                    (issue_id,),
                ).fetchone()
                if row is None:
                    raise KeyError(f"Issue {issue_id!r} not found")
                event_payload: dict[str, Any] = {
                    "event": "issue.actioned",
                    "issue_id": issue_id,
                    "rule_id": row[0],
                    "rule_version": row[1],
                    "stage": row[2],
                    "action": action,
                    "new_status": new_status,
                    "reason": reason,
                    "actor": actor,
                    "actioned_at": actioned_at,
                }
                _append_chain(con, actioned_at, event_payload)
                con.execute(
                    """
                    UPDATE issues
                    SET status = %s, actioned_by = %s, actioned_at = %s, action_reason = %s
                    WHERE issue_id = %s
                    """,
                    (new_status, actor, actioned_at, reason, issue_id),
                )
                con.commit()
            except BaseException:
                con.rollback()
                raise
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
        with connect_postgres_with_retry(self._url) as con:
            row = con.execute(
                """
                SELECT issue_id FROM issues
                WHERE rule_id = %s AND rule_version = %s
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
        return verify_pg_issues_chain(self._url)

    def iter_events(self) -> list[dict[str, Any]]:
        with connect_postgres_with_retry(self._url) as con:
            rows = con.execute(
                "SELECT payload, prev_hash, hash FROM issues_chain ORDER BY seq ASC"
            ).fetchall()
        out = []
        for raw_payload, prev_hash, cur_hash in rows:
            p = raw_payload if isinstance(raw_payload, dict) else json.loads(raw_payload)
            out.append({**p, "prev_hash": prev_hash, "hash": cur_hash})
        return out

    def close(self) -> None:
        return None


def issues_in_postgres() -> bool:
    return is_postgres(os.environ.get("DATABASE_URL", ""))


def open_issue_store(
    db_path: str | Path,
    log_path: str | Path | None = None,
    *,
    audit_log: AuditLog | None = None,
    trace_id: str = "issues",
) -> IssueStore:
    """Postgres when ``DATABASE_URL`` is Postgres, otherwise SQLite/JSONL ``IssueStore``."""
    raw = os.environ.get("DATABASE_URL", "")
    if is_postgres(raw):
        return PgIssueStore(raw, audit_log=audit_log, trace_id=trace_id)
    return IssueStore(db_path=db_path, log_path=log_path, audit_log=audit_log, trace_id=trace_id)

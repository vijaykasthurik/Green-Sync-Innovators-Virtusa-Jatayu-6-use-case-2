"""SQLite Rulebook DB with transactional approval-to-draft and C6 audit logging."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from src.audit.c6 import AuditEvent, AuditLog
from src.rulebook.models import DraftVersionResult, RulebookEntry, RulebookUpdate


class AlreadyDecidedError(RuntimeError):
    """Raised when attempting to decide an update that is no longer pending."""


class DraftCreationError(RuntimeError):
    """Raised when creating the downstream draft rule version fails."""


class MissingSourceQuoteError(ValueError):
    """Raised when an entry cannot name its verbatim source sentence."""


class DraftCreator(Protocol):
    """Contract matching Akash S M's POST /api/rules/{id}/versions endpoint."""

    def create_draft(
        self,
        *,
        entry: RulebookEntry,
        actor: str,
        reason: str,
    ) -> DraftVersionResult: ...


class StandaloneDraftStandIn:
    """Typed stand-in used ONLY until Akash S M's src/store/ merges onto main.

    Always returns status='draft' — never 'live'. Documented honestly in
    docs/reports/vijay-c4.md so Step 3 integration replaces it with RuleStore.
    """

    def __init__(self) -> None:
        self._versions: dict[str, int] = {}
        self.created: list[DraftVersionResult] = []

    def create_draft(
        self,
        *,
        entry: RulebookEntry,
        actor: str,
        reason: str,
    ) -> DraftVersionResult:
        if not entry.source_quote or not entry.source_quote.strip():
            raise MissingSourceQuoteError("Draft requires a verbatim source_quote.")
        next_v = self._versions.get(entry.rule_id, 0) + 1
        self._versions[entry.rule_id] = next_v
        draft = DraftVersionResult(
            rule_id=entry.rule_id,
            version=next_v,
            status="draft",
            source_ref=entry.source_ref,
            source_quote=entry.source_quote,
        )
        self.created.append(draft)
        return draft


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _diff_entries(prev: RulebookEntry | None, curr: RulebookEntry) -> str:
    if prev is None:
        return json.dumps(
            {
                "kind": "initial",
                "threshold_value": {"from": None, "to": curr.threshold_value},
                "source_ref": {"from": None, "to": curr.source_ref},
            },
            sort_keys=True,
        )
    changes: dict[str, dict[str, object]] = {}
    for field in (
        "subject",
        "condition_field",
        "condition_op",
        "threshold_value",
        "threshold_unit",
        "action",
        "effective_from",
        "source_ref",
        "source_quote",
    ):
        old_val = getattr(prev, field)
        new_val = getattr(curr, field)
        if old_val != new_val:
            changes[field] = {"from": old_val, "to": new_val}
    return json.dumps(changes, sort_keys=True)


class RulebookStore:
    """Persistent local store for fetched Rulebook entries and pending updates."""

    def __init__(
        self,
        db_path: str | Path,
        audit_log: AuditLog | None = None,
        trace_id: str = "rulebook",
    ) -> None:
        self._db_path = Path(db_path)
        if str(db_path) != ":memory:":
            self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.isolation_level = None  # explicit BEGIN / COMMIT / ROLLBACK
        self._audit = audit_log
        self._trace_id = trace_id
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS rulebook_entries (
              entry_id TEXT PRIMARY KEY,
              rule_id TEXT NOT NULL,
              revision INTEGER NOT NULL,
              subject TEXT NOT NULL,
              condition_field TEXT NOT NULL,
              condition_op TEXT NOT NULL,
              threshold_value REAL NOT NULL,
              threshold_unit TEXT NOT NULL,
              action TEXT NOT NULL,
              effective_from TEXT NOT NULL,
              source_ref TEXT NOT NULL,
              source_quote TEXT NOT NULL,
              fetched_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS rulebook_updates (
              update_id TEXT PRIMARY KEY,
              entry_id TEXT NOT NULL,
              rule_id TEXT NOT NULL,
              from_revision INTEGER,
              to_revision INTEGER NOT NULL,
              diff TEXT NOT NULL,
              detected_at TEXT NOT NULL,
              decision TEXT NOT NULL CHECK (decision IN ('pending','approved','rejected')),
              decided_by TEXT,
              decided_at TEXT,
              decision_reason TEXT
            );
            """
        )

    def _row_to_entry(self, row: sqlite3.Row) -> RulebookEntry:
        return RulebookEntry(**dict(row))

    def _row_to_update(self, row: sqlite3.Row) -> RulebookUpdate:
        return RulebookUpdate(**dict(row))

    def list_entries(self) -> list[RulebookEntry]:
        rows = self._conn.execute(
            "SELECT * FROM rulebook_entries ORDER BY rule_id ASC, revision DESC"
        ).fetchall()
        return [self._row_to_entry(r) for r in rows]

    def get_latest_entry(self, rule_id: str) -> RulebookEntry | None:
        row = self._conn.execute(
            "SELECT * FROM rulebook_entries WHERE rule_id = ? ORDER BY revision DESC LIMIT 1",
            (rule_id,),
        ).fetchone()
        return self._row_to_entry(row) if row else None

    def get_entry(self, entry_id: str) -> RulebookEntry | None:
        row = self._conn.execute(
            "SELECT * FROM rulebook_entries WHERE entry_id = ?",
            (entry_id,),
        ).fetchone()
        return self._row_to_entry(row) if row else None

    def list_updates(self, decision: str | None = None) -> list[RulebookUpdate]:
        if decision:
            rows = self._conn.execute(
                "SELECT * FROM rulebook_updates WHERE decision = ? ORDER BY detected_at DESC",
                (decision,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM rulebook_updates ORDER BY detected_at DESC"
            ).fetchall()
        return [self._row_to_update(r) for r in rows]

    def get_update(self, update_id: str) -> RulebookUpdate | None:
        row = self._conn.execute(
            "SELECT * FROM rulebook_updates WHERE update_id = ?",
            (update_id,),
        ).fetchone()
        return self._row_to_update(row) if row else None

    def record_fetched_entry(
        self,
        entry: RulebookEntry,
        *,
        actor: str = "system:fetch",
    ) -> RulebookUpdate | None:
        """Store entry if new revision; create exactly one pending update on revision change."""
        latest = self.get_latest_entry(entry.rule_id)
        if latest is not None and entry.revision <= latest.revision:
            return None

        now = _utc_now()
        update_id = f"RBU-{uuid.uuid4().hex[:8].upper()}"
        diff_json = _diff_entries(latest, entry)

        self._conn.execute("BEGIN")
        try:
            self._conn.execute(
                """
                INSERT INTO rulebook_entries (
                  entry_id, rule_id, revision, subject, condition_field, condition_op,
                  threshold_value, threshold_unit, action, effective_from,
                  source_ref, source_quote, fetched_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.entry_id,
                    entry.rule_id,
                    entry.revision,
                    entry.subject,
                    entry.condition_field,
                    entry.condition_op,
                    entry.threshold_value,
                    entry.threshold_unit,
                    entry.action,
                    entry.effective_from,
                    entry.source_ref,
                    entry.source_quote,
                    entry.fetched_at or now,
                ),
            )
            created: RulebookUpdate | None = None
            if latest is not None:
                self._conn.execute(
                    """
                    INSERT INTO rulebook_updates (
                      update_id, entry_id, rule_id, from_revision, to_revision,
                      diff, detected_at, decision
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')
                    """,
                    (
                        update_id,
                        entry.entry_id,
                        entry.rule_id,
                        latest.revision,
                        entry.revision,
                        diff_json,
                        now,
                    ),
                )
                created = RulebookUpdate(
                    update_id=update_id,
                    entry_id=entry.entry_id,
                    rule_id=entry.rule_id,
                    from_revision=latest.revision,
                    to_revision=entry.revision,
                    diff=diff_json,
                    detected_at=now,
                    decision="pending",
                )
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise

        if self._audit is not None:
            self._audit.append(
                AuditEvent(
                    trace_id=self._trace_id,
                    actor=actor,
                    action="rulebook.fetched",
                    outcome="update_detected" if created else "seeded",
                    payload={
                        "rule_id": entry.rule_id,
                        "entry_id": entry.entry_id,
                        "revision": entry.revision,
                        "update_id": created.update_id if created else None,
                    },
                )
            )
        return created

    def decide_update(
        self,
        *,
        update_id: str,
        decision: str,
        reason: str,
        actor: str,
        draft_creator: DraftCreator | None = None,
    ) -> tuple[RulebookUpdate, DraftVersionResult | None]:
        """Atomically record decision and (on approve) create a DRAFT rule version.

        If draft creation fails, the SQLite transaction rolls back so the update
        remains 'pending'. Approval NEVER creates a live rule version.
        """
        if decision not in ("approved", "rejected"):
            raise ValueError(f"Unsupported decision: {decision}")
        clean_reason = reason.strip()
        if not clean_reason:
            raise ValueError("Decision reason is required.")

        now = _utc_now()
        draft: DraftVersionResult | None = None

        self._conn.execute("BEGIN")
        try:
            row = self._conn.execute(
                "SELECT * FROM rulebook_updates WHERE update_id = ?",
                (update_id,),
            ).fetchone()
            if row is None:
                raise KeyError(update_id)
            if row["decision"] != "pending":
                raise AlreadyDecidedError(
                    f"Update {update_id} already decided as {row['decision']}."
                )

            entry_row = self._conn.execute(
                "SELECT * FROM rulebook_entries WHERE entry_id = ?",
                (row["entry_id"],),
            ).fetchone()
            if entry_row is None:
                raise DraftCreationError(f"Rulebook entry {row['entry_id']} missing.")
            entry = self._row_to_entry(entry_row)

            self._conn.execute(
                """
                UPDATE rulebook_updates
                SET decision = ?, decided_by = ?, decided_at = ?, decision_reason = ?
                WHERE update_id = ?
                """,
                (decision, actor, now, clean_reason, update_id),
            )

            if decision == "approved":
                if not entry.source_quote or not entry.source_quote.strip():
                    raise MissingSourceQuoteError(
                        "Cannot approve update into a draft without a verbatim source_quote."
                    )
                if draft_creator is None:
                    raise DraftCreationError("No draft creator configured.")
                draft = draft_creator.create_draft(
                    entry=entry,
                    actor=actor,
                    reason=clean_reason,
                )
                if draft.status != "draft":
                    raise DraftCreationError(
                        f"Refused non-draft version status '{draft.status}'."
                    )

            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise

        updated = self.get_update(update_id)
        assert updated is not None

        if self._audit is not None:
            self._audit.append(
                AuditEvent(
                    trace_id=self._trace_id,
                    actor=actor,
                    action=(
                        "rulebook.update.approved"
                        if decision == "approved"
                        else "rulebook.update.rejected"
                    ),
                    outcome=decision,
                    payload={
                        "update_id": update_id,
                        "rule_id": updated.rule_id,
                        "from_revision": updated.from_revision,
                        "to_revision": updated.to_revision,
                        "reason": clean_reason,
                        "draft_version": draft.version if draft else None,
                        "draft_status": draft.status if draft else None,
                        "source_ref": entry.source_ref,
                    },
                )
            )
        return updated, draft

    def close(self) -> None:
        self._conn.close()

"""Postgres-backed RulebookStore using ``rulebook_entries`` and ``rulebook_updates``."""

from __future__ import annotations

import os
import uuid
from pathlib import Path

from src.audit.c6 import AuditEvent, AuditLog
from src.db.connection import connect_postgres_with_retry, is_postgres, normalize_pg_url
from src.rulebook.models import DraftVersionResult, RulebookEntry, RulebookUpdate
from src.rulebook.store import (
    AlreadyDecidedError,
    DraftCreationError,
    DraftCreator,
    MissingSourceQuoteError,
    RulebookStore,
    _diff_entries,
    _utc_now,
)


class PgRulebookStore(RulebookStore):
    """Drop-in Postgres replacement for ``RulebookStore``."""

    def __init__(
        self,
        url: str,
        audit_log: AuditLog | None = None,
        trace_id: str = "rulebook",
    ) -> None:
        self._url = normalize_pg_url(url)
        self._db_path = Path("postgres://rulebook")
        self._audit = audit_log
        self._trace_id = trace_id

    def list_entries(self) -> list[RulebookEntry]:
        from psycopg.rows import dict_row

        with connect_postgres_with_retry(self._url) as con:
            rows = con.cursor(row_factory=dict_row).execute(
                "SELECT * FROM rulebook_entries ORDER BY rule_id ASC, revision DESC"
            ).fetchall()
        return [RulebookEntry(**r) for r in rows]

    def get_latest_entry(self, rule_id: str) -> RulebookEntry | None:
        from psycopg.rows import dict_row

        with connect_postgres_with_retry(self._url) as con:
            row = con.cursor(row_factory=dict_row).execute(
                "SELECT * FROM rulebook_entries WHERE rule_id = %s ORDER BY revision DESC LIMIT 1",
                (rule_id,),
            ).fetchone()
        return RulebookEntry(**row) if row else None

    def get_entry(self, entry_id: str) -> RulebookEntry | None:
        from psycopg.rows import dict_row

        with connect_postgres_with_retry(self._url) as con:
            row = con.cursor(row_factory=dict_row).execute(
                "SELECT * FROM rulebook_entries WHERE entry_id = %s",
                (entry_id,),
            ).fetchone()
        return RulebookEntry(**row) if row else None

    def list_updates(self, decision: str | None = None) -> list[RulebookUpdate]:
        from psycopg.rows import dict_row

        with connect_postgres_with_retry(self._url) as con:
            cur = con.cursor(row_factory=dict_row)
            if decision:
                rows = cur.execute(
                    "SELECT * FROM rulebook_updates WHERE decision = %s ORDER BY detected_at DESC",
                    (decision,),
                ).fetchall()
            else:
                rows = cur.execute(
                    "SELECT * FROM rulebook_updates ORDER BY detected_at DESC"
                ).fetchall()
        return [RulebookUpdate(**r) for r in rows]

    def get_update(self, update_id: str) -> RulebookUpdate | None:
        from psycopg.rows import dict_row

        with connect_postgres_with_retry(self._url) as con:
            row = con.cursor(row_factory=dict_row).execute(
                "SELECT * FROM rulebook_updates WHERE update_id = %s",
                (update_id,),
            ).fetchone()
        return RulebookUpdate(**row) if row else None

    def record_fetched_entry(
        self,
        entry: RulebookEntry,
        *,
        actor: str = "system:fetch",
    ) -> RulebookUpdate | None:
        from psycopg.rows import dict_row

        now = _utc_now()
        update_id = f"RBU-{uuid.uuid4().hex[:8].upper()}"
        created: RulebookUpdate | None = None

        with connect_postgres_with_retry(self._url) as con:
            try:
                con.execute("SELECT pg_advisory_xact_lock(hashtext('rulebook_store'))")
                cur = con.cursor(row_factory=dict_row)
                latest_row = cur.execute(
                    "SELECT * FROM rulebook_entries WHERE rule_id = %s "
                    "ORDER BY revision DESC LIMIT 1",
                    (entry.rule_id,),
                ).fetchone()
                latest = RulebookEntry(**latest_row) if latest_row else None
                if latest is not None and entry.revision <= latest.revision:
                    con.commit()
                    return None
                diff_json = _diff_entries(latest, entry)
                con.execute(
                    """
                    INSERT INTO rulebook_entries (
                      entry_id, rule_id, revision, subject, condition_field, condition_op,
                      threshold_value, threshold_unit, action, effective_from,
                      source_ref, source_quote, fetched_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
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
                if latest is not None:
                    con.execute(
                        """
                        INSERT INTO rulebook_updates (
                          update_id, entry_id, rule_id, from_revision, to_revision,
                          diff, detected_at, decision
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, 'pending')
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
                con.commit()
            except BaseException:
                con.rollback()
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
        from psycopg.rows import dict_row

        if decision not in ("approved", "rejected"):
            raise ValueError(f"Unsupported decision: {decision}")
        clean_reason = reason.strip()
        if not clean_reason:
            raise ValueError("Decision reason is required.")

        now = _utc_now()
        draft: DraftVersionResult | None = None

        with connect_postgres_with_retry(self._url) as con:
            try:
                con.execute("SELECT pg_advisory_xact_lock(hashtext('rulebook_store'))")
                cur = con.cursor(row_factory=dict_row)
                row = cur.execute(
                    "SELECT * FROM rulebook_updates WHERE update_id = %s",
                    (update_id,),
                ).fetchone()
                if row is None:
                    raise KeyError(update_id)
                if row["decision"] != "pending":
                    raise AlreadyDecidedError(
                        f"Update {update_id} already decided as {row['decision']}."
                    )
                entry_row = cur.execute(
                    "SELECT * FROM rulebook_entries WHERE entry_id = %s",
                    (row["entry_id"],),
                ).fetchone()
                if entry_row is None:
                    raise DraftCreationError(f"Rulebook entry {row['entry_id']} missing.")
                entry = RulebookEntry(**entry_row)

                con.execute(
                    """
                    UPDATE rulebook_updates
                    SET decision = %s, decided_by = %s, decided_at = %s, decision_reason = %s
                    WHERE update_id = %s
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
                con.commit()
            except BaseException:
                con.rollback()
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
        return None


def open_rulebook_store(
    db_path: str | Path,
    *,
    audit_log: AuditLog | None = None,
    trace_id: str = "rulebook",
) -> RulebookStore:
    """Postgres when ``DATABASE_URL`` is Postgres, otherwise SQLite ``RulebookStore``."""
    raw = os.environ.get("DATABASE_URL", "")
    if is_postgres(raw):
        return PgRulebookStore(raw, audit_log=audit_log, trace_id=trace_id)
    return RulebookStore(db_path=db_path, audit_log=audit_log, trace_id=trace_id)

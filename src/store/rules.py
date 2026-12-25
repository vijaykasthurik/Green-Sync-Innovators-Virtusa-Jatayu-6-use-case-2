"""Append-only SQLite rule store with DB-enforced immutability and atomic audit."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from src.contracts.obligation import ThresholdSpec
from src.contracts.rule import RuleStatus, RuleVersion

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS rule_versions (
  rule_id              TEXT    NOT NULL,
  version              INTEGER NOT NULL,
  status               TEXT    NOT NULL
                       CHECK (status IN ('draft','shadow','live','retired')),
  description          TEXT    NOT NULL DEFAULT '',
  dsl                  TEXT    NOT NULL,
  action               TEXT,
  subject              TEXT,
  document_id          TEXT,
  keywords             TEXT,
  threshold_json       TEXT,
  exceptions           TEXT,
  linked_policy_clause TEXT,
  effective_date       TEXT,
  last_changed         TEXT,

  parent_version       INTEGER,
  share                INTEGER CHECK (share IS NULL OR share BETWEEN 0 AND 100),
  change_intent        TEXT,
  obligation           TEXT,
  source_circular      TEXT,
  source_quote         TEXT,
  finding_id           TEXT,
  source_run           TEXT,
  created_at           TEXT    NOT NULL,
  created_by           TEXT    NOT NULL,

  PRIMARY KEY (rule_id, version)
);

CREATE TRIGGER IF NOT EXISTS rule_versions_no_update
BEFORE UPDATE OF rule_id, version, parent_version, dsl, threshold_json,
                 subject, action, exceptions, effective_date, change_intent,
                 obligation, source_circular, source_quote, finding_id,
                 source_run, created_at, created_by
ON rule_versions
BEGIN SELECT RAISE(ABORT, 'rule_versions is append-only'); END;

CREATE TRIGGER IF NOT EXISTS rule_versions_no_delete
BEFORE DELETE ON rule_versions
BEGIN SELECT RAISE(ABORT, 'rule_versions is append-only'); END;

CREATE UNIQUE INDEX IF NOT EXISTS rule_versions_one_live
  ON rule_versions(rule_id) WHERE status = 'live';

CREATE TABLE IF NOT EXISTS rule_audit (
  seq       INTEGER PRIMARY KEY AUTOINCREMENT,
  ts        TEXT    NOT NULL,
  action    TEXT    NOT NULL,
  rule_id   TEXT    NOT NULL,
  version   INTEGER NOT NULL,
  actor     TEXT    NOT NULL,
  role      TEXT    NOT NULL,
  detail    TEXT    NOT NULL,
  prev_hash TEXT    NOT NULL,
  hash      TEXT    NOT NULL
);
"""

_SHADOW_GATES = ("validators", "backtest", "selftest", "impact")
_LIVE_GATES = ("gate2", "shadow_coverage", "no_unexplained_disagreement")


class RuleStoreError(Exception):
    """Base error for rule store operations."""


class IllegalTransition(RuleStoreError):
    """Raised when a requested status move is not permitted by the state machine."""


class GateBlocked(RuleStoreError):
    """Raised when a transition is legal but refused by an unmet gate."""

    def __init__(self, gate: str, message: str | None = None) -> None:
        self.gate = gate
        super().__init__(message or f"Blocked by gate: {gate}")


class NotAuthorised(RuleStoreError):
    """Raised when the caller's role is not permitted to perform a transition."""


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _canon(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def _row_to_rule(row: sqlite3.Row) -> RuleVersion:
    thr = json.loads(row["threshold_json"]) if row["threshold_json"] else None
    eff = date.fromisoformat(row["effective_date"]) if row["effective_date"] else None
    chg = date.fromisoformat(row["last_changed"]) if row["last_changed"] else None
    return RuleVersion(
        rule_id=row["rule_id"],
        version=row["version"],
        status=RuleStatus(row["status"]),
        description=row["description"],
        dsl=row["dsl"],
        action=row["action"],
        subject=row["subject"],
        document_id=row["document_id"],
        keywords=json.loads(row["keywords"]) if row["keywords"] else [],
        threshold=ThresholdSpec(**thr) if thr else None,
        exceptions=json.loads(row["exceptions"]) if row["exceptions"] else [],
        linked_policy_clause=row["linked_policy_clause"],
        effective_date=eff,
        last_changed=chg,
        parent_version=row["parent_version"],
        share=row["share"],
        change_intent=row["change_intent"],
        obligation=row["obligation"],
        source_circular=row["source_circular"],
        source_quote=row["source_quote"],
        finding_id=row["finding_id"],
        source_run=row["source_run"],
        created_at=row["created_at"],
        created_by=row["created_by"],
    )


class RuleStore:
    """Append-only versioned rule store backed by SQLite."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            self._add_missing_columns(con)
            con.executescript(_SCHEMA_SQL)

    @staticmethod
    def _add_missing_columns(con: sqlite3.Connection) -> None:
        """Bring a store made before drafts carried their finding up to date.

        Old rows keep NULL: where they came from was never recorded. The update trigger is
        dropped so the schema script recreates it with the new columns locked as well.
        """

        def missing() -> list[str]:
            have = {r["name"] for r in con.execute("PRAGMA table_info(rule_versions)")}
            return [c for c in ("finding_id", "source_run") if have and c not in have]

        if not missing():
            return
        con.execute("BEGIN IMMEDIATE")
        for column in missing():  # looked up again: another process may have just done it
            con.execute(f"ALTER TABLE rule_versions ADD COLUMN {column} TEXT")
        con.execute("DROP TRIGGER IF EXISTS rule_versions_no_update")
        con.commit()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db_path, timeout=5)
        con.row_factory = sqlite3.Row
        return con

    def _append_audit(
        self,
        con: sqlite3.Connection,
        *,
        action: str,
        rule_id: str,
        version: int,
        actor: str,
        role: str,
        detail: dict[str, Any],
    ) -> None:
        last = con.execute("SELECT hash FROM rule_audit ORDER BY seq DESC LIMIT 1").fetchone()
        prev_hash = last["hash"] if last else "GENESIS"
        ts = _now_iso()
        detail_json = _canon(detail)
        body = {
            "ts": ts,
            "action": action,
            "rule_id": rule_id,
            "version": version,
            "actor": actor,
            "role": role,
            "detail": detail_json,
            "prev_hash": prev_hash,
        }
        digest = hashlib.sha256(_canon(body).encode("utf-8")).hexdigest()
        con.execute(
            "INSERT INTO rule_audit("
            "ts, action, rule_id, version, actor, role, detail, prev_hash, hash) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (ts, action, rule_id, version, actor, role, detail_json, prev_hash, digest),
        )

    def verify_audit_chain(self) -> tuple[bool, int | None]:
        with self._connect() as con:
            rows = con.execute("SELECT * FROM rule_audit ORDER BY seq ASC").fetchall()
        prev = "GENESIS"
        for idx, r in enumerate(rows):
            if r["prev_hash"] != prev:
                return False, idx
            body = {
                "ts": r["ts"],
                "action": r["action"],
                "rule_id": r["rule_id"],
                "version": r["version"],
                "actor": r["actor"],
                "role": r["role"],
                "detail": r["detail"],
                "prev_hash": r["prev_hash"],
            }
            if hashlib.sha256(_canon(body).encode("utf-8")).hexdigest() != r["hash"]:
                return False, idx
            prev = r["hash"]
        return True, None

    def create_draft(self, rule: RuleVersion, *, actor: str, role: str = "analyst") -> RuleVersion:
        if rule.status != RuleStatus.DRAFT:
            raise IllegalTransition("create_draft only accepts status='draft'.")
        if rule.share is not None:
            raise IllegalTransition("create_draft requires share=None.")
        with self._connect() as con:
            try:
                con.execute("BEGIN")
                con.execute(
                    """
                    INSERT INTO rule_versions (
                      rule_id, version, status, description, dsl, action, subject,
                      document_id, keywords, threshold_json, exceptions,
                      linked_policy_clause, effective_date, last_changed,
                      parent_version, share, change_intent, obligation,
                      source_circular, source_quote, finding_id, source_run,
                      created_at, created_by
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        rule.rule_id,
                        rule.version,
                        RuleStatus.DRAFT.value,
                        rule.description,
                        rule.dsl,
                        rule.action,
                        rule.subject,
                        rule.document_id,
                        json.dumps(rule.keywords),
                        rule.threshold.model_dump_json() if rule.threshold else None,
                        json.dumps(rule.exceptions),
                        rule.linked_policy_clause,
                        rule.effective_date.isoformat() if rule.effective_date else None,
                        rule.last_changed.isoformat() if rule.last_changed else None,
                        rule.parent_version,
                        None,
                        rule.change_intent,
                        rule.obligation,
                        rule.source_circular,
                        rule.source_quote,
                        rule.finding_id,
                        rule.source_run,
                        rule.created_at,
                        actor,
                    ),
                )
                self._append_audit(
                    con,
                    action="rule.draft.created",
                    rule_id=rule.rule_id,
                    version=rule.version,
                    actor=actor,
                    role=role,
                    detail={
                        "parent_version": rule.parent_version,
                        **({"finding_id": rule.finding_id} if rule.finding_id else {}),
                        **({"source_run": rule.source_run} if rule.source_run else {}),
                    },
                )
                con.commit()
            except Exception:
                con.rollback()
                raise
        return self.get_version(rule.rule_id, rule.version)  # type: ignore[return-value]

    def get_version(self, rule_id: str, version: int) -> RuleVersion | None:
        with self._connect() as con:
            row = con.execute(
                "SELECT * FROM rule_versions WHERE rule_id = ? AND version = ?",
                (rule_id, version),
            ).fetchone()
        return _row_to_rule(row) if row else None

    def get_live(self, rule_id: str) -> RuleVersion | None:
        with self._connect() as con:
            row = con.execute(
                "SELECT * FROM rule_versions WHERE rule_id = ? AND status = 'live'",
                (rule_id,),
            ).fetchone()
        return _row_to_rule(row) if row else None

    def list_versions(self, rule_id: str) -> list[RuleVersion]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT * FROM rule_versions WHERE rule_id = ? ORDER BY version ASC",
                (rule_id,),
            ).fetchall()
        return [_row_to_rule(r) for r in rows]

    def list_by_status(self, *statuses: RuleStatus) -> list[RuleVersion]:
        """Every version of every rule with one of these statuses, in the order created."""
        marks = ",".join("?" * len(statuses))
        with self._connect() as con:
            rows = con.execute(
                f"SELECT * FROM rule_versions WHERE status IN ({marks}) ORDER BY rowid",
                tuple(s.value for s in statuses),
            ).fetchall()
        return [_row_to_rule(r) for r in rows]

    def list_audit(self, rule_id: str) -> list[dict[str, Any]]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT * FROM rule_audit WHERE rule_id = ? ORDER BY seq ASC", (rule_id,)
            ).fetchall()
        return [dict(r) for r in rows]

    def set_status(
        self,
        rule_id: str,
        version: int,
        new_status: RuleStatus,
        *,
        actor: str,
        actor_role: str,
        share: int | None = None,
        # Gates are verified at the API boundary (src/api/rules.py), not inside this
        # persistence layer; see docs/adr/0003-gates-verified-at-api-boundary.md.
        gates_passed: dict[str, bool] | None = None,
        gates_source: str = "unspecified",
        reason: str = "",
        withdraw_rule: bool = False,
    ) -> RuleVersion:
        gates = gates_passed or {}
        role = actor_role.lower()
        checked_gates: dict[str, bool] = {}

        with self._connect() as con:
            row = con.execute(
                "SELECT * FROM rule_versions WHERE rule_id = ? AND version = ?",
                (rule_id, version),
            ).fetchone()
            if row is None:
                raise KeyError(f"Unknown rule version: {rule_id}@{version}")
            cur = RuleStatus(row["status"])

            if cur == RuleStatus.RETIRED:
                raise IllegalTransition("Retired versions cannot change status.")
            if cur == new_status:
                raise IllegalTransition(f"Rule is already in status '{cur.value}'.")

            if (cur, new_status) == (RuleStatus.DRAFT, RuleStatus.SHADOW):
                if role not in ("admin", "compliance"):
                    raise NotAuthorised(
                        f"Role '{actor_role}' cannot move draft to shadow "
                        "(requires admin or compliance)."
                    )
                for g in _SHADOW_GATES:
                    passed = bool(gates.get(g))
                    checked_gates[g] = passed
                    if not passed:
                        raise GateBlocked(
                            g, f"Cannot move draft to shadow: gate '{g}' has not passed."
                        )
            elif (cur, new_status) == (RuleStatus.DRAFT, RuleStatus.RETIRED):
                if role not in ("admin", "compliance"):
                    raise NotAuthorised(
                        f"Role '{actor_role}' cannot retire a draft (requires admin or compliance)."
                    )
            elif (cur, new_status) == (RuleStatus.SHADOW, RuleStatus.LIVE):
                if role != "admin":
                    raise NotAuthorised(
                        f"Role '{actor_role}' cannot promote shadow to live (requires admin)."
                    )
                for g in _LIVE_GATES:
                    passed = bool(gates.get(g))
                    checked_gates[g] = passed
                    if not passed:
                        raise GateBlocked(
                            g, f"Cannot promote shadow to live: gate '{g}' has not passed."
                        )
            elif (cur, new_status) == (RuleStatus.SHADOW, RuleStatus.RETIRED):
                if role != "admin":
                    raise NotAuthorised(
                        f"Role '{actor_role}' cannot halt a shadow rule (requires admin)."
                    )
            elif (cur, new_status) == (RuleStatus.LIVE, RuleStatus.RETIRED):
                if role != "admin":
                    raise NotAuthorised(
                        f"Role '{actor_role}' cannot retire a live rule (requires admin)."
                    )
                # A rule has at most one live version, so this always leaves it with none.
                # Replacing it (rollout) or restoring the last one (rollback) does not.
                if not withdraw_rule:
                    raise IllegalTransition(
                        "Retiring the live version would leave this rule with no live version. "
                        "Replace it through the rollout or roll it back; to withdraw the rule "
                        "entirely, send withdraw_rule=true."
                    )
            else:
                raise IllegalTransition(
                    f"Illegal transition from '{cur.value}' to '{new_status.value}'."
                )

            try:
                con.execute("BEGIN")
                self._put(con, rule_id, version, new_status, share)
                self._append_audit(
                    con,
                    action="rule.status.changed",
                    rule_id=rule_id,
                    version=version,
                    actor=actor,
                    role=actor_role,
                    detail={
                        "from": cur.value,
                        "to": new_status.value,
                        "share": share,
                        "reason": reason,
                        "withdraw_rule": withdraw_rule and cur == RuleStatus.LIVE,
                        "gates_checked": checked_gates,
                        "gates_source": gates_source if checked_gates else None,
                    },
                )
                con.commit()
            except Exception:
                con.rollback()
                raise

        return self.get_version(rule_id, version)  # type: ignore[return-value]

    def import_live(
        self, rule_id: str, version: int, *, actor: str, actor_role: str, reason: str
    ) -> RuleVersion:
        """Record a rule that was already in production before this system existed.

        Not a way to promote anything: it is refused unless the draft is the only version the
        rule has ever had. No gate is claimed; the audit names every one as not run.
        """
        with self._transaction(actor_role) as con:
            rows = con.execute(
                "SELECT version, status FROM rule_versions WHERE rule_id = ?", (rule_id,)
            ).fetchall()
            if [(r["version"], r["status"]) for r in rows] != [(version, RuleStatus.DRAFT.value)]:
                raise IllegalTransition(
                    "Only a rule with a single draft and no other version can be imported as live."
                )
            self._put(con, rule_id, version, RuleStatus.LIVE, 100)
            self._append_audit(
                con,
                action="rule.imported",
                rule_id=rule_id,
                version=version,
                actor=actor,
                role=actor_role,
                detail={
                    "from": RuleStatus.DRAFT.value,
                    "to": RuleStatus.LIVE.value,
                    "share": 100,
                    "reason": reason,
                    "gates_checked": {},
                    "gates_not_run": [*_SHADOW_GATES, *_LIVE_GATES],
                    "gates_source": "not_run",
                },
            )
        return self.get_version(rule_id, version)

    # ---- rollout: replace, re-share and restore a live version, one transaction each ----

    @contextmanager
    def _transaction(self, actor_role: str):
        role = actor_role.lower()
        if role not in ("admin",):
            raise NotAuthorised(f"Role '{actor_role}' cannot change a rollout (requires admin).")
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            yield con
            con.commit()
        except BaseException:
            con.rollback()
            raise
        finally:
            con.close()

    @staticmethod
    def _live_row(con: sqlite3.Connection, rule_id: str) -> sqlite3.Row | None:
        return con.execute(
            "SELECT * FROM rule_versions WHERE rule_id = ? AND status = 'live'", (rule_id,)
        ).fetchone()

    @staticmethod
    def _put(
        con: sqlite3.Connection, rule_id: str, version: int, status: RuleStatus, share: int | None
    ) -> None:
        if share is not None and not (0 <= share <= 100):
            raise ValueError(f"share must be between 0 and 100 (or None), got {share!r}.")
        con.execute(
            "UPDATE rule_versions SET status = ?, share = ? WHERE rule_id = ? AND version = ?",
            (status.value, share, rule_id, version),
        )

    @staticmethod
    def _previous_row(con: sqlite3.Connection, rule_id: str, version: int) -> sqlite3.Row | None:
        """The version that ``version`` replaced when it was promoted, from the audit."""
        for e in con.execute(
            "SELECT detail FROM rule_audit WHERE rule_id = ? AND version = ? "
            "AND action = 'rollout.advance' ORDER BY seq DESC",
            (rule_id, version),
        ):
            replaced = json.loads(e["detail"]).get("supersedes")
            if replaced is not None:
                return con.execute(
                    "SELECT * FROM rule_versions WHERE rule_id = ? AND version = ?",
                    (rule_id, replaced),
                ).fetchone()
        return None

    def promote_candidate(
        self,
        rule_id,
        version,
        *,
        share,
        actor,
        actor_role,
        gates_passed,
        reason,
        gates_source="unspecified",
    ) -> RuleVersion:
        with self._transaction(actor_role) as con:
            row = con.execute(
                "SELECT * FROM rule_versions WHERE rule_id = ? AND version = ?",
                (rule_id, version),
            ).fetchone()
            if row is None:
                raise KeyError(f"Unknown rule version: {rule_id}@{version}")
            if row["status"] != RuleStatus.SHADOW.value:
                raise IllegalTransition("Only a shadow version can be promoted.")
            checked_gates: dict[str, bool] = {}
            for g in _LIVE_GATES:
                passed = bool(gates_passed.get(g))
                checked_gates[g] = passed
                if not passed:
                    raise GateBlocked(
                        g, f"Cannot promote shadow to live: gate '{g}' has not passed."
                    )
            live = self._live_row(con, rule_id)
            if live is not None:
                if live["share"] not in (None, 100):
                    raise IllegalTransition("Another version is still being rolled out.")
                # The share stays on the retired row: it is the stage a rollback restores.
                self._put(con, rule_id, live["version"], RuleStatus.RETIRED, live["share"])
            self._put(con, rule_id, version, RuleStatus.LIVE, share)
            self._append_audit(
                con,
                action="rollout.advance",
                rule_id=rule_id,
                version=version,
                actor=actor,
                role=actor_role,
                detail={
                    "from_share": 0,
                    "to_share": share,
                    "supersedes": live["version"] if live else None,
                    "reason": reason,
                    "gates_checked": checked_gates,
                    "gates_source": gates_source,
                },
            )
        return self.get_version(rule_id, version)  # type: ignore[return-value]

    def set_share(
        self, rule_id, version, *, share, expected_share, actor, actor_role, reason
    ) -> RuleVersion:
        with self._transaction(actor_role) as con:
            live = self._live_row(con, rule_id)
            if live is None or live["version"] != version or live["share"] != expected_share:
                raise IllegalTransition("The rollout changed in the meantime. Look again.")
            self._put(con, rule_id, version, RuleStatus.LIVE, share)
            before = 100 if expected_share is None else expected_share
            self._append_audit(
                con,
                action="rollout.advance" if share > before else "rollout.halt",
                rule_id=rule_id,
                version=version,
                actor=actor,
                role=actor_role,
                detail={"from_share": expected_share, "to_share": share, "reason": reason},
            )
        return self.get_version(rule_id, version)  # type: ignore[return-value]

    def previous_stable(self, rule_id) -> RuleVersion | None:
        with self._connect() as con:
            live = self._live_row(con, rule_id)
            row = self._previous_row(con, rule_id, live["version"]) if live else None
        return _row_to_rule(row) if row else None

    def rollback_live(self, rule_id, *, actor, actor_role, reason, issue_id) -> RuleVersion:
        with self._transaction(actor_role) as con:
            live = self._live_row(con, rule_id)
            previous = self._previous_row(con, rule_id, live["version"]) if live else None
            if previous is None:
                raise IllegalTransition(f"Rule '{rule_id}' has no earlier version to restore.")
            self._put(con, rule_id, live["version"], RuleStatus.RETIRED, live["share"])
            self._put(con, rule_id, previous["version"], RuleStatus.LIVE, previous["share"])
            self._append_audit(
                con,
                action="rollout.rollback",
                rule_id=rule_id,
                version=previous["version"],
                actor=actor,
                role=actor_role,
                detail={
                    "retired": live["version"],
                    "restored": previous["version"],
                    "restored_share": previous["share"],
                    "issue_id": issue_id,
                    "reason": reason,
                },
            )
            restored = previous["version"]
        return self.get_version(rule_id, restored)  # type: ignore[return-value]

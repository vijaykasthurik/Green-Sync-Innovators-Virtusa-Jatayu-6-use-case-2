"""STAND-IN for three operations ``src/store/rules.py`` does not have yet.

Test code only. It runs on the real store's schema, triggers, unique index and audit chain.
``make_store`` uses the real methods as soon as they exist. The same methods are proposed to
the owner of ``src/store`` in ``docs/rollout-engine/patches/rules_store_rollout.patch``.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager

from src.contracts.rule import RuleStatus, RuleVersion
from src.rollout.lifecycle_store import supports_rollout
from src.store.rules import (
    _LIVE_GATES,
    GateBlocked,
    IllegalTransition,
    NotAuthorised,
    RuleStore,
    _row_to_rule,
)


class StandInRolloutStore(RuleStore):
    # --- proposed methods begin ---
    @contextmanager
    def _transaction(self, actor_role: str):
        if actor_role.lower() != "admin":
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
        self, rule_id, version, *, share, actor, actor_role, gates_passed, reason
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
            for g in _LIVE_GATES:
                if not gates_passed.get(g):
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
                },
            )
        return self.get_version(rule_id, version)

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
        return self.get_version(rule_id, version)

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
        return self.get_version(rule_id, restored)

    # --- proposed methods end ---


def make_store(path) -> RuleStore:
    real = RuleStore(path)
    return real if supports_rollout(real) else StandInRolloutStore(path)

"""What the admin screens show about the rollout in progress. Read only.

``src/api/admin.py`` calls one function per section with no arguments, and shows the reason
when it raises. So "nothing to show" is raised here as a sentence, never returned as an empty
or healthy looking value.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from src.contracts.rule import RuleStatus, RuleVersion
from src.gate2.signatures import LEGS, gate2_state
from src.rollout import service
from src.rollout.cohorts import DEMO_COHORTS, DEMO_USERS, STAGES
from src.rollout.ledger import Ledger
from src.store.rules import RuleStore


class NothingToShow(RuntimeError):
    """There is no such section right now. The message says why."""


@contextmanager
def _data() -> Iterator[tuple[RuleStore, Ledger]]:
    from src.api.storage import data_path  # the same files the lifecycle API uses

    ledger = Ledger(data_path("lifecycle.db"))
    try:
        yield RuleStore(data_path("rules.sqlite3")), ledger
    finally:
        ledger.close()


def _in_progress(store: RuleStore) -> RuleVersion | None:
    """The version live for only some people, or else the newest one in shadow."""
    with store._connect() as con:  # read only
        found = con.execute(
            "SELECT rule_id, version FROM rule_versions WHERE status = ? "
            "OR (status = ? AND share < 100) ORDER BY status = ? DESC, rowid DESC LIMIT 1",
            (RuleStatus.SHADOW.value, RuleStatus.LIVE.value, RuleStatus.LIVE.value),
        ).fetchone()
    return store.get_version(found[0], found[1]) if found else None


def _state(store: RuleStore, ledger: Ledger) -> service.RolloutState:
    rule = _in_progress(store)
    if rule is None:
        raise NothingToShow("no rollout is in progress")
    return service.rollout_state(store, ledger, rule.rule_id)


def rollout_summary() -> dict[str, Any]:
    with _data() as (store, ledger):
        s = _state(store, ledger)
    # A store that cannot roll back stops the next stage whatever the gates say.
    why = s.blocked_by if s.available else s.unavailable_reason
    blocked = {}
    for stage in STAGES:
        if s.next_stage is None or stage < s.next_stage:
            continue
        if stage > s.next_stage:
            blocked[str(stage)] = f"stage {s.next_stage}% must come before {stage}%"
        elif why:
            blocked[str(stage)] = why
    inside = set(DEMO_COHORTS[max(x for x in STAGES if x <= s.stage)])
    return {
        "rule_id": s.rule_id,
        "version": s.version,
        "stage": s.stage,
        "users": [{"user_id": u, "name": u, "in_cohort": u in inside} for u in DEMO_USERS],
        "blocked_gates": blocked,
        "available": s.available,
        "armed": s.armed,
        "armed_reason": s.armed_reason,
    }


def monitors_summary() -> dict[str, Any]:
    with _data() as (store, ledger):
        s = _state(store, ledger)
    if not s.monitors:
        raise NothingToShow("monitors start once a version is live for some customers")
    worst = [m for m in s.monitors if m.status == s.monitors_overall]
    text = "; ".join(f"{m.name}: {m.reason}" for m in worst)
    if s.monitors_overall == "unknown":
        raise NothingToShow(f"the monitors cannot tell yet: {text}")
    return {"status": s.monitors_overall, "summary": text}


def gate2_summary() -> dict[str, Any]:
    with _data() as (store, ledger):
        rule = _in_progress(store)
        if rule is None:
            last = ledger.rows(
                "SELECT rule_id, version FROM gate2_signatures ORDER BY id DESC LIMIT 1"
            )
            rule = store.get_version(last[0]["rule_id"], last[0]["version"]) if last else None
            if rule is None or rule.status != RuleStatus.DRAFT:
                raise NothingToShow("no rule version is waiting for signatures")
        state = gate2_state(ledger, rule.rule_id, rule.version)
    return {
        "rule_id": rule.rule_id,
        "version": rule.version,
        "status": state.status,
        "signed_roles": [s.leg for s in state.signatures if s.decision == "approve"],
        "required_roles": list(LEGS),
        "blocked_by": state.blocked_by,
    }

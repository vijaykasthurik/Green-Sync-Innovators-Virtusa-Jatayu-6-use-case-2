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
from src.rollout.issues_adapter import check_issues
from src.rollout.ledger import Ledger
from src.rollout.pg_ledger import open_ledger
from src.store.open_rules import open_rule_store
from src.store.rules import RuleStore


class NothingToShow(RuntimeError):
    """There is no such section right now. The message says why."""


@contextmanager
def _data() -> Iterator[tuple[RuleStore, Ledger]]:
    from src.api.storage import data_path  # the same files the lifecycle API uses

    ledger = open_ledger(data_path("lifecycle.db"))
    try:
        yield open_rule_store(data_path("rules.sqlite3")), ledger
    finally:
        ledger.close()


def _in_progress(store: RuleStore) -> RuleVersion | None:
    """The version live for only some people, or else the newest one in shadow."""
    partial = [r for r in store.list_by_status(RuleStatus.LIVE) if r.share not in (None, 100)]
    waiting = partial or store.list_by_status(RuleStatus.SHADOW)
    return waiting[-1] if waiting else None


def shown_rule_id() -> str | None:
    """The rule the rollout section is about. None when it has nothing to show."""
    with _data() as (store, _):
        rule = _shown(store)
    return rule.rule_id if rule else None


def _shown(store: RuleStore) -> RuleVersion | None:
    """The version an admin may have to act on.

    One that reached everyone stays on the screen while it can still be rolled back: that is
    when a rollback matters most. A live version with an open critical issue comes first.
    """
    live = store.list_by_status(RuleStatus.LIVE)
    if service.supports_rollout(store):
        can_go_back = [r for r in live if store.previous_stable(r.rule_id) is not None]
    else:
        can_go_back = []
    urgent = [r for r in can_go_back if check_issues(r.rule_id, r.version).issue_id]
    if urgent:
        return urgent[-1]
    return _in_progress(store) or (can_go_back[-1] if can_go_back else None)


def _state(store: RuleStore, ledger: Ledger) -> service.RolloutState:
    rule = _shown(store)
    if rule is None:
        raise NothingToShow("no rollout is in progress and no live version can be rolled back")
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
        "can_roll_back": s.available and s.rollback_to is not None,
        "min_stage_seconds": s.min_stage_seconds,
    }


def monitors_summary() -> dict[str, Any]:
    with _data() as (store, ledger):
        s = _state(store, ledger)
    if not s.monitors:
        raise NothingToShow("monitors start once a version is live for some customers")
    worst = [m for m in s.monitors if m.status == s.monitors_overall]
    text = "; ".join(f"{m.name}: {m.reason}" for m in worst)
    # "unknown" is an answer with a reason, so it is returned like the others, never as a colour.
    return {
        "status": s.monitors_overall,
        "summary": text,
        "monitors": [m.model_dump() for m in s.monitors],
    }


def stage_ladder() -> list[dict[str, int]]:
    """The rollout stages, and how many of the demonstration customers each one reaches."""
    return [{"stage": s, "users": len(DEMO_COHORTS[s])} for s in STAGES if s]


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

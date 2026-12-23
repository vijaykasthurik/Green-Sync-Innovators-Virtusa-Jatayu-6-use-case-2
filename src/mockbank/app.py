"""The bank application a rule is rolled out to.

Inside the cohort a borrower gets the new version, outside it the previous one. Both go
through the one shared ``evaluate()``.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from pydantic import BaseModel, ConfigDict

from src.backtest.effects import label_of
from src.contracts.rule import Decision, RuleVersion
from src.rollout.cohorts import in_cohort
from src.rollout.ledger import Ledger, dumps, now_iso
from src.rollout.lifecycle_store import supports_rollout
from src.rules.evaluate import evaluate
from src.shadow.service import observe
from src.store.rules import RuleStore

log = logging.getLogger("mockbank")

NO_QUOTE = "No source sentence is recorded for this version of the rule."


class NoServingVersion(Exception):
    """No version of the rule can decide for this person."""


class BankDecision(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    decision: Decision
    effect: str  # what the decision means, in the rule's own words
    application_id: str
    rule_id: str
    rule_version: int
    in_rollout: bool  # is this person inside the current partial rollout?
    source_quote: str | None
    source_circular: str | None
    source_note: str | None = None  # why there is no quote, when there is none


def _route(
    store: RuleStore, rule_id: str, subject: str
) -> tuple[RuleVersion, RuleVersion, RuleVersion | None, bool]:
    """(live, serving, the other version while a rollout is partial, in rollout)"""
    live = store.get_live(rule_id)
    if live is None:
        raise NoServingVersion(f"{rule_id} has no live version.")
    if live.share is None or live.share == 100:
        return live, live, None, False
    previous = store.previous_stable(rule_id) if supports_rollout(store) else None
    inside = in_cohort(subject, live.share)
    if inside:
        return live, live, previous, True
    if previous is None:
        raise NoServingVersion(
            f"{rule_id} is live for {live.share}% and has no earlier version for everyone else."
        )
    return live, previous, live, False


def _answer(
    rule: RuleVersion, decision: Decision, application: dict[str, Any], inside: bool
) -> BankDecision:
    return BankDecision(
        decision=decision,
        effect=label_of(rule, decision),
        application_id=application["application_id"],
        rule_id=rule.rule_id,
        rule_version=rule.version,
        in_rollout=inside,
        source_quote=rule.source_quote,
        source_circular=rule.source_circular,
        source_note=None if rule.source_quote else NO_QUOTE,
    )


def decide(
    store: RuleStore, ledger: Ledger, rule_id: str, subject: str, application: dict[str, Any]
) -> BankDecision:
    live, serving, other, inside = _route(store, rule_id, subject)
    decision = evaluate(serving, application)
    try:
        ledger.record(
            "served_decisions",
            {
                "rule_id": rule_id,
                "version": serving.version,
                "live_version": live.version,
                "subject": subject,
                "outcome": decision.outcome,
                "effect": label_of(serving, decision),
                "other_version": other.version if other else None,
                "other_effect": label_of(other, evaluate(other, application)) if other else None,
                "application": dumps(application),
                "decided_at": now_iso(),
            },
        )
        # Shadow compares with what the live rule says, so only when everyone gets it.
        if serving.version == live.version and other is None:
            observe(store, ledger, application, live, decision)
    except Exception:
        # The borrower's decision must not depend on our record keeping. What was lost shows
        # up as missing coverage and missing monitor data, which block; it never passes a gate.
        log.exception("a decision was given but could not be recorded")
    return _answer(serving, decision, application, inside)


def current_for(
    store: RuleStore, ledger: Ledger, rule_id: str, subject: str
) -> BankDecision | None:
    """This person's latest application, decided by the version they get now. Records nothing."""
    found = ledger.rows(
        "SELECT application FROM served_decisions WHERE rule_id = ? AND subject = ? "
        "ORDER BY id DESC LIMIT 1",
        (rule_id, subject),
    )
    if not found:
        return None
    application = json.loads(found[0]["application"])
    _, serving, _, inside = _route(store, rule_id, subject)
    return _answer(serving, evaluate(serving, application), application, inside)

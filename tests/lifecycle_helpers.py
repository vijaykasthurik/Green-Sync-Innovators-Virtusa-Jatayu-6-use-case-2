"""Shared builders for the rule lifecycle tests. Decisions always come from evaluate()."""

from __future__ import annotations

import sys
from types import ModuleType, SimpleNamespace

from src.backtest.effects import effect_of
from src.contracts.rule import RuleVersion
from src.rules.evaluate import evaluate

RULE_ID = "RULE-MSE-COLLATERAL-01"
LAKH = 100_000


def rule(version: int = 1, threshold: int = 20 * LAKH, **changes) -> RuleVersion:
    data = {
        "rule_id": RULE_ID,
        "version": version,
        "dsl": f"IF borrower_class == 'MSE' AND facility_amount > {threshold} "
        "THEN require_collateral = TRUE",
        "action": "require",
        "subject": "Collateral",
        "source_quote": "The sentence behind the rule.",
        "source_circular": "CIRC-1",
        "created_at": "2025-07-01T00:00:00+00:00",
        "created_by": "test",
    }
    return RuleVersion(**(data | changes))


def application(i: int, amount: float, **changes) -> dict:
    return {
        "application_id": f"APP-{i:06d}",
        "customer_id": f"CUST-{i % 500:06d}",
        "decided_at": "2026-01-01T00:00:00Z",
        "loan_amount": amount,
        "facility_amount": amount,
        "currency": "INR",
        "borrower_class": "MSE",
        "purpose": "business",
        "sector": "trade",
        "existing_exposure": 0,
    } | changes


def recorded(live: RuleVersion, app: dict) -> dict:
    d = evaluate(live, app)
    return app | {
        "rule_id": live.rule_id,
        "rule_version": live.version,
        "decision": d.outcome,
        "effect": effect_of(live, d),
    }


def history(live: RuleVersion, amounts) -> list[dict]:
    return [recorded(live, application(i, a)) for i, a in enumerate(amounts, start=1)]


def connect_issue_desk(monkeypatch, issue_id: str | None = None) -> dict:
    """STAND-IN for ``src/issues`` (Denipal's branch), with the same functions and results.

    Change ``desk["open"]`` to raise or clear a critical issue.
    """
    desk = {"open": issue_id}
    store = SimpleNamespace(
        verify_chain=lambda: (True, None),
        iter_events=lambda: [{"event": "issue.reported"}],
        list=lambda: ["one old issue"],
    )
    module = ModuleType("src.issues")
    module.get_default_store = lambda: store
    module.has_open_critical = lambda rule_id, version, *, store=None: (
        desk["open"] is not None,
        desk["open"],
    )
    monkeypatch.setitem(sys.modules, "src.issues", module)
    return desk

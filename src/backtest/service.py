"""Score a stored draft: self-test, backtest, impact and validators, kept as one record.

This is the only place the evidence for "draft to shadow" is produced. Nothing accepts a
caller's word that a gate has passed.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict

from src.backtest.effects import INDETERMINATE, NO_MATCH
from src.backtest.harness import SelfTestFailed, run_backtest
from src.backtest.models import BacktestResult, SelfTestResult
from src.contracts.clause import ClauseRegistry
from src.contracts.rule import RuleStatus, RuleVersion, ValidationResult
from src.impact.analysis import ImpactResult, analyse_impact
from src.mockbank.history import known_versions, load_history, manifest_id
from src.rollout.ledger import Ledger, event, now_iso
from src.store.rules import RuleStore
from src.validation.validators import (
    validate_v1_structural,
    validate_v2_provenance,
    validate_v3_conflict,
    validate_v4_regression,
)


class Scoring(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    rule_id: str
    version: int
    compared_with: int
    self_test: SelfTestResult
    backtest: BacktestResult | None = None  # None: refused, see self_test.reason
    impact: ImpactResult | None = None
    validators: list[ValidationResult]
    scored_at: str

    def gates(self) -> dict[str, str | None]:
        """Each draft-to-shadow gate, with the reason it blocks or None when it passed."""
        failed = [v for v in self.validators if v.passed is not True]
        validators = "; ".join(
            f"{v.validator} {'could not run' if v.passed is None else 'failed'}: {v.reason}"
            for v in failed
        )
        return {
            "validators": validators or None,
            "selftest": None if self.self_test.passed else self.self_test.reason,
            "backtest": None if self.backtest else "the backtest was refused and has no result",
            "impact": (
                "impact was not computed" if self.impact is None else self.impact.blocked_by
            ),
        }


class NotScorable(Exception):
    """This version cannot be scored, with a reason a person can read."""


def served_history(ledger: Ledger, rule_id: str) -> tuple[list[dict[str, Any]], int]:
    """What the bank has decided since the committed history, as history rows, and the last id.

    The committed history can only hold the versions that were live when it was generated.
    With these rows the self-test also covers what the newest live version really decided.
    """
    found = ledger.rows(
        "SELECT id, version, subject, outcome, effect, application, decided_at "
        "FROM served_decisions WHERE rule_id = ? ORDER BY id",
        (rule_id,),
    )
    rows = []
    for r in found:
        application = json.loads(r["application"])
        took_effect = r["effect"] not in (NO_MATCH, INDETERMINATE)
        rows.append(
            application
            | {
                "customer_id": application.get("customer_id") or r["subject"],
                "decided_at": r["decided_at"],
                "rule_id": rule_id,
                "rule_version": r["version"],
                "decision": r["outcome"],
                "effect": r["effect"] if took_effect else None,
            }
        )
    return rows, found[-1]["id"] if found else 0


def score_draft(
    store: RuleStore,
    ledger: Ledger,
    rule_id: str,
    version: int,
    *,
    actor: str,
    registry: ClauseRegistry | None = None,
    live_rules: Sequence[RuleVersion] = (),
    history: Sequence[dict[str, Any]] | None = None,
) -> Scoring:
    draft = store.get_version(rule_id, version)
    if draft is None:
        raise KeyError(f"{rule_id}@{version}")
    if draft.status != RuleStatus.DRAFT:
        raise NotScorable(f"Version {version} is {draft.status.value}; only a draft is scored.")
    live = store.get_live(rule_id)
    if live is None:
        raise NotScorable(f"{rule_id} has no live version to compare the draft with.")

    # Versions the store knows win over the history's own copies: if the two ever differ,
    # the self-test must see what the store would really run, and fail.
    earlier = {r.version: r for r in known_versions(rule_id)}
    earlier.update({r.version: r for r in store.list_versions(rule_id)})
    if history is None:
        served, last = served_history(ledger, rule_id)
        history, manifest = load_history(rule_id=rule_id) + served, manifest_id()
        if served:
            # Served decisions are never changed or removed, so the last id fixes the set.
            manifest += f"+{len(served)} served decisions, last {last}"
    else:
        manifest = "supplied by caller"

    ledger.write(event(rule_id, version, "backtest.started", "ok", actor, live=live.version))
    backtest: BacktestResult | None = None
    impact: ImpactResult | None = None
    try:
        has_live_rows = any(
            r.get("rule_id") == rule_id and r.get("rule_version") == live.version for r in history
        )
        backtest = run_backtest(
            draft,
            live,
            history,
            earlier_versions=earlier.values(),
            history_manifest=manifest,
            allow_prior_baseline=not has_live_rows,
        )
        tested_reason = (
            f"All {backtest.rows} recorded decisions were reproduced."
            if has_live_rows
            else (
                f"All {backtest.rows} recorded decisions (prior versions) were reproduced; "
                f"live version {live.version} has no historical rows yet."
            )
        )
        tested = SelfTestResult(
            rule_id=rule_id,
            version=live.version,
            passed=True,
            rows=backtest.rows,
            disagreements=0,
            reason=tested_reason,
        )
        impact = analyse_impact(backtest)
    except SelfTestFailed as exc:
        tested = exc.result

    scoring = Scoring(
        rule_id=rule_id,
        version=version,
        compared_with=live.version,
        self_test=tested,
        backtest=backtest,
        impact=impact,
        validators=[
            validate_v1_structural(draft),
            validate_v2_provenance(draft, registry),
            validate_v3_conflict(draft, list(live_rules)),
            validate_v4_regression(draft, backtest),
        ],
        scored_at=now_iso(),
    )
    ledger.write(
        event(
            rule_id,
            version,
            "backtest.selftest",
            "ok" if tested.passed else "failed",
            actor,
            reason=tested.reason,
        ),
    )
    ledger.write(
        event(
            rule_id,
            version,
            "rule.validated",
            "ok" if scoring.gates()["validators"] is None else "blocked",
            actor,
            results=[v.model_dump() for v in scoring.validators],
        ),
    )
    if impact is not None:
        ledger.write(
            event(
                rule_id,
                version,
                "impact.computed",
                impact.gate,
                actor,
                blocked_by=impact.blocked_by,
                affected_customers=impact.affected_customers,
            ),
        )
    ledger.write(
        event(
            rule_id,
            version,
            "backtest.completed",
            "ok" if backtest else "refused",
            actor,
            changed=backtest.changed if backtest else None,
            rows=backtest.rows if backtest else None,
        ),
        "scorings",
        {
            "rule_id": rule_id,
            "version": version,
            "body": scoring.model_dump_json(),
            "actor": actor,
            "created_at": scoring.scored_at,
        },
    )
    return scoring


def latest_scoring(ledger: Ledger, rule_id: str, version: int) -> Scoring | None:
    found = ledger.rows(
        "SELECT body FROM scorings WHERE rule_id = ? AND version = ? ORDER BY id DESC LIMIT 1",
        (rule_id, version),
    )
    return Scoring(**json.loads(found[0]["body"])) if found else None

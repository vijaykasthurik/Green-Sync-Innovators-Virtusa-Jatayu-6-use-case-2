"""Shadow: evaluate the candidate on live traffic, record it, never apply it.

Shadow has no clock. It is finished when it has seen enough, and it says what is missing.
"""

from __future__ import annotations

import json
import logging
import threading
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from src.backtest.effects import AMOUNT_FIELD, amount_threshold, in_boundary_band, label_of
from src.backtest.models import BacktestResult
from src.backtest.service import latest_scoring
from src.contracts.rule import Decision, RuleStatus, RuleVersion
from src.rollout.ledger import Ledger, dumps, event, now_iso, trace_of
from src.rules.evaluate import evaluate
from src.store.rules import GateBlocked, RuleStore

log = logging.getLogger("shadow")

# Whether an application was kept for shadow. Never what the candidate decided.
ShadowRecord = Literal["saved", "failed", "not_running"]
_LOST_ACTION = "shadow.record_failed"
# Losses that could not even be noted in the ledger: (database, rule, version) -> applications.
_UNNOTED: dict[tuple[str, str, int], set[str]] = {}
_LOCK = threading.Lock()

# ---- what "seen enough" means, in one place. Both must hold. ----
# Different applications evaluated, whatever their amount.
MIN_EVALUATIONS = 200
# Of those, how many had an amount within 20 percent of the old or the new threshold. Only
# these can tell the two versions apart.
MIN_IN_BAND = 50
# A live amount may fall just outside the range the history happened to contain.
RANGE_TOLERANCE = 0.05


class ShadowDifference(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    application_id: str
    live_effect: str
    shadow_effect: str
    reason: str
    predicted: bool  # did the backtest see this same kind of change?
    evaluated_at: str
    application: dict[str, Any]


class ShadowResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    rule_id: str
    version: int
    evaluated: int
    agreed: int
    differed: int
    unexplained: int
    differences: list[ShadowDifference] = Field(default_factory=list)
    coverage_met: bool
    coverage_reason: str
    # Applications that were decided but could not be recorded here. Coverage is not met while
    # there are any. Deciding the same application again records it and clears it.
    not_recorded: list[str] = Field(default_factory=list)


def start_shadow(
    store: RuleStore, ledger: Ledger, rule_id: str, version: int, *, actor: str, actor_role: str
) -> RuleVersion:
    """Move a scored draft into shadow. The gates come from the stored scoring, nowhere else."""
    if store.get_version(rule_id, version) is None:
        raise KeyError(f"{rule_id}@{version}")
    scoring = latest_scoring(ledger, rule_id, version)
    if scoring is None:
        raise GateBlocked("backtest", "This draft has not been backtested yet.")
    live = store.get_live(rule_id)
    if live is None or live.version != scoring.compared_with:
        raise GateBlocked(
            "backtest",
            f"The live version changed since this draft was backtested against version "
            f"{scoring.compared_with}. Run the backtest again.",
        )
    gates = scoring.gates()
    for gate, why in gates.items():
        if why:
            raise GateBlocked(gate, why)
    started = store.set_status(
        rule_id,
        version,
        RuleStatus.SHADOW,
        actor=actor,
        actor_role=actor_role,
        gates_passed={g: why is None for g, why in gates.items()},
        gates_source="server",
        reason=f"shadow against live version {live.version}",
    )
    ledger.write(event(rule_id, version, "shadow.started", "ok", actor, live=live.version))
    return started


def observe(
    store: RuleStore,
    ledger: Ledger,
    application: dict[str, Any],
    live: RuleVersion,
    live_decision: Decision,
) -> ShadowRecord:
    """Evaluate every shadow version of this rule on one live application and record it.

    Never raises, and returns only whether it was recorded: the caller has no way to act on a
    shadow result, and a borrower's decision must not depend on our record keeping.
    """
    outcome: ShadowRecord = "not_running"
    for candidate in store.list_versions(live.rule_id):
        if candidate.status != RuleStatus.SHADOW:
            continue
        try:
            _record(ledger, application, live, live_decision, candidate)
        except Exception as exc:
            log.exception("a shadow evaluation could not be recorded")
            _note_loss(ledger, candidate, application["application_id"], exc)
            outcome = "failed"
        else:
            outcome = "failed" if outcome == "failed" else "saved"
    return outcome


def _note_loss(ledger: Ledger, candidate: RuleVersion, application_id: str, exc: Exception) -> None:
    rule_id, version = candidate.rule_id, candidate.version
    try:
        ledger.write(
            event(
                rule_id,
                version,
                _LOST_ACTION,
                "failed",
                "system",
                application_id=application_id,
                error=type(exc).__name__,
            )
        )
    except Exception:
        log.exception("the lost shadow evaluation could not be noted either")
        with _LOCK:
            _UNNOTED.setdefault((ledger.db_path, rule_id, version), set()).add(application_id)


def _not_recorded(ledger: Ledger, rule_id: str, version: int) -> list[str]:
    """Applications lost and not recorded since."""
    noted = ledger.rows(
        "SELECT payload_json FROM audit_events WHERE trace_id = ? AND span_id = ? AND action = ?",
        (trace_of(rule_id), f"{rule_id}@{version}", _LOST_ACTION),
    )
    lost = {json.loads(r["payload_json"])["application_id"] for r in noted}
    with _LOCK:
        lost |= _UNNOTED.get((ledger.db_path, rule_id, version), set())
    if not lost:
        return []
    kept = ledger.rows(
        "SELECT DISTINCT application_id FROM shadow_evaluations WHERE rule_id = ? AND version = ?",
        (rule_id, version),
    )
    return sorted(lost - {r["application_id"] for r in kept})


def _record(
    ledger: Ledger,
    application: dict[str, Any],
    live: RuleVersion,
    live_decision: Decision,
    candidate: RuleVersion,
) -> None:
    decision = evaluate(candidate, application)
    thresholds = [t for t in map(amount_threshold, (live, candidate)) if t is not None]
    ledger.record(
        "shadow_evaluations",
        {
            "rule_id": live.rule_id,
            "version": candidate.version,
            "live_version": live.version,
            "application_id": application["application_id"],
            "live_effect": label_of(live, live_decision),
            "shadow_effect": label_of(candidate, decision),
            "reason": decision.reason,
            "in_band": int(in_boundary_band(application, thresholds)),
            "application": dumps(application),
            "evaluated_at": now_iso(),
        },
    )


def _was_predicted(backtest: BacktestResult | None, row: dict[str, Any], app: dict) -> bool:
    if backtest is None:
        return False
    amount = app.get(AMOUNT_FIELD)
    for t in backtest.transitions:
        if (t.before, t.after) != (row["live_effect"], row["shadow_effect"]):
            continue
        if t.min_amount is None or t.max_amount is None:
            return True
        if amount is None:
            return False
        low, high = t.min_amount * (1 - RANGE_TOLERANCE), t.max_amount * (1 + RANGE_TOLERANCE)
        return low <= float(amount) <= high
    return False


def shadow_result(store: RuleStore, ledger: Ledger, rule_id: str, version: int) -> ShadowResult:
    candidate = store.get_version(rule_id, version)
    if candidate is None:
        raise KeyError(f"{rule_id}@{version}")
    scoring = latest_scoring(ledger, rule_id, version)
    where = "FROM shadow_evaluations WHERE rule_id = ? AND version = ?"
    key = (rule_id, version)
    evaluated = ledger.count(f"SELECT COUNT(*) {where}", key)
    distinct = ledger.count(f"SELECT COUNT(DISTINCT application_id) {where}", key)
    in_band = ledger.count(f"SELECT COUNT(DISTINCT application_id) {where} AND in_band = 1", key)
    differences = []
    for row in ledger.rows(f"SELECT * {where} AND live_effect != shadow_effect ORDER BY id", key):
        app = json.loads(row["application"])
        differences.append(
            ShadowDifference(
                application_id=row["application_id"],
                live_effect=row["live_effect"],
                shadow_effect=row["shadow_effect"],
                reason=row["reason"],
                predicted=_was_predicted(scoring.backtest if scoring else None, row, app),
                evaluated_at=row["evaluated_at"],
                application=app,
            )
        )

    compared = store.get_version(rule_id, scoring.compared_with) if scoring else None
    has_band = any(amount_threshold(r) is not None for r in (candidate, compared) if r)
    missing = []
    if distinct < MIN_EVALUATIONS:
        missing.append(f"{distinct} of {MIN_EVALUATIONS} applications evaluated")
    if has_band and in_band < MIN_IN_BAND:
        missing.append(f"{in_band} of {MIN_IN_BAND} applications near the threshold")
    lost = _not_recorded(ledger, rule_id, version)
    if lost:
        missing.append(
            f"{len(lost)} applications could not be recorded and must be decided again "
            f"({', '.join(lost[:5])}{', ...' if len(lost) > 5 else ''})"
        )
    if missing:
        reason = "Not enough seen yet: " + "; ".join(missing) + "."
    elif has_band:
        reason = f"{distinct} applications evaluated, {in_band} of them near the threshold."
    else:
        reason = (
            f"{distinct} applications evaluated. This rule tests no amount, so there is no "
            "threshold to be near."
        )
    return ShadowResult(
        rule_id=rule_id,
        version=version,
        evaluated=evaluated,
        agreed=evaluated - len(differences),
        differed=len(differences),
        unexplained=sum(not d.predicted for d in differences),
        differences=differences,
        coverage_met=not missing,
        coverage_reason=reason,
        not_recorded=lost,
    )

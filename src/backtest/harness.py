"""The backtest harness, and the self-test that makes its numbers mean anything.

Before a draft is scored, the harness replays the rules that made the recorded decisions and
must reproduce every one. If it cannot, ``run_backtest`` raises: a number from a harness that
cannot reproduce the present is worse than no number.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from typing import Any

from src.backtest.effects import AMOUNT_FIELD, INDETERMINATE, effect_of, label_of
from src.backtest.models import (
    BacktestResult,
    ChangedRow,
    Direction,
    Disagreement,
    SelfTestResult,
    Transition,
)
from src.contracts.rule import Decision, RuleVersion
from src.rules.evaluate import evaluate

SAMPLE_SIZE = 20
SEGMENT_FIELDS = ("borrower_class", "sector", "purpose")
# What the bank recorded about a row. Everything else in the row is the application itself.
_RECORD_FIELDS = ("rule_id", "rule_version", "decision", "effect")


class SelfTestFailed(RuntimeError):
    """The harness could not reproduce the recorded decisions, so it refuses to score."""

    def __init__(self, result: SelfTestResult) -> None:
        self.result = result
        super().__init__(f"Backtest refused: {result.reason}")


def application_of(row: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if k not in _RECORD_FIELDS}


def self_test(
    history: Sequence[dict[str, Any]],
    live_rule: RuleVersion,
    earlier_versions: Iterable[RuleVersion] = (),
    *,
    allow_prior_baseline: bool = False,
) -> SelfTestResult:
    """Replay the recorded decisions and compare each with what was recorded.

    Rows the live version decided are replayed with it. A history that spans a version change
    also holds rows an earlier version decided; those are replayed with that version, passed
    in ``earlier_versions``. A row whose version was not supplied is a failure, not a skip.
    When ``allow_prior_baseline`` is True (post-rollout scoring before history includes the
    new live version), prior recorded versions must still exist and reproduce 100%.
    """
    versions = {v.version: v for v in earlier_versions if v.rule_id == live_rule.rule_id}
    versions[live_rule.version] = live_rule
    rows = [r for r in history if r["rule_id"] == live_rule.rule_id]

    def result(
        passed: bool, reason: str, bad: int = 0, first: Disagreement | None = None
    ) -> SelfTestResult:
        return SelfTestResult(
            rule_id=live_rule.rule_id,
            version=live_rule.version,
            passed=passed,
            rows=len(rows),
            disagreements=bad,
            first_disagreement=first,
            reason=reason,
        )

    has_live_rows = any(r["rule_version"] == live_rule.version for r in rows)
    if not rows:
        return result(
            False,
            f"The history holds no decisions made by {live_rule.rule_id}, "
            "so there is nothing to reproduce.",
        )
    if not has_live_rows and not allow_prior_baseline:
        return result(
            False,
            f"The history holds no decisions made by {live_rule.rule_id} version "
            f"{live_rule.version}, so there is nothing to reproduce.",
        )
    missing = sorted({r["rule_version"] for r in rows} - set(versions))
    if missing:
        return result(
            False,
            f"The history holds decisions made by version {missing[0]} of "
            f"{live_rule.rule_id}, whose text was not supplied.",
        )

    bad = 0
    first: Disagreement | None = None
    for row in rows:
        rule = versions[row["rule_version"]]
        application = application_of(row)
        decision = evaluate(rule, application)
        if decision.outcome == row["decision"] and (
            "effect" not in row or effect_of(rule, decision) == row["effect"]
        ):
            continue
        bad += 1
        if first is None:
            first = Disagreement(
                application_id=row["application_id"],
                decided_at=row["decided_at"],
                rule_version=row["rule_version"],
                recorded_decision=row["decision"],
                replayed_decision=decision.outcome,
                reason=decision.reason,
                application=application,
            )
    if first is None:
        if has_live_rows:
            return result(True, f"All {len(rows)} recorded decisions were reproduced.")
        return result(
            True,
            f"All {len(rows)} recorded decisions (prior versions) were reproduced; "
            f"live version {live_rule.version} has no historical rows yet.",
        )
    return result(
        False,
        f"{bad} of {len(rows)} recorded decisions were not reproduced. First: "
        f"{first.application_id} was recorded as '{first.recorded_decision}' but replays "
        f"as '{first.replayed_decision}'.",
        bad,
        first,
    )


def direction_of(
    before_rule: RuleVersion, before: Decision, after_rule: RuleVersion, after: Decision
) -> str:
    """'stricter', 'looser' or 'unclassified' for a decision that changed."""
    if INDETERMINATE in (before.outcome, after.outcome) or before.matched == after.matched:
        return "unclassified"
    if before_rule.action != after_rule.action:
        return "unclassified"  # taking effect no longer means the same thing
    tightened = after.matched != (after_rule.action == "permit")
    return "stricter" if tightened else "looser"


def run_backtest(
    draft: RuleVersion,
    live_rule: RuleVersion,
    history: Sequence[dict[str, Any]],
    *,
    earlier_versions: Iterable[RuleVersion] = (),
    history_manifest: str,
    ran_at: str | None = None,
    allow_prior_baseline: bool = False,
) -> BacktestResult:
    """Score ``draft`` against ``live_rule`` over the history. Raises if the self-test fails.

    The comparison is draft against live on every application, not draft against what was
    recorded: a row an older version decided would otherwise show that old change as this
    draft's doing, and a draft identical to the live rule would not score zero.
    """
    if draft.rule_id != live_rule.rule_id:
        raise ValueError(f"{draft.rule_id} cannot be scored against {live_rule.rule_id}.")
    checked = self_test(
        history, live_rule, earlier_versions, allow_prior_baseline=allow_prior_baseline
    )
    if not checked.passed:
        raise SelfTestFailed(checked)

    rows = [r for r in history if r["rule_id"] == live_rule.rule_id]
    changed: list[ChangedRow] = []
    indeterminate = 0
    for row in rows:
        application = application_of(row)
        before, after = evaluate(live_rule, application), evaluate(draft, application)
        indeterminate += after.outcome == INDETERMINATE
        was, now = label_of(live_rule, before), label_of(draft, after)
        if was == now:
            continue
        changed.append(
            ChangedRow(
                application_id=row["application_id"],
                customer_id=row["customer_id"],
                decided_at=row["decided_at"],
                before=was,
                after=now,
                direction=direction_of(live_rule, before, draft, after),
                reason=after.reason,
                application=application,
            )
        )

    return BacktestResult(
        rule_id=draft.rule_id,
        version=draft.version,
        compared_with=live_rule.version,
        self_test_passed=True,
        rows=len(rows),
        changed=len(changed),
        changed_pct=round(100 * len(changed) / len(rows), 2),
        indeterminate=indeterminate,
        direction=Direction(**Counter(c.direction for c in changed)),
        transitions=_transitions(changed),
        sample_changed=_sample(changed),
        affected_customers=len({c.customer_id for c in changed}),
        affected_applications=len({c.application_id for c in changed}),
        segments={
            f: dict(sorted(Counter(str(c.application.get(f)) for c in changed).items()))
            for f in SEGMENT_FIELDS
        },
        ran_at=ran_at or datetime.now(UTC).isoformat(),
        history_manifest=history_manifest,
    )


def _transitions(changed: list[ChangedRow]) -> list[Transition]:
    groups: dict[tuple[str, str], list[ChangedRow]] = defaultdict(list)
    for c in changed:
        groups[(c.before, c.after)].append(c)
    out = []
    for (before, after), members in sorted(groups.items()):
        amounts = [
            float(c.application[AMOUNT_FIELD])
            for c in members
            if c.application.get(AMOUNT_FIELD) is not None
        ]
        out.append(
            Transition(
                before=before,
                after=after,
                count=len(members),
                min_amount=min(amounts, default=None),
                max_amount=max(amounts, default=None),
            )
        )
    return out


def _sample(changed: list[ChangedRow]) -> list[ChangedRow]:
    """Up to SAMPLE_SIZE rows, taken in turn from each direction that occurred.

    Taking simply the first rows could hide a rare movement the wrong way, which is exactly
    what a reviewer needs to see.
    """
    groups: dict[str, list[ChangedRow]] = defaultdict(list)
    for c in changed:
        groups[c.direction].append(c)
    turns = [(i, d, c) for d, g in groups.items() for i, c in enumerate(g[:SAMPLE_SIZE])]
    turns.sort(key=lambda t: (t[0], t[1]))
    return [c for _, _, c in turns[:SAMPLE_SIZE]]

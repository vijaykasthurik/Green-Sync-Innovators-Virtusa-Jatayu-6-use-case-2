"""Tests for RuleStore rollout methods, audit detail, and post-rollout self-test."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.backtest.harness import self_test
from src.contracts.obligation import ThresholdSpec
from src.contracts.rule import RuleStatus, RuleVersion
from src.rules.evaluate import evaluate
from src.store.rules import GateBlocked, IllegalTransition, NotAuthorised, RuleStore


def _rule(rule_id: str, version: int, limit: float) -> RuleVersion:
    return RuleVersion(
        rule_id=rule_id,
        version=version,
        status=RuleStatus.DRAFT,
        dsl=f"IF borrower_class == 'MSE' AND facility_amount > {limit:g} "
        "THEN require_collateral = TRUE",
        action="require",
        subject="MSE collateral",
        threshold=ThresholdSpec(value=limit, unit="INR", comparator="<="),
        created_at=datetime.now(UTC).isoformat(),
        created_by="u-analyst",
    )


def _seed_live(store: RuleStore, rule_id: str, version: int, limit: float) -> RuleVersion:
    store.create_draft(_rule(rule_id, version, limit), actor="u-analyst", role="analyst")
    store.set_status(
        rule_id,
        version,
        RuleStatus.SHADOW,
        actor="u-admin",
        actor_role="admin",
        gates_passed={g: True for g in ("validators", "backtest", "selftest", "impact")},
        gates_source="server",
        reason="seeded shadow",
    )
    return store.set_status(
        rule_id,
        version,
        RuleStatus.LIVE,
        actor="u-admin",
        actor_role="admin",
        share=100,
        gates_passed={g: True for g in ("gate2", "shadow_coverage", "no_unexplained_disagreement")},
        gates_source="server",
        reason="seeded live",
    )


def test_promote_set_share_previous_stable_and_rollback_chain(tmp_path: Path):
    store = RuleStore(tmp_path / "rules.sqlite3")
    rule_id = "RULE-ROLLOUT-1"
    _seed_live(store, rule_id, 1, 500000)

    # Draft v2 -> shadow
    store.create_draft(_rule(rule_id, 2, 2000000), actor="u-analyst", role="analyst")
    store.set_status(
        rule_id,
        2,
        RuleStatus.SHADOW,
        actor="u-admin",
        actor_role="admin",
        gates_passed={g: True for g in ("validators", "backtest", "selftest", "impact")},
        gates_source="server",
        reason="ready",
    )

    live_gates = {g: True for g in ("gate2", "shadow_coverage", "no_unexplained_disagreement")}

    # Non-admin refused on promote_candidate
    with pytest.raises(NotAuthorised):
        store.promote_candidate(
            rule_id, 2, share=5, actor="u-a", actor_role="analyst",
            gates_passed=live_gates, gates_source="server", reason="nope",
        )

    # Missing gate refused
    with pytest.raises(GateBlocked):
        store.promote_candidate(
            rule_id, 2, share=5, actor="u-admin", actor_role="admin",
            gates_passed={"gate2": True}, gates_source="server", reason="nope",
        )

    # Promote v2 -> live at 5%, retiring v1
    promoted = store.promote_candidate(
        rule_id, 2, share=5, actor="u-admin", actor_role="admin",
        gates_passed=live_gates, gates_source="server", reason="stage 1",
    )
    assert promoted.status == RuleStatus.LIVE and promoted.share == 5
    assert store.get_version(rule_id, 1).status == RuleStatus.RETIRED
    assert store.previous_stable(rule_id).version == 1
    assert store.verify_audit_chain() == (True, None)

    # Audit records server gate results
    audits = store.list_audit(rule_id)
    adv = [a for a in audits if a["action"] == "rollout.advance"][-1]
    detail = json.loads(adv["detail"])
    assert detail["gates_source"] == "server"
    assert detail["gates_checked"] == live_gates

    # set_share optimistic lock
    with pytest.raises(IllegalTransition):
        store.set_share(
            rule_id, 2, share=25, expected_share=50, actor="u-admin",
            actor_role="ADMIN", reason="stale",
        )

    updated = store.set_share(
        rule_id, 2, share=25, expected_share=5, actor="u-admin",
        actor_role="ADMIN", reason="stage 2",
    )
    assert updated.share == 25
    assert store.verify_audit_chain() == (True, None)

    # Roll back without any gates -> v1 restored to live at its prior share (100)
    restored = store.rollback_live(
        rule_id, actor="u-admin", actor_role="admin",
        reason="critical issue", issue_id="ISS-0007",
    )
    assert restored.version == 1 and restored.status == RuleStatus.LIVE and restored.share == 100
    assert store.get_version(rule_id, 2).status == RuleStatus.RETIRED
    assert store.verify_audit_chain() == (True, None)


def test_self_test_post_rollout_allows_prior_baseline_only_when_explicit():
    v7 = _rule("RULE-1", 7, 500000)
    v8 = _rule("RULE-1", 8, 2000000)
    app = {"application_id": "APP-1", "decided_at": "2026-01-01T00:00:00Z",
           "borrower_class": "MSE", "facility_amount": 800000}
    dec = evaluate(v7, app)
    history = [{**app, "rule_id": "RULE-1", "rule_version": 7, "decision": dec.outcome}]

    # Default strict mode refuses when live version has no rows
    strict = self_test(history, v8, earlier_versions=[v7])
    assert strict.passed is False

    # Post-rollout prior-baseline mode reproduces prior version 100% and states why honestly
    post = self_test(history, v8, earlier_versions=[v7], allow_prior_baseline=True)
    assert post.passed is True
    assert "no historical rows yet" in post.reason

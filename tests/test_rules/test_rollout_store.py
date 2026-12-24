"""Tests for RuleStore rollout methods (promote_candidate, set_share, previous_stable, rollback)."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.contracts.obligation import ThresholdSpec
from src.contracts.rule import RuleStatus, RuleVersion
from src.store.rules import GateBlocked, IllegalTransition, NotAuthorised, RuleStore

_SHADOW_GATES = {g: True for g in ("validators", "backtest", "selftest", "impact")}
_LIVE_GATES = {g: True for g in ("gate2", "shadow_coverage", "no_unexplained_disagreement")}


def _rule(rule_id: str, version: int) -> RuleVersion:
    return RuleVersion(
        rule_id=rule_id,
        version=version,
        status=RuleStatus.DRAFT,
        description=f"Rule {rule_id} v{version}",
        dsl=(
            "IF borrower_class == 'MSE' AND facility_amount > 500000 "
            "THEN require_collateral = TRUE"
        ),
        action="require",
        subject="Collateral requirement for MSE credit facilities",
        document_id="KVB-MSME-POLICY",
        keywords=["collateral", "mse"],
        threshold=ThresholdSpec(value=500000, unit="INR", comparator="<="),
        exceptions=[],
        source_circular="RBI-TEST-2026",
        source_quote="Banks shall not accept collateral security for MSE loans up to Rs. 20 lakh.",
        created_at="2026-12-24T00:00:00+00:00",
        created_by="u-admin",
    )


def _setup_v1_live_v2_shadow(store: RuleStore, rule_id: str = "RULE-ROLLOUT-01") -> None:
    store.create_draft(_rule(rule_id, 1), actor="u-1", role="analyst")
    store.set_status(
        rule_id,
        1,
        RuleStatus.SHADOW,
        actor="u-c",
        actor_role="compliance",
        gates_passed=_SHADOW_GATES,
    )
    store.set_status(
        rule_id,
        1,
        RuleStatus.LIVE,
        actor="u-a",
        actor_role="admin",
        share=100,
        gates_passed=_LIVE_GATES,
    )
    store.create_draft(_rule(rule_id, 2), actor="u-1", role="analyst")
    store.set_status(
        rule_id,
        2,
        RuleStatus.SHADOW,
        actor="u-c",
        actor_role="compliance",
        gates_passed=_SHADOW_GATES,
    )


def test_promote_set_share_rollback_audit_and_chain_verifies(tmp_path: Path) -> None:
    store = RuleStore(tmp_path / "rollout.sqlite3")
    _setup_v1_live_v2_shadow(store)

    # Promote v2 at 10% share, superseding v1
    v2 = store.promote_candidate(
        "RULE-ROLLOUT-01",
        2,
        share=10,
        actor="u-a",
        actor_role="admin",
        gates_passed=_LIVE_GATES,
        reason="Initial canary",
    )
    assert v2.status == RuleStatus.LIVE and v2.share == 10
    v1 = store.get_version("RULE-ROLLOUT-01", 1)
    assert v1 is not None and v1.status == RuleStatus.RETIRED and v1.share == 100

    prev = store.previous_stable("RULE-ROLLOUT-01")
    assert prev is not None and prev.version == 1

    # Advance share 10 -> 25
    v2 = store.set_share(
        "RULE-ROLLOUT-01",
        2,
        share=25,
        expected_share=10,
        actor="u-a",
        actor_role="admin",
        reason="Clean canary metrics",
    )
    assert v2.share == 25

    # Halt share 25 -> 0
    v2 = store.set_share(
        "RULE-ROLLOUT-01",
        2,
        share=0,
        expected_share=25,
        actor="u-a",
        actor_role="admin",
        reason="Pause for review",
    )
    assert v2.share == 0

    # Rollback to v1
    restored = store.rollback_live(
        "RULE-ROLLOUT-01",
        actor="u-a",
        actor_role="admin",
        reason="Disagreement observed",
        issue_id="ISS-101",
    )
    assert restored.version == 1
    assert restored.status == RuleStatus.LIVE
    assert restored.share == 100
    v2_after = store.get_version("RULE-ROLLOUT-01", 2)
    assert v2_after is not None and v2_after.status == RuleStatus.RETIRED

    # Verify audit actions and unbroken SHA-256 hash chain
    actions = [e["action"] for e in store.list_audit("RULE-ROLLOUT-01")]
    assert "rollout.advance" in actions
    assert "rollout.halt" in actions
    assert "rollout.rollback" in actions
    ok, bad_idx = store.verify_audit_chain()
    assert ok is True and bad_idx is None


def test_rollout_role_checks_require_admin(tmp_path: Path) -> None:
    store = RuleStore(tmp_path / "roles.sqlite3")
    _setup_v1_live_v2_shadow(store)

    for bad_role in ("analyst", "compliance", "approver"):
        with pytest.raises(NotAuthorised):
            store.promote_candidate(
                "RULE-ROLLOUT-01",
                2,
                share=10,
                actor="u-x",
                actor_role=bad_role,
                gates_passed=_LIVE_GATES,
                reason="nope",
            )

    store.promote_candidate(
        "RULE-ROLLOUT-01",
        2,
        share=10,
        actor="u-a",
        actor_role="admin",
        gates_passed=_LIVE_GATES,
        reason="ok",
    )

    for bad_role in ("analyst", "compliance", "approver"):
        with pytest.raises(NotAuthorised):
            store.set_share(
                "RULE-ROLLOUT-01",
                2,
                share=25,
                expected_share=10,
                actor="u-x",
                actor_role=bad_role,
                reason="nope",
            )
        with pytest.raises(NotAuthorised):
            store.rollback_live(
                "RULE-ROLLOUT-01",
                actor="u-x",
                actor_role=bad_role,
                reason="nope",
                issue_id="ISS-1",
            )


def test_rollout_transition_and_gate_refusals(tmp_path: Path) -> None:
    store = RuleStore(tmp_path / "transitions.sqlite3")
    store.create_draft(_rule("R-1", 1), actor="u-1", role="analyst")

    # Cannot rollback when nothing is live or no previous version exists
    assert store.previous_stable("R-1") is None
    with pytest.raises(IllegalTransition):
        store.rollback_live("R-1", actor="u-a", actor_role="admin", reason="none", issue_id="ISS-0")

    # Cannot promote a draft directly
    with pytest.raises(IllegalTransition):
        store.promote_candidate(
            "R-1",
            1,
            share=10,
            actor="u-a",
            actor_role="admin",
            gates_passed=_LIVE_GATES,
            reason="skip",
        )

    store.set_status(
        "R-1",
        1,
        RuleStatus.SHADOW,
        actor="u-c",
        actor_role="compliance",
        gates_passed=_SHADOW_GATES,
    )

    # GateBlocked when live gate missing
    with pytest.raises(GateBlocked):
        store.promote_candidate(
            "R-1",
            1,
            share=10,
            actor="u-a",
            actor_role="admin",
            gates_passed={"gate2": True},
            reason="missing",
        )

    # Valid promote at 10% share (no previous version)
    store.promote_candidate(
        "R-1",
        1,
        share=10,
        actor="u-a",
        actor_role="admin",
        gates_passed=_LIVE_GATES,
        reason="first",
    )
    assert store.previous_stable("R-1") is None
    with pytest.raises(IllegalTransition):
        store.rollback_live(
            "R-1", actor="u-a", actor_role="admin", reason="no prev", issue_id="ISS"
        )

    # Optimistic-lock refusal on stale expected_share
    with pytest.raises(IllegalTransition):
        store.set_share(
            "R-1",
            1,
            share=50,
            expected_share=25,
            actor="u-a",
            actor_role="admin",
            reason="stale",
        )

    # Invalid share bounds refused
    with pytest.raises(ValueError, match="share must be between 0 and 100"):
        store.set_share(
            "R-1",
            1,
            share=150,
            expected_share=10,
            actor="u-a",
            actor_role="admin",
            reason="oob",
        )

    # Cannot promote v2 while v1 is still mid-rollout (share != 100 / None)
    store.create_draft(_rule("R-1", 2), actor="u-1", role="analyst")
    store.set_status(
        "R-1",
        2,
        RuleStatus.SHADOW,
        actor="u-c",
        actor_role="compliance",
        gates_passed=_SHADOW_GATES,
    )
    with pytest.raises(IllegalTransition, match="still being rolled out"):
        store.promote_candidate(
            "R-1",
            2,
            share=10,
            actor="u-a",
            actor_role="admin",
            gates_passed=_LIVE_GATES,
            reason="mid",
        )

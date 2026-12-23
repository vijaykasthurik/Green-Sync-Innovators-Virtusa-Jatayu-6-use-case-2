from __future__ import annotations

import sqlite3

import pytest

from src.contracts.rule import RuleStatus
from src.gate2.signatures import SignatureRefused, gate2_state, revise_rejected, sign
from src.rollout.ledger import Ledger, trace_of
from src.store.rules import NotAuthorised, RuleStore
from tests.lifecycle_helpers import RULE_ID, rule


@pytest.fixture()
def env(tmp_path):
    store, ledger = RuleStore(tmp_path / "rules.db"), Ledger(tmp_path / "life.db")
    store.create_draft(rule(2), actor="author")
    yield store, ledger
    ledger.close()


def put(env, leg, actor=None, role=None, decision="approve", version=2, **kw):
    return sign(
        *env, RULE_ID, version, leg=leg, decision=decision, actor=actor or f"u-{leg}",
        actor_name=f"Name {actor or leg}", actor_role=role or leg, **kw,
    )  # fmt: skip


def test_all_three_legs_are_required(env):
    assert put(env, "compliance").waiting_for == ["risk", "it"]
    s = put(env, "risk")
    assert s.status == "waiting" and s.blocked_by == "Gate 2 is waiting for: it"
    assert put(env, "it").status == "passed"


def test_an_admin_cannot_satisfy_the_gate(env):
    for leg in ("compliance", "risk", "it"):
        with pytest.raises(NotAuthorised):
            put(env, leg, actor="boss", role="admin")
    assert gate2_state(env[1], RULE_ID, 2).signatures == []


def test_one_person_cannot_sign_two_legs_even_after_a_role_change(env):
    put(env, "compliance", actor="same")
    with pytest.raises(SignatureRefused, match="already signed"):
        put(env, "risk", actor="same", role="risk")
    # and the database refuses it without the Python check
    with pytest.raises(sqlite3.IntegrityError):
        env[1].record("gate2_signatures", {
            "rule_id": RULE_ID, "version": 2, "leg": "risk", "decision": "approve", "reason": "",
            "actor": "same", "actor_name": "x", "signed_at": "t"})  # fmt: skip


def test_a_leg_is_signed_once_and_signatures_are_append_only(env):
    put(env, "it")
    with pytest.raises(SignatureRefused):
        put(env, "it", actor="another")
    for sql in ("UPDATE gate2_signatures SET decision='reject'", "DELETE FROM gate2_signatures"):
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            env[1]._conn.execute(sql)


def test_a_rejection_closes_the_gate_and_a_revision_is_a_new_version(env):
    store, ledger = env
    before = store.get_version(RULE_ID, 2)
    with pytest.raises(ValueError):
        put(env, "risk", decision="reject", reason="no destination")
    s = put(env, "risk", decision="reject", reason="Limit too high", destination="authoring")
    assert s.status == "rejected" and "Limit too high" in s.blocked_by
    with pytest.raises(SignatureRefused, match="closed"):
        put(env, "it")
    new = revise_rejected(
        store, ledger, RULE_ID, 2, actor="author", actor_role="analyst", description="v3"
    )
    assert (new.version, new.parent_version, new.status) == (3, 2, RuleStatus.DRAFT)
    assert store.get_version(RULE_ID, 2) == before
    assert gate2_state(ledger, RULE_ID, 3).signatures == []


def test_a_closed_or_unrejected_version_cannot_be_revised(env):
    with pytest.raises(SignatureRefused):
        revise_rejected(*env, RULE_ID, 2, actor="a", actor_role="analyst")
    put(env, "it", decision="reject", reason="Not wanted", destination="closed")
    with pytest.raises(SignatureRefused, match="closed for good"):
        revise_rejected(*env, RULE_ID, 2, actor="a", actor_role="analyst")


def test_signatures_are_audited_with_names_and_the_chain_verifies(env):
    put(env, "compliance")
    events = env[1].list_events(trace_of(RULE_ID))
    assert events[-1]["action"] == "gate2.signed"
    assert events[-1]["payload"]["name"] == "Name compliance"
    assert env[1].verify_chain()


def test_a_failed_audit_leaves_no_signature(env, monkeypatch):
    def fail(_):
        raise RuntimeError("audit down")

    monkeypatch.setattr(env[1], "append", fail)
    with pytest.raises(RuntimeError):
        put(env, "it")
    assert gate2_state(env[1], RULE_ID, 2).signatures == []

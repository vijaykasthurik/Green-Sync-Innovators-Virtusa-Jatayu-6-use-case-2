"""Comprehensive tests for Milestones 1–4: RuleStore, Writer, Evaluate, Validators, API."""

from __future__ import annotations

import datetime as dt_mod
import random
import sqlite3
from pathlib import Path

import pytest

from src.checks.c5_diff import _extract_dsl_threshold
from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.enums import SourceKind
from src.contracts.fragment import TextFragment
from src.contracts.obligation import Obligation, ThresholdSpec
from src.contracts.rule import RuleStatus, RuleVersion
from src.rules.adapt import to_rule_record
from src.rules.evaluate import evaluate
from src.rules.writer import draft_from_change_intent
from src.store.rules import GateBlocked, IllegalTransition, NotAuthorised, RuleStore
from src.validation.validators import (
    validate_v1_structural,
    validate_v2_provenance,
    validate_v3_conflict,
    validate_v4_regression,
)


def _rule(
    rule_id: str = "RULE-MSE-COLLATERAL-01",
    version: int = 1,
    status: RuleStatus = RuleStatus.DRAFT,
    dsl: str = (
        "IF borrower_class == 'MSE' AND facility_amount > 500000 THEN require_collateral = TRUE"
    ),
    threshold: ThresholdSpec | None = None,
    exceptions: list[str] | None = None,
) -> RuleVersion:
    return RuleVersion(
        rule_id=rule_id,
        version=version,
        status=status,
        description="Collateral requirement",
        dsl=dsl,
        action="require",
        subject="Collateral requirement for MSE credit facilities",
        document_id="KVB-MSME-POLICY",
        keywords=["collateral", "mse"],
        threshold=threshold or ThresholdSpec(value=500000, unit="INR", comparator="<="),
        exceptions=exceptions or [],
        source_circular="RBI-TEST-2026",
        source_quote="Banks shall not accept collateral security for MSE loans up to Rs. 20 lakh.",
        created_at="2026-12-23T00:00:00+00:00",
        created_by="u-admin",
    )


# ------------------------------------------------------------------ Milestone 1: RuleStore


def test_store_append_only_triggers_and_one_live_index(tmp_path: Path):
    db = tmp_path / "rules.sqlite3"
    store = RuleStore(db)
    r1 = store.create_draft(_rule(version=1), actor="u-1", role="analyst")
    assert r1.status == RuleStatus.DRAFT

    # Bypass Python wrapper with a raw cursor — DB trigger must refuse UPDATE of locked column
    con = sqlite3.connect(db)
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        con.execute("UPDATE rule_versions SET dsl = 'hacked' WHERE rule_id = ?", (r1.rule_id,))
    # DB trigger must refuse DELETE
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        con.execute("DELETE FROM rule_versions WHERE rule_id = ?", (r1.rule_id,))
    con.close()

    # Promote v1 to live through legal gates
    all_shadow = {g: True for g in ("validators", "backtest", "selftest", "impact")}
    all_live = {g: True for g in ("gate2", "shadow_coverage", "no_unexplained_disagreement")}
    store.set_status(
        r1.rule_id,
        1,
        RuleStatus.SHADOW,
        actor="u-1",
        actor_role="compliance",
        gates_passed=all_shadow,
    )
    store.set_status(
        r1.rule_id,
        1,
        RuleStatus.LIVE,
        actor="u-a",
        actor_role="admin",
        share=100,
        gates_passed=all_live,
    )

    # Second live version for same rule must fail at DB unique index level
    store.create_draft(_rule(version=2), actor="u-1", role="analyst")
    con = sqlite3.connect(db)
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "UPDATE rule_versions SET status = 'live' WHERE rule_id = ? AND version = 2",
            (r1.rule_id,),
        )
    con.close()

    ok, bad_idx = store.verify_audit_chain()
    assert ok is True and bad_idx is None


def test_store_transitions_gates_and_atomic_audit_rollback(tmp_path: Path, monkeypatch):
    store = RuleStore(tmp_path / "rules.sqlite3")
    r = store.create_draft(_rule(version=1), actor="u-1", role="analyst")

    # Wrong role refused
    with pytest.raises(NotAuthorised):
        store.set_status(r.rule_id, 1, RuleStatus.SHADOW, actor="u-1", actor_role="analyst")

    # GateBlocked carries readable gate name
    with pytest.raises(GateBlocked) as exc:
        store.set_status(
            r.rule_id, 1, RuleStatus.SHADOW, actor="u-c", actor_role="compliance", gates_passed={}
        )
    assert exc.value.gate == "validators"
    assert "validators" in str(exc.value)

    # Skipping draft -> live is illegal
    with pytest.raises(IllegalTransition):
        store.set_status(r.rule_id, 1, RuleStatus.LIVE, actor="u-a", actor_role="admin")

    # Failing audit write rolls back status change
    def boom(*_a, **_kw):
        raise RuntimeError("audit disk full")

    monkeypatch.setattr(store, "_append_audit", boom)
    all_shadow = {g: True for g in ("validators", "backtest", "selftest", "impact")}
    with pytest.raises(RuntimeError, match="audit disk full"):
        store.set_status(
            r.rule_id,
            1,
            RuleStatus.SHADOW,
            actor="u-c",
            actor_role="compliance",
            gates_passed=all_shadow,
        )
    assert store.get_version(r.rule_id, 1).status == RuleStatus.DRAFT


# ------------------------------------------------------------------ Milestone 3: Writer & Adapt


def test_writer_deterministic_roundtrips_and_no_llm(monkeypatch):
    import src.agents.client as agent_client

    def forbid_llm(*_a, **_kw):
        raise RuntimeError("LLM client must never be called by deterministic rule writer")

    monkeypatch.setattr(agent_client.LLMClient, "__init__", forbid_llm)

    parent = _rule(version=7, status=RuleStatus.LIVE)
    ob = Obligation(
        obligation_id="OB-1",
        document_id="RBI-2026-AMD",
        clause_id="C-3",
        quote="Banks shall not accept collateral security in the case of loans up to Rs. 20 lakh.",
        subject="Collateral requirement for MSE credit facilities",
        action="prohibit",
        threshold=ThresholdSpec(value=2000000, unit="INR", comparator="<="),
    )

    class FakeIntent:
        intent_id = "CI-1"

    d1 = draft_from_change_intent(
        FakeIntent(), ob, parent, created_at="2026-12-23T00:00:00Z", created_by="u-1"
    )
    d2 = draft_from_change_intent(
        FakeIntent(), ob, parent, created_at="2026-12-23T00:00:00Z", created_by="u-1"
    )
    assert d1 == d2
    assert d1.status == RuleStatus.DRAFT
    assert d1.version == 8
    assert d1.parent_version == 7
    assert d1.source_quote == ob.quote
    parsed = _extract_dsl_threshold(d1.dsl)
    assert parsed is not None and float(parsed.value) == 2000000.0

    # Adapter preserves RuleRecord fields
    rec = to_rule_record(d1)
    assert rec.rule_id == d1.rule_id and rec.dsl == d1.dsl and rec.threshold == d1.threshold

    # Missing threshold or quote raises
    with pytest.raises(ValueError, match="threshold"):
        draft_from_change_intent(
            FakeIntent(),
            ob.model_copy(update={"threshold": None}),
            parent,
            created_at="t",
            created_by="u",
        )
    with pytest.raises(ValueError, match="quote"):
        draft_from_change_intent(
            FakeIntent(),
            ob.model_copy(update={"quote": ""}),
            parent,
            created_at="t",
            created_by="u",
        )


# ------------------------------------------------------------------ Milestone 4: Evaluate & V1–V4


@pytest.mark.parametrize(
    ("op", "rhs", "val", "expected"),
    [
        ("<", 500000, 499999, True),
        ("<", 500000, 500000, False),
        ("<=", 500000, 500000, True),
        (">", 500000, 500000, False),
        (">", 500000, 500001, True),
        (">=", 500000, 500000, True),
        ("==", 500000, 500000, True),
        ("!=", 500000, 500001, True),
        ("max", 500000, 500000, True),
        ("min", 500000, 500000, True),
        ("exact", 500000, 500000, True),
    ],
)
def test_evaluate_all_nine_comparators_and_purity(op, rhs, val, expected, monkeypatch):
    def forbid(*_a, **_kw):
        raise RuntimeError("evaluate must be pure")

    monkeypatch.setattr(random, "random", forbid)
    monkeypatch.setattr(sqlite3, "connect", forbid)
    monkeypatch.setattr(dt_mod, "date", forbid)

    r = _rule(
        dsl=(
            f"IF borrower_class == 'MSE' AND facility_amount {op} {rhs} "
            "THEN require_collateral = TRUE"
        )
    )
    dec = evaluate(r, {"borrower_class": "MSE", "facility_amount": val, "currency": "INR"})
    assert dec.matched is expected
    assert dec.reason


def test_evaluate_missing_field_unit_mismatch_and_exception():
    r = _rule(exceptions=["priority_waiver"])
    assert evaluate(r, {"borrower_class": "MSE"}).outcome == "indeterminate"
    assert (
        evaluate(r, {"borrower_class": "MSE", "facility_amount": 600000, "currency": "USD"}).outcome
        == "indeterminate"
    )
    assert (
        evaluate(
            r,
            {
                "borrower_class": "MSE",
                "facility_amount": 600000,
                "currency": "INR",
                "exceptions": ["priority_waiver"],
            },
        ).matched
        is False
    )


def test_validators_v1_to_v4():
    quote = "Banks shall not accept collateral security for MSE loans up to Rs. 20 lakh."
    frag = TextFragment(
        text=quote,
        page=1,
        bbox=(0.0, 0.0, 100.0, 20.0),
        source=SourceKind.NATIVE,
        confidence=1.0,
        block_index=0,
    )
    clause = Clause(
        clause_id="C-3",
        document_id="RBI-TEST-2026",
        heading_path=["Collateral-free loans"],
        text=quote,
        fragments=[frag],
        char_start=0,
        char_end=len(quote),
        page_start=1,
        page_end=1,
    )
    reg = ClauseRegistry(document_id="RBI-TEST-2026", clauses=[clause], full_text=quote)

    r = _rule()
    assert validate_v1_structural(r).passed is True
    assert validate_v2_provenance(r, reg).passed is True
    bad_v2 = validate_v2_provenance(r.model_copy(update={"source_quote": "not in source"}), reg)
    assert bad_v2.passed is False and "RBI-TEST-2026" in bad_v2.reason

    assert validate_v3_conflict(r, []).passed is True
    other = _rule(rule_id="OTHER").model_copy(update={"action": "prohibit"})
    assert validate_v3_conflict(r, [other]).passed is False

    # V4 MUST return None (not False) when backtest is unavailable
    v4 = validate_v4_regression(r, backtest_result=None)
    assert v4.passed is None
    assert v4.reason == "backtest_unavailable"


def test_load_rule_repository_status_filter_behavior(tmp_path: Path):
    """Documents the c5_diff status-filter trap: shadow rules are skipped by design."""
    import json

    from src.checks.c5_diff import load_rule_repository

    repo_file = tmp_path / "rules.json"
    repo_file.write_text(
        json.dumps(
            {
                "rules": [
                    {
                        "rule_id": "R-LIVE",
                        "version": 1,
                        "status": "live",
                        "description": "Live rule",
                        "dsl": (
                            "IF borrower_class == 'MSE' AND facility_amount > 500000 "
                            "THEN require_collateral = TRUE"
                        ),
                        "action": "require",
                        "subject": "Collateral requirement",
                    },
                    {
                        "rule_id": "R-SHADOW",
                        "version": 1,
                        "status": "shadow",
                        "description": "Shadow rule",
                        "dsl": (
                            "IF borrower_class == 'MSE' AND facility_amount > 2000000 "
                            "THEN require_collateral = TRUE"
                        ),
                        "action": "require",
                        "subject": "Collateral requirement",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    _forms, records = load_rule_repository(repo_file)
    ids = {r.rule_id for r in records.values()}
    assert "R-LIVE" in ids
    assert "R-SHADOW" not in ids


# ------------------------------------------------------------------ Milestone 5: Policy & Drift


def test_policy_absent_reports_not_compared_never_aligned():
    from src.api import vocab
    from src.checks.c5_diff import NormalisedForm, diff_forms

    circular = NormalisedForm(
        document_id="RBI-2026-AMD",
        subject="Collateral requirement for MSE credit facilities",
        action="prohibit",
        threshold=ThresholdSpec(value=2000000, unit="INR", comparator="<="),
    )
    rule = NormalisedForm(
        document_id="RULE-MSE-COLLATERAL-01",
        subject="Collateral requirement for MSE credit facilities",
        action="require",
        threshold=ThresholdSpec(value=500000, unit="INR", comparator=">"),
    )

    report = diff_forms(circular=circular, policy=None, rule=rule)
    assert report.policy_vs_rule_status == "not_compared_missing_policy"
    assert report.circular_vs_policy_status == "not_compared_missing_policy"
    assert report.circular_vs_rule_status == "compared"
    label = vocab.NOT_COMPARED[report.policy_vs_rule_status].lower()
    assert "no bank policy" in label
    assert "aligned" not in label
    assert "no drift" not in label


def test_run_pipeline_embedder_matches_models_toml():
    from scripts.run_pipeline import _load_embedder_from_config

    embedder = _load_embedder_from_config()
    assert [e.alias for e in embedder.chain] == ["embed_primary", "embed_secondary"]
    assert embedder.active_alias == "embed_primary"
    assert embedder.active_dim == 1024
    assert embedder.backend_id == "cloud:embed_primary:dim=1024"


def test_rule_audit_hash_chain_detects_tampering(tmp_path: Path):
    """Mutating a row directly in SQLite must be caught by verify_audit_chain()."""
    db = tmp_path / "tamper.sqlite3"
    store = RuleStore(db)
    r = store.create_draft(_rule(version=1), actor="u-1", role="analyst")
    all_shadow = {g: True for g in ("validators", "backtest", "selftest", "impact")}
    store.set_status(
        r.rule_id,
        1,
        RuleStatus.SHADOW,
        actor="u-c",
        actor_role="compliance",
        gates_passed=all_shadow,
    )
    ok, bad_idx = store.verify_audit_chain()
    assert ok is True and bad_idx is None

    # Tamper with the first audit row directly via SQLite
    con = sqlite3.connect(db)
    con.execute("UPDATE rule_audit SET actor = 'mallory' WHERE rowid = 1")
    con.commit()
    con.close()

    ok_after, bad_idx_after = store.verify_audit_chain()
    assert ok_after is False
    assert bad_idx_after == 0


def test_evaluate_fixture_rules_produce_distinct_then_outcomes():
    from src.checks.c5_diff import load_rule_repository

    _forms, recs = load_rule_repository("tests/fixtures/standalone/rule_repository.json")
    app = {"borrower_class": "MSE", "facility_amount": 600000, "purpose": "business"}
    outcomes: dict[str, str] = {}
    for rec in recs.values():
        if rec.rule_id in outcomes:
            continue
        rv = RuleVersion(
            **{
                **rec.model_dump(),
                "status": RuleStatus.LIVE,
                "created_at": "2026-12-23T00:00:00Z",
                "created_by": "test",
            }
        )
        dec = evaluate(rv, app)
        assert dec.matched is True
        outcomes[rec.rule_id] = dec.outcome

    assert outcomes == {
        "RULE-MSE-COLLATERAL-01": "require_collateral",
        "RULE-MSE-PREPAY-01": "prepayment_charge_pct",
        "RULE-MSE-TAT-01": "sanction_sla_days",
    }
    assert len(set(outcomes.values())) == 3


def test_evaluate_unparseable_then_returns_indeterminate_not_approve():
    bad_then = "do something unspecified"
    r = _rule(dsl=f"IF borrower_class == 'MSE' THEN {bad_then}")
    dec = evaluate(r, {"borrower_class": "MSE"})
    assert dec.outcome == "indeterminate"
    assert dec.outcome != "approve"
    assert bad_then in dec.reason


def test_evaluate_non_matching_condition_returns_no_match():
    r = _rule(dsl="IF borrower_class == 'MSE' AND facility_amount > 500000 THEN flag = TRUE")
    dec = evaluate(r, {"borrower_class": "LARGE", "facility_amount": 600000, "currency": "INR"})
    assert dec.outcome == "no_match"
    assert dec.matched is False

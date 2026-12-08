"""Tests for integration/fix-round-1: coverage detector, rule resolution, and meta subject."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.track_b_e2e import _TestControlledOpenAI
from src.agents.a1_extractor import A1Extractor
from src.agents.a2_verifier import A2BlindVerifier
from src.agents.a3_advocate import A3Advocate
from src.agents.a4_challenger import A4Challenger
from src.agents.a5_adjudicator import A5Adjudicator
from src.agents.a6_gap_analyst import A6GapAnalyst
from src.agents.base import ModelConfig
from src.agents.client import LLMClient
from src.audit.c6 import AuditLog
from src.checks.c3_coverage import detect_obligation_language, evaluate_clause_coverage
from src.checks.c5_diff import (
    check_conflicts,
    diff_forms,
    load_rule_repository,
    obligation_to_normalised,
    resolve_rule_for_obligation,
)
from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.enums import DocType, SourceKind
from src.contracts.fragment import TextFragment
from src.contracts.obligation import Obligation, ThresholdSpec
from src.docintel.api import process_document
from src.docintel.pack import extract_document_meta
from src.knowledge.loader import load_active_obligations
from src.knowledge.profile import synthetic_kvb_profile
from src.orchestrator.pipeline import TrackBOrchestrator


def _clause(clause_id: str, text: str) -> Clause:
    frag = TextFragment(
        text=text,
        page=1,
        bbox=(10.0, 10.0, 200.0, 30.0),
        source=SourceKind.NATIVE,
        confidence=1.0,
        block_index=0,
    )
    return Clause(
        clause_id=clause_id,
        document_id="DOC",
        heading_path=("Section",),
        text=text,
        fragments=(frag,),
        char_start=0,
        char_end=len(text),
        page_start=1,
        page_end=1,
    )


def test_detect_obligation_language_cues_and_non_operative_boilerplate() -> None:
    cues_1, trig_1 = detect_obligation_language(
        "Banks shall ensure that all MSE accounts are tracked. Effective May 2026."
    )
    assert "banks shall ensure" in cues_1
    assert "Banks shall ensure" in trig_1

    cues_del, _ = detect_obligation_language("(iii) Paragraph 117 shall be deleted.")
    assert cues_del == []

    cues_month, _ = detect_obligation_language("circular issued in May 2026.")
    assert cues_month == []

    cues_may, _ = detect_obligation_language("Banks may, on good track record, raise limits.")
    assert "may" in cues_may


def test_coverage_detector_flags_missed_clause_in_orchestrator(tmp_path: Path) -> None:
    c1 = _clause("DOC::1", "Banks shall not accept collateral security up to Rs. 20 lakh.")
    c2 = _clause("DOC::2", "Banks must disclose this policy prominently on the website.")
    c3 = _clause("DOC::3", "(iii) Paragraph 117 shall be substituted as below.")
    reg = ClauseRegistry(
        document_id="DOC",
        clauses=[c1, c2, c3],
        full_text="\n".join([c1.text, c2.text, c3.text]),
    )
    cfg = ModelConfig(provider="nvidia", model="stub", fallback=None)

    def _extract_only_c1(_msg: str) -> str:
        return json.dumps(
            {
                "obligations": [
                    {
                        "clause_index": 1,
                        "quote": c1.text,
                        "subject": "MSE collateral",
                        "action": "prohibit",
                        "condition": None,
                        "threshold": {"value": 2000000.0, "unit": "INR", "comparator": "<="},
                        "exceptions": [],
                        "effective_date": "2026-04-01",
                    }
                ]
            }
        )

    audit = AuditLog(db_path=tmp_path / "cov.db")
    orch = TrackBOrchestrator(
        a1=A1Extractor(
            LLMClient("a1", cfg, client=_TestControlledOpenAI(_extract_only_c1), use_cache=False)
        ),
        a2=A2BlindVerifier(
            LLMClient("a2", cfg, client=_TestControlledOpenAI(_extract_only_c1), use_cache=False)
        ),
        a3=A3Advocate(
            LLMClient("a3", cfg, client=_TestControlledOpenAI(lambda _: "ok"), use_cache=False)
        ),
        a4=A4Challenger(
            LLMClient("a4", cfg, client=_TestControlledOpenAI(lambda _: "ok"), use_cache=False)
        ),
        a5=A5Adjudicator(
            LLMClient(
                "a5",
                cfg,
                client=_TestControlledOpenAI(
                    lambda _: json.dumps(
                        {
                            "recommendation": "applicable",
                            "confidence": 0.9,
                            "reasoning": "ok",
                            "key_arguments_for": [],
                            "key_arguments_against": [],
                        }
                    )
                ),
                use_cache=False,
            ),
            audit_log=audit,
        ),
        a6=A6GapAnalyst(
            LLMClient("a6", cfg, client=_TestControlledOpenAI(lambda _: "gap"), use_cache=False)
        ),
        audit_log=audit,
    )
    res = orch.run(reg, profile=synthetic_kvb_profile(), trace_id="tr-cov")
    assert res.coverage_report is not None
    assert res.coverage_report.total_clauses == 3
    assert res.coverage_report.clauses_with_obligations == 1
    assert res.coverage_report.clauses_with_language_no_obligation == 1
    assert res.coverage_report.flagged_clauses[0].clause_id == "DOC::2"
    cov_escs = [e for e in res.escalations if e.evidence.check_failed == "C3_coverage"]
    assert len(cov_escs) == 1
    assert cov_escs[0].evidence.clause_id == "DOC::2"
    assert "must disclose" in cov_escs[0].evidence.quote.lower()
    assert audit.verify_chain() is True
    audit.close()


def test_coverage_clear_when_all_obligation_clauses_covered() -> None:
    c1 = _clause("DOC::1", "Banks shall report quarterly.")
    reg = ClauseRegistry(document_id="DOC", clauses=[c1], full_text=c1.text)
    ob = Obligation(
        obligation_id="ob-1",
        version=1,
        document_id="DOC",
        clause_id="DOC::1",
        quote=c1.text,
        subject="Quarterly reporting",
        action="report",
    )
    report, escs = evaluate_clause_coverage(reg, [ob], trace_id="tr-clear")
    assert report.total_clauses == 1
    assert report.clauses_with_obligations == 1
    assert report.clauses_with_language_no_obligation == 0
    assert escs == []


def test_stable_rule_resolution_works_with_structural_track_a_ids() -> None:
    rule_forms, rule_records = load_rule_repository(
        "tests/fixtures/standalone/rule_repository.json"
    )

    structural_ob = Obligation(
        obligation_id="ob-col",
        version=1,
        document_id="RBI-MSME-AMENDMENT-2026-8bc69adf",
        clause_id="RBI-MSME-AMENDMENT-2026-8bc69adf::3-the-amendment-directions-modify-the::a",
        quote=(
            "Banks are mandated not to accept collateral security in the case of loans "
            "up to ₹20 lakh extended to units in the MSE sector."
        ),
        subject="Acceptance of collateral security for loans extended to units in the MSE sector",
        action="prohibit",
        threshold=ThresholdSpec(value=2000000, unit="INR", comparator="<="),
    )
    pol_cid = "KVB-MSME-POLICY-f10c4a56::part-a-policy-of-msme-credit::9-concessions-to-msmes::c"
    rf, rec, resolution = resolve_rule_for_obligation(
        structural_ob, pol_cid, rule_forms, rule_records
    )
    assert resolution.matched is True
    assert resolution.matched_via == "obligation_semantic_match"
    assert resolution.rule_id == "RULE-MSE-COLLATERAL-01"
    assert rec is not None and rf is not None

    pol_form = obligation_to_normalised(structural_ob)
    diff = diff_forms(obligation_to_normalised(structural_ob), pol_form, rf)
    assert diff.circular_vs_policy_status == "compared"
    assert diff.circular_vs_rule_status == "compared"
    assert diff.policy_vs_rule_status == "compared"
    assert diff.has_drift is True

    # Unrelated Credit Guarantee Scheme clause must fail closed cleanly
    cgtmse_ob = Obligation(
        obligation_id="ob-cgtmse",
        version=1,
        document_id="RBI-MSME-AMENDMENT-2026-8bc69adf",
        clause_id="RBI-MSME-AMENDMENT-2026-8bc69adf::3-the-amendment-directions-modify-the::c",
        quote="(c) Banks may avail the benefit of Credit Guarantee Scheme cover, where applicable.",
        subject="Availment of Credit Guarantee Scheme cover by banks",
        action="permit",
    )
    rf_none, rec_none, res_none = resolve_rule_for_obligation(
        cgtmse_ob, "unmatched-policy", rule_forms, rule_records
    )
    assert rf_none is None and rec_none is None
    assert res_none.matched is False
    diff_none = diff_forms(obligation_to_normalised(cgtmse_ob), None, rf_none)
    assert diff_none.circular_vs_rule_status == "not_compared_missing_rule"
    assert diff_none.policy_vs_rule_status == "not_compared_missing_both"


def test_active_obligations_conflict_check_works_with_structural_clause_ids() -> None:
    active_obs = load_active_obligations("tests/fixtures/standalone/active_obligations.json")
    prepay_structural_ob = Obligation(
        obligation_id="ob-prepay-real",
        version=1,
        document_id="RBI-PREPAYMENT-2025-170-abc",
        clause_id="RBI-PREPAYMENT-2025-170-abc::para-3::a",
        quote="Banks shall not levy pre-payment charges on business loans to MSE borrowers.",
        subject="Pre-payment charges on MSE business loans",
        action="prohibit",
        threshold=ThresholdSpec(value=5000000, unit="INR", comparator="<="),
    )
    conflicts = check_conflicts(prepay_structural_ob, active_obs)
    assert len(conflicts) == 1
    assert "OBL-LEGACY-0042" in conflicts[0]


def test_extract_document_meta_ignores_rbi_url_subject() -> None:
    _, reg = process_document(
        "tests/fixtures/track_a/pdfs/rbi_msme_amendment_2026.pdf", DocType.CIRCULAR
    )
    meta = extract_document_meta(reg)
    assert "rbi.org.in" not in meta["subject"].lower()
    assert "Amendment" in meta["subject"] or "MSME" in meta["subject"]

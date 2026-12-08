"""Regression tests for Track B Round 2 fixes (A1-A5, B1-B3, C1-C5, D1-D4, E1-E2)."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from scripts.track_b_e2e import _TestControlledOpenAI
from src.agents.a1_extractor import A1Extractor, ExtractedObligation
from src.agents.a2_verifier import A2BlindVerifier
from src.agents.a3_advocate import A3Advocate
from src.agents.a4_challenger import A4Challenger
from src.agents.a5_adjudicator import A5Adjudicator
from src.agents.a6_gap_analyst import A6GapAnalyst
from src.agents.base import ModelConfig, load_model_configs, model_family
from src.agents.client import LLMClient
from src.audit.c6 import AuditLog
from src.checks.c1_grounding import ground
from src.checks.c2_double_read import double_read_threshold
from src.checks.c4_applicability import Applicability, can_auto_pass
from src.checks.c5_diff import NormalisedForm, check_conflicts, diff_forms
from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.context import ContextPack
from src.contracts.enums import DocType, RelationKind, SourceKind
from src.contracts.fragment import TextFragment
from src.contracts.obligation import Obligation, ThresholdSpec
from src.knowledge.loader import extract_policy_forms
from src.knowledge.profile import synthetic_kvb_profile
from src.orchestrator.pipeline import TrackBOrchestrator
from tests.fixtures import load_registry


def _frag(text: str, *, groundable: bool = True) -> TextFragment:
    return TextFragment(
        text=text,
        page=1,
        bbox=(0.0, 0.0, 100.0, 20.0),
        source=SourceKind.NATIVE,
        confidence=1.0,
        ocr_engine=None,
        block_index=0,
        groundable=groundable,
    )


def _clause(
    cid: str,
    text: str,
    *,
    doc_id: str = "doc1",
    char_start: int = 0,
    groundable: bool = True,
    requires_review: bool = False,
) -> Clause:
    return Clause(
        clause_id=cid,
        document_id=doc_id,
        heading_path=["Section 1"],
        text=text,
        page_start=1,
        page_end=1,
        char_start=char_start,
        char_end=char_start + len(text),
        fragments=[_frag(text, groundable=groundable)],
        requires_review=requires_review,
    )


def test_a1_missing_policy_never_silently_passes_and_distinct_policy_rule_differ() -> None:
    circ = NormalisedForm(
        action="prohibit",
        subject="MSE loans",
        threshold=ThresholdSpec(value=2_000_000, unit="INR", comparator="<="),
    )
    rule = NormalisedForm(
        action="prohibit",
        subject="MSE loans",
        threshold=ThresholdSpec(value=500_000, unit="INR", comparator="<="),
    )
    pol = NormalisedForm(
        action="prohibit",
        subject="MSE loans",
        threshold=ThresholdSpec(value=1_000_000, unit="INR", comparator="<="),
    )

    missing_pol = diff_forms(circ, None, rule)
    assert missing_pol.circular_vs_policy_status == "not_compared_missing_policy"
    assert missing_pol.policy_vs_rule_status == "not_compared_missing_policy"
    assert missing_pol.circular_vs_rule_status == "compared"
    assert len(missing_pol.circular_vs_rule) == 1

    all_present = diff_forms(circ, pol, rule)
    assert all_present.circular_vs_policy_status == "compared"
    assert all_present.circular_vs_rule_status == "compared"
    assert all_present.policy_vs_rule_status == "compared"
    assert all_present.circular_vs_policy != all_present.circular_vs_rule
    assert all_present.policy_vs_rule != all_present.circular_vs_rule


def test_a1_extract_policy_forms_reuses_a1_and_c1(tmp_path: Path) -> None:
    pol_text = "Collateral-free loans to MSE units shall be extended up to Rs. 10 lakh."
    pol_reg = ClauseRegistry(
        document_id="KVB-POL-1",
        clauses=[_clause("KVB-POL-1::p9", pol_text, doc_id="KVB-POL-1")],
        full_text=pol_text,
    )
    cfg = ModelConfig(provider="nvidia", model="stub-a1", fallback=None)
    payload = json.dumps(
        {
            "obligations": [
                {
                    "clause_index": 1,
                    "quote": pol_text,
                    "subject": "MSE units collateral-free loans",
                    "action": "require",
                    "condition": None,
                    "threshold": {"value": "Rs. 10 lakh", "unit": "INR", "comparator": "<="},
                    "exceptions": [],
                    "effective_date": None,
                }
            ]
        }
    )
    a1 = A1Extractor(
        LLMClient("a1", cfg, client=_TestControlledOpenAI(lambda _: payload), use_cache=False)
    )
    audit = AuditLog(db_path=tmp_path / "pol.db")
    forms, rejected = extract_policy_forms(pol_reg, a1, audit_log=audit, trace_id="pol-test")
    audit.close()
    assert rejected == []
    assert "KVB-POL-1::p9" in forms
    assert forms["KVB-POL-1::p9"].threshold == ThresholdSpec(
        value="Rs. 10 lakh", unit="INR", comparator="<="
    )


def test_b1_a3_and_a4_use_different_model_families_and_validator_enforces(tmp_path: Path) -> None:
    configs = load_model_configs()
    # Typhoon serves one chat model on primary, using distinct keys + distinct NIM fallbacks.
    assert configs["a3"].provider == "typhoon"
    assert configs["a4"].provider == "typhoon"
    assert configs["a3"].key_alias != configs["a4"].key_alias
    assert model_family(configs["a3"].chain[-1].model) != model_family(
        configs["a4"].chain[-1].model
    )

    bad_toml = tmp_path / "bad_models.toml"
    bad_toml.write_text(
        '[a1]\nprovider="nvidia"\nmodel="minimaxai/minimax-m3.1-flash"\n'
        '[a2]\nprovider="nvidia"\nmodel="moonshotai/kimi-k2-thinking"\n'
        '[a3]\nprovider="nvidia"\nmodel="minimaxai/minimax-m3.1-flash"\n'
        '[a4]\nprovider="nvidia"\nmodel="minimaxai/minimax-m3.1-flash"\n'
        '[a5]\nprovider="nvidia"\nmodel="nvidia/nemotron-3.5-super-vl-120b-a12b"\n'
        '[mid]\nprovider="nvidia"\nmodel="poolside/laguna-xs-2.1"\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="must belong to different model families"):
        load_model_configs(bad_toml)


def test_c2_double_read_catches_exceeds_strict_gt_and_agree_cases() -> None:
    ob_gt = ExtractedObligation(
        clause_id="RBI-2023-24-40::annex-para-7",
        quote=(
            "Compromise settlements where the time for payment exceeds three months "
            "shall be treated as restructuring."
        ),
        subject="Compromise settlements",
        action="require",
        threshold=ThresholdSpec(value=3, unit="months", comparator=">="),
    )
    res = double_read_threshold(ob_gt)
    assert res.agreed is False
    assert res.status == "threshold_mismatch"
    assert res.independent_candidates[0].comparator == ">"

    ob_ok = ExtractedObligation(
        clause_id="c1",
        quote="Banks shall not accept collateral for loans up to Rs. 20 lakh.",
        subject="MSE loans",
        action="prohibit",
        threshold=ThresholdSpec(value="Rs. 20 lakh", unit="INR", comparator="<="),
    )
    assert double_read_threshold(ob_ok).agreed is True


def test_c3_can_auto_pass_blocks_false_unknown_ocr_and_review() -> None:
    base_ob = Obligation(
        obligation_id="ob1",
        document_id="doc1",
        clause_id="doc1::c1",
        quote="Banks shall do X.",
        subject="X",
        action="require",
        has_ocr=False,
        min_confidence=1.0,
        is_scanned_doc=False,
        requires_review=False,
    )
    app_true = Applicability(value="TRUE", reason="matches")
    app_false = Applicability(value="FALSE", reason="does not apply")
    app_unknown = Applicability(
        value="UNKNOWN", reason="missing field", missing_fields=["bank_category"]
    )

    assert can_auto_pass(base_ob, applicability=app_true) is True
    assert can_auto_pass(base_ob, applicability=app_false) is False
    assert can_auto_pass(base_ob, applicability=app_unknown) is False
    assert (
        can_auto_pass(base_ob.model_copy(update={"requires_review": True}), applicability=app_true)
        is False
    )
    assert (
        can_auto_pass(
            base_ob,
            applicability=app_true,
            clause=_clause("doc1::c1", "Banks shall do X.", requires_review=True),
        )
        is False
    )


def test_c4_check_conflicts_paraphrase_match_and_topic_guard() -> None:
    new_ob = Obligation(
        obligation_id="new-1",
        document_id="doc-new",
        clause_id="doc-new::1",
        quote="Banks shall not accept collateral security for MSE borrowers.",
        subject="Micro and Small Enterprise (MSE) borrowers",
        action="prohibit",
    )
    active_same = Obligation(
        obligation_id="old-mse",
        document_id="doc-old",
        clause_id="doc-old::1",
        quote="Banks may levy fees or accept collateral from MSE borrowers.",
        subject="MSE borrowers",
        action="permit",
    )
    active_unrelated = Obligation(
        obligation_id="old-gold",
        document_id="doc-old",
        clause_id="doc-old::2",
        quote="Banks may lend against gold jewellery.",
        subject="Gold jewellery loans",
        action="permit",
    )
    conflicts = check_conflicts(new_ob, [active_same, active_unrelated])
    assert any("old-mse" in c for c in conflicts)
    assert not any("old-gold" in c for c in conflicts)


def test_d1_to_d4_contract_guards_raw_offsets_groundable_and_enums() -> None:
    # D4 enums
    assert {m.value for m in DocType} == {"circular", "policy", "rule_export"}
    assert {m.value for m in RelationKind} == {"new", "amended", "superseding", "unknown"}

    # D1 extra=forbid on contracts & D3 TextFragment invariants
    with pytest.raises(ValidationError):
        TextFragment(
            text="x",
            page=1,
            bbox=(0.0, 0.0, 1.0, 1.0),
            source=SourceKind.NATIVE,
            confidence=1.0,
            ocr_engine=None,
            block_index=0,
            unexpected_extra_field=123,  # type: ignore[call-arg]
        )
    with pytest.raises(ValidationError):
        TextFragment(
            text="x",
            page=1,
            bbox=(0.0, 0.0, 1.0, 1.0),
            source=SourceKind.NATIVE,
            confidence=0.9,
            ocr_engine=None,
            block_index=0,
        )
    with pytest.raises(ValidationError):
        TextFragment(
            text="x",
            page=1,
            bbox=(0.0, 0.0, 1.0, 1.0),
            source=SourceKind.OCR,
            confidence=0.8,
            ocr_engine=None,
            block_index=0,
        )

    # D2 raw offset & D1 non-groundable fragment
    raw_text = "Heading\n\n   Banks shall report daily."
    bad_text = "Unreliable OCR gibberish text."
    c_raw = _clause("c::1", raw_text, doc_id="doc-raw", groundable=True)
    c_ungroundable = _clause(
        "c::2", bad_text, doc_id="doc-raw", char_start=len(raw_text) + 1, groundable=False
    )
    reg = ClauseRegistry(
        document_id="doc-raw",
        clauses=[c_raw, c_ungroundable],
        full_text=f"{raw_text}\n{bad_text}",
    )
    g_raw = ground("Banks shall report daily.", reg)
    assert g_raw.grounded is True
    assert raw_text[g_raw.char_offset :].startswith("Banks shall report daily.")

    g_bad = ground("Unreliable OCR gibberish text.", reg)
    assert g_bad.grounded is False
    assert g_bad.reason == "fragment_not_groundable"


def test_e1_a2_strips_document_identity_from_prompt() -> None:
    captured: list[str] = []

    def _capture(user_prompt: str) -> str:
        captured.append(user_prompt)
        return json.dumps({"obligations": []})

    cfg = ModelConfig(provider="nvidia", model="stub-a2", fallback=None)
    a2 = A2BlindVerifier(
        LLMClient("a2", cfg, client=_TestControlledOpenAI(_capture), use_cache=False)
    )
    pack = ContextPack(
        pack_id="SECRET-PACK-999",
        document_id="RBI/SECRET/2026/123",
        target_clauses=[_clause("C::1", "Banks shall report monthly.")],
        neighbour_clauses=[],
        defined_terms={},
        document_meta={
            "document_id": "RBI/SECRET/2026/123",
            "circular_no": "CIR-SECRET-123",
            "storage_path": "/secret/path.pdf",
            "pdf_sha256": "deadbeef",
            "doc_type": "circular",
        },
    )
    a2.run(pack)
    assert len(captured) == 1
    assert "RBI/SECRET/2026/123" not in captured[0]
    assert "CIR-SECRET-123" not in captured[0]
    assert "SECRET-PACK-999" not in captured[0]
    assert '"doc_type": "circular"' in captured[0]


def test_b3_l3_disagreement_routes_to_debate_and_e2_tracks_models(tmp_path: Path) -> None:
    reg = load_registry("rbi_prepayment_charges_synthetic")
    c0_text = reg.clauses[0].text
    a1_payload = json.dumps(
        {
            "obligations": [
                {
                    "clause_index": 1,
                    "quote": c0_text,
                    "subject": "MSE floating rate term loans",
                    "action": "prohibit",
                    "condition": None,
                    "threshold": None,
                    "exceptions": [],
                    "effective_date": None,
                }
            ]
        }
    )
    a2_different = json.dumps({"obligations": []})
    audit = AuditLog(db_path=tmp_path / "b3.db")
    cfg_a1 = ModelConfig(provider="nvidia", model="minimaxai/stub-a1", fallback=None)
    cfg_a2 = ModelConfig(provider="nvidia", model="moonshotai/stub-a2", fallback=None)
    cfg_a3 = ModelConfig(provider="nvidia", model="minimaxai/stub-a3", fallback=None)
    cfg_a4 = ModelConfig(provider="nvidia", model="poolside/stub-a4", fallback=None)
    cfg_a5 = ModelConfig(provider="nvidia", model="nvidia/stub-a5", fallback=None)

    orch = TrackBOrchestrator(
        a1=A1Extractor(
            LLMClient(
                "a1", cfg_a1, client=_TestControlledOpenAI(lambda _: a1_payload), use_cache=False
            )
        ),
        a2=A2BlindVerifier(
            LLMClient(
                "a2", cfg_a2, client=_TestControlledOpenAI(lambda _: a2_different), use_cache=False
            )
        ),
        a3=A3Advocate(
            LLMClient(
                "a3",
                cfg_a3,
                client=_TestControlledOpenAI(lambda _: "A1 extraction holds."),
                use_cache=False,
            )
        ),
        a4=A4Challenger(
            LLMClient(
                "a4",
                cfg_a4,
                client=_TestControlledOpenAI(lambda _: "A2 did not extract it."),
                use_cache=False,
            )
        ),
        a5=A5Adjudicator(
            LLMClient(
                "a5",
                cfg_a5,
                client=_TestControlledOpenAI(
                    lambda _: json.dumps(
                        {
                            "ruling": "cannot_determine",
                            "reasoning": "Needs review.",
                            "confidence": 0.6,
                        }
                    )
                ),
                use_cache=False,
            ),
            audit_log=audit,
        ),
        a6=A6GapAnalyst(
            LLMClient("mid", cfg_a4, client=_TestControlledOpenAI(lambda _: "{}"), use_cache=False)
        ),
        audit_log=audit,
    )
    res = orch.run(reg, profile=synthetic_kvb_profile(), trace_id="tr-b3")
    audit.close()

    assert len(res.debates) == 1
    assert len(res.findings) == 1
    f = res.findings[0]
    assert f.obligation.model_used == "minimaxai/stub-a1"
    assert f.debate is not None
    assert f.debate.advocate_model == "minimaxai/stub-a3"
    assert f.debate.challenger_model == "poolside/stub-a4"
    assert f.debate.adjudicator_model == "nvidia/stub-a5"
    assert any("Layer 3 A1 vs A2 disagreement" in c for c in f.conflicts)


def test_a5_c5_finding_diffs_match_intents_with_dynamic_risk_score(tmp_path: Path) -> None:
    reg = load_registry("rbi_prepayment_charges_synthetic")
    c0_text = reg.clauses[0].text
    a1_payload = json.dumps(
        {
            "obligations": [
                {
                    "clause_index": 1,
                    "quote": c0_text,
                    "subject": "MSE floating rate term loans",
                    "action": "prohibit",
                    "condition": None,
                    "threshold": None,
                    "exceptions": [],
                    "effective_date": None,
                }
            ]
        }
    )
    a6_payload = json.dumps(
        {"summary": "Policy and rule differ from circular prohibition on prepayment fees."}
    )
    pol_forms = {
        reg.clauses[0].clause_id: NormalisedForm(
            action="permit",
            subject="MSE floating rate term loans",
            threshold=ThresholdSpec(value="Rs. 10 lakh", unit="INR", comparator="<="),
        )
    }
    rule_forms = {
        reg.clauses[0].clause_id: NormalisedForm(
            action="permit",
            subject="MSE floating rate term loans",
            threshold=ThresholdSpec(value="Rs. 5 lakh", unit="INR", comparator="<="),
        )
    }
    audit = AuditLog(db_path=tmp_path / "a5c5.db")
    cfg = ModelConfig(provider="nvidia", model="minimaxai/stub-a1", fallback=None)
    cfg2 = ModelConfig(provider="nvidia", model="moonshotai/stub-a2", fallback=None)
    cfg4 = ModelConfig(provider="nvidia", model="poolside/stub-a4", fallback=None)
    orch = TrackBOrchestrator(
        a1=A1Extractor(
            LLMClient(
                "a1", cfg, client=_TestControlledOpenAI(lambda _: a1_payload), use_cache=False
            )
        ),
        a2=A2BlindVerifier(
            LLMClient(
                "a2", cfg2, client=_TestControlledOpenAI(lambda _: a1_payload), use_cache=False
            )
        ),
        a3=A3Advocate(
            LLMClient("a3", cfg, client=_TestControlledOpenAI(lambda _: "ok"), use_cache=False)
        ),
        a4=A4Challenger(
            LLMClient("a4", cfg4, client=_TestControlledOpenAI(lambda _: "ok"), use_cache=False)
        ),
        a5=A5Adjudicator(
            LLMClient(
                "a5",
                cfg4,
                client=_TestControlledOpenAI(
                    lambda _: json.dumps(
                        {"ruling": "applies", "reasoning": "ok", "confidence": 0.9}
                    )
                ),
                use_cache=False,
            ),
            audit_log=audit,
        ),
        a6=A6GapAnalyst(
            LLMClient(
                "mid", cfg4, client=_TestControlledOpenAI(lambda _: a6_payload), use_cache=False
            )
        ),
        audit_log=audit,
    )
    res = orch.run(
        reg,
        profile=synthetic_kvb_profile(),
        policy_forms=pol_forms,
        rule_forms=rule_forms,
        trace_id="tr-a5c5",
    )
    evs = audit.list_events("tr-a5c5")
    audit.close()

    assert len(res.findings) == 1
    f = res.findings[0]
    assert f.diff.circular_vs_policy_status == "compared"
    assert f.diff.circular_vs_rule_status == "compared"
    assert f.diff.policy_vs_rule_status == "compared"
    assert len(f.change_intents) == 3
    assert {ci.gap_type for ci in f.change_intents} == {
        "policy_redraft",
        "rule_change",
        "policy_vs_rule_drift",
    }
    for ci in f.change_intents:
        assert ci.executable is False
        assert ci.risk_score == f.risk_score and ci.risk_score > 0
        assert ci.model_used == "poolside/stub-a4"
    actions = [e["action"] for e in evs if e["actor"] == "C5"]
    assert actions.index("conflict_check") < actions.index("structural_diff")

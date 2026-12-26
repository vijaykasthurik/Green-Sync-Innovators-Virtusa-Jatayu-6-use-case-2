import json
import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.agents.a1_extractor import A1Extractor, ExtractedObligation
from src.agents.a2_verifier import A2BlindVerifier
from src.agents.a3_advocate import A3Advocate
from src.agents.a4_challenger import A4Challenger
from src.agents.a5_adjudicator import A5Adjudicator
from src.agents.a6_gap_analyst import A6GapAnalyst
from src.agents.base import ModelConfig
from src.agents.client import AccountRateLimiter, LLMClient
from src.audit.c6 import AuditLog
from src.checks.c4_applicability import Predicate, can_auto_pass, requires_human_verification
from src.checks.c5_diff import NormalisedForm
from src.contracts.clause import Clause
from src.contracts.context import ContextPack
from src.contracts.document import DocumentRecord
from src.contracts.enums import DocType, RelationKind
from src.contracts.errors import AgentError
from src.contracts.obligation import Obligation, ThresholdSpec
from src.knowledge.embed import DeterministicTestEmbedder
from src.knowledge.index import HybridIndex
from src.knowledge.profile import synthetic_kvb_profile
from src.orchestrator.machine import PipelineMachine
from src.orchestrator.pipeline import TrackBOrchestrator
from src.report.findings import record_decision_1, record_decision_2, submit_correction
from tests.fixtures import load_registry


class _MockCompletionClient:
    def __init__(self, handler) -> None:
        self._handler = handler
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        model = kwargs["model"]
        user_msg = kwargs["messages"][1]["content"]
        content = self._handler(model, user_msg)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
            usage=SimpleNamespace(prompt_tokens=20, completion_tokens=10, total_tokens=30),
        )


def _make_llm(slot: str, model: str, handler, tmp_path: Path, *, fallback: str | None = None):
    return LLMClient(
        slot,
        ModelConfig(provider="nvidia", model=model, fallback=fallback),
        client=_MockCompletionClient(handler),
        limiter=AccountRateLimiter(rpm=10_000.0, burst=20.0),
        cache_dir=tmp_path,
        use_cache=False,
    )


def _make_orchestrator(tmp_path: Path, audit: AuditLog, *, a1_handler=None, a2_handler=None):
    reg = load_registry("rbi_prepayment_charges_synthetic")
    default_payload = json.dumps(
        {
            "obligations": [
                {
                    "clause_index": 1,
                    "quote": reg.clauses[0].text,
                    "subject": "MSE floating rate term loans",
                    "action": "prohibit",
                    "condition": "floating rate term loans to MSEs",
                    "threshold": {"value": 5000000, "unit": "INR", "comparator": "<="},
                    "exceptions": [],
                    "effective_date": "2025-01-01",
                }
            ]
        }
    )
    a1_fn = a1_handler or (lambda _m, _u: default_payload)
    a2_fn = a2_handler or (lambda _m, _u: default_payload)
    c_a1 = _make_llm("a1", "mock-a1", a1_fn, tmp_path)
    c_a2 = _make_llm("a2", "mock-a2", a2_fn, tmp_path)
    c_a3 = _make_llm("mid", "mock-mid", lambda _m, _u: "Applies to MSE loans.", tmp_path)
    c_a4 = _make_llm("mid", "mock-mid", lambda _m, _u: "Check fixed-rate carveout.", tmp_path)
    c_a5 = _make_llm(
        "a5",
        "mock-a5-ultra",
        lambda _m, _u: json.dumps(
            {"ruling": "applies", "reasoning": "MSE floating rate applies.", "confidence": 0.9}
        ),
        tmp_path,
        fallback="mock-a5-nano",
    )
    c_a6 = _make_llm(
        "mid",
        "mock-mid",
        lambda _m, _u: json.dumps({"summary": "Threshold gap detected deterministically."}),
        tmp_path,
    )
    return TrackBOrchestrator(
        a1=A1Extractor(c_a1),
        a2=A2BlindVerifier(c_a2),
        a3=A3Advocate(c_a3),
        a4=A4Challenger(c_a4),
        a5=A5Adjudicator(c_a5, audit_log=audit),
        a6=A6GapAnalyst(c_a6),
        audit_log=audit,
    )


def test_scenario_a_applicable_obligation_and_drift_e2e(tmp_path: Path) -> None:
    reg = load_registry("rbi_prepayment_charges_synthetic")
    kvb_reg = load_registry("kvb_msme_policy_synthetic")
    idx = HybridIndex(embedder=DeterministicTestEmbedder())
    idx.add(kvb_reg, DocType.POLICY)

    audit = AuditLog(db_path=tmp_path / "audit.db")
    orch = _make_orchestrator(tmp_path, audit)
    c0_id = reg.clauses[0].clause_id
    res = orch.run(
        reg,
        profile=synthetic_kvb_profile(),
        policy_index=idx,
        policy_forms={
            c0_id: NormalisedForm(
                subject="MSE floating rate term loans",
                action="prohibit",
                condition="floating rate term loans to MSEs",
                threshold=ThresholdSpec(value=5000000, unit="INR", comparator="<="),
                effective_date=date(2025, 1, 1),
            )
        },
        rule_forms={
            c0_id: NormalisedForm(
                subject="MSE floating rate term loans",
                action="prohibit",
                condition="floating rate term loans to MSEs",
                threshold=ThresholdSpec(value=2000000, unit="INR", comparator="<="),
                effective_date=date(2025, 1, 1),
            )
        },
        high_impact_clauses={c0_id},
        trace_id="tr-scen-a",
    )
    assert res.blocked is False
    assert len(res.verified_obligations) == 1
    assert len(res.findings) == 1
    f = res.findings[0]
    assert f.applicability is not None and f.applicability.value == "TRUE"
    assert f.is_drift is True
    assert any(
        ci.gap_type == "policy_vs_rule_drift" and ci.executable is False for ci in f.change_intents
    )
    assert res.debates[f.obligation.obligation_id].ruling == "applies"
    assert res.audit_verified is True
    idx.close()
    audit.close()


def test_scenario_b_non_applicable_false_routes_to_findings_zero_intents(tmp_path: Path) -> None:
    reg = load_registry("rbi_prepayment_charges_synthetic")
    audit = AuditLog(db_path=tmp_path / "audit.db")
    orch = _make_orchestrator(tmp_path, audit)
    res = orch.run(
        reg,
        profile=synthetic_kvb_profile(),
        predicates={
            reg.clauses[0].clause_id: Predicate(
                expression="bank_category == 'urban_cooperative_bank'",
                fields=["bank_category"],
            )
        },
        trace_id="tr-scen-b",
    )
    assert len(res.findings) == 1
    f = res.findings[0]
    assert f.applicability is not None and f.applicability.value == "FALSE"
    assert f.applicability.requires_compliance_signoff is True
    assert f.change_intents == []
    assert res.audit_verified is True
    audit.close()


def test_scenario_c_unknown_applicability_escalates_and_blocks_intents(tmp_path: Path) -> None:
    reg = load_registry("rbi_prepayment_charges_synthetic")
    audit = AuditLog(db_path=tmp_path / "audit.db")
    orch = _make_orchestrator(tmp_path, audit)
    res = orch.run(
        reg,
        profile=synthetic_kvb_profile(),
        predicates={
            reg.clauses[0].clause_id: Predicate(
                expression="offers_cgtmse_cover == True",
                fields=["offers_cgtmse_cover"],
            )
        },
        trace_id="tr-scen-c",
    )
    assert any(e.kind == "unknown_data" for e in res.escalations)
    assert res.findings == []
    assert res.audit_verified is True
    audit.close()


def test_scenario_d_conflicting_obligation_exits_before_diff(tmp_path: Path) -> None:
    reg = load_registry("rbi_prepayment_charges_synthetic")
    audit = AuditLog(db_path=tmp_path / "audit.db")
    orch = _make_orchestrator(tmp_path, audit)
    active_conflict = Obligation(
        obligation_id="active-permit-1",
        document_id="RBI/EXISTING/1",
        clause_id="EX::1",
        quote="Banks may levy charges on MSE floating rate term loans.",
        subject="MSE floating rate term loans",
        action="permit",
    )
    res = orch.run(
        reg,
        profile=synthetic_kvb_profile(),
        active_obligations=[active_conflict],
        trace_id="tr-scen-d",
    )
    assert len(res.findings) == 1
    assert len(res.findings[0].conflicts) == 1
    assert res.findings[0].change_intents == []
    actions = [ev["action"] for ev in audit.list_events("tr-scen-d")]
    assert "conflict_detected" in actions
    assert "structural_diff" not in actions
    audit.close()


def test_scenario_e_ocr_obligation_applicable_but_gated(tmp_path: Path) -> None:
    reg = load_registry("rbi_prepayment_charges_synthetic")
    ocr_clause = reg.clauses[0].model_copy(update={"has_ocr": True, "min_confidence": 0.81})
    ocr_reg = reg.model_copy(update={"clauses": [ocr_clause, reg.clauses[1]]})
    scanned_rec = DocumentRecord(
        document_id=ocr_reg.document_id,
        doc_type=DocType.CIRCULAR,
        title="OCR Circular",
        pdf_sha256="abc",
        storage_path="s",
        relation=RelationKind.NEW,
        relates_to=[],
        page_count=1,
        ocr_page_count=1,
        is_scanned_doc=True,
        ingested_at=datetime.now(UTC),
    )
    audit = AuditLog(db_path=tmp_path / "audit.db")
    orch = _make_orchestrator(tmp_path, audit)
    res = orch.run(
        ocr_reg,
        record=scanned_rec,
        profile=synthetic_kvb_profile(),
        trace_id="tr-scen-e",
    )
    assert len(res.findings) == 1
    f = res.findings[0]
    assert f.applicability is not None and f.applicability.value == "TRUE"
    assert requires_human_verification(f.obligation, scanned_rec) is True
    assert can_auto_pass(f.obligation, scanned_rec) is False
    assert any(e.kind == "low_confidence" for e in res.escalations)
    audit.close()


def test_scenario_f_retry_agent_error_and_partial_progression(tmp_path: Path) -> None:
    reg = load_registry("rbi_prepayment_charges_synthetic")
    calls = {"a1": 0}

    class _FailOnRetryA1:
        def run(
            self,
            clauses: list[Clause],
            *,
            disagreement_hint: str | None = None,
            use_cache: bool | None = None,
        ):
            calls["a1"] += 1
            if disagreement_hint is not None:
                raise AgentError("a1", 1, "Request timed out on retry")
            return [
                ExtractedObligation(
                    quote=clauses[0].text,
                    clause_id=clauses[0].clause_id,
                    subject="MSE floating rate term loans",
                    action="prohibit",
                    threshold=ThresholdSpec(value=5000000, unit="INR", comparator="<="),
                )
            ]

    class _DisagreeA2:
        def run(self, pack: ContextPack):
            c0 = pack.target_clauses[0]
            return [
                ExtractedObligation(
                    quote=c0.text,
                    clause_id=c0.clause_id,
                    subject="MSE floating rate term loans",
                    action="prohibit",
                    threshold=ThresholdSpec(value=2000000, unit="INR", comparator="<="),
                )
            ]

    audit = AuditLog(db_path=tmp_path / "audit.db")
    machine = PipelineMachine(_FailOnRetryA1(), _DisagreeA2(), audit_log=audit, retry_ceiling=1)  # type: ignore[arg-type]
    res = machine.run_layer3(reg, trace_id="tr-scen-f1")
    assert res.verified_obligations == []
    assert any(e.kind == "technical" for e in res.escalations)
    assert len(res.blocked_spans) == 1
    assert audit.verify_chain() is True

    # Partial progression: 1 agreed obligation + 1 disputed obligation
    class _PartialA1:
        def run(
            self,
            clauses: list[Clause],
            *,
            disagreement_hint: str | None = None,
            use_cache: bool | None = None,
        ):
            return [
                ExtractedObligation(
                    quote=clauses[0].text,
                    clause_id=clauses[0].clause_id,
                    subject="MSE floating rate term loans",
                    action="prohibit",
                    threshold=ThresholdSpec(value=5000000, unit="INR", comparator="<="),
                ),
                ExtractedObligation(
                    quote=clauses[1].text,
                    clause_id=clauses[1].clause_id,
                    subject="Website disclosure",
                    action="disclose",
                ),
            ]

    class _PartialA2:
        def run(self, pack: ContextPack):
            c0 = pack.target_clauses[0]
            return [
                ExtractedObligation(
                    quote=c0.text,
                    clause_id=c0.clause_id,
                    subject="Banks",
                    action="prohibit",
                    threshold=ThresholdSpec(value=5000000, unit="INR", comparator="<="),
                )
            ]

    l3_partial = PipelineMachine(_PartialA1(), _PartialA2(), audit_log=audit).run_layer3(  # type: ignore[arg-type]
        reg, trace_id="tr-scen-f2"
    )
    assert len(l3_partial.verified_obligations) == 1
    assert l3_partial.verified_obligations[0].action == "prohibit"
    assert len(l3_partial.verified_registry.unresolved_entries()) == 1
    assert any(e.kind == "disagreement" for e in l3_partial.escalations)
    audit.close()


def test_scenario_g_gate1_correction_and_c6_tamper(tmp_path: Path) -> None:
    reg = load_registry("rbi_prepayment_charges_synthetic")
    db_path = tmp_path / "gov.db"
    audit = AuditLog(db_path=db_path)
    orch = _make_orchestrator(tmp_path, audit)
    res = orch.run(reg, profile=synthetic_kvb_profile(), trace_id="tr-scen-g")
    f0 = res.findings[0]

    record_decision_1(f0, accepted=True, actor="officer_1", audit_log=audit, trace_id="tr-scen-g")
    record_decision_2(f0, authorised=True, actor="officer_1", audit_log=audit, trace_id="tr-scen-g")
    gold_path = tmp_path / "gold.jsonl"
    v2 = submit_correction(
        f0,
        wrong_component="layer3_extraction",
        corrected_fields={"subject": "MSE floating rate term loans (corrected)"},
        actor="officer_2",
        audit_log=audit,
        trace_id="tr-scen-g",
        gold_path=gold_path,
    )
    assert v2.version == 2
    assert gold_path.exists()
    events = audit.list_events("tr-scen-g")
    assert any(e["action"] == "gate1_decision_1_accept_findings" for e in events)
    assert any(e["action"] == "gate1_decision_2_authorise_phase2" for e in events)
    assert audit.verify_chain() is True
    audit.close()

    conn = sqlite3.connect(db_path)
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("UPDATE audit_events SET outcome = 'tampered' WHERE rowid = 1")
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("DELETE FROM audit_events WHERE rowid = 1")
    conn.close()

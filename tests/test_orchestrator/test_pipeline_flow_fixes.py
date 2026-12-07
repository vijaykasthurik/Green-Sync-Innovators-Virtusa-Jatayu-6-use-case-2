from pathlib import Path

from src.agents.a1_extractor import ExtractedObligation
from src.audit.c6 import AuditLog
from src.checks.c4_applicability import (
    Predicate,
    build_predicate,
    can_auto_pass,
    evaluate,
    requires_human_verification,
)
from src.contracts.clause import Clause
from src.contracts.context import ContextPack
from src.contracts.obligation import Obligation
from src.knowledge.profile import synthetic_kvb_profile
from src.orchestrator.pipeline import TrackBOrchestrator
from tests.fixtures import load_registry


class _OneClauseA1:
    def run(self, clauses: list[Clause], *, disagreement_hint: str | None = None):
        c0 = clauses[0]
        return [
            ExtractedObligation(
                quote=c0.text,
                clause_id=c0.clause_id,
                subject="MSE floating rate term loans",
                action="prohibit",
            )
        ]


class _OneClauseA2:
    def run(self, pack: ContextPack):
        c0 = pack.target_clauses[0]
        return [
            ExtractedObligation(
                quote=c0.text,
                clause_id=c0.clause_id,
                subject="MSE floating rate term loans",
                action="prohibit",
            )
        ]


class _StubMid:
    def run(self, *args, **kwargs):
        raise AssertionError("A6/mid must not run when conflict or FALSE exits early")


def test_conflict_check_runs_before_diff_and_produces_zero_change_intents(tmp_path: Path) -> None:
    reg = load_registry("rbi_prepayment_charges_synthetic")
    audit = AuditLog(db_path=tmp_path / "audit.db")
    orch = TrackBOrchestrator(
        a1=_OneClauseA1(),  # type: ignore[arg-type]
        a2=_OneClauseA2(),  # type: ignore[arg-type]
        a3=_StubMid(),  # type: ignore[arg-type]
        a4=_StubMid(),  # type: ignore[arg-type]
        a5=_StubMid(),  # type: ignore[arg-type]
        a6=_StubMid(),  # type: ignore[arg-type]
        audit_log=audit,
    )
    active_ob = Obligation(
        obligation_id="active-permit-mse",
        document_id="RBI/EXISTING/1",
        clause_id="EXISTING::1",
        quote="Banks may levy charges on MSE floating rate term loans.",
        subject="MSE floating rate term loans",
        action="permit",
    )
    res = orch.run(
        reg,
        profile=synthetic_kvb_profile(),
        active_obligations=[active_ob],
        trace_id="tr-conflict-first",
    )
    assert len(res.findings) == 1
    f = res.findings[0]
    assert len(f.conflicts) == 1
    assert f.change_intents == []

    events = audit.list_events("tr-conflict-first")
    actions = [ev["action"] for ev in events]
    assert "conflict_detected" in actions
    assert "structural_diff" not in actions
    assert "explain_gaps" not in actions
    audit.close()


def test_false_applicability_appears_in_findings_with_signoff(tmp_path: Path) -> None:
    reg = load_registry("rbi_prepayment_charges_synthetic")
    audit = AuditLog(db_path=tmp_path / "audit.db")
    orch = TrackBOrchestrator(
        a1=_OneClauseA1(),  # type: ignore[arg-type]
        a2=_OneClauseA2(),  # type: ignore[arg-type]
        a3=_StubMid(),  # type: ignore[arg-type]
        a4=_StubMid(),  # type: ignore[arg-type]
        a5=_StubMid(),  # type: ignore[arg-type]
        a6=_StubMid(),  # type: ignore[arg-type]
        audit_log=audit,
    )
    false_pred = Predicate(
        expression="bank_category == 'urban_cooperative_bank'",
        fields=["bank_category"],
    )
    res = orch.run(
        reg,
        profile=synthetic_kvb_profile(),
        predicates={reg.clauses[0].clause_id: false_pred},
        trace_id="tr-false-app",
    )
    assert len(res.findings) == 1
    f = res.findings[0]
    assert f.predicate == false_pred
    assert f.applicability is not None
    assert f.applicability.value == "FALSE"
    assert f.applicability.evaluated_with["bank_category"] == "scheduled_commercial_bank"
    assert f.applicability.requires_compliance_signoff is True
    assert f.change_intents == []

    events = audit.list_events("tr-false-app")
    c4_events = [ev for ev in events if ev["actor"] == "C4" and ev["outcome"] == "FALSE"]
    assert len(c4_events) == 1
    audit.close()


def test_build_predicate_is_deterministic() -> None:
    ob = Obligation(
        obligation_id="ob-det",
        document_id="RBI/TEST/1",
        clause_id="C-1",
        quote="No pre-payment charges on floating rate MSE term loans.",
        subject="MSE floating rate term loans",
        action="prohibit",
    )
    p1 = build_predicate(ob)
    p2 = build_predicate(ob)
    assert p1 == p2
    assert p1.model_dump_json() == p2.model_dump_json()


def test_ocr_obligation_is_applicable_but_gated() -> None:
    profile = synthetic_kvb_profile()
    ob = Obligation(
        obligation_id="ob-ocr-gate",
        document_id="RBI/TEST/1",
        clause_id="C-1",
        quote="No pre-payment charges on MSE loans.",
        subject="MSE loans",
        action="prohibit",
        has_ocr=True,
        min_confidence=0.82,
    )
    app = evaluate(build_predicate(ob), profile)
    assert app.value == "TRUE"
    assert requires_human_verification(ob) is True
    assert can_auto_pass(ob) is False

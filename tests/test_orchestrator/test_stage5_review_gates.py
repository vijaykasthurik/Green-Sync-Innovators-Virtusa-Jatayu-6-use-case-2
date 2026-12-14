import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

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
from src.checks.c1_grounding import ground
from src.checks.c4_applicability import can_auto_pass
from src.checks.c5_diff import NormalisedForm
from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.document import DocumentRecord
from src.contracts.enums import DocType, RelationKind, SourceKind
from src.contracts.fragment import TextFragment
from src.contracts.obligation import Obligation
from src.docintel.api import process_document
from src.knowledge.profile import synthetic_kvb_profile
from src.orchestrator.pipeline import TrackBOrchestrator


def _build_orch(tmp_path: Path, quote: str, clause_index: int = 1) -> TrackBOrchestrator:
    cfg = ModelConfig(provider="nvidia", model="stub", fallback=None)

    def _extract(_msg: str) -> str:
        return json.dumps(
            {
                "obligations": [
                    {
                        "clause_index": clause_index,
                        "quote": quote,
                        "subject": "MSE collateral security",
                        "action": "prohibit",
                        "condition": None,
                        "threshold": None,
                        "exceptions": [],
                        "effective_date": None,
                    }
                ]
            }
        )

    audit = AuditLog(db_path=tmp_path / "stage5.db")
    return TrackBOrchestrator(
        a1=A1Extractor(
            LLMClient("a1", cfg, client=_TestControlledOpenAI(_extract), use_cache=False)
        ),
        a2=A2BlindVerifier(
            LLMClient("a2", cfg, client=_TestControlledOpenAI(_extract), use_cache=False)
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
                        {"ruling": "applies", "reasoning": "ok", "confidence": 0.9}
                    )
                ),
                use_cache=False,
            ),
            audit_log=audit,
        ),
        a6=A6GapAnalyst(
            LLMClient(
                "mid",
                cfg,
                client=_TestControlledOpenAI(lambda _: json.dumps({"summary": "Gap summary."})),
                use_cache=False,
            )
        ),
        audit_log=audit,
    )


def test_stage5_real_track_a_non_groundable_fragment_fails_c1(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Measured OCR confidence below floor on Track A real scanned PDF must fail C1."""
    # Use rapidocr -> doctr so synthetic scan exhibits low-conf / corrupted-currency fragments.
    monkeypatch.setenv("OCR_BACKEND", "rapidocr")
    _, scan_reg = process_document(
        "tests/fixtures/track_a/pdfs/rbi_msme_amendment_2026_scanned.pdf",
        DocType.CIRCULAR,
    )
    low_frag = next(f for c in scan_reg.clauses for f in c.fragments if not f.groundable)
    assert low_frag.source == SourceKind.OCR
    res = ground(low_frag.text, scan_reg)
    assert res.grounded is False
    assert res.reason == "fragment_not_groundable"


def test_stage5_review_marked_clause_raises_escalation_and_blocks_auto_pass(tmp_path: Path) -> None:
    """A clause flagged requires_review must raise an escalation and make can_auto_pass False."""
    q = "Banks shall not accept collateral security for MSE loans up to Rs. 20 lakh."
    frag = TextFragment(
        text=q,
        page=1,
        bbox=(0.0, 0.0, 100.0, 20.0),
        source=SourceKind.NATIVE,
        confidence=1.0,
        block_index=0,
    )
    clause = Clause(
        clause_id="REV-CL::1",
        document_id="REV-CL",
        heading_path=("1.",),
        text=q,
        fragments=(frag,),
        char_start=0,
        char_end=len(q),
        page_start=1,
        page_end=1,
        requires_review=True,
    )
    reg = ClauseRegistry(document_id="REV-CL", clauses=[clause], full_text=q)
    ob = Obligation(
        obligation_id="ob-rev-1",
        document_id="REV-CL",
        clause_id=clause.clause_id,
        quote=q,
        subject="MSE collateral security",
        action="prohibit",
    )
    assert can_auto_pass(ob, clause=clause) is False

    orch = _build_orch(tmp_path, q)
    res = orch.run(
        reg,
        profile=synthetic_kvb_profile(),
        policy_forms={clause.clause_id: NormalisedForm(action="permit", subject="MSE loans")},
        rule_forms={clause.clause_id: NormalisedForm(action="permit", subject="MSE loans")},
        trace_id="tr-stage5-review",
    )
    orch.audit_log.close()
    assert any(
        esc.kind == "low_confidence" and esc.evidence.clause_id == clause.clause_id
        for esc in res.escalations
    )
    assert all(ci.human_review_required is True for ci in res.findings[0].change_intents)


def test_stage5_failed_pages_blocks_change_intent_on_failed_page_clauses(tmp_path: Path) -> None:
    """Clauses on DocumentRecord.failed_pages must not produce any ChangeIntent."""
    q_p1 = "Banks shall extend collateral-free loans up to Rs. 20 lakh."
    q_p2 = "Banks shall not accept collateral security from MSE units."
    f1 = TextFragment(
        text=q_p1,
        page=1,
        bbox=(0.0, 0.0, 100.0, 20.0),
        source=SourceKind.NATIVE,
        confidence=1.0,
        block_index=0,
    )
    f2 = TextFragment(
        text=q_p2,
        page=2,
        bbox=(0.0, 0.0, 100.0, 20.0),
        source=SourceKind.NATIVE,
        confidence=1.0,
        block_index=0,
    )
    c1 = Clause(
        clause_id="FP-DOC::1",
        document_id="FP-DOC",
        heading_path=("1.",),
        text=q_p1,
        fragments=(f1,),
        char_start=0,
        char_end=len(q_p1),
        page_start=1,
        page_end=1,
    )
    c2 = Clause(
        clause_id="FP-DOC::2",
        document_id="FP-DOC",
        heading_path=("2.",),
        text=q_p2,
        fragments=(f2,),
        char_start=len(q_p1) + 1,
        char_end=len(q_p1) + 1 + len(q_p2),
        page_start=2,
        page_end=2,
    )
    reg = ClauseRegistry(document_id="FP-DOC", clauses=[c1, c2], full_text=f"{q_p1}\n{q_p2}")
    rec = DocumentRecord(
        document_id="FP-DOC",
        doc_type=DocType.CIRCULAR,
        title="Failed Page Circular",
        pdf_sha256="deadbeef",
        storage_path="storage/fp.pdf",
        relation=RelationKind.NEW,
        relates_to=[],
        page_count=2,
        ocr_page_count=1,
        is_scanned_doc=False,
        ingested_at=datetime.now(UTC),
        failed_page_count=1,
        failed_pages=[1],
    )

    cfg = ModelConfig(provider="nvidia", model="stub", fallback=None)

    def _dual_extract(_msg: str) -> str:
        return json.dumps(
            {
                "obligations": [
                    {
                        "clause_index": 1,
                        "quote": q_p1,
                        "subject": "collateral-free loans",
                        "action": "require",
                        "condition": None,
                        "threshold": None,
                        "exceptions": [],
                        "effective_date": None,
                    },
                    {
                        "clause_index": 2,
                        "quote": q_p2,
                        "subject": "MSE collateral security",
                        "action": "prohibit",
                        "condition": None,
                        "threshold": None,
                        "exceptions": [],
                        "effective_date": None,
                    },
                ]
            }
        )

    audit = AuditLog(db_path=tmp_path / "fp.db")
    orch = TrackBOrchestrator(
        a1=A1Extractor(
            LLMClient("a1", cfg, client=_TestControlledOpenAI(_dual_extract), use_cache=False)
        ),
        a2=A2BlindVerifier(
            LLMClient("a2", cfg, client=_TestControlledOpenAI(_dual_extract), use_cache=False)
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
                        {"ruling": "applies", "reasoning": "ok", "confidence": 0.9}
                    )
                ),
                use_cache=False,
            ),
            audit_log=audit,
        ),
        a6=A6GapAnalyst(
            LLMClient(
                "mid",
                cfg,
                client=_TestControlledOpenAI(lambda _: json.dumps({"summary": "Gap summary."})),
                use_cache=False,
            )
        ),
        audit_log=audit,
    )
    res = orch.run(
        reg,
        record=rec,
        profile=synthetic_kvb_profile(),
        policy_forms={
            c1.clause_id: NormalisedForm(action="permit", subject="collateral-free loans"),
            c2.clause_id: NormalisedForm(action="permit", subject="MSE loans"),
        },
        rule_forms={
            c1.clause_id: NormalisedForm(action="permit", subject="collateral-free loans"),
            c2.clause_id: NormalisedForm(action="permit", subject="MSE loans"),
        },
        trace_id="tr-stage5-failed-page",
    )
    audit.close()

    f_p1 = next(f for f in res.findings if f.obligation.clause_id == c1.clause_id)
    f_p2 = next(f for f in res.findings if f.obligation.clause_id == c2.clause_id)
    assert f_p1.change_intents == []
    assert any("failed_pages" in msg for msg in f_p1.conflicts)
    assert len(f_p2.change_intents) == 2
    assert any(esc.evidence.check_failed == "failed_pages" for esc in res.escalations)

import json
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
from src.checks.c5_diff import NormalisedForm
from src.contracts.enums import DocType
from src.docintel.api import build_context_pack, process_document
from src.knowledge.profile import synthetic_kvb_profile
from src.orchestrator.machine import PipelineMachine, _default_pack_builder
from src.orchestrator.pipeline import TrackBOrchestrator
from tests.fixtures import load_registry


def test_stage4_real_pdf_and_fixture_path_and_pack_review_markings(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pdf_path = Path("tests/fixtures/track_a/pdfs/rbi_msme_amendment_2026.pdf")
    rec, reg = process_document(str(pdf_path), DocType.CIRCULAR)
    assert len(reg.clauses) >= 5

    # Both pack builders produce valid ContextPacks; Track A's enriches neighbours & meta
    cid = reg.clauses[2].clause_id
    default_pack = _default_pack_builder(reg, [cid])
    track_a_pack = build_context_pack(reg, [cid])
    assert default_pack.document_id == reg.document_id
    assert track_a_pack.document_id == reg.document_id
    assert len(track_a_pack.neighbour_clauses) >= 1
    assert track_a_pack.document_meta.get("circular_no") == "RBI/2025-26/206"

    # A2 receives Track A review markings when pack is built from a review-marked clause.
    # Use rapidocr -> doctr here because ocria-nano resolves all currency tokens cleanly.
    monkeypatch.setenv("OCR_BACKEND", "rapidocr")
    _, scan_reg = process_document(
        "tests/fixtures/track_a/pdfs/rbi_msme_amendment_2026_scanned.pdf",
        DocType.CIRCULAR,
    )
    monkeypatch.delenv("OCR_BACKEND", raising=False)
    flagged_clause = next(c for c in scan_reg.clauses if c.requires_review)
    flagged_pack = build_context_pack(scan_reg, [flagged_clause.clause_id])
    assert flagged_pack.requires_review is True
    assert len(flagged_pack.review_reasons) >= 1

    seen_a2_prompts: list[str] = []

    def _a2_capture(user_msg: str) -> str:
        seen_a2_prompts.append(user_msg)
        return json.dumps({"obligations": []})

    cfg = ModelConfig(provider="nvidia", model="stub", fallback=None)
    a2 = A2BlindVerifier(
        LLMClient("a2", cfg, client=_TestControlledOpenAI(_a2_capture), use_cache=False)
    )
    a2.run(flagged_pack)
    assert len(seen_a2_prompts) == 1
    assert "REVIEW WARNINGS:" in seen_a2_prompts[0]
    assert "requires_review=True" in seen_a2_prompts[0]
    assert "[REVIEW REQUIRED:" in seen_a2_prompts[0]

    # End-to-end orchestrator runs both on real PDF (using build_context_pack) and on fixture path
    q_clause = reg.clauses[2]
    q_quote = "Banks are mandated not to accept collateral security"
    assert q_quote in q_clause.text

    def _extract_stub(msg: str) -> str:
        if q_quote in msg:
            section = msg.split("TARGET CLAUSES:\n", 1)[-1]
            idx = next(
                int(blk.split("]", 1)[0])
                for blk in section.split("[")
                if q_quote in blk and blk[:1].isdigit()
            )
            return json.dumps(
                {
                    "obligations": [
                        {
                            "clause_index": idx,
                            "quote": q_quote,
                            "subject": "MSE collateral security",
                            "action": "prohibit",
                            "condition": "loans up to Rs. 20 lakh",
                            "threshold": {"value": 2000000, "unit": "INR", "comparator": "<="},
                            "exceptions": [],
                            "effective_date": "2026-04-01",
                        }
                    ]
                }
            )
        return json.dumps({"obligations": []})

    audit = AuditLog(db_path=tmp_path / "stage4.db")
    orch = TrackBOrchestrator(
        a1=A1Extractor(
            LLMClient("a1", cfg, client=_TestControlledOpenAI(_extract_stub), use_cache=False)
        ),
        a2=A2BlindVerifier(
            LLMClient("a2", cfg, client=_TestControlledOpenAI(_extract_stub), use_cache=False)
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
                client=_TestControlledOpenAI(
                    lambda _: json.dumps({"summary": "Threshold changed."})
                ),
                use_cache=False,
            )
        ),
        audit_log=audit,
    )
    assert orch.machine.pack_builder is build_context_pack
    res_real = orch.run(
        reg,
        record=rec,
        profile=synthetic_kvb_profile(),
        policy_forms={q_clause.clause_id: NormalisedForm(action="permit", subject="MSE loans")},
        rule_forms={q_clause.clause_id: NormalisedForm(action="permit", subject="MSE loans")},
        trace_id="tr-stage4-real",
    )
    assert res_real.blocked is False
    assert len(res_real.findings) == 1
    assert res_real.findings[0].obligation.clause_id == q_clause.clause_id

    # Fixture path with _default_pack_builder still runs cleanly
    fix_reg = load_registry("rbi_prepayment_charges_synthetic")
    fix_machine = PipelineMachine(
        orch.a1, orch.a2, audit_log=audit, pack_builder=_default_pack_builder
    )
    assert fix_machine.pack_builder is _default_pack_builder
    assert len(fix_reg.clauses) >= 1
    audit.close()

"""Stage 6 tests: CLI integration, effective_date propagation, and all_resolved family check."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from config.settings import settings
from scripts.run_pipeline import _serialize_models, run_end_to_end
from scripts.track_b_e2e import _TestControlledOpenAI
from src.agents.a1_extractor import A1Extractor
from src.agents.a2_verifier import A2BlindVerifier
from src.agents.base import ModelConfig
from src.agents.client import LLMClient
from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.document import DocumentRecord
from src.contracts.enums import DocType, RelationKind, SourceKind
from src.contracts.fragment import TextFragment
from src.orchestrator.escalation import compute_sla_status
from src.orchestrator.machine import PipelineMachine, _resolve_document_effective_date


def _make_clause(clause_id: str, text: str, page: int = 1) -> Clause:
    frag = TextFragment(
        text=text,
        page=page,
        bbox=(10.0, 10.0, 200.0, 30.0),
        source=SourceKind.NATIVE,
        confidence=1.0,
        block_index=0,
    )
    return Clause(
        clause_id=clause_id,
        document_id="RBI-TEST-DOC",
        heading_path=("Test",),
        text=text,
        fragments=(frag,),
        char_start=0,
        char_end=len(text),
        page_start=page,
        page_end=page,
    )


def test_resolve_document_effective_date_from_record_and_commencement() -> None:
    commencement_clause = _make_clause(
        "RBI-TEST-DOC::2",
        "These directions shall come into effect from April 1, 2026.",
    )
    reg = ClauseRegistry(
        document_id="RBI-TEST-DOC",
        clauses=[commencement_clause],
        full_text=commencement_clause.text,
    )
    record_without_date = DocumentRecord(
        document_id="RBI-TEST-DOC",
        doc_type=DocType.CIRCULAR,
        title="Test Circular",
        issue_date=date(2026, 2, 1),
        effective_date=None,
        pdf_sha256="abc123",
        storage_path="test.pdf",
        relation=RelationKind.NEW,
        relates_to=[],
        page_count=1,
        ocr_page_count=0,
        is_scanned_doc=False,
        ingested_at=datetime.now(UTC),
    )
    assert _resolve_document_effective_date(reg, record_without_date) == date(2026, 4, 1)

    record_with_date = record_without_date.model_copy(update={"effective_date": date(2026, 5, 1)})
    assert _resolve_document_effective_date(reg, record_with_date) == date(2026, 5, 1)


def test_layer3_propagates_document_effective_date_to_obligations_and_sla() -> None:
    quote = "Banks shall not accept collateral security for MSE loans up to Rs. 10 lakh."
    c_comm = _make_clause(
        "RBI-TEST-DOC::1", "This circular shall come into force on April 1, 2026."
    )
    c_rule = _make_clause("RBI-TEST-DOC::2", quote)
    reg = ClauseRegistry(
        document_id="RBI-TEST-DOC",
        clauses=[c_comm, c_rule],
        full_text=f"{c_comm.text}\n{c_rule.text}",
    )
    cfg = ModelConfig(provider="nvidia", model="stub", fallback=None)

    def _extract(_msg: str) -> str:
        return json.dumps(
            {
                "obligations": [
                    {
                        "clause_index": 2,
                        "quote": quote,
                        "subject": "collateral security for MSE loans",
                        "action": "prohibit",
                        "condition": None,
                        "threshold": {"value": 1000000.0, "unit": "INR", "comparator": "<="},
                        "exceptions": [],
                        "effective_date": None,
                    }
                ]
            }
        )

    machine = PipelineMachine(
        a1=A1Extractor(
            LLMClient("a1", cfg, client=_TestControlledOpenAI(_extract), use_cache=False)
        ),
        a2=A2BlindVerifier(
            LLMClient("a2", cfg, client=_TestControlledOpenAI(_extract), use_cache=False)
        ),
    )
    res = machine.run_layer3(reg, record=None, trace_id="tr-eff")
    assert len(res.verified_obligations) == 1
    ob = res.verified_obligations[0]
    assert ob.effective_date == date(2026, 4, 1)
    sla = compute_sla_status(ob.effective_date, today=date(2026, 3, 25))
    assert sla == "escalate"


def test_serialize_models_detects_family_overlap_across_all_resolved_models() -> None:
    configs = {
        "a1": ModelConfig(provider="nvidia", model="deepseek-ai/deepseek-v3.2", fallback=None),
        "a2": ModelConfig(provider="nvidia", model="openai/gpt-oss-120b", fallback=None),
        "a3": ModelConfig(
            provider="nvidia", model="deepseek-ai/deepseek-v3.2", fallback="openai/gpt-oss-120b"
        ),
        "a4": ModelConfig(
            provider="nvidia",
            model="meta/llama-4-maverick-17b-128e-instruct",
            fallback="openai/gpt-oss-120b",
        ),
        "a5": ModelConfig(provider="nvidia", model="moonshotai/kimi-k2-thinking", fallback=None),
        "mid": ModelConfig(provider="nvidia", model="openai/gpt-oss-20b", fallback=None),
    }
    records = [
        {"slot": "a1", "model": "deepseek-ai/deepseek-v3.2", "used_fallback": False},
        {"slot": "a2", "model": "openai/gpt-oss-120b", "used_fallback": False},
        # Mid-run A3 falls back to gpt-oss-120b, later succeeds on deepseek; A4 hits gpt-oss-120b
        {"slot": "a3", "model": "openai/gpt-oss-120b", "used_fallback": True},
        {"slot": "a3", "model": "deepseek-ai/deepseek-v3.2", "used_fallback": False},
        {"slot": "a4", "model": "meta/llama-4-maverick-17b-128e-instruct", "used_fallback": False},
        {"slot": "a4", "model": "openai/gpt-oss-120b", "used_fallback": True},
        {"slot": "a5", "model": "moonshotai/kimi-k2-thinking", "used_fallback": False},
        {"slot": "mid", "model": "openai/gpt-oss-20b", "used_fallback": False},
    ]
    summary = _serialize_models(records, configs)
    assert summary["a1_a2_same_family"] is False
    assert summary["a3_a4_same_family"] is True
    assert "openai/gpt-oss-120b" in summary["a3"]["all_resolved"]
    assert "openai/gpt-oss-120b" in summary["a4"]["all_resolved"]


def test_cli_run_end_to_end_real_pdf_with_stub_llm(
    monkeypatch: Any,
    tmp_path: Path,
) -> None:
    pdf_path = Path("tests/fixtures/track_a/pdfs/rbi_msme_amendment_2026.pdf")
    profile_path = Path("tests/fixtures/standalone/bank_profile.json")
    quote = (
        "Banks are mandated not to accept collateral security in the case of loans up to "
        "\u20b920 lakh extended to units in the MSE sector."
    )

    class _StubTrackingClient(LLMClient):
        def __init__(
            self, *, slot: str, config: ModelConfig, records: list[dict], **_: Any
        ) -> None:
            def _respond(prompt_text: str) -> str:
                records.append(
                    {
                        "slot": slot,
                        "model": config.model,
                        "used_fallback": False,
                        "http_429_retries": 0,
                    }
                )
                if slot in {"a1", "a2"} and (
                    "collateral security" in prompt_text.lower() or "20 lakh" in prompt_text
                ):
                    return json.dumps(
                        {
                            "obligations": [
                                {
                                    "clause_index": 3,
                                    "quote": quote,
                                    "subject": "collateral security for MSE loans",
                                    "action": "prohibit",
                                    "condition": "units in the MSE sector",
                                    "threshold": {
                                        "value": 2000000.0,
                                        "unit": "INR",
                                        "comparator": "<=",
                                    },
                                    "exceptions": [],
                                    "effective_date": None,
                                }
                            ]
                        }
                    )
                return json.dumps({"obligations": []})

            super().__init__(
                slot,
                config,
                client=_TestControlledOpenAI(_respond),
                use_cache=False,
            )

    monkeypatch.setattr("scripts.run_pipeline._StrictTrackingClient", _StubTrackingClient)
    monkeypatch.setattr(
        "scripts.run_pipeline.settings",
        settings.model_copy(update={"storage_dir": tmp_path / "storage"}),
    )
    out_file = tmp_path / "cli_out.json"
    result = run_end_to_end(pdf_path, profile_path, out_path=out_file, offline=True)
    assert out_file.is_file()
    assert result["clause_count"] == 6
    assert result["audit_verified"] is True
    assert result["blocked"] is False
    assert len(result["findings"]) >= 1
    first = result["findings"][0]
    assert first["effective_date"] == "2026-04-01"
    assert first["sla_tier"] is not None
    assert first["page"] >= 1
    assert len(first["fragments"]) >= 1

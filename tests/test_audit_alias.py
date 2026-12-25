"""No provider or model name reaches a run artefact or the audit log."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime

from src.api.sanitize import key_alias
from src.audit.alias import alias_names
from src.audit.c6 import AuditEvent, AuditLog
from src.report.store import RunStore, TrackBRunResult, resolve_execution_mode

NAMES = re.compile(r"typhoon|nvidia|\bnim\b|nemotron|minimax|laguna|poolside|ollama|bge-m3", re.I)
QUOTE = "The NIM of the bank shall be disclosed."

RECORD = {
    "slot": "a1",
    "provider": "typhoon",
    "model": "typhoon-v2.5-30b-a3b-instruct",
    "key_alias": "typhoon-3",
    "fallback_reason": "typhoon-1/typhoon-v2.5-30b-a3b-instruct failed at "
    "https://api.opentyphoon.ai/v1; NIM used; set NVIDIA_API_KEY",
    "attempt_history": [{"provider": "nim", "model": "minimaxai/minimax-m3.1-flash"}],
}


def test_identifiers_are_aliased_and_source_text_is_not():
    out = alias_names(
        {
            "llm_records": [RECORD],
            "per_key_telemetry": {"typhoon-1": {"calls": 1}, "nim": {"calls": 2}},
            "embedder_backend_id": "ollama:bge-m3",
            "independence_note": "OpenTyphoon serves one chat model.",
            "source_quote": QUOTE,
        }
    )
    assert out.pop("source_quote") == QUOTE
    assert not NAMES.search(json.dumps(out)), json.dumps(out)
    assert out["llm_records"][0]["key_alias"] == "service-a-3"
    assert set(out["per_key_telemetry"]) == {"service-a-1", "service-b"}
    # one model keeps one alias, different models keep different ones
    assert out["llm_records"][0]["model"] != out["llm_records"][0]["attempt_history"][0]["model"]
    assert alias_names(out) == out


def test_the_run_store_and_audit_log_write_aliases(tmp_path):
    mode = resolve_execution_mode([RECORD])
    assert mode == "live_service_a"
    store = RunStore(runs_dir=tmp_path)
    result = TrackBRunResult(trace_id="t1", mode=mode, llm_records=[RECORD])
    assert not NAMES.search(store.save(result).read_text(encoding="utf-8"))
    assert store.load("t1").mode == mode

    log = AuditLog(tmp_path / "audit.db")
    log.append(
        AuditEvent(
            trace_id="t1",
            span_id="s",
            actor="a1",
            action="extracted",
            outcome="OK",
            payload={"model_used": RECORD["model"]},
            created_at=datetime.now(UTC),
        )
    )
    assert not NAMES.search(log.list_events("t1")[0]["payload"].__str__())
    assert log.verify_chain()


def test_the_ui_still_names_the_key():
    assert key_alias("service-a-3") == key_alias("typhoon-3") == "Service A · key 3"
    assert key_alias("service-b") == "Service B"


def test_source_text_with_nova_titan_amazon_aws_is_unchanged_and_c1_grounds():
    from src.checks.c1_grounding import ground
    from src.contracts.clause import Clause, ClauseRegistry
    from src.contracts.enums import DocType, SourceKind
    from src.contracts.fragment import TextFragment

    quote = "Vendor Nova Titan Amazon AWS cloud infrastructure disclosures apply."
    frag = TextFragment(
        text=quote,
        page=1,
        bbox=(0.0, 0.0, 100.0, 10.0),
        source=SourceKind.NATIVE,
        block_index=0,
        confidence=1.0,
    )
    clause = Clause(
        clause_id="TEST::1",
        document_id="TEST",
        heading_path=["1"],
        text=quote,
        char_start=0,
        char_end=len(quote),
        page_start=1,
        page_end=1,
        fragments=[frag],
    )
    reg = ClauseRegistry(document_id="TEST", full_text=quote, clauses=[clause])
    out = alias_names({"quote": quote, "model": "openai.gpt-oss-120b"})
    assert out["quote"] == quote
    assert "openai.gpt-oss" not in out["model"]
    assert ground(out["quote"], reg).grounded is True

import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.agents.a3_advocate import A3Advocate
from src.agents.a4_challenger import A4Challenger
from src.agents.a5_adjudicator import A5Adjudicator, DebateResult, run_debate
from src.agents.base import ModelConfig, load_model_configs
from src.agents.client import AccountRateLimiter, LLMClient
from src.audit.alias import alias_names
from src.audit.c6 import AuditLog
from src.checks.c4_applicability import (
    Predicate,
    UnsafePredicateError,
    can_auto_pass,
    evaluate,
)
from src.contracts.document import DocumentRecord
from src.contracts.enums import DocType, RelationKind
from src.contracts.errors import AgentError
from src.contracts.obligation import Obligation
from src.knowledge.profile import synthetic_kvb_profile
from tests.fixtures import load_registry


class _StubClient:
    def __init__(self, text: str) -> None:
        self._text = text
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=self._text))],
            usage=SimpleNamespace(prompt_tokens=20, completion_tokens=10, total_tokens=30),
        )


def test_c4_absent_field_returns_unknown_never_false() -> None:
    profile = synthetic_kvb_profile()
    pred = Predicate(
        expression="borrower_class == 'MSE' and offers_cgtmse_cover == True",
        fields=["borrower_class", "offers_cgtmse_cover"],
    )
    app = evaluate(pred, profile)
    assert app.value == "UNKNOWN"
    assert "offers_cgtmse_cover" in app.missing_fields


def test_c4_true_and_false_both_require_compliance_signoff() -> None:
    profile = synthetic_kvb_profile()
    t = evaluate(
        Predicate(expression="borrower_class == 'MSE'", fields=["borrower_class"]),
        profile,
    )
    assert t.value == "TRUE"
    assert t.evaluated_with["borrower_class"] == "MSE"
    assert t.requires_compliance_signoff is True

    f = evaluate(
        Predicate(expression="borrower_class == 'CORPORATE'", fields=["borrower_class"]),
        profile,
    )
    assert f.value == "FALSE"
    assert f.requires_compliance_signoff is True


def test_c4_rejects_code_injection_never_uses_eval() -> None:
    profile = synthetic_kvb_profile()
    with pytest.raises(UnsafePredicateError):
        evaluate(Predicate(expression="__import__('os').system('ls')", fields=[]), profile)


def test_ocr_and_scanned_doc_cannot_autopass() -> None:
    ocr_ob = Obligation(
        obligation_id="ob-ocr",
        document_id="doc-1",
        clause_id="c-1",
        quote="Fee is 0.50%",
        subject="MSE",
        action="require",
        has_ocr=True,
        min_confidence=0.87,
    )
    assert can_auto_pass(ocr_ob) is False

    native_ob = ocr_ob.model_copy(update={"has_ocr": False, "min_confidence": 1.0})
    scanned_rec = DocumentRecord(
        document_id="doc-1",
        doc_type=DocType.CIRCULAR,
        title="Scanned",
        pdf_sha256="abc",
        storage_path="s",
        relation=RelationKind.NEW,
        relates_to=[],
        page_count=10,
        ocr_page_count=9,
        is_scanned_doc=True,
        ingested_at=datetime.now(UTC),
    )
    assert can_auto_pass(native_ob, scanned_rec) is False
    assert can_auto_pass(native_ob) is True


def test_a3_a4_a5_debate_sequence(tmp_path: Path) -> None:
    reg = load_registry("rbi_prepayment_charges_synthetic")
    ob = Obligation(
        obligation_id="ob-1",
        document_id=reg.document_id,
        clause_id=reg.clauses[0].clause_id,
        quote=reg.clauses[0].text,
        subject="MSE",
        action="prohibit",
        exceptions=["fixed rate loans", "corporate borrowers"],
    )
    cfg = ModelConfig(provider="nvidia", model="m", fallback="fb")
    a3 = A3Advocate(
        LLMClient(
            "mid",
            cfg,
            client=_StubClient("Applies to MSE."),
            cache_dir=tmp_path,
            use_cache=False,
        )
    )
    a4 = A4Challenger(
        LLMClient(
            "mid",
            cfg,
            client=_StubClient("Fixed-rate carve-out."),
            cache_dir=tmp_path,
            use_cache=False,
        )
    )
    a5 = A5Adjudicator(
        LLMClient(
            "a5",
            cfg,
            client=_StubClient(
                json.dumps(
                    {
                        "ruling": "applies",
                        "reasoning": "Floating rate MSE loans are covered.",
                        "confidence": 0.85,
                    }
                )
            ),
            cache_dir=tmp_path,
            use_cache=False,
        )
    )
    res = run_debate(ob, reg, {"borrower_class": "MSE"}, a3, a4, a5)
    assert res.ruling == "applies"
    assert res.advocate_argument == "Applies to MSE."
    assert res.challenger_argument == "Fixed-rate carve-out."


class _RoutingStubClient:
    def __init__(self, handler) -> None:
        self._handler = handler
        self.calls: list[str] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        model = kwargs["model"]
        self.calls.append(model)
        content = self._handler(model)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
            usage=SimpleNamespace(prompt_tokens=20, completion_tokens=10, total_tokens=30),
        )


def _sample_obligation() -> Obligation:
    return Obligation(
        obligation_id="ob-a5-test",
        document_id="RBI/TEST/1",
        clause_id="RBI-TEST::para-1",
        quote="The RE shall verify borrower eligibility before sanction.",
        subject="Borrower eligibility verification",
        action="require",
        exceptions=["priority sector", "government guaranteed"],
    )


def test_a5_config_prioritizes_ultra_over_nano() -> None:
    configs = load_model_configs()
    a5_cfg = configs["a5"]
    assert a5_cfg.provider == "typhoon"
    assert a5_cfg.model == "typhoon-v2.5-30b-a3b-instruct"
    assert a5_cfg.chain[-1].provider == "nim"
    assert a5_cfg.chain[-1].model == "nvidia/nemotron-3-ultra-550b-a55b"
    assert a5_cfg.temperature == 0.0


def test_a5_ultra_runs_first_and_nano_not_called_on_success(tmp_path: Path) -> None:
    a5_cfg = load_model_configs()["a5"]
    stub = _RoutingStubClient(
        lambda _m: json.dumps(
            {"ruling": "applies", "reasoning": "Clause applies.", "confidence": 0.9}
        )
    )
    audit = AuditLog(db_path=tmp_path / "audit.db")
    llm = LLMClient(
        "a5",
        a5_cfg,
        client=stub,
        limiter=AccountRateLimiter(rpm=1000.0, burst=10.0),
        cache_dir=tmp_path,
        use_cache=False,
    )
    adj = A5Adjudicator(client=llm, audit_log=audit)
    res = adj.run(
        _sample_obligation(), "A3 arg", "A4 arg", adjudication_id="adj-1", trace_id="tr-1"
    )

    assert isinstance(res, DebateResult)
    assert stub.calls == ["typhoon-v2.5-30b-a3b-instruct"]
    assert res.ruling == "applies"
    assert res.advocate_argument == "A3 arg"
    assert res.challenger_argument == "A4 arg"
    assert len(adj.adjudication_logs) == 1
    log = adj.adjudication_logs[0]
    assert log["adjudication_id"] == "adj-1"
    assert log["model_used"] == "typhoon-v2.5-30b-a3b-instruct"
    assert log["attempt_role"] == "primary"
    assert log["status"] == "success"
    assert log["fallback_reason"] is None
    assert log["ruling"] == "applies"
    assert log["evidence_refs"] == {
        "obligation_id": "ob-a5-test",
        "document_id": "RBI/TEST/1",
        "clause_id": "RBI-TEST::para-1",
    }
    events = audit.list_events("tr-1")
    assert len(events) == 1
    assert events[0]["payload"]["model_used"] == alias_names("typhoon-v2.5-30b-a3b-instruct")
    audit.close()


def test_a5_uncertain_ultra_ruling_does_not_trigger_nano(tmp_path: Path) -> None:
    a5_cfg = load_model_configs()["a5"]
    stub = _RoutingStubClient(
        lambda _m: json.dumps(
            {
                "ruling": "cannot_determine",
                "reasoning": "Conflicting evidence on applicability.",
                "confidence": 0.4,
            }
        )
    )
    llm = LLMClient(
        "a5",
        a5_cfg,
        client=stub,
        limiter=AccountRateLimiter(rpm=1000.0, burst=10.0),
        cache_dir=tmp_path,
        use_cache=False,
    )
    adj = A5Adjudicator(client=llm)
    res = adj.run(_sample_obligation(), "A3 arg", "A4 arg")

    assert res.ruling == "cannot_determine"
    assert stub.calls == ["typhoon-v2.5-30b-a3b-instruct"]
    assert adj.adjudication_logs[0]["attempt_role"] == "primary"


def test_a5_falls_back_to_nano_on_operational_failure(tmp_path: Path) -> None:
    a5_cfg = load_model_configs()["a5"]

    def _handler(model: str) -> str:
        if model == "typhoon-v2.5-30b-a3b-instruct":
            raise ValueError("HTTP 503 service unavailable")
        return json.dumps(
            {"ruling": "does_not_apply", "reasoning": "Fallback evaluation.", "confidence": 0.75}
        )

    stub = _RoutingStubClient(_handler)
    audit = AuditLog(db_path=tmp_path / "audit.db")
    llm = LLMClient(
        "a5",
        a5_cfg,
        client=stub,
        limiter=AccountRateLimiter(rpm=1000.0, burst=10.0),
        cache_dir=tmp_path,
        use_cache=False,
    )
    adj = A5Adjudicator(client=llm, audit_log=audit)
    res = adj.run(
        _sample_obligation(), "A3 arg", "A4 arg", adjudication_id="adj-fb", trace_id="tr-fb"
    )

    assert stub.calls == [
        "typhoon-v2.5-30b-a3b-instruct",
        "typhoon-v2.5-30b-a3b-instruct",
        "typhoon-v2.5-30b-a3b-instruct",
        "typhoon-v2.5-30b-a3b-instruct",
        "nvidia/nemotron-3-ultra-550b-a55b",
    ]
    assert res.ruling == "does_not_apply"
    log = adj.adjudication_logs[0]
    assert log["model_used"] == "nvidia/nemotron-3-ultra-550b-a55b"
    assert log["attempt_role"] == "fallback"
    assert log["status"] == "success"
    assert "HTTP 503" in (log["fallback_reason"] or "")
    assert log["ruling"] == "does_not_apply"
    audit.close()


def test_a5_both_models_failing_raises_controlled_error_and_logs(tmp_path: Path) -> None:
    a5_cfg = load_model_configs()["a5"]

    def _always_fail(_model: str) -> str:
        raise ValueError("endpoint down")

    stub = _RoutingStubClient(_always_fail)
    audit = AuditLog(db_path=tmp_path / "audit.db")
    llm = LLMClient(
        "a5",
        a5_cfg,
        client=stub,
        limiter=AccountRateLimiter(rpm=1000.0, burst=10.0),
        cache_dir=tmp_path,
        use_cache=False,
    )
    adj = A5Adjudicator(client=llm, audit_log=audit)
    with pytest.raises(AgentError) as exc_info:
        adj.run(
            _sample_obligation(), "A3 arg", "A4 arg", adjudication_id="adj-err", trace_id="tr-err"
        )

    assert "typhoon-v2.5-30b-a3b-instruct" in exc_info.value.detail
    assert "nvidia/nemotron-3-ultra-550b-a55b" in exc_info.value.detail
    assert stub.calls == [
        "typhoon-v2.5-30b-a3b-instruct",
        "typhoon-v2.5-30b-a3b-instruct",
        "typhoon-v2.5-30b-a3b-instruct",
        "typhoon-v2.5-30b-a3b-instruct",
        "nvidia/nemotron-3-ultra-550b-a55b",
    ]
    log = adj.adjudication_logs[0]
    assert log["status"] == "failure"
    assert log["ruling"] is None
    assert audit.verify_chain() is True
    audit.close()

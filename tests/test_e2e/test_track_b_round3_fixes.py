"""Regression tests for Track B Round 3 end-to-end fixes."""

import json
from pathlib import Path

import pytest
from types import SimpleNamespace

import httpx
from openai import RateLimitError

from scripts.track_b_e2e import _StrictTrackingClient, _TestControlledOpenAI
from src.agents.a1_extractor import A1Extractor
from src.agents.a2_verifier import A2BlindVerifier
from src.agents.a3_advocate import A3Advocate
from src.agents.a4_challenger import A4Challenger
from src.agents.a5_adjudicator import A5Adjudicator
from src.agents.a6_gap_analyst import A6GapAnalyst
from src.agents.base import ModelConfig, load_model_configs
from src.agents.client import AccountRateLimiter, LLMClient
from src.audit.c6 import AuditLog
from src.checks.c5_diff import NormalisedForm, check_conflicts, select_best_policy_hit
from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.enums import DocType, SourceKind
from src.contracts.fragment import TextFragment
from src.contracts.obligation import Obligation
from src.knowledge.embed import DeterministicTestEmbedder
from src.knowledge.index import HybridIndex
from src.knowledge.profile import synthetic_kvb_profile
from src.orchestrator.pipeline import TrackBOrchestrator


def test_layer5_policy_topic_guard_prevents_prepayment_mismatch() -> None:
    reg_kvb = ClauseRegistry.model_validate_json(
        Path("tests/fixtures/standalone/registry_kvb_policy.json").read_text(encoding="utf-8")
    )
    idx = HybridIndex(embedder=DeterministicTestEmbedder())
    idx.add(reg_kvb, DocType.POLICY)

    ob_pmegp = Obligation(
        obligation_id="ob-pmegp",
        document_id="RBI/2025-26/206",
        clause_id="RBI-2025-26-206::para-4-1::b",
        quote=(
            "Banks shall extend collateral free loans up to Rs. 20 lakh to all units "
            "financed under the Prime Minister Employment Generation Programme "
            "administered by KVIC."
        ),
        subject=(
            "Collateral free loans to all units financed under the "
            "Prime Minister Employment Generation Programme administered by KVIC"
        ),
        action="require",
    )
    hits = idx.search(f"{ob_pmegp.subject} {ob_pmegp.quote}", k=5, kind=DocType.POLICY)
    idx.close()
    policy_forms = {
        "KVB-MSME-POLICY-2026::para-9::a": NormalisedForm(
            action="prohibit",
            subject="Collateral security for credit facilities to MSE sector",
        ),
        "KVB-MSME-POLICY-2026::para-9::h": NormalisedForm(
            action="prohibit",
            subject="Pre-payment charges on MSE business loans",
        ),
    }
    selected = select_best_policy_hit(ob_pmegp, hits, policy_forms=policy_forms)
    assert selected != "KVB-MSME-POLICY-2026::para-9::h"

    # When only unrelated prepayment hits exist, fail closed to unmatched-policy
    only_prepay = [h for h in hits if h.clause_id == "KVB-MSME-POLICY-2026::para-9::h"]
    assert select_best_policy_hit(ob_pmegp, only_prepay, policy_forms=policy_forms) == (
        "unmatched-policy"
    )


@pytest.mark.network
def test_layer5_policy_topic_guard_live_selects_para_9a() -> None:
    import os

    from src.knowledge.embed import CloudEmbedderChain

    if not any(os.environ.get(f"BEDROCK_API_KEY_{i}", "").strip() for i in range(1, 6)):
        pytest.skip("No BEDROCK_API_KEY_* set for live @pytest.mark.network test")

    reg_kvb = ClauseRegistry.model_validate_json(
        Path("tests/fixtures/standalone/registry_kvb_policy.json").read_text(encoding="utf-8")
    )
    idx = HybridIndex(embedder=CloudEmbedderChain())
    idx.add(reg_kvb, DocType.POLICY)

    ob_pmegp = Obligation(
        obligation_id="ob-pmegp",
        document_id="RBI/2025-26/206",
        clause_id="RBI-2025-26-206::para-4-1::b",
        quote=(
            "Banks shall extend collateral free loans up to Rs. 20 lakh to all units "
            "financed under the Prime Minister Employment Generation Programme "
            "administered by KVIC."
        ),
        subject=(
            "Collateral free loans to all units financed under the "
            "Prime Minister Employment Generation Programme administered by KVIC"
        ),
        action="require",
    )
    hits = idx.search(f"{ob_pmegp.subject} {ob_pmegp.quote}", k=5, kind=DocType.POLICY)
    idx.close()
    policy_forms = {
        "KVB-MSME-POLICY-2026::para-9::a": NormalisedForm(
            action="prohibit",
            subject="Collateral security for credit facilities to MSE sector",
        ),
        "KVB-MSME-POLICY-2026::para-9::h": NormalisedForm(
            action="prohibit",
            subject="Pre-payment charges on MSE business loans",
        ),
    }
    selected = select_best_policy_hit(ob_pmegp, hits, policy_forms=policy_forms)
    assert selected == "KVB-MSME-POLICY-2026::para-9::a"


def test_paraphrased_mse_conflict_matches_while_collateral_does_not() -> None:
    existing = Obligation(
        obligation_id="OBL-LEGACY-0042",
        document_id="RBI-2022-23-88",
        clause_id="RBI-2022-23-88::para-4",
        quote="Banks may levy pre-payment charges on business loans above Rs. 50 lakh.",
        subject="MSE business loans",
        action="permit",
    )
    paraphrase = Obligation(
        obligation_id="P29-PARAPHRASE",
        document_id="RBI/TEST",
        clause_id="RBI/TEST::1",
        quote=(
            "Banks shall not levy any pre-payment charges on floating rate loans "
            "extended to MSE units."
        ),
        subject="Micro and Small Enterprise units floating-rate credit",
        action="prohibit",
    )
    collateral_prohibit = Obligation(
        obligation_id="D1-COLLAT",
        document_id="RBI/2025-26/206",
        clause_id="RBI-2025-26-206::para-4-1::a",
        quote=(
            "Banks shall not accept collateral security for loans up to Rs. 20 lakh "
            "extended to units in the MSE sector."
        ),
        subject="Collateral security for loans extended to units in the MSE sector",
        action="prohibit",
    )
    assert len(check_conflicts(paraphrase, [existing])) == 1
    assert check_conflicts(collateral_prohibit, [existing]) == []


def test_usage_persists_fallback_reason_in_cache_and_tracks_429(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    req = httpx.Request("POST", "https://example.com")
    calls: list[str] = []

    def _create(**kwargs):
        m = kwargs["model"]
        calls.append(m)
        if m == "primary-m":
            raise RateLimitError(
                "429 rate limited",
                response=httpx.Response(429, request=req),
                body={"error": "rate_limit"},
            )
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="fallback reply"))],
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15),
        )

    fake_openai = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=_create)))
    cfg = ModelConfig(provider="nvidia", model="primary-m", fallback="fb-m")
    recs: list[dict] = []
    cli = _StrictTrackingClient(
        "a1",
        cfg,
        client=fake_openai,
        limiter=AccountRateLimiter(rpm=1000.0, burst=10.0),
        cache_dir=tmp_path,
        use_cache=True,
        records=recs,
    )
    out1, u1 = cli.complete("sys", "user prompt")
    assert out1 == "fallback reply"
    assert u1.model == "fb-m"
    assert u1.http_429_retries == 3
    assert "429" in (u1.fallback_reason or "")
    assert recs[0]["http_429_retries"] == 3
    assert "429" in (recs[0]["fallback_reason"] or "")

    # Second call replays from disk cache and preserves fallback_reason & used_fallback
    out2, u2 = cli.complete("sys", "user prompt")
    assert out2 == "fallback reply"
    assert u2.cached is True
    assert cli.last_used_fallback is True
    assert "429" in (cli.last_fallback_reason or "")


def test_change_intent_exposes_human_review_required_and_reasons(tmp_path: Path) -> None:
    q = "Banks shall not levy any pre-payment charges on floating rate term loans to MSE units."
    reg = ClauseRegistry(
        document_id="REV-DOC",
        full_text=q,
        clauses=[
            Clause(
                clause_id="REV-DOC::1",
                document_id="REV-DOC",
                heading_path=["1"],
                text=q,
                char_start=0,
                char_end=len(q),
                page_start=1,
                page_end=1,
                fragments=[
                    TextFragment(
                        text=q,
                        page=1,
                        bbox=(0.0, 0.0, 10.0, 10.0),
                        source=SourceKind.OCR,
                        confidence=0.91,
                        ocr_engine="doctr",
                        block_index=0,
                        groundable=True,
                        low_confidence=False,
                        lexical_doubt=False,
                    )
                ],
                requires_review=True,
            )
        ],
    )
    a1_json = json.dumps(
        {
            "obligations": [
                {
                    "clause_index": 1,
                    "quote": q,
                    "subject": "MSE units floating rate term loans",
                    "action": "prohibit",
                    "condition": None,
                    "threshold": None,
                    "exceptions": [],
                    "effective_date": None,
                }
            ]
        }
    )
    a6_json = json.dumps({"summary": "Policy requires update."})
    cfg = ModelConfig(provider="nvidia", model="minimaxai/stub-a1", fallback=None)
    cfg2 = ModelConfig(provider="nvidia", model="nvidia/stub-a2", fallback=None)
    cfg4 = ModelConfig(provider="nvidia", model="poolside/stub-a4", fallback=None)
    audit = AuditLog(db_path=tmp_path / "r3.db")
    orch = TrackBOrchestrator(
        a1=A1Extractor(
            LLMClient("a1", cfg, client=_TestControlledOpenAI(lambda _: a1_json), use_cache=False)
        ),
        a2=A2BlindVerifier(
            LLMClient("a2", cfg2, client=_TestControlledOpenAI(lambda _: a1_json), use_cache=False)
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
                cfg2,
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
            LLMClient("mid", cfg4, client=_TestControlledOpenAI(lambda _: a6_json), use_cache=False)
        ),
        audit_log=audit,
    )
    res = orch.run(
        reg,
        profile=synthetic_kvb_profile(),
        policy_forms={"REV-DOC::1": NormalisedForm(action="permit", subject="MSE loans")},
        rule_forms={"REV-DOC::1": NormalisedForm(action="permit", subject="MSE loans")},
        trace_id="tr-r3-rev",
    )
    audit.close()

    assert len(res.findings) == 1
    assert len(res.findings[0].change_intents) == 2
    for ci in res.findings[0].change_intents:
        assert ci.human_review_required is True
        assert "has_ocr" in ci.review_reasons
        assert "requires_review" in ci.review_reasons


def test_a5_slot_uses_bounded_timeout_and_max_tokens() -> None:
    from src.orchestrator.machine import DEFAULT_CLAUSE_BATCH_SIZE

    assert DEFAULT_CLAUSE_BATCH_SIZE == 4
    configs = load_model_configs()
    assert configs["a1"].timeout_seconds == 30.0
    assert configs["a1"].chain[-1].timeout_s == 65.0
    cfg = configs["a5"]
    assert cfg.provider == "bedrock"
    assert cfg.model == "moonshotai.kimi-k2.5"
    assert cfg.chain[-1].model == "nvidia/nemotron-3-ultra-550b-a55b"
    assert cfg.timeout_seconds == 30.0
    assert cfg.max_tokens == 2048

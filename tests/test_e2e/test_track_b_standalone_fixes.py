"""Regression tests for Track B standalone fixes:
1. SourceKind lowercase contract values ('native', 'ocr').
2. Active-obligation loading (Amendment 1 T3/T4 only, never fabricating maker_checker).
3. Rule-repository ingestion into Layer 5 (rule_to_normalised, load_rule_repository, policy_cid).
4. Offline replay & cache consistency (replay_only, fallback preservation, deterministic ordering).
"""

import json
from datetime import UTC, datetime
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
from src.agents.client import LLMClient
from src.audit.c6 import AuditLog
from src.checks.c5_diff import load_rule_repository
from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.document import DocumentRecord
from src.contracts.enums import DocType, RelationKind, SourceKind
from src.contracts.fragment import TextFragment
from src.contracts.obligation import Obligation
from src.knowledge.embed import DeterministicTestEmbedder
from src.knowledge.index import HybridIndex
from src.knowledge.loader import load_active_obligations
from src.knowledge.profile import BankProfile, synthetic_kvb_profile
from src.orchestrator.pipeline import TrackBOrchestrator


def test_source_kind_matches_interface_contract_lowercase() -> None:
    assert SourceKind.NATIVE.value == "native"
    assert SourceKind.OCR.value == "ocr"
    reg_path = Path("tests/fixtures/standalone/registry_rbi_amendment_ocr.json")
    if reg_path.exists():
        reg = ClauseRegistry.model_validate_json(reg_path.read_text(encoding="utf-8"))
        assert any(c.has_ocr for c in reg.clauses)


def test_load_active_obligations_no_fabricated_verification(tmp_path: Path) -> None:
    src = Path("tests/fixtures/standalone/active_obligations.json")
    if src.exists():
        obs = load_active_obligations(src)
        assert len(obs) == 1
        assert obs[0].obligation_id == "OBL-LEGACY-0042"
        assert obs[0].min_confidence == 1.0
        assert obs[0].verified_by == "human"

    custom = tmp_path / "active.json"
    custom.write_text(
        json.dumps(
            {
                "obligations": [
                    {
                        "obligation_id": "OBL-MC-1",
                        "version": 1,
                        "document_id": "DOC-1",
                        "clause_id": "DOC-1::p1",
                        "quote": "Banks shall report.",
                        "subject": "Reporting",
                        "action": "report",
                        "confidence": 0.95,
                        "verified_by": "maker_checker",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    obs2 = load_active_obligations(custom)
    assert obs2[0].verified_by == "maker_checker"
    assert obs2[0].min_confidence == 0.95


def test_rule_repository_ingestion_into_layer5(tmp_path: Path) -> None:
    rule_path = Path("tests/fixtures/standalone/rule_repository.json")
    forms, records = load_rule_repository(rule_path)
    assert "RULE-MSE-COLLATERAL-01" in forms
    assert "KVB-MSME-POLICY-2026::para-9::a" in forms
    assert records["KVB-MSME-POLICY-2026::para-9::a"].version == 7
    assert forms["RULE-MSE-COLLATERAL-01"].action == "require"
    assert forms["RULE-MSE-PREPAY-01"].action == "prohibit"
    assert forms["RULE-MSE-COLLATERAL-01"].threshold is not None
    assert forms["RULE-MSE-COLLATERAL-01"].threshold.value == 500000

    # Verify TrackBOrchestrator resolves rule_forms via policy_cid and passes rule_id/version
    kvb_clause = Clause(
        clause_id="KVB-MSME-POLICY-2026::para-9::a",
        document_id="KVB-MSME-POLICY-2026",
        heading_path=["9", "a"],
        text="Collateral free loan limit for MSE credit facilities is Rs. 10 lakh.",
        fragments=[
            TextFragment(
                text="Collateral free loan limit for MSE credit facilities is Rs. 10 lakh.",
                page=1,
                bbox=(0.0, 0.0, 100.0, 20.0),
                source=SourceKind.NATIVE,
                confidence=1.0,
                block_index=0,
            )
        ],
        char_start=0,
        char_end=68,
        page_start=1,
        page_end=1,
    )
    kvb_reg = ClauseRegistry(
        document_id="KVB-MSME-POLICY-2026",
        clauses=[kvb_clause],
        full_text=kvb_clause.text,
    )
    idx = HybridIndex(embedder=DeterministicTestEmbedder())
    idx.add(kvb_reg, DocType.POLICY)

    circ_text = "Banks shall not require collateral for MSE credit facilities up to Rs. 25 lakh."
    circ_clause = Clause(
        clause_id="RBI-2026::para-1",
        document_id="RBI/2026/1",
        heading_path=["1"],
        text=circ_text,
        fragments=[
            TextFragment(
                text=circ_text,
                page=1,
                bbox=(0.0, 0.0, 100.0, 20.0),
                source=SourceKind.NATIVE,
                confidence=1.0,
                block_index=0,
            )
        ],
        char_start=0,
        char_end=len(circ_text),
        page_start=1,
        page_end=1,
    )
    circ_reg = ClauseRegistry(document_id="RBI/2026/1", clauses=[circ_clause], full_text=circ_text)
    rec = DocumentRecord(
        document_id="RBI/2026/1",
        doc_type=DocType.CIRCULAR,
        title="RBI MSE Collateral",
        pdf_sha256="sha",
        storage_path="mem",
        relation=RelationKind.NEW,
        relates_to=[],
        page_count=1,
        ocr_page_count=0,
        is_scanned_doc=False,
        ingested_at=datetime.now(UTC),
    )

    extraction_json = json.dumps(
        {
            "obligations": [
                {
                    "clause_index": 1,
                    "quote": circ_text,
                    "subject": "MSE credit facilities collateral",
                    "action": "require",
                    "condition": "facility_amount <= 2500000",
                    "threshold": {"value": 2500000, "unit": "INR", "comparator": "<="},
                    "exceptions": [],
                    "effective_date": None,
                }
            ]
        }
    )

    def _fake_create(**kwargs):
        sys_msg = kwargs["messages"][0]["content"]
        if "Gap Analyst" in sys_msg or "GAP_TYPE" in kwargs["messages"][1]["content"]:
            content = json.dumps({"summary": "Update threshold from 500000 to 2500000"})
        else:
            content = extraction_json
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=10, total_tokens=20),
        )

    fake_openai = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=_fake_create))
    )
    cfg_a1 = ModelConfig(provider="nvidia", model="minimaxai/minimax-m3.1-flash")
    cfg_a2 = ModelConfig(provider="nvidia", model="moonshotai/kimi-k3.1-pro")
    cfg_mid = ModelConfig(provider="nvidia", model="minimaxai/minimax-m3.1-flash")
    cfg_a5 = ModelConfig(provider="nvidia", model="nvidia/nemotron-3-ultra-550b-a55b")

    audit = AuditLog(db_path=tmp_path / "audit.db")
    orch = TrackBOrchestrator(
        a1=A1Extractor(LLMClient("a1", cfg_a1, client=fake_openai, use_cache=False)),
        a2=A2BlindVerifier(LLMClient("a2", cfg_a2, client=fake_openai, use_cache=False)),
        a3=A3Advocate(LLMClient("mid", cfg_mid, client=fake_openai, use_cache=False)),
        a4=A4Challenger(LLMClient("mid", cfg_mid, client=fake_openai, use_cache=False)),
        a5=A5Adjudicator(
            LLMClient("a5", cfg_a5, client=fake_openai, use_cache=False), audit_log=audit
        ),
        a6=A6GapAnalyst(LLMClient("mid", cfg_mid, client=fake_openai, use_cache=False)),
        audit_log=audit,
    )
    profile = synthetic_kvb_profile()
    res = orch.run(
        circ_reg,
        record=rec,
        profile=profile,
        policy_index=idx,
        rule_forms=forms,
        rule_records=records,
        trace_id="tr-rule-ingest",
    )
    assert len(res.findings) == 1
    assert len(res.findings[0].diff.circular_vs_rule) > 0
    rule_intents = [ci for ci in res.findings[0].change_intents if ci.gap_type == "rule_change"]
    assert rule_intents
    assert rule_intents[0].target["id"] == "RULE-MSE-COLLATERAL-01"
    assert rule_intents[0].target["version"] == "v7"


def test_offline_replay_cache_consistency(tmp_path: Path) -> None:
    calls = {"n": 0}

    def _create(**kwargs):
        calls["n"] += 1
        if kwargs["model"] == "primary-model":
            raise RuntimeError("primary down")
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="cached-answer"))],
            usage=SimpleNamespace(prompt_tokens=5, completion_tokens=5, total_tokens=10),
        )

    fake_openai = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=_create)))
    cfg = ModelConfig(provider="nvidia", model="primary-model", fallback="fallback-model")
    cache_dir = tmp_path / "cache"

    live = LLMClient("a1", cfg, client=fake_openai, cache_dir=cache_dir, use_cache=True)
    out1, u1 = live.complete("sys", "usr")
    assert out1 == "cached-answer"
    assert u1.cached is False
    assert live.last_used_fallback is True

    replay = LLMClient("a1", cfg, client=None, cache_dir=cache_dir, replay_only=True)
    out2, u2 = replay.complete("sys", "usr")
    assert out2 == "cached-answer"
    assert u2.cached is True
    assert replay.last_used_fallback is True
    assert calls["n"] == 2  # primary + fallback once; replay made 0 calls

    with pytest.raises(RuntimeError, match="CACHE MISS in replay mode"):
        replay.complete("sys", "unseen-user")


def test_c3_matches_ucb_actor_subjects_and_c4_handles_standalone_profiles() -> None:
    from src.checks.c3_comparator import compare
    from src.checks.c4_applicability import build_predicate, evaluate
    from src.contracts.obligation import ThresholdSpec

    q_ucb = (
        "The limits on unsecured advances to a single borrower shall be Rs. 5 lakh for a "
        "Tier 1 UCB, Rs. 7.5 lakh for a Tier 2 UCB, and Rs. 10 lakh for a Tier 3 or Tier 4 UCB."
    )
    a1_ucb = [
        ExtractedObligation(
            clause_id="RBI-2026-27-40::para-203",
            quote=q_ucb,
            subject="Unsecured advances to a single borrower",
            action="require",
            condition="for a Tier 1 UCB",
            threshold=ThresholdSpec(value=500000, unit="INR", comparator="<="),
        ),
        ExtractedObligation(
            clause_id="RBI-2026-27-40::para-203",
            quote=q_ucb,
            subject="Unsecured advances to a single borrower",
            action="require",
            condition="for a Tier 2 UCB",
            threshold=ThresholdSpec(value=750000, unit="INR", comparator="<="),
        ),
    ]
    a2_ucb = [
        ExtractedObligation(
            clause_id="RBI-2026-27-40::para-203",
            quote=q_ucb,
            subject="Urban Co-operative Banks (Tier 1)",
            action="require",
            condition="for a Tier 1 UCB",
            threshold=ThresholdSpec(value=500000, unit="INR", comparator="<="),
        ),
        ExtractedObligation(
            clause_id="RBI-2026-27-40::para-203",
            quote=q_ucb,
            subject="Urban Co-operative Banks (Tier 2)",
            action="require",
            condition="for a Tier 2 UCB",
            threshold=ThresholdSpec(value=750000, unit="INR", comparator="<="),
        ),
    ]
    c3_res = compare(a1_ucb, a2_ucb)
    assert c3_res.agree is True
    assert c3_res.matched == [(0, 0), (1, 1)]

    # Verify C4 build_predicate + evaluate on standalone full vs incomplete bank profiles
    prof_full = BankProfile.model_validate_json(
        Path("tests/fixtures/standalone/bank_profile.json").read_text(encoding="utf-8")
    )
    prof_inc = BankProfile.model_validate_json(
        Path("tests/fixtures/standalone/bank_profile_incomplete.json").read_text(encoding="utf-8")
    )
    ob_mse = Obligation(
        obligation_id="ob-mse",
        document_id="RBI-2025-26-206",
        clause_id="RBI-2025-26-206::para-4-1::c",
        quote="Banks may dispense with collateral for loans up to Rs. 25 lakh to MSE units.",
        subject="MSE units collateral",
        action="permit",
    )
    ob_ucb = Obligation(
        obligation_id="ob-ucb",
        document_id="RBI-2026-27-40",
        clause_id="RBI-2026-27-40::para-203",
        quote=q_ucb,
        subject="Urban Co-operative Banks (Tier 1)",
        action="require",
    )
    assert evaluate(build_predicate(ob_mse, prof_full), prof_full).value == "TRUE"
    assert evaluate(build_predicate(ob_mse, prof_inc), prof_inc).value == "UNKNOWN"
    assert "bank_category" in evaluate(build_predicate(ob_mse, prof_inc), prof_inc).missing_fields
    assert evaluate(build_predicate(ob_ucb, prof_full), prof_full).value == "FALSE"
    ob_ucb_moratorium = Obligation(
        obligation_id="ob-ucb-mor",
        document_id="RBI-2026-27-40",
        clause_id="RBI-2026-27-40::para-116",
        quote=(
            "Moratorium may be allowed only in cases of housing loans extended for "
            "under construction houses."
        ),
        subject="Moratorium",
        action="permit",
    )
    assert (
        evaluate(
            build_predicate(
                ob_ucb_moratorium,
                prof_full,
                document_context="These Directions apply to Urban Co-operative Banks.",
            ),
            prof_full,
        ).value
        == "FALSE"
    )


def test_extra_fallbacks_chain_and_outage_blocks() -> None:
    from src.contracts.errors import AgentError

    seen_models: list[str] = []

    def _create(**kwargs):
        m = kwargs["model"]
        seen_models.append(m)
        if m in ("m-primary", "m-fb1"):
            raise RuntimeError(f"{m} down")
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="from-fb2"))],
            usage=SimpleNamespace(prompt_tokens=3, completion_tokens=3, total_tokens=6),
        )

    cfg = ModelConfig(
        provider="nvidia",
        model="m-primary",
        fallback="m-fb1",
        extra_fallbacks=["m-fb2"],
    )
    client = LLMClient(
        "a1",
        cfg,
        client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=_create))),
        use_cache=False,
    )
    out, usage = client.complete("sys", "usr")
    assert out == "from-fb2"
    assert usage.model == "m-fb2"
    assert client.last_used_fallback is True
    assert seen_models == ["m-primary", "m-fb1", "m-fb2"]

    # Total outage must raise AgentError, never fabricate success
    def _all_down(**kwargs):
        raise RuntimeError("all endpoints unreachable")

    down_client = LLMClient(
        "a1",
        cfg,
        client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=_all_down))),
        use_cache=False,
    )
    with pytest.raises(AgentError, match="Fallback#2 \\(m-fb2\\) failed"):
        down_client.complete("sys", "usr")


def test_extended_rule_dsl_and_concurrent_layer3_batches(tmp_path: Path) -> None:
    from datetime import date

    from src.orchestrator.machine import PipelineMachine

    rules_file = tmp_path / "rules_ext.json"
    rules_file.write_text(
        json.dumps(
            {
                "rules": [
                    {
                        "rule_id": "RULE-EXT-01",
                        "version": 4,
                        "status": "active",
                        "description": "KFS validity extension",
                        "dsl": (
                            "WHEN facility_amount <= Rs. 50 lakh UNLESS wilful default "
                            "THEN shall not levy prepayment_charge"
                        ),
                        "linked_policy_clause": "KVB::p1",
                        "effective_date": "2026-04-01",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    forms, records = load_rule_repository(rules_file)
    nf = forms["RULE-EXT-01"]
    assert nf.action == "prohibit"
    assert nf.threshold is not None
    assert nf.threshold.value == 5000000
    assert nf.threshold.unit == "INR"
    assert nf.exceptions == ["wilful default"]
    assert nf.effective_date == date(2026, 4, 1)
    assert records["KVB::p1"].version == 4

    # Concurrent multi-batch Layer 3 preserves deterministic clause order across 4 batches
    clauses = [
        Clause(
            clause_id=f"DOC::c{i}",
            document_id="DOC",
            heading_path=[f"{i}"],
            text=f"Banks shall report item {i} quarterly.",
            fragments=[
                TextFragment(
                    text=f"Banks shall report item {i} quarterly.",
                    page=1,
                    bbox=(0.0, 0.0, 100.0, 20.0),
                    source=SourceKind.NATIVE,
                    confidence=1.0,
                    block_index=i,
                )
            ],
            char_start=i * 40,
            char_end=(i + 1) * 40,
            page_start=1,
            page_end=1,
        )
        for i in range(6)
    ]
    reg = ClauseRegistry(
        document_id="DOC",
        clauses=clauses,
        full_text="\n".join(c.text for c in clauses),
    )

    class _BatchA1:
        def run(self, batch, *, disagreement_hint=None):
            return [
                ExtractedObligation(
                    quote=c.text,
                    clause_id=c.clause_id,
                    subject=f"item {c.clause_id}",
                    action="report",
                )
                for c in batch
            ]

    class _BatchA2:
        def run(self, pack):
            return [
                ExtractedObligation(
                    quote=c.text,
                    clause_id=c.clause_id,
                    subject=f"item {c.clause_id}",
                    action="report",
                )
                for c in pack.target_clauses
            ]

    audit = AuditLog(db_path=tmp_path / "batch_audit.db")
    machine = PipelineMachine(_BatchA1(), _BatchA2(), audit_log=audit, batch_size=2)  # type: ignore[arg-type]
    res = machine.run_layer3(reg, trace_id="tr-concurrent-batches")
    assert [ob.clause_id for ob in res.verified_obligations] == [f"DOC::c{i}" for i in range(6)]
    assert res.escalations == []
    audit.close()

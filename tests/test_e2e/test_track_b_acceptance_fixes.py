import json
from datetime import UTC, date, datetime
from pathlib import Path

from streamlit.testing.v1 import AppTest

from config.settings import settings
from scripts.track_b_e2e import (
    _offline_a1_a2_json,
    _offline_a6_json,
    _StrictTrackingClient,
    _TestControlledOpenAI,
    run_track_b_e2e,
)
from src.agents.a1_extractor import A1Extractor
from src.agents.a2_verifier import A2BlindVerifier
from src.agents.a3_advocate import A3Advocate
from src.agents.a4_challenger import A4Challenger
from src.agents.a5_adjudicator import A5Adjudicator
from src.agents.a6_gap_analyst import A6GapAnalyst
from src.agents.base import ModelConfig, load_model_configs
from src.agents.client import _ACCOUNT_LIMITER, AccountRateLimiter, LLMClient, get_key_limiter
from src.audit.c6 import AuditLog
from src.checks.c4_applicability import can_auto_pass
from src.checks.c5_diff import NormalisedForm
from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.document import DocumentRecord
from src.contracts.enums import DocType, RelationKind, SourceKind
from src.contracts.fragment import TextFragment
from src.contracts.obligation import ThresholdSpec
from src.knowledge.profile import ProfileField, synthetic_kvb_profile
from src.orchestrator.pipeline import TrackBOrchestrator, compute_input_fingerprint
from src.report.findings import submit_correction
from src.report.store import RunStore
from tests.fixtures import load_registry


def test_input_fingerprint_determinism_and_collision_resistance() -> None:
    reg = load_registry("rbi_prepayment_charges_synthetic")
    prof = synthetic_kvb_profile()
    pf = {
        reg.clauses[0].clause_id: NormalisedForm(
            subject="MSE",
            action="prohibit",
            threshold=ThresholdSpec(value=5000000, unit="INR", comparator="<="),
        )
    }
    rf = {
        reg.clauses[0].clause_id: NormalisedForm(
            subject="MSE",
            action="prohibit",
            threshold=ThresholdSpec(value=2000000, unit="INR", comparator="<="),
        )
    }

    fp1 = compute_input_fingerprint(reg, profile=prof, policy_forms=pf, rule_forms=rf)
    fp2 = compute_input_fingerprint(reg, profile=prof, policy_forms=pf, rule_forms=rf)
    assert fp1 == fp2
    assert fp1.startswith("tr-")

    # Mutate circular clause
    reg_mod = reg.model_copy(
        update={
            "clauses": [
                reg.clauses[0].model_copy(update={"text": reg.clauses[0].text + " (amended)"}),
                reg.clauses[1],
            ]
        }
    )
    assert compute_input_fingerprint(reg_mod, profile=prof, policy_forms=pf, rule_forms=rf) != fp1

    # Mutate bank profile
    prof_mod = synthetic_kvb_profile()
    prof_mod.set_field(
        ProfileField(
            field="borrower_class",
            value="CORPORATE",
            type="enum",
            as_of=date(2026, 2, 1),
            source="UPDATED",
            version=2,
        )
    )
    assert compute_input_fingerprint(reg, profile=prof_mod, policy_forms=pf, rule_forms=rf) != fp1

    # Mutate policy form and rule form
    pf_mod = {
        reg.clauses[0].clause_id: NormalisedForm(
            subject="MSE",
            action="prohibit",
            threshold=ThresholdSpec(value=4000000, unit="INR", comparator="<="),
        )
    }
    rf_mod = {
        reg.clauses[0].clause_id: NormalisedForm(
            subject="MSE",
            action="prohibit",
            threshold=ThresholdSpec(value=1000000, unit="INR", comparator="<="),
        )
    }
    assert compute_input_fingerprint(reg, profile=prof, policy_forms=pf_mod, rule_forms=rf) != fp1
    assert compute_input_fingerprint(reg, profile=prof, policy_forms=pf, rule_forms=rf_mod) != fp1


def test_changed_profile_execution_and_idempotency_isolation(tmp_path: Path) -> None:
    reg = load_registry("rbi_prepayment_charges_synthetic")
    db_file = tmp_path / "iso.db"
    runs_dir = tmp_path / "runs"

    res_mse = run_track_b_e2e(
        "offline",
        db_path=db_file,
        runs_dir=runs_dir,
        cache_dir=tmp_path / "cache",
    )

    # Second run with same inputs produces same deterministic fingerprint
    res_mse_2 = run_track_b_e2e(
        "offline",
        db_path=db_file,
        runs_dir=runs_dir,
        cache_dir=tmp_path / "cache",
    )
    assert res_mse.trace_id == res_mse_2.trace_id

    # Changed profile produces a different trace_id and FALSE applicability on clause 0
    corp_prof = synthetic_kvb_profile()
    corp_prof.set_field(
        ProfileField(
            field="borrower_class",
            value="CORPORATE",
            type="enum",
            as_of=date(2026, 2, 1),
            source="CORP_PROFILE",
            version=2,
        )
    )
    fp_corp = compute_input_fingerprint(reg, profile=corp_prof)
    assert fp_corp != res_mse.trace_id

    audit = AuditLog(db_path=db_file)
    store = RunStore(runs_dir=runs_dir)
    off_lim = AccountRateLimiter(rpm=10_000)
    cfg = ModelConfig(provider="nvidia", model="TEST_CONTROLLED_OFFLINE", fallback=None)
    orch = TrackBOrchestrator(
        a1=A1Extractor(
            LLMClient(
                "a1",
                cfg,
                client=_TestControlledOpenAI(_offline_a1_a2_json),
                limiter=off_lim,
                use_cache=False,
            )
        ),
        a2=A2BlindVerifier(
            LLMClient(
                "a2",
                cfg,
                client=_TestControlledOpenAI(_offline_a1_a2_json),
                limiter=off_lim,
                use_cache=False,
            )
        ),
        a3=A3Advocate(
            LLMClient(
                "mid",
                cfg,
                client=_TestControlledOpenAI(lambda _: "applies"),
                limiter=off_lim,
                use_cache=False,
            )
        ),
        a4=A4Challenger(
            LLMClient(
                "mid",
                cfg,
                client=_TestControlledOpenAI(lambda _: "does not apply"),
                limiter=off_lim,
                use_cache=False,
            )
        ),
        a5=A5Adjudicator(
            LLMClient(
                "a5",
                cfg,
                client=_TestControlledOpenAI(
                    lambda _: json.dumps(
                        {"ruling": "does_not_apply", "reasoning": "corp", "confidence": 0.9}
                    )
                ),
                limiter=off_lim,
                use_cache=False,
            )
        ),
        a6=A6GapAnalyst(
            LLMClient(
                "mid",
                cfg,
                client=_TestControlledOpenAI(_offline_a6_json),
                limiter=off_lim,
                use_cache=False,
            )
        ),
        audit_log=audit,
        run_store=store,
    )
    res_corp = orch.run(reg, profile=corp_prof, trace_id=fp_corp)
    assert res_corp.findings[0].applicability is not None
    assert res_corp.findings[0].applicability.value == "FALSE"
    assert audit.verify_chain() is True
    audit.close()


def test_same_input_replay_zero_external_calls(tmp_path: Path) -> None:
    cache_dir = tmp_path / "llm_cache"
    cfg = ModelConfig(provider="nvidia", model="m-replay", fallback=None)

    # Warm cache using stub
    warm_client = _StrictTrackingClient(
        "a1",
        cfg,
        client=_TestControlledOpenAI(lambda _: "ok-warm"),
        limiter=AccountRateLimiter(rpm=10_000),
        cache_dir=cache_dir,
        use_cache=True,
        forbid_network=False,
    )
    out1, u1 = warm_client.complete("sys", "identical-input")
    assert out1 == "ok-warm"
    assert u1.cached is False

    # Replay with forbid_network=True -> 0 external calls
    replay_recs: list[dict] = []
    replay_client = _StrictTrackingClient(
        "a1",
        cfg,
        client=None,
        limiter=AccountRateLimiter(rpm=10_000),
        cache_dir=cache_dir,
        use_cache=True,
        forbid_network=True,
        records=replay_recs,
    )
    out2, u2 = replay_client.complete("sys", "identical-input")
    assert out2 == "ok-warm"
    assert u2.cached is True
    assert len(replay_recs) == 1
    assert replay_recs[0]["cached"] is True


def test_streamlit_gate1_decisions_persist_across_restart(tmp_path: Path, monkeypatch) -> None:
    db_file = tmp_path / "gate1.db"
    runs_dir = tmp_path / "runs"
    monkeypatch.setattr(settings, "storage_dir", tmp_path)
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{db_file}")

    res = run_track_b_e2e(
        "offline",
        db_path=db_file,
        runs_dir=runs_dir,
        cache_dir=tmp_path / "cache",
    )
    app_path = Path(__file__).resolve().parents[2] / "src" / "ui" / "app.py"

    # Session 1: click Decision 1 and Decision 2
    at1 = AppTest.from_file(app_path).run(timeout=30)
    assert not at1.exception
    d1 = next(b for b in at1.button if "Decision 1" in b.label)
    d1.click().run(timeout=30)
    assert any("Decision 1 recorded: accepted" in s.value for s in at1.success)

    d2 = next(b for b in at1.button if "Decision 2" in b.label)
    d2.click().run(timeout=30)
    assert any("Decision 2 recorded: authorised" in s.value for s in at1.success)

    # Verify two distinct AuditEvents in SQLite
    audit = AuditLog(db_path=db_file)
    events = audit.list_events(res.trace_id)
    actions = [e["action"] for e in events]
    assert "gate1_decision_1_accept_findings" in actions
    assert "gate1_decision_2_authorise_phase2" in actions
    assert audit.verify_chain() is True
    audit.close()

    # Session 2 (simulates app restart): persisted RunStore retains both decisions
    at2 = AppTest.from_file(app_path).run(timeout=30)
    assert not at2.exception
    reloaded = RunStore(runs_dir=runs_dir).load(res.trace_id)
    assert reloaded is not None
    # Highest-risk finding (selected by default in UI) has both decisions persisted
    top_finding = sorted(reloaded.findings, key=lambda f: f.risk_score, reverse=True)[0]
    assert top_finding.decision_1 == "accepted"
    assert top_finding.decision_2 == "authorised"


def test_complete_correction_lifecycle_persists_version_and_gold_set(tmp_path: Path) -> None:
    db_file = tmp_path / "corr.db"
    runs_dir = tmp_path / "runs"
    gold_file = tmp_path / "gold_obligations.jsonl"

    res = run_track_b_e2e(
        "offline",
        db_path=db_file,
        runs_dir=runs_dir,
        cache_dir=tmp_path / "cache",
    )
    audit = AuditLog(db_path=db_file)
    finding = res.findings[0]
    assert finding.obligation.version == 1

    updated = submit_correction(
        finding,
        wrong_component="layer4_predicate",
        corrected_fields={"subject": "MSE floating-rate term loans <= 50L"},
        actor="human:compliance",
        audit_log=audit,
        trace_id=res.trace_id,
        gold_path=gold_file,
    )
    assert updated.version == 2
    assert updated.verified_by == "human"

    lines = gold_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["wrong_component"] == "layer4_predicate"
    assert entry["obligation"]["version"] == 2

    events = audit.list_events(res.trace_id)
    corr_events = [e for e in events if e["action"] == "correction_routed"]
    assert len(corr_events) == 1
    assert corr_events[0]["outcome"] == "layer4_predicate"
    assert audit.verify_chain() is True
    audit.close()


def test_ocr_and_scanned_doc_cannot_autopass_in_orchestrator_gate(tmp_path: Path) -> None:
    ocr_text = "Processing fee for MSE working capital limits above ₹25 lakh is 0.50%."
    frag = TextFragment(
        text=ocr_text,
        page=25,
        bbox=(60.0, 180.0, 500.0, 210.0),
        source=SourceKind.OCR,
        confidence=0.85,
        ocr_engine="rapidocr",
        block_index=0,
    )
    clause = Clause(
        clause_id="SYNTHETIC-OCR::page-25::table",
        document_id="SYNTHETIC-OCR-DOC",
        heading_path=["Annexure"],
        text=ocr_text,
        fragments=[frag],
        char_start=0,
        char_end=len(ocr_text),
        page_start=25,
        page_end=25,
    )
    reg = ClauseRegistry(document_id="SYNTHETIC-OCR-DOC", clauses=[clause], full_text=ocr_text)
    rec = DocumentRecord(
        document_id="SYNTHETIC-OCR-DOC",
        doc_type=DocType.CIRCULAR,
        title="Scanned Circular",
        pdf_sha256="ocrsha",
        storage_path="synthetic",
        relation=RelationKind.NEW,
        relates_to=[],
        page_count=1,
        ocr_page_count=1,
        is_scanned_doc=True,
        ingested_at=datetime.now(UTC),
    )

    payload = json.dumps(
        {
            "obligations": [
                {
                    "clause_index": 1,
                    "quote": ocr_text,
                    "subject": "MSE working capital",
                    "action": "require",
                    "threshold": {"value": 0.5, "unit": "%", "comparator": "=="},
                    "exceptions": [],
                }
            ]
        }
    )
    off_lim = AccountRateLimiter(rpm=10_000)
    cfg = ModelConfig(provider="nvidia", model="TEST_CONTROLLED_OFFLINE", fallback=None)
    audit = AuditLog(db_path=tmp_path / "ocr.db")

    orch = TrackBOrchestrator(
        a1=A1Extractor(
            LLMClient(
                "a1",
                cfg,
                client=_TestControlledOpenAI(lambda _: payload),
                limiter=off_lim,
                use_cache=False,
            )
        ),
        a2=A2BlindVerifier(
            LLMClient(
                "a2",
                cfg,
                client=_TestControlledOpenAI(lambda _: payload),
                limiter=off_lim,
                use_cache=False,
            )
        ),
        a3=A3Advocate(
            LLMClient(
                "mid",
                cfg,
                client=_TestControlledOpenAI(lambda _: "applies"),
                limiter=off_lim,
                use_cache=False,
            )
        ),
        a4=A4Challenger(
            LLMClient(
                "mid",
                cfg,
                client=_TestControlledOpenAI(lambda _: "no"),
                limiter=off_lim,
                use_cache=False,
            )
        ),
        a5=A5Adjudicator(
            LLMClient(
                "a5",
                cfg,
                client=_TestControlledOpenAI(
                    lambda _: json.dumps(
                        {"ruling": "applies", "reasoning": "ok", "confidence": 0.8}
                    )
                ),
                limiter=off_lim,
                use_cache=False,
            )
        ),
        a6=A6GapAnalyst(
            LLMClient(
                "mid",
                cfg,
                client=_TestControlledOpenAI(lambda _: json.dumps({"summary": "gap"})),
                limiter=off_lim,
                use_cache=False,
            )
        ),
        audit_log=audit,
    )

    res = orch.run(reg, record=rec, profile=synthetic_kvb_profile(), trace_id="tr-ocr-gate")
    assert len(res.verified_obligations) == 1
    ob = res.verified_obligations[0]
    assert ob.has_ocr is True
    assert ob.is_scanned_doc is True
    assert ob.verified_by == "human"
    assert can_auto_pass(ob, rec) is False
    assert any(e.kind == "low_confidence" for e in res.escalations)
    events = audit.list_events("tr-ocr-gate")
    assert any(e["action"] == "confidence_floor_enforced" for e in events)
    audit.close()


def test_live_uses_shared_35rpm_limiter_while_offline_is_exempt() -> None:
    configs = load_model_configs()
    live_client = _StrictTrackingClient("a1", configs["a1"], use_cache=True)
    expected_lim = (
        get_key_limiter(configs["a1"].key_alias) if configs["a1"].key_alias else _ACCOUNT_LIMITER
    )
    assert live_client._limiter is expected_lim
    assert live_client._limiter.rpm == 35

    offline_client = LLMClient(
        "a1",
        ModelConfig(provider="nvidia", model="TEST_CONTROLLED_OFFLINE", fallback=None),
        client=_TestControlledOpenAI(lambda _: "ok"),
        limiter=AccountRateLimiter(rpm=10_000),
        use_cache=False,
    )
    assert offline_client._limiter is not _ACCOUNT_LIMITER

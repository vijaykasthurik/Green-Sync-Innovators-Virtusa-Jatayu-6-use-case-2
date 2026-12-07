import json
from pathlib import Path

from streamlit.testing.v1 import AppTest

from scripts.track_b_e2e import _TestControlledOpenAI, run_track_b_e2e
from src.agents.a1_extractor import A1Extractor
from src.agents.a2_verifier import A2BlindVerifier
from src.agents.a3_advocate import A3Advocate
from src.agents.a4_challenger import A4Challenger
from src.agents.a5_adjudicator import A5Adjudicator
from src.agents.a6_gap_analyst import A6GapAnalyst
from src.agents.base import ModelConfig
from src.agents.client import LLMClient
from src.audit.c6 import AuditLog
from src.checks.c4_applicability import Predicate
from src.contracts.errors import AgentError
from src.knowledge.profile import synthetic_kvb_profile
from src.orchestrator.pipeline import TrackBOrchestrator
from src.report.store import RunStore
from tests.fixtures import load_pack, load_registry


def test_complete_offline_e2e_pipeline_and_conditional_debate(tmp_path: Path) -> None:
    db_file = tmp_path / "e2e.db"
    runs_dir = tmp_path / "runs"
    res = run_track_b_e2e(
        "offline",
        db_path=db_file,
        runs_dir=runs_dir,
        cache_dir=tmp_path / "cache",
        trace_id="tr-e2e-offline",
    )

    assert res.trace_id == "tr-e2e-offline"
    assert res.mode == "offline_deterministic"
    assert res.blocked is False
    assert len(res.verified_obligations) == 2
    assert res.c3_agree is True
    # Debate triggered ONLY for high-impact clause 1, NOT forced on clause 2
    assert len(res.debates) == 1
    assert res.verified_obligations[0].obligation_id in res.debates
    assert res.verified_obligations[1].obligation_id not in res.debates

    assert len(res.findings) == 2
    assert any(f.is_drift for f in res.findings)
    assert res.audit_verified is True

    # Persisted to RunStore
    store = RunStore(runs_dir=runs_dir)
    loaded = store.load("tr-e2e-offline")
    assert loaded is not None
    assert loaded.findings[0].finding_id == res.findings[0].finding_id


def test_blocking_escalation_halts_pipeline_progression(tmp_path: Path) -> None:
    reg = load_registry("rbi_prepayment_charges_synthetic")
    audit = AuditLog(db_path=tmp_path / "blocked.db")
    store = RunStore(runs_dir=tmp_path / "runs")

    class _FailA1:
        def run(self, clauses, *, disagreement_hint=None):
            raise AgentError("a1", 1, "Simulated 500")

    cfg = ModelConfig(provider="nvidia", model="stub", fallback=None)
    dummy = LLMClient("mid", cfg, client=_TestControlledOpenAI(lambda _: "{}"), use_cache=False)
    orch = TrackBOrchestrator(
        a1=_FailA1(),  # type: ignore[arg-type]
        a2=A2BlindVerifier(dummy),
        a3=A3Advocate(dummy),
        a4=A4Challenger(dummy),
        a5=A5Adjudicator(dummy),
        a6=A6GapAnalyst(dummy),
        audit_log=audit,
        run_store=store,
    )
    res = orch.run(reg, profile=synthetic_kvb_profile(), trace_id="tr-halt")
    assert res.blocked is True
    assert res.findings == []
    assert any(e.kind == "technical" for e in res.escalations)
    assert audit.verify_chain() is True
    audit.close()


def test_c4_unknown_missing_profile_field_escalates_and_blocks_gap(tmp_path: Path) -> None:
    reg = load_registry("rbi_prepayment_charges_synthetic")
    audit = AuditLog(db_path=tmp_path / "unk.db")
    cfg = ModelConfig(provider="nvidia", model="stub", fallback=None)

    from scripts.track_b_e2e import _offline_a1_a2_json, _offline_a6_json

    c_a1 = LLMClient("a1", cfg, client=_TestControlledOpenAI(_offline_a1_a2_json), use_cache=False)
    c_a2 = LLMClient("a2", cfg, client=_TestControlledOpenAI(_offline_a1_a2_json), use_cache=False)
    c_a6 = LLMClient("mid", cfg, client=_TestControlledOpenAI(_offline_a6_json), use_cache=False)
    c_a3 = LLMClient("a3", cfg, client=_TestControlledOpenAI(lambda _: "Applies."), use_cache=False)
    c_a4 = LLMClient(
        "a4",
        cfg,
        client=_TestControlledOpenAI(lambda _: "Missing field prevents proof."),
        use_cache=False,
    )
    c_a5 = LLMClient(
        "a5",
        cfg,
        client=_TestControlledOpenAI(
            lambda _: json.dumps(
                {"ruling": "cannot_determine", "reasoning": "Missing field.", "confidence": 0.5}
            )
        ),
        use_cache=False,
    )

    orch = TrackBOrchestrator(
        a1=A1Extractor(c_a1),
        a2=A2BlindVerifier(c_a2),
        a3=A3Advocate(c_a3),
        a4=A4Challenger(c_a4),
        a5=A5Adjudicator(c_a5),
        a6=A6GapAnalyst(c_a6),
        audit_log=audit,
    )
    res = orch.run(
        reg,
        profile=synthetic_kvb_profile(),
        predicates={
            reg.clauses[0].clause_id: Predicate(
                expression="nonexistent_bank_field == True",
                fields=["nonexistent_bank_field"],
            )
        },
        trace_id="tr-unk",
    )
    assert any(e.kind == "unknown_data" for e in res.escalations)
    # Clause 0 was blocked by unknown_data so only clause 1 produced a finding
    assert len(res.findings) == 1
    assert res.findings[0].obligation.clause_id == reg.clauses[1].clause_id
    audit.close()


def test_contract_context_pack_fixture_isolation() -> None:
    pack = load_pack("CP-rbi-prepayment-0001")
    blob = pack.model_dump_json().lower()
    for banned in ("obligation", "a1_output", "hint", "suggest", "expected", "extracted"):
        assert banned not in blob
    assert pack.pack_id == "CP-rbi-prepayment-0001"


def test_streamlit_loads_persisted_run_from_runstore(tmp_path: Path, monkeypatch) -> None:
    from config.settings import settings

    monkeypatch.setattr(settings, "storage_dir", tmp_path)
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{tmp_path / 'ui.db'}")

    # Persist a run to the isolated RunStore first
    res = run_track_b_e2e(
        "offline",
        db_path=tmp_path / "ui.db",
        runs_dir=tmp_path / "runs",
        cache_dir=tmp_path / "cache",
        trace_id="tr-ui-persisted",
    )
    assert res.audit_verified is True

    app_path = Path(__file__).resolve().parents[2] / "src" / "ui" / "app.py"
    at = AppTest.from_file(app_path).run(timeout=30)
    assert not at.exception
    assert any("tr-ui-persisted" in sb.options for sb in at.selectbox)

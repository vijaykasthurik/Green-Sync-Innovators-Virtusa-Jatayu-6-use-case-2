"""Tests for B6 Track B policy loader consumer and Track A interface boundary."""

import sys
from datetime import UTC, date, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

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
from src.contracts.clause import ClauseRegistry
from src.contracts.document import DocumentRecord
from src.contracts.enums import DocType, RelationKind
from src.contracts.errors import DocIntelError
from src.contracts.obligation import ThresholdSpec
from src.knowledge.embed import CloudEmbedderChain, DeterministicTestEmbedder
from src.knowledge.index import HybridIndex
from src.knowledge.loader import load_policy
from src.knowledge.profile import synthetic_kvb_profile
from src.orchestrator.pipeline import TrackBOrchestrator
from tests.fixtures import load_registry


def _make_policy_record(
    reg: ClauseRegistry, *, pdf_path: str = "kvb_msme_policy.pdf"
) -> DocumentRecord:
    return DocumentRecord(
        document_id=reg.document_id,
        doc_type=DocType.POLICY,
        title="Synthetic KVB MSME Policy",
        issue_date=date(2025, 4, 1),
        effective_date=date(2025, 4, 1),
        pdf_sha256="sha256-synthetic-kvb-policy-001",
        storage_path=pdf_path,
        relation=RelationKind.NEW,
        relates_to=[],
        page_count=12,
        ocr_page_count=0,
        is_scanned_doc=False,
        ingested_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


def _install_fake_docintel(
    monkeypatch: pytest.MonkeyPatch,
    fn: Any,
) -> None:
    fake_api = ModuleType("src.docintel.api")
    fake_api.process_document = fn  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "src.docintel.api", fake_api)
    import src.docintel as docintel_pkg

    monkeypatch.setattr(docintel_pkg, "api", fake_api, raising=False)


def test_a_load_policy_delegates_exactly_once(monkeypatch: pytest.MonkeyPatch) -> None:
    reg = load_registry("kvb_msme_policy_synthetic")
    expected_rec = _make_policy_record(reg)
    calls: list[tuple[str, DocType]] = []

    def fake_process_document(
        pdf_path: str, doc_type: DocType
    ) -> tuple[DocumentRecord, ClauseRegistry]:
        calls.append((pdf_path, doc_type))
        return expected_rec, reg

    _install_fake_docintel(monkeypatch, fake_process_document)
    load_policy("data/policies/kvb_msme.pdf")

    assert len(calls) == 1
    assert calls[0][0] == "data/policies/kvb_msme.pdf"


def test_b_load_policy_passes_doc_type_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    reg = load_registry("kvb_msme_policy_synthetic")
    expected_rec = _make_policy_record(reg)
    received_types: list[DocType] = []

    def fake_process_document(
        pdf_path: str, doc_type: DocType
    ) -> tuple[DocumentRecord, ClauseRegistry]:
        received_types.append(doc_type)
        return expected_rec, reg

    _install_fake_docintel(monkeypatch, fake_process_document)
    load_policy("data/policies/kvb_msme.pdf")

    assert received_types == [DocType.POLICY]
    assert received_types[0] is not DocType.CIRCULAR


def test_c_load_policy_preserves_record_and_registry_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reg = load_registry("kvb_msme_policy_synthetic")
    expected_rec = _make_policy_record(reg, pdf_path="minio://policies/kvb-2026.pdf")

    def fake_process_document(
        pdf_path: str, doc_type: DocType
    ) -> tuple[DocumentRecord, ClauseRegistry]:
        return expected_rec, reg

    _install_fake_docintel(monkeypatch, fake_process_document)
    out_rec, out_reg = load_policy("minio://policies/kvb-2026.pdf")

    assert out_rec.document_id == expected_rec.document_id
    assert out_rec.pdf_sha256 == "sha256-synthetic-kvb-policy-001"
    assert out_rec.page_count == 12
    assert out_rec.ocr_page_count == 0
    assert out_rec.is_scanned_doc is False
    assert out_rec.storage_path == "minio://policies/kvb-2026.pdf"
    assert out_reg.document_id == reg.document_id
    assert len(out_reg.clauses) == len(reg.clauses)


def test_d_load_policy_rejects_invalid_contract_returns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reg = load_registry("kvb_msme_policy_synthetic")

    # Case 1: Non-tuple return
    _install_fake_docintel(monkeypatch, lambda _p, _d: "not-a-tuple")
    with pytest.raises(DocIntelError, match="2-tuple"):
        load_policy("bad.pdf")

    # Case 2: Invalid DocumentRecord fields
    _install_fake_docintel(monkeypatch, lambda _p, _d: ({"bad": "data"}, reg))
    with pytest.raises(DocIntelError, match="contract-incompatible"):
        load_policy("bad.pdf")

    # Case 3: Wrong DocType returned in DocumentRecord
    wrong_rec = _make_policy_record(reg).model_copy(update={"doc_type": DocType.CIRCULAR})
    _install_fake_docintel(monkeypatch, lambda _p, _d: (wrong_rec, reg))
    with pytest.raises(DocIntelError, match="DocType.POLICY"):
        load_policy("bad.pdf")


def test_e_load_policy_missing_track_a_api_raises_explicit_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "src.docintel.api", None)  # type: ignore[arg-type]
    with pytest.raises(DocIntelError, match="src.docintel.api") as exc_info:
        load_policy("missing_track_a.pdf")
    assert exc_info.value.stage == "layer2_unavailable"


def test_f_load_policy_propagates_track_a_processing_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def failing_process_document(pdf_path: str, doc_type: DocType) -> Any:
        raise DocIntelError("ocr_failed", f"Corrupt PDF at {pdf_path}")

    _install_fake_docintel(monkeypatch, failing_process_document)
    with pytest.raises(DocIntelError, match="Corrupt PDF at corrupt.pdf") as exc_info:
        load_policy("corrupt.pdf")
    assert exc_info.value.stage == "ocr_failed"


def test_g_loader_to_hybrid_index_with_persistence_and_reload(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    reg = load_registry("kvb_msme_policy_synthetic")
    expected_rec = _make_policy_record(reg)
    _install_fake_docintel(monkeypatch, lambda _p, _d: (expected_rec, reg))

    loaded_rec, loaded_reg = load_policy("kvb_msme_policy.pdf")
    db_file = tmp_path / "policy_kb.sqlite"

    idx = HybridIndex(db_path=db_file, embedder=DeterministicTestEmbedder(dim=128))
    idx.add(loaded_reg, loaded_rec.doc_type)
    hits = idx.search("collateral free loan limit", k=3, kind=DocType.POLICY)
    assert len(hits) == 3
    assert all(h.doc_type == DocType.POLICY for h in hits)
    assert all(h.document_id == loaded_rec.document_id for h in hits)
    assert "SYNTHETIC-KVB-MSME-2026::para-9::c" in [h.clause_id for h in hits]
    idx.close()

    # Reload from disk and verify identical traceability
    reloaded = HybridIndex(db_path=db_file, embedder=DeterministicTestEmbedder(dim=128))
    reloaded_hits = reloaded.search("collateral free loan limit", k=3, kind=DocType.POLICY)
    assert reloaded_hits[0].clause_id == hits[0].clause_id
    assert reloaded_hits[0].document_id == loaded_rec.document_id
    reloaded.close()


@pytest.mark.live
def test_g_live_cloud_loader_to_hybrid_index(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    embedder = CloudEmbedderChain()
    try:
        embedder.encode(["healthcheck"])
    except Exception as exc:
        pytest.skip(f"Cloud embedder not reachable: {exc}")

    reg = load_registry("kvb_msme_policy_synthetic")
    expected_rec = _make_policy_record(reg)
    _install_fake_docintel(monkeypatch, lambda _p, _d: (expected_rec, reg))
    loaded_rec, loaded_reg = load_policy("kvb_msme_policy.pdf")

    db_file = tmp_path / "cloud_policy_kb.sqlite"
    idx = HybridIndex(db_path=db_file, embedder=embedder)
    idx.add(loaded_reg, loaded_rec.doc_type)
    hits = idx.search("collateral free loan limit", k=3, kind=DocType.POLICY)
    assert hits[0].clause_id == "SYNTHETIC-KVB-MSME-2026::para-9::c"
    assert hits[0].embedding_backend.startswith("cloud:")
    assert hits[0].doc_type == DocType.POLICY
    idx.close()

    reloaded = HybridIndex(db_path=db_file, embedder=CloudEmbedderChain())
    reloaded_hits = reloaded.search("collateral free loan limit", k=3, kind=DocType.POLICY)
    assert reloaded_hits[0].clause_id == "SYNTHETIC-KVB-MSME-2026::para-9::c"
    reloaded.close()


def test_b6_loader_to_pipeline_c5_drift_and_change_intent(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # 1. Load synthetic policy via Track B loader boundary
    pol_reg = load_registry("kvb_msme_policy_synthetic")
    pol_rec = _make_policy_record(pol_reg)
    _install_fake_docintel(monkeypatch, lambda _p, _d: (pol_rec, pol_reg))
    loaded_rec, loaded_pol_reg = load_policy("kvb_msme_policy.pdf")

    pol_index = HybridIndex(db_path=tmp_path / "kb.sqlite", embedder=DeterministicTestEmbedder())
    pol_index.add(loaded_pol_reg, loaded_rec.doc_type)

    # 2. Retrieve actual policy clause for collateral-free MSME loan limit and derive policy form
    retrieved_hits = pol_index.search("collateral free loan limit", k=3, kind=DocType.POLICY)
    target_hit = next(
        h for h in retrieved_hits if h.clause_id == "SYNTHETIC-KVB-MSME-2026::para-9::c"
    )
    assert "₹20 lakh" in target_hit.text

    policy_forms = {
        target_hit.clause_id: NormalisedForm(
            subject="collateral-free micro and small enterprise loans",
            action="prohibit",
            condition="sanctioned_limit <= 20 lakh",
            threshold=ThresholdSpec(value=20.0, unit="INR_lakh", comparator="<="),
            exceptions=[],
            effective_date=date(2025, 4, 1),
        )
    }

    rule_forms = {
        target_hit.clause_id: NormalisedForm(
            subject="collateral-free micro and small enterprise loans",
            action="prohibit",
            condition="sanctioned_limit <= 10 lakh",
            threshold=ThresholdSpec(value=10.0, unit="INR_lakh", comparator="<="),
            exceptions=[],
            effective_date=date(2025, 4, 1),
        )
    }

    # 3. Run TrackBOrchestrator with retrieved policy index, policy & rule forms
    import json

    circ_reg = load_registry("rbi_prepayment_charges_synthetic")
    c0_quote = circ_reg.clauses[0].text
    c1_quote = circ_reg.clauses[1].text

    def _a1_a2_json(user_msg: str) -> str:
        ob1 = {
            "clause_index": 1,
            "quote": c0_quote,
            "subject": "collateral free loan limit",
            "action": "prohibit",
            "condition": "floating rate term loans to MSEs",
            "threshold": {"value": 5000000, "unit": "INR", "comparator": "<="},
            "exceptions": [],
            "effective_date": "2026-01-01",
        }
        ob2 = {
            "clause_index": 2,
            "quote": c1_quote,
            "subject": "Bank website disclosure",
            "action": "disclose",
            "condition": None,
            "threshold": None,
            "exceptions": [],
            "effective_date": "2026-01-01",
        }
        if "clause 2" in user_msg.lower() or "website" in user_msg.lower():
            if "pre-payment" not in user_msg.lower():
                return json.dumps({"obligations": [ob2]})
        if "pre-payment" in user_msg.lower() and "website" not in user_msg.lower():
            return json.dumps({"obligations": [ob1]})
        return json.dumps({"obligations": [ob1, ob2]})

    cfg = ModelConfig(provider="nvidia", model="stub", fallback=None)
    audit = AuditLog(db_path=tmp_path / "audit.db")
    orch = TrackBOrchestrator(
        a1=A1Extractor(
            LLMClient("a1", cfg, client=_TestControlledOpenAI(_a1_a2_json), use_cache=False)
        ),
        a2=A2BlindVerifier(
            LLMClient("a2", cfg, client=_TestControlledOpenAI(_a1_a2_json), use_cache=False)
        ),
        a3=A3Advocate(
            LLMClient(
                "mid",
                cfg,
                client=_TestControlledOpenAI(lambda _: "Circular prohibits MSE pre-payment fees."),
                use_cache=False,
            )
        ),
        a4=A4Challenger(
            LLMClient(
                "mid",
                cfg,
                client=_TestControlledOpenAI(lambda _: "Verify floating-rate vs fixed-rate scope."),
                use_cache=False,
            )
        ),
        a5=A5Adjudicator(
            LLMClient(
                "a5",
                cfg,
                client=_TestControlledOpenAI(
                    lambda _: json.dumps(
                        {
                            "ruling": "applies",
                            "reasoning": "Bank offers floating-rate MSE loans.",
                            "confidence": 0.92,
                        }
                    )
                ),
                use_cache=False,
            )
        ),
        a6=A6GapAnalyst(
            LLMClient(
                "mid",
                cfg,
                client=_TestControlledOpenAI(
                    lambda _: json.dumps(
                        {
                            "summary": (
                                "DRIFT: policy caps collateral-free limit at ₹20 lakh "
                                "while circular raises limit to ₹50 lakh."
                            )
                        }
                    )
                ),
                use_cache=False,
            )
        ),
        audit_log=audit,
    )

    res = orch.run(
        circ_reg,
        profile=synthetic_kvb_profile(),
        policy_index=pol_index,
        policy_forms=policy_forms,
        rule_forms=rule_forms,
        trace_id="tr-b6-pipeline-test",
    )
    pol_index.close()

    assert res.blocked is False
    assert len(res.findings) == 2
    # Finding for clause 0 must have policy_vs_rule DRIFT and reference retrieved policy clause
    f0 = next(f for f in res.findings if f.obligation.clause_id == circ_reg.clauses[0].clause_id)
    assert f0.is_drift is True
    assert len(f0.diff.policy_vs_rule) > 0
    assert f0.change_intents
    assert "SYNTHETIC-KVB-MSME-2026::para-9::c" in f0.change_intents[0].evidence
    assert f0.change_intents[0].executable is False
    assert f0.obligation.clause_id == circ_reg.clauses[0].clause_id
    assert f0.page == circ_reg.clauses[0].page_start
    assert f0.bbox is not None
    assert audit.verify_chain() is True


def test_hybrid_index_vector_space_guard_detects_and_rebuilds(tmp_path: Path) -> None:
    import json

    import pytest

    pol_reg = load_registry("kvb_msme_policy_synthetic")
    db = tmp_path / "kb.sqlite"
    emb = DeterministicTestEmbedder()
    idx = HybridIndex(db_path=db, embedder=emb)
    idx.add(pol_reg, DocType.POLICY)

    # Healthy index passes with self-cosine ~ 1.0
    assert idx.ensure_vector_space(probe_cosine_min=0.99, rebuild=False) >= 0.99

    # Poison stored vector to simulate stale mismatched-model cache stamped with same alias
    row = idx._conn.execute("SELECT clause_id, embedding_json FROM kb_clauses LIMIT 1").fetchone()
    bad_vec = [-x for x in json.loads(row[1])]
    idx._conn.execute(
        "UPDATE kb_clauses SET embedding_json = ? WHERE clause_id = ?",
        (json.dumps(bad_vec), row[0]),
    )
    idx._conn.execute("UPDATE kb_clauses SET embedding_json = ?", (json.dumps(bad_vec),))
    idx._conn.commit()

    # Must refuse without rebuild=True
    with pytest.raises(ValueError, match="vector-space mismatch"):
        idx.ensure_vector_space(probe_cosine_min=0.99, rebuild=False)

    # Must rebuild cleanly with rebuild=True and restore self-cosine >= 0.99
    idx.ensure_vector_space(probe_cosine_min=0.99, rebuild=True)
    assert idx.ensure_vector_space(probe_cosine_min=0.99, rebuild=False) >= 0.99
    idx.close()


def test_policy_store_keys_index_by_backend_and_dim(tmp_path: Path) -> None:
    from src.knowledge.policy_store import PolicyStore

    ps = PolicyStore(tmp_path / "pstore")
    p_default = ps.index_path("abc123")
    p_primary = ps.index_path("abc123", embedding_backend="cloud:embed_primary:dim=1024")
    p_secondary = ps.index_path("abc123", embedding_backend="cloud:embed_secondary:dim=1024")
    assert p_default.name == "index.sqlite3"
    assert p_primary != p_secondary
    assert p_primary != p_default
    assert "embed_primary" in p_primary.name and "1024" in p_primary.name
    assert "embed_secondary" in p_secondary.name and "1024" in p_secondary.name


def test_hybrid_index_writes_through_to_pg_embedding_store(monkeypatch, tmp_path: Path) -> None:
    from types import SimpleNamespace

    captured: list[tuple] = []

    class _FakeEmbStore:
        def upsert(self, source_type, source_id, text_hash, embedding, model_alias) -> None:
            captured.append((source_type, source_id, text_hash, len(embedding), model_alias))

    import src.db.stores.factory as fac

    monkeypatch.setattr(
        fac,
        "get_stores",
        lambda: SimpleNamespace(backend="postgres", embeddings=_FakeEmbStore()),
    )
    pol_reg = load_registry("kvb_msme_policy_synthetic")
    idx = HybridIndex(db_path=tmp_path / "pg_wt.sqlite", embedder=DeterministicTestEmbedder())
    idx.add(pol_reg, DocType.POLICY)
    idx.close()
    assert len(captured) == len(pol_reg.clauses)
    assert all(row[0] == "policy" for row in captured)

import sys
from datetime import UTC, date, datetime
from pathlib import Path
from types import ModuleType

import pytest

from src.contracts.document import DocumentRecord
from src.contracts.enums import DocType, RelationKind
from src.contracts.errors import DocIntelError
from src.knowledge.embed import DeterministicTestEmbedder
from src.knowledge.index import HybridIndex
from src.knowledge.loader import load_policy
from src.knowledge.profile import BankProfile, ProfileField, synthetic_kvb_profile
from tests.fixtures import load_registry


def test_bank_profile_versioned_as_of_replay() -> None:
    profile = BankProfile()
    profile.set_field(
        ProfileField(
            field="asset_size_crore",
            value=95000,
            type="number",
            as_of=date(2026, 1, 15),
            source="Q3_REPORT",
            version=1,
        )
    )
    profile.set_field(
        ProfileField(
            field="asset_size_crore",
            value=112000,
            type="number",
            as_of=date(2026, 3, 31),
            source="FY26_AUDIT",
            version=2,
        )
    )

    assert profile.get("asset_size_crore", as_of=date(2026, 2, 1)).value == 95000
    assert profile.get("asset_size_crore", as_of=date(2026, 4, 1)).value == 112000
    assert profile.get("missing_field") is None

    syn = synthetic_kvb_profile()
    assert syn.is_synthetic is True
    assert syn.fields["borrower_class"].source == "SYNTHETIC_KVB_PROFILE"


def test_hybrid_index_returns_9c_in_top_3() -> None:
    reg = load_registry("kvb_msme_policy_synthetic")
    idx = HybridIndex(embedder=DeterministicTestEmbedder())
    idx.add(reg, DocType.POLICY)

    hits = idx.search("collateral free loan limit", k=3, kind=DocType.POLICY)
    assert len(hits) == 3
    assert all(h.embedding_backend == "deterministic-test:128" for h in hits)
    top_ids = [h.clause_id for h in hits]
    assert "SYNTHETIC-KVB-MSME-2026::para-9::c" in top_ids
    idx.close()


def test_hybrid_index_prevents_mixing_backends_and_supports_rebuild(tmp_path: Path) -> None:
    reg = load_registry("kvb_msme_policy_synthetic")
    db_file = tmp_path / "kb.sqlite"

    idx1 = HybridIndex(db_path=db_file, embedder=DeterministicTestEmbedder(dim=128))
    idx1.add(reg, DocType.POLICY)
    idx1.close()

    # Reloading with a different backend MUST raise ValueError
    with pytest.raises(ValueError, match="Embedding backend mismatch"):
        HybridIndex(db_path=db_file, embedder=DeterministicTestEmbedder(dim=64))

    # Passing rebuild=True clears old vectors and switches backend cleanly
    idx2 = HybridIndex(
        db_path=db_file,
        embedder=DeterministicTestEmbedder(dim=64),
        rebuild=True,
    )
    assert idx2.search("collateral free loan limit", k=1) == []
    idx2.add(reg, DocType.POLICY)
    hits = idx2.search("collateral free loan limit", k=3, kind=DocType.POLICY)
    assert all(h.embedding_backend == "deterministic-test:64" for h in hits)
    idx2.close()


def test_load_policy_uses_docintel_api_seam(monkeypatch: pytest.MonkeyPatch) -> None:
    # Real seam is wired: missing file goes through src.docintel.api and raises DocIntelError
    with pytest.raises(DocIntelError, match=r"\[load\] file not found: dummy\.pdf"):
        load_policy("dummy.pdf")

    # When Track A is blocked/unavailable, load_policy raises DocIntelError rather than falling back
    with monkeypatch.context() as mp:
        mp.setitem(sys.modules, "src.docintel.api", None)  # type: ignore[arg-type]
        with pytest.raises(DocIntelError, match="src.docintel.api"):
            load_policy("dummy.pdf")

    # When Track A's api.py is present, load_policy delegates directly to process_document
    reg = load_registry("kvb_msme_policy_synthetic")
    rec = DocumentRecord(
        document_id=reg.document_id,
        doc_type=DocType.POLICY,
        title="Synthetic KVB Policy",
        pdf_sha256="deadbeef",
        storage_path="synthetic",
        relation=RelationKind.NEW,
        relates_to=[],
        page_count=25,
        ocr_page_count=1,
        is_scanned_doc=False,
        ingested_at=datetime.now(UTC),
    )
    fake_api = ModuleType("src.docintel.api")
    fake_api.process_document = lambda path, doc_type: (rec, reg)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "src.docintel.api", fake_api)

    got_rec, got_reg = load_policy("kvb_msme_policy.pdf")
    assert got_rec.document_id == reg.document_id
    assert got_reg.clauses[0].clause_id == reg.clauses[0].clause_id

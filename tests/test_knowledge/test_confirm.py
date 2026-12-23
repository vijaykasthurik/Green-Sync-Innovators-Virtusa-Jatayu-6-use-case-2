"""Tests for Milestone D4: negative confirmation and committed corpus manifest."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.knowledge.confirm import (
    VERDICT_LABELS,
    CorpusDocumentEntry,
    CorpusManifest,
    load_manifest,
    negative_confirmation,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _manifest() -> CorpusManifest:
    return CorpusManifest(
        documents=[
            CorpusDocumentEntry(
                doc_id="KVB-MSME-POLICY-2026",
                path="tests/fixtures/track_a/pdfs/kvb_msme_policy.pdf",
                sha256="a" * 64,
                page_count=25,
                ingested_at="2026-12-23",
                subject_areas=["msme", "collateral", "collateral-free"],
            )
        ]
    )


def test_returns_absent_confirmed_when_subject_area_is_covered():
    res = negative_confirmation(
        {"subject": "Collateral requirement for MSE credit facilities"},
        _manifest(),
    )
    assert res.verdict == "absent_confirmed"
    assert res.label == VERDICT_LABELS["absent_confirmed"]
    assert "KVB-MSME-POLICY-2026" in res.covered_by_documents


def test_returns_absent_unconfirmed_when_subject_area_not_covered():
    res = negative_confirmation(
        {"subject": "Cross-border cryptocurrency settlement"},
        _manifest(),
    )
    assert res.verdict == "absent_unconfirmed"
    assert res.label == VERDICT_LABELS["absent_unconfirmed"]
    assert res.verdict != "absent_confirmed"


def test_returns_not_searched_when_corpus_or_search_unavailable():
    r1 = negative_confirmation({"subject": "collateral"}, None)
    r2 = negative_confirmation({"subject": "collateral"}, _manifest(), embedder_available=False)
    r3 = negative_confirmation({"subject": "collateral"}, _manifest(), index_available=False)
    r4 = negative_confirmation({"subject": "collateral"}, _manifest(), search_ran=False)

    for r in (r1, r2, r3, r4):
        assert r.verdict == "not_searched"
        assert r.label == VERDICT_LABELS["not_searched"]
        assert r.verdict != "absent_confirmed"


def test_found_true_raises_value_error():
    with pytest.raises(ValueError):
        negative_confirmation({"subject": "collateral"}, _manifest(), found=True)


def test_committed_manifest_loads_and_matches_real_files():
    manifest_path = REPO_ROOT / "data" / "corpus" / "manifest.json"
    manifest = load_manifest(manifest_path)
    assert len(manifest.documents) >= 5
    for doc in manifest.documents:
        assert (REPO_ROOT / doc.path).is_file(), f"Missing manifest file: {doc.path}"
        assert len(doc.sha256) == 64
        assert doc.page_count >= 1
        assert doc.subject_areas

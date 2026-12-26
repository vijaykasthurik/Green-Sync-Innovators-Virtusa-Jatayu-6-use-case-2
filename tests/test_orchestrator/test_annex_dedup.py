"""Tests for Phase 5(b) annex summary-of-changes deduplication."""

from __future__ import annotations

from types import SimpleNamespace

from src.orchestrator.pipeline import filter_annex_summary_duplicates


def _ob(oid: str, clause_id: str, subject: str, quote: str = "") -> SimpleNamespace:
    return SimpleNamespace(obligation_id=oid, clause_id=clause_id, subject=subject, quote=quote)


def test_annex_summary_rows_linked_to_body_not_duplicated() -> None:
    body = [
        _ob("ob-1", "DOC::3", "collateral security", "Banks shall extend collateral-free loans up to Rs. 20 lakh"),
        _ob("ob-2", "DOC::8", "MSE lending policy", "Board review of MSE lending policy within three months"),
    ]
    annex = [
        _ob("d-1", "DOC::annex-summary-of-changes", "Collateral-free loans to MSE units", "Up to Rs. 20 lakh"),
        _ob("d-2", "DOC::annex-summary-of-changes", "Board review of MSE lending policy", "Within three months"),
    ]
    kept, links = filter_annex_summary_duplicates(body + annex)
    assert [o.obligation_id for o in kept] == ["ob-1", "ob-2"]
    assert len(links) == 2
    assert links[0]["annex_clause_id"] == "DOC::annex-summary-of-changes"
    assert links[0]["linked_body_clause_id"] == "DOC::3"
    assert links[1]["linked_body_clause_id"] == "DOC::8"


def test_annex_only_document_keeps_all_obligations() -> None:
    only_annex = [
        _ob("d-1", "DOC::annex-summary-of-changes", "Collateral-free loans", "Up to Rs. 20 lakh"),
    ]
    kept, links = filter_annex_summary_duplicates(only_annex)
    assert [o.obligation_id for o in kept] == ["d-1"]
    assert links == []

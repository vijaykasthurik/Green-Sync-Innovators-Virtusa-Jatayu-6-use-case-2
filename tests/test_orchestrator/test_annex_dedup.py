"""Tests for Phase 5(b) annex summary-of-changes deduplication."""

from __future__ import annotations

from types import SimpleNamespace

from src.orchestrator.pipeline import filter_annex_summary_duplicates


def _ob(oid: str, clause_id: str, subject: str, quote: str = "", threshold: dict | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        obligation_id=oid, clause_id=clause_id, subject=subject, quote=quote, threshold=threshold
    )


def test_annex_summary_rows_linked_to_body_not_duplicated() -> None:
    body = [
        _ob("ob-1", "DOC::3", "collateral security", "collateral-free loans up to Rs. 20 lakh", {"value": 2000000, "unit": "INR"}),
        _ob("ob-2", "DOC::3", "limit for collateral-free loans", "discretionary limit up to Rs. 50 lakh", {"value": 5000000, "unit": "INR"}),
        _ob("ob-3", "DOC::8", "MSE lending policy", "Board review of MSE lending policy within three months", {"value": 3, "unit": "months"}),
    ]
    annex = [
        _ob("d-1", "DOC::annex-summary-of-changes", "Collateral-free loans to MSE units", "Up to Rs. 20 lakh", {"value": 2000000, "unit": "INR"}),
        _ob("d-2", "DOC::annex-summary-of-changes", "Board review of MSE lending policy", "Within three months", {"value": 3, "unit": "months"}),
    ]
    kept, links = filter_annex_summary_duplicates(body + annex)
    assert [o.obligation_id for o in kept] == ["ob-1", "ob-2", "ob-3"]
    assert len(links) == 2
    assert links[0]["linked_body_obligation_id"] == "ob-1"  # 20L -> ob-1, NOT 50L ob-2!
    assert links[0]["match_method"] == "threshold+tokens"
    assert links[1]["linked_body_clause_id"] == "DOC::8"


def test_annex_row_with_unmatched_threshold_is_kept() -> None:
    body = [
        _ob("ob-1", "DOC::3", "collateral security", "up to Rs. 20 lakh", {"value": 2000000, "unit": "INR"}),
    ]
    annex = [
        _ob("d-new", "DOC::annex-summary-of-changes", "New penalty fee", "Rs. 99 lakh penalty", {"value": 9900000, "unit": "INR"}),
    ]
    kept, links = filter_annex_summary_duplicates(body + annex)
    assert [o.obligation_id for o in kept] == ["ob-1", "d-new"]
    assert links == []


def test_annex_only_document_keeps_all_obligations() -> None:
    only_annex = [
        _ob("d-1", "DOC::annex-summary-of-changes", "Collateral-free loans", "Up to Rs. 20 lakh"),
    ]
    kept, links = filter_annex_summary_duplicates(only_annex)
    assert [o.obligation_id for o in kept] == ["d-1"]
    assert links == []

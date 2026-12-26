"""Tests for src.api.normalise.clause_label (no 'Clause Clause' for annex headings)."""

from __future__ import annotations

from src.api.normalise import clause_label


def test_clause_label_numeric_and_subclause() -> None:
    assert clause_label("DOC::3-the-amendment-directions::a") == "Clause 3(a)"
    assert clause_label("DOC::para-4") == "Clause 4"
    assert clause_label("DOC::7") == "Clause 7"


def test_clause_label_annex_and_preamble() -> None:
    assert clause_label("UPLOAD-8a7eef59::annex-summary-of-changes") == "Annex summary of changes"
    assert clause_label("UPLOAD-8a7eef59::preamble") == "Preamble"


def test_clause_label_empty() -> None:
    assert clause_label(None) is None
    assert clause_label("") is None
    assert clause_label("ONLYDOC") is None

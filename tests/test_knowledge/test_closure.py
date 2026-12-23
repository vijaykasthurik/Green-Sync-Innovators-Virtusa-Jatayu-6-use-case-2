"""Tests for Milestone D3: reference closure report."""

from __future__ import annotations

from datetime import UTC, datetime

from src.contracts.document import DocumentRecord
from src.contracts.enums import DocType, RelationKind
from src.knowledge.closure import annotate_comparison_closure, build_closure_report


def _doc(
    doc_id: str,
    title: str,
    circular_no: str | None = None,
    doc_type: DocType = DocType.POLICY,
) -> DocumentRecord:
    return DocumentRecord(
        document_id=doc_id,
        doc_type=doc_type,
        title=title,
        circular_no=circular_no,
        pdf_sha256="a" * 64,
        storage_path=f"tests/fixtures/{doc_id}.pdf",
        relation=RelationKind.NEW,
        relates_to=[],
        page_count=5,
        ocr_page_count=0,
        is_scanned_doc=False,
        source_url="https://example.invalid/doc.pdf",
        ingested_at=datetime(2026, 12, 23, tzinfo=UTC),
    )


def test_complete_corpus_when_all_references_present():
    master = _doc(
        "RBI-MD-2026",
        "Master Direction - Credit Facilities to MSMEs",
        circular_no="RBI/2025-26/10",
    )
    text = (
        "This circular refers to RBI/2025-26/10 and details in Annexure I.\n\n"
        "Annexure I\nSchedule of eligible borrowers."
    )
    report = build_closure_report("CIRC-1", text, known_documents=[master])
    assert report.corpus_complete is True
    assert report.unresolved == []
    assert report.missing_names == []
    assert any(r.ref_id == "RBI/2025-26/10" and r.status == "present" for r in report.references)
    assert any(r.ref_id == "Annexure I" and r.status == "present" for r in report.references)


def test_missing_annexure_and_circular_marks_corpus_incomplete():
    text = (
        "As per paragraph 4.2 of the Master Direction dated March 15, 2024, "
        "banks shall also follow RBI/2023-24/99 and submit the return in Annexure II."
    )
    report = build_closure_report("CIRC-2", text, known_documents=[])
    assert report.corpus_complete is False
    by_id = {r.ref_id: r for r in report.unresolved}
    assert "RBI/2023-24/99" in by_id
    assert by_id["RBI/2023-24/99"].status == "absent"
    assert "Annexure II" in by_id
    assert by_id["Annexure II"].status == "absent"
    assert any(r.kind == "paragraph" and r.status == "absent" for r in report.unresolved)

    annotated = annotate_comparison_closure({"status": "compared"}, report)
    assert annotated["corpus_complete"] is False
    assert "Annexure II" in annotated["missing_references"]
    assert "RBI/2023-24/99" in annotated["missing_references"]


def test_vague_annexure_pointer_is_unresolvable():
    text = "The limit shall be updated as shown in the attached annexure."
    report = build_closure_report("CIRC-3", text, known_documents=[])
    assert report.corpus_complete is False
    assert any(
        r.kind == "annexure" and r.status == "unresolvable" for r in report.unresolved
    )

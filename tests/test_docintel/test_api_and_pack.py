import inspect
from datetime import date
from pathlib import Path

import numpy as np
import pymupdf
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from src.contracts.context import ContextPack
from src.contracts.document import DocumentRecord
from src.contracts.enums import DocType
from src.contracts.errors import DocIntelError
from src.docintel.api import (
    _CIRCULAR_RE,
    _DEPT_RE,
    build_context_pack,
    extract_effective_date,
    extract_issue_and_update_dates,
    process_document,
    process_ingested_document,
    run_layer2_pipeline,
)
from src.docintel.ocr.base import OcrResult
from src.docintel.ocr.cascade import OcrCascade, OcrEscalation
from src.ingestion.models import Base, DocumentRow
from src.ingestion.store import get_by_sha256
from src.ingestion.watcher import ingest_manual_pdf

FIXTURE_KVB = Path("tests/fixtures/track_a/pdfs/kvb_msme_policy.pdf")
FIXTURE_SCANNED = Path("tests/fixtures/track_a/pdfs/scanned_sample.pdf")


def test_api_signatures_match_interface_contract() -> None:
    sig_proc = inspect.signature(process_document)
    assert list(sig_proc.parameters.keys()) == ["pdf_path", "doc_type"]

    sig_pack = inspect.signature(build_context_pack)
    assert list(sig_pack.parameters.keys()) == ["registry", "clause_ids"]


def test_process_document_kvb_acceptance_and_determinism() -> None:
    record, registry = process_document(str(FIXTURE_KVB), DocType.POLICY)

    assert isinstance(record, DocumentRecord)
    assert record.doc_type is DocType.POLICY
    assert record.page_count == 25
    assert record.ocr_page_count == 1
    assert record.is_scanned_doc is False
    assert len(record.pdf_sha256) == 64

    assert "pre-payment charges" in registry.full_text
    assert "Classification | PUBLIC" not in registry.full_text
    assert "Page 5 of 25" not in registry.full_text

    # Offset round-trip invariant for every clause.
    for clause in registry.clauses:
        assert registry.full_text[clause.char_start : clause.char_end] == clause.text

    # Exact quote grounding on paragraph 9(h) and rejection of paraphrase.
    hits = registry.find_quote("bank shall not levy any pre-payment charges")
    assert len(hits) == 1
    assert registry.find_quote("the bank will not charge for prepayment") == []

    # Page 25 Annexure table clause is flagged as OCR.
    ocr_clauses = [c for c in registry.clauses if c.has_ocr]
    assert len(ocr_clauses) >= 1
    assert any("Jagadhari" in c.text and "Panipat" in c.text for c in ocr_clauses)

    # Determinism: same PDF twice yields identical clause_id lists.
    _, registry2 = process_document(str(FIXTURE_KVB), DocType.POLICY)
    assert [c.clause_id for c in registry.clauses] == [c.clause_id for c in registry2.clauses]


def test_process_document_scanned_sample_sets_scanned_flag() -> None:
    record, registry = process_document(str(FIXTURE_SCANNED), DocType.CIRCULAR)
    assert record.page_count == 1
    assert record.ocr_page_count == 1
    assert record.is_scanned_doc is True
    assert len(registry.clauses) >= 1
    assert any(c.has_ocr for c in registry.clauses)


def test_process_document_raises_docintel_error_on_unusable_file(tmp_path: Path) -> None:
    with pytest.raises(DocIntelError) as exc_missing:
        process_document(str(tmp_path / "missing.pdf"), DocType.CIRCULAR)
    assert exc_missing.value.stage == "load"

    bad_pdf = tmp_path / "not_a_pdf.pdf"
    bad_pdf.write_text("<html>Access denied</html>", encoding="utf-8")
    with pytest.raises(DocIntelError) as exc_bad:
        process_document(str(bad_pdf), DocType.CIRCULAR)
    assert exc_bad.value.stage == "load"


def test_build_context_pack_pure_byte_identical_and_isolated() -> None:
    _, registry = process_document(str(FIXTURE_KVB), DocType.POLICY)
    hits = registry.find_quote("bank shall not levy any pre-payment charges")
    target_id = hits[0][0]

    pack1 = build_context_pack(registry, [target_id])
    pack2 = build_context_pack(registry, [target_id])

    assert isinstance(pack1, ContextPack)
    assert pack1.model_dump_json() == pack2.model_dump_json()
    assert pack1.pack_id.startswith("CP-")
    assert [c.clause_id for c in pack1.target_clauses] == [target_id]
    assert len(pack1.neighbour_clauses) == 2

    # Isolation invariant: no A1 leak or hint vocabulary in serialized pack.
    blob = pack1.model_dump_json().lower()
    for banned in ("obligation", "a1", "hint", "suggest", "expected", "extracted"):
        assert banned not in blob


def test_single_authoritative_document_record_across_layer1_and_layer2(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'single_record.db'}")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as session:
            l1_record = ingest_manual_pdf(
                FIXTURE_KVB,
                DocType.POLICY,
                session=session,
                storage_dir=tmp_path / "storage",
            )
            enriched_record, registry = process_ingested_document(l1_record, session=session)
            rows = session.scalars(select(DocumentRow)).all()

            assert len(rows) == 1
            assert enriched_record.document_id == l1_record.document_id
            assert rows[0].document_id == enriched_record.document_id
            assert registry.document_id == enriched_record.document_id
            assert all(
                c.clause_id.startswith(enriched_record.document_id) for c in registry.clauses
            )
            assert rows[0].page_count == 25
            assert rows[0].ocr_page_count == 1
            assert enriched_record.ingested_at == l1_record.ingested_at

            # Direct process_document() also produces the exact same Layer 1 document_id
            # and clause_ids aligned to it.
            direct_record, direct_reg = process_document(str(FIXTURE_KVB), DocType.POLICY)
            assert direct_record.document_id == enriched_record.document_id
            assert direct_reg.document_id == direct_record.document_id
            assert all(
                c.clause_id.startswith(direct_record.document_id) for c in direct_reg.clauses
            )
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("RBI/2025-26/206", "RBI/2025-26/206"),
        ("RBI/FIDD/2017-2018/56", "RBI/FIDD/2017-2018/56"),
        ("RBI/DOR/2025-26/170", "RBI/DOR/2025-26/170"),
        ("RBI/2026-27/40", "RBI/2026-27/40"),
        ("RBI/2025-2/10", None),
    ],
)
def test_circular_number_regex_supports_two_and_four_digit_second_year(
    text: str,
    expected: str | None,
) -> None:
    m = _CIRCULAR_RE.search(text)
    assert (m.group(0) if m else None) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Master Direction FIDD.MSME & NFS.12/06.02.31/2017-18", "FIDD"),
        ("FIDD.MSME & NFS.BC.No.12/06.02.31/2025-26", "FIDD"),
        ("DOR.CRE.REC.30/07-01-005/2026-27", "DOR"),
        ("DOR.MCS.REC.No.89/01-01-032/2025-26", "DOR"),
        ("The Department of Regulation (DOR) issued credit guidance for banks.", None),
    ],
)
def test_dept_code_regex_matches_all_real_forms_and_ignores_prose(
    text: str,
    expected: str | None,
) -> None:
    m = _DEPT_RE.search(text)
    assert (m.group(1) if m else None) == expected


@pytest.mark.parametrize(
    ("text", "expected_date", "expected_cond_fragment"),
    [
        (
            "4. The above amendment shall come into force for all loans to MSE borrowers "
            "sanctioned or renewed on or after April 01, 2026.",
            date(2026, 4, 1),
            "on or after",
        ),
        (
            "4. The above amendments shall come into force from October 1, 2026, "
            "or an earlier date when adopted by a UCB in entirety.",
            date(2026, 10, 1),
            "earlier date when adopted",
        ),
        (
            "These instructions shall be effective from 15 July 2026 unless withdrawn.",
            date(2026, 7, 15),
            "unless withdrawn",
        ),
        (
            "This circular is applicable to commercial banks on or after May 1, 2026.",
            date(2026, 5, 1),
            None,
        ),
        (
            "1 Modified vide Amendment Directions dated February 09, 2026 and the amendment "
            "shall come into force on or after April 01, 2026.",
            None,
            None,
        ),
    ],
)
def test_extract_effective_date_captures_dates_and_conditions(
    text: str,
    expected_date: date | None,
    expected_cond_fragment: str | None,
) -> None:
    eff, _, cond = extract_effective_date(text)
    assert eff == expected_date
    if expected_cond_fragment is not None:
        assert cond is not None and expected_cond_fragment in cond.lower()


def test_extract_issue_and_update_dates_prefers_header_and_tolerates_ocr_spacing() -> None:
    # 1. OCR spacing removed in circular header date must not fall back to body reference date.
    ocr_lines = [
        "RESERVE BANK OF INDIA",
        "RB1/2025-26/206",
        "FIDD.MSME & NFS.BC.No.12/06.02.31/2025-26 February09,2026",
        "Lending to MSME Sector (Amendment) Directions, 2026",
        "Please refer to the Master Direction (Updated as on July 23, 2025).",
    ]
    issue_ocr, _, upd_ocr, _ = extract_issue_and_update_dates(ocr_lines)
    assert issue_ocr == date(2026, 2, 9)
    assert upd_ocr is None

    # 2. Both original issue date and "Updated as on" date are preserved cleanly.
    md_lines = [
        "RESERVE BANK OF INDIA",
        "RBI/FIDD/2017-2018/56",
        "Master Direction FIDD.MSME & NFS.12/06.02.31/2017-18 July 24, 2017",
        "(Updated as on February 09, 2026)",
        "(Updated as on July 23, 2025)",
        "Master Direction - Lending to Micro, Small & Medium Enterprises (MSME) Sector",
    ]
    issue_md, issue_src, upd_md, upd_src = extract_issue_and_update_dates(md_lines)
    assert issue_md == date(2017, 7, 24)
    assert issue_src is not None and "July 24, 2017" in issue_src
    assert upd_md == date(2026, 2, 9)
    assert upd_src is not None and "February 09, 2026" in upd_src


class _FixedOcrStub:
    def __init__(self, name: str, by_height: dict[bool, list[OcrResult]]) -> None:
        self.name = name
        self._by_height = by_height

    def run(
        self,
        img: np.ndarray,
        region: tuple[float, float, float, float],
    ) -> list[OcrResult]:
        # Page 1 has region width ~400; page 2 has height > 450 so stub separates both cleanly.
        is_page2 = region[3] > 420.0
        return self._by_height.get(is_page2, [])


def test_partial_page_ocr_failure_continues_and_marks_failed_page(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pdf_path = tmp_path / "partial_scan.pdf"
    doc = pymupdf.open()
    p1 = doc.new_page(width=400, height=400)
    for i in range(16):
        p1.draw_line((20, 20 + i * 10), (320, 20 + i * 10), width=1.0)
    p2 = doc.new_page(width=400, height=500)
    for i in range(16):
        p2.draw_line((20, 20 + i * 10), (320, 20 + i * 10), width=1.0)
    doc.save(pdf_path)
    doc.close()

    fail_lines = [
        OcrResult(text="Unreadable page 1", bbox=(20.0, 40.0, 250.0, 60.0), confidence=0.45)
    ]
    pass_lines = [
        OcrResult(
            text="1. Valid clause from page 2",
            bbox=(20.0, 50.0, 350.0, 75.0),
            confidence=0.97,
        )
    ]
    stub_cascade = OcrCascade(
        primary=_FixedOcrStub("rapidocr", {False: fail_lines, True: pass_lines}),
        fallback=_FixedOcrStub("doctr", {False: fail_lines, True: pass_lines}),
    )
    monkeypatch.setattr("src.docintel.api.create_cascade", lambda: stub_cascade)
    monkeypatch.setattr("src.docintel.api.should_preprocess", lambda _d, _s: False)

    record, registry = process_document(str(pdf_path), DocType.CIRCULAR)
    assert record.failed_page_count == 0
    assert record.failed_pages == []
    assert "Valid clause from page 2" in registry.full_text
    assert "Unreadable page 1" in registry.full_text
    assert len(registry.clauses) >= 1
    p1_clause = next(c for c in registry.clauses if "Unreadable page 1" in c.text)
    assert p1_clause.requires_review is True
    assert registry.find_quote("Unreadable page 1") == []

    # Unusable (junk check failure) page 1 is marked failed while page 2 proceeds.
    junk_lines = [
        OcrResult(
            text="bad \ufffd\ufffd\ufffd\ufffd\ufffd\ufffd\ufffd\ufffd\ufffd",
            bbox=(20.0, 40.0, 250.0, 60.0),
            confidence=0.92,
        )
    ]
    junk_cascade = OcrCascade(
        primary=_FixedOcrStub("rapidocr", {False: junk_lines, True: pass_lines}),
        fallback=_FixedOcrStub("doctr", {False: junk_lines, True: pass_lines}),
    )
    monkeypatch.setattr("src.docintel.api.create_cascade", lambda: junk_cascade)
    junk_rec, junk_reg = process_document(str(pdf_path), DocType.CIRCULAR)
    assert junk_rec.failed_page_count == 1
    assert junk_rec.failed_pages == [1]
    assert len(junk_rec.warnings) >= 1
    assert "Valid clause from page 2" in junk_reg.full_text
    assert "\ufffd" not in junk_reg.full_text

    # Single-page unusable (all-junk) failure raises OcrEscalation / DocIntelError.
    single_pdf = tmp_path / "all_fail.pdf"
    doc_single = pymupdf.open()
    ps = doc_single.new_page(width=400, height=400)
    for i in range(16):
        ps.draw_line((20, 20 + i * 10), (320, 20 + i * 10), width=1.0)
    doc_single.save(single_pdf)
    doc_single.close()
    with pytest.raises(OcrEscalation):
        process_document(str(single_pdf), DocType.CIRCULAR)


def test_rbi_documents_populate_both_dept_code_and_full_dept_ref() -> None:
    expected = [
        (
            "tests/fixtures/track_a/pdfs/rbi_prepayment_charges.pdf",
            "DOR",
            "DOR.MCS.REC.No.89/01-01-032/2025-26",
        ),
        (
            "tests/fixtures/track_a/pdfs/rbi_msme_master_direction_2026.pdf",
            "FIDD",
            "FIDD.MSME & NFS.12/06.02.31/2017-18",
        ),
        (
            "tests/fixtures/track_a/pdfs/rbi_msme_amendment_2026.pdf",
            "FIDD",
            "FIDD.MSME & NFS.BC.No.12/06.02.31/2025-26",
        ),
        (
            "tests/fixtures/track_a/pdfs/rbi_ucb_credit_facilities_2026.pdf",
            "DOR",
            "DOR.CRE.REC.30/07-01-005/2026-27",
        ),
    ]
    for path_str, exp_code, exp_ref in expected:
        if not Path(path_str).is_file():
            continue
        rec, _ = process_document(path_str, DocType.CIRCULAR)
        assert rec.dept_code == exp_code
        assert rec.dept_ref == exp_ref


def test_fix_h_retains_low_confidence_fragment_marks_clause_review_and_blocks_grounding(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pdf_path = tmp_path / "scanned_fix_h.pdf"
    doc = pymupdf.open()
    p1 = doc.new_page(width=400, height=400)
    for i in range(16):
        p1.draw_line((20, 20 + i * 10), (320, 20 + i * 10), width=1.0)
    p2 = doc.new_page(width=400, height=500)
    for i in range(16):
        p2.draw_line((20, 20 + i * 10), (320, 20 + i * 10), width=1.0)
    doc.save(pdf_path)
    doc.close()

    mixed_p1 = [
        OcrResult(
            text="1. Banks shall extend collateral-free loans up to 20 lakh",
            bbox=(20.0, 40.0, 350.0, 60.0),
            confidence=0.98,
        ),
        OcrResult(
            text="unverified garbled cell",
            bbox=(20.0, 70.0, 220.0, 90.0),
            confidence=0.61,
        ),
    ]
    clean_p2 = [
        OcrResult(
            text="2. Effective from April 01, 2026.",
            bbox=(20.0, 50.0, 340.0, 75.0),
            confidence=0.97,
        )
    ]
    stub_cascade = OcrCascade(
        primary=_FixedOcrStub("rapidocr", {False: mixed_p1, True: clean_p2}),
        fallback=_FixedOcrStub("doctr", {False: mixed_p1, True: clean_p2}),
    )
    monkeypatch.setattr("src.docintel.api.create_cascade", lambda: stub_cascade)
    monkeypatch.setattr("src.docintel.api.should_preprocess", lambda _d, _s: False)

    artifacts = run_layer2_pipeline(pdf_path, DocType.CIRCULAR)
    assert artifacts.record.failed_page_count == 0
    assert artifacts.record.failed_pages == []
    assert "unverified garbled cell" in artifacts.registry.full_text
    assert "20 lakh" in artifacts.registry.full_text

    c1 = next(c for c in artifacts.registry.clauses if "unverified garbled cell" in c.text)
    assert c1.requires_review is True
    assert any(esc.clause_id == c1.clause_id for esc in artifacts.escalations)
    low_frag = next(f for f in c1.fragments if "unverified garbled cell" in f.text)
    assert low_frag.low_confidence is True
    assert low_frag.groundable is False
    assert low_frag.confidence == pytest.approx(0.61)

    assert artifacts.registry.find_quote("unverified garbled cell") == []
    assert len(artifacts.registry.find_quote("collateral-free loans up to 20 lakh")) == 1

    # Blank / empty engine output on page 1 still marks page 1 failed while keeping page 2.
    empty_cascade = OcrCascade(
        primary=_FixedOcrStub("rapidocr", {False: [], True: clean_p2}),
        fallback=_FixedOcrStub("doctr", {False: [], True: clean_p2}),
    )
    monkeypatch.setattr("src.docintel.api.create_cascade", lambda: empty_cascade)
    artifacts_empty = run_layer2_pipeline(pdf_path, DocType.CIRCULAR)
    assert artifacts_empty.record.failed_page_count == 1
    assert artifacts_empty.record.failed_pages == [1]
    assert "Effective from April 01, 2026" in artifacts_empty.registry.full_text


def test_fix_j_month_year_issue_date_preserves_month_precision_and_db_roundtrip(
    tmp_path: Path,
) -> None:
    pdf_path = tmp_path / "kvb_cover_month.pdf"
    doc = pymupdf.open()
    pg = doc.new_page(width=595, height=842)
    pg.insert_text((72, 100), "KARUR VYSYA BANK MSME POLICY", fontsize=14)
    pg.insert_text((72, 130), "September - 2026", fontsize=12)
    for idx in range(30):
        pg.insert_text(
            (72, 170 + idx * 18),
            f"{idx + 1}. Banks shall follow MSME credit norms and fair lending provisions.",
            fontsize=10,
        )
    doc.save(pdf_path)
    doc.close()

    issue_val, issue_src, _, _ = extract_issue_and_update_dates(
        ["KARUR VYSYA BANK MSME POLICY", "September - 2026"]
    )
    assert issue_val == "2026-09"
    assert issue_src == "September - 2026"

    engine = create_engine(f"sqlite:///{(tmp_path / 'j.db').as_posix()}")
    Base.metadata.create_all(engine)
    with Session(engine) as sess:
        rec_l1 = ingest_manual_pdf(pdf_path, DocType.POLICY, session=sess, storage_dir=tmp_path)
        sess.commit()
        enriched, _ = process_ingested_document(rec_l1, session=sess, persist=True)
        assert enriched.issue_date == "2026-09"
        assert enriched.issue_date_precision == "month"
        assert enriched.issue_date_source_text == "September - 2026"

        reloaded = get_by_sha256(sess, enriched.pdf_sha256)
        assert reloaded is not None
        assert reloaded.issue_date == "2026-09"
        assert reloaded.issue_date_precision == "month"
        assert reloaded.issue_date_source_text == "September - 2026"
    engine.dispose()

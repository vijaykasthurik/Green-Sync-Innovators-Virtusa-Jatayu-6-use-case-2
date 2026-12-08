"""Permanent close-out tests for Part 1-3 fixes, P13-P17 seam probes, and Part 5.3 validator."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pymupdf
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.document import DocumentRecord
from src.contracts.enums import DocType, RelationKind, SourceKind
from src.contracts.errors import DocIntelError
from src.contracts.fragment import TextFragment
from src.docintel.api import (
    build_context_pack,
    process_document,
    process_ingested_document,
    run_layer2_pipeline,
)
from src.docintel.merge import join_text
from src.docintel.ocr.base import OcrResult
from src.docintel.ocr.cascade import (
    OcrCascade,
    check_identifier_sanity,
    quality_gate,
    should_run_fallback,
)
from src.ingestion.models import Base
from src.ingestion.watcher import ingest_manual_pdf

_ROOT = Path(__file__).resolve().parents[2]
_DIGITAL_AMEND = _ROOT / "tests" / "fixtures" / "track_a" / "pdfs" / "rbi_msme_amendment_2026.pdf"
_SCANNED_SAMPLE = _ROOT / "tests" / "fixtures" / "track_a" / "pdfs" / "scanned_sample.pdf"


class _StubEngine:
    def __init__(self, name: str, results: list[OcrResult]) -> None:
        self.name = name
        self._results = results
        self.calls = 0

    def run(
        self,
        img: np.ndarray,
        region: tuple[float, float, float, float],
    ) -> list[OcrResult]:
        self.calls += 1
        return list(self._results)


def _make_blank_vector_pdf(path: Path, pages: int = 1) -> Path:
    doc = pymupdf.open()
    for idx in range(pages):
        pg = doc.new_page(width=400, height=400 + idx * 100)
        for i in range(16):
            pg.draw_line((20, 20 + i * 10), (320, 20 + i * 10), width=1.0)
    doc.save(path)
    doc.close()
    return path


def _make_text_pdf(path: Path, lines: list[str], *, repeated_header: str | None = None) -> Path:
    doc = pymupdf.open()
    for pno in range(3):
        pg = doc.new_page(width=595, height=842)
        if repeated_header:
            pg.insert_text((72, 24), repeated_header, fontsize=9)
        if pno == 0:
            y = 120
            for ln in lines:
                for wrapped in textwrap.wrap(ln, width=76) or [""]:
                    pg.insert_text((72, y), wrapped, fontsize=11)
                    y += 18
        else:
            for j in range(4):
                pg.insert_text(
                    (72, 120 + j * 18),
                    (
                        f"Continuation operational paragraph {j + 1} on page {pno + 1} "
                        "providing digital reference context."
                    ),
                    fontsize=11,
                )
    doc.save(path)
    doc.close()
    return path


def test_b1_ocr_cascade_run_returns_results_and_gate_verdict_without_raising() -> None:
    low_primary = [OcrResult(text="weak line", bbox=(10.0, 20.0, 200.0, 40.0), confidence=0.61)]
    bad_fb = [OcrResult(text="weaker line", bbox=(10.0, 20.0, 200.0, 40.0), confidence=0.52)]
    cascade = OcrCascade(
        primary=_StubEngine("rapidocr", low_primary),
        fallback=_StubEngine("doctr", bad_fb),
    )
    img = np.zeros((100, 100, 3), dtype=np.uint8)
    out = cascade.run(img, (0.0, 0.0, 100.0, 100.0))
    results, eng = out
    assert eng == "rapidocr"
    assert results == low_primary
    assert out.gate_passed is False
    assert out.gate_result.passed is False
    assert out.trace.selection_reason


def test_b2_scanned_document_resolves_relation_after_layer2_ocr(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    md_pdf = _make_text_pdf(
        tmp_path / "md.pdf",
        [
            "RESERVE BANK OF INDIA",
            "RBI/FIDD/2017-2018/56",
            "Master Direction FIDD.MSME & NFS.12/06.02.31/2017-18 July 24, 2017",
            "Master Direction - Lending to Micro, Small & Medium Enterprises (MSME) Sector",
            "These Directions govern bank lending to MSME borrowers.",
        ],
    )
    scanned_amd_pdf = _make_blank_vector_pdf(tmp_path / "amd_scan.pdf", pages=1)
    ocr_lines = [
        OcrResult(text="RESERVE BANK OF INDIA", bbox=(50.0, 40.0, 350.0, 60.0), confidence=0.99),
        OcrResult(text="RBI/2025-26/206", bbox=(50.0, 65.0, 200.0, 82.0), confidence=0.98),
        OcrResult(
            text="FIDD.MSME & NFS.BC.No.12/06.02.31/2025-26 February 09, 2026",
            bbox=(50.0, 88.0, 380.0, 106.0),
            confidence=0.96,
        ),
        OcrResult(
            text=(
                "Lending to Micro, Small & Medium Enterprises (MSME) Sector "
                "(Amendment) Directions, 2026"
            ),
            bbox=(50.0, 112.0, 390.0, 130.0),
            confidence=0.98,
        ),
        OcrResult(
            text=(
                "Please refer to the Master Direction - Lending to Micro, Small & Medium "
                "Enterprises (MSME) Sector (hereinafter referred to as 'the Directions')."
            ),
            bbox=(50.0, 136.0, 390.0, 160.0),
            confidence=0.97,
        ),
        OcrResult(
            text="2. The Amendment Directions modify the Directions below.",
            bbox=(50.0, 166.0, 360.0, 184.0),
            confidence=0.98,
        ),
    ]
    stub_cascade = OcrCascade(
        primary=_StubEngine("rapidocr", ocr_lines),
        fallback=_StubEngine("doctr", []),
    )

    engine = create_engine(f"sqlite:///{(tmp_path / 'b2.db').as_posix()}")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as sess:
            md_l1 = ingest_manual_pdf(md_pdf, DocType.CIRCULAR, session=sess, storage_dir=tmp_path)
            md_l2, _ = process_ingested_document(md_l1, session=sess, persist=True)
            assert md_l2.relation is RelationKind.NEW

            scan_l1 = ingest_manual_pdf(
                scanned_amd_pdf,
                DocType.CIRCULAR,
                session=sess,
                storage_dir=tmp_path,
            )
            assert scan_l1.relation is RelationKind.UNKNOWN
            assert scan_l1.relates_to == []

            monkeypatch.setattr("src.docintel.api.create_cascade", lambda: stub_cascade)
            monkeypatch.setattr("src.docintel.api.should_preprocess", lambda _d, _s: False)
            scan_l2, _ = process_ingested_document(scan_l1, session=sess, persist=True)
            assert scan_l2.relation is RelationKind.AMENDED
            assert scan_l2.relates_to == [md_l2.document_id]
    finally:
        engine.dispose()


def test_b4_layer2_relation_uses_header_stripped_registry_text(tmp_path: Path) -> None:
    banner = "CONFIDENTIAL | INTERNAL HEADER"
    pdf_path = _make_text_pdf(
        tmp_path / "hdr.pdf",
        [
            "Bank MSME Credit Policy 2026",
            "1. Standalone operational guidance for branches.",
        ],
        repeated_header=banner,
    )
    rec, reg = process_document(str(pdf_path), DocType.POLICY)
    assert banner not in reg.full_text
    assert rec.relation is RelationKind.NEW


def test_b5_ocr_table_row_boundaries_preserved_in_full_text_and_grounding() -> None:
    table_frags = [
        TextFragment(
            text="Annexure - 1 Clusters",
            page=25,
            bbox=(50.0, 40.0, 300.0, 58.0),
            source=SourceKind.NATIVE,
            confidence=1.0,
            ocr_engine=None,
            block_index=0,
        ),
    ]
    rows = [
        ("Sr", "Sector", "State", "Cluster", (0.98, 0.98, 0.98, 0.98)),
        ("5", "Bricks", "Karnataka", "Bangalore", (0.99, 0.99, 0.99, 0.99)),
        ("6", "Bricks", "Bihar", "Begusarai", (0.68, 0.97, 0.97, 0.97)),
    ]
    idx = 1
    for r_i, (*cols, confs) in enumerate(rows):
        y0 = 80.0 + r_i * 22.0
        for c_i, (val, conf) in enumerate(zip(cols, confs, strict=True)):
            is_low = conf < 0.85
            table_frags.append(
                TextFragment(
                    text=val,
                    page=25,
                    bbox=(50.0 + c_i * 100.0, y0, 140.0 + c_i * 100.0, y0 + 16.0),
                    source=SourceKind.OCR,
                    confidence=conf,
                    ocr_engine="rapidocr",
                    block_index=idx,
                    low_confidence=is_low,
                    warnings=(f"confidence: {conf:.4f} below 0.85",) if is_low else (),
                )
            )
            idx += 1

    joined = join_text(table_frags)
    expected_rows = (
        "Sr | Sector | State | Cluster\n"
        "5 | Bricks | Karnataka | Bangalore\n"
        "6 | Bricks | Bihar | Begusarai"
    )
    assert expected_rows in joined
    clause = Clause(
        clause_id="DOC::annex",
        document_id="DOC",
        heading_path=("Annexure - 1",),
        text=joined,
        fragments=tuple(table_frags),
        char_start=0,
        char_end=len(joined),
        page_start=25,
        page_end=25,
    )
    reg = ClauseRegistry(document_id="DOC", clauses=[clause], full_text=joined)
    assert len(reg.find_quote("5 | Bricks | Karnataka | Bangalore")) == 1
    assert reg.find_quote("Bangalore 6 Bricks") == []


def test_c1_gate_failures_label_originating_engine() -> None:
    p_res = [OcrResult(text="RB1/2025-26/206", bbox=(10.0, 10.0, 150.0, 28.0), confidence=0.95)]
    f_res = [OcrResult(text="bad line", bbox=(10.0, 10.0, 150.0, 28.0), confidence=0.61)]
    cascade = OcrCascade(
        primary=_StubEngine("rapidocr", p_res),
        fallback=_StubEngine("doctr", f_res),
    )
    out = cascade.run(np.zeros((100, 100, 3), dtype=np.uint8), (0.0, 0.0, 100.0, 100.0))
    assert out.trace.primary_failures
    assert all(msg.startswith("[rapidocr] ") for msg in out.trace.primary_failures)
    assert out.trace.fallback_failures
    assert all(msg.startswith("[doctr] ") for msg in out.trace.fallback_failures)


def test_c2_escalations_keep_gate_failures_and_lexical_findings_distinct(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pdf_path = _make_blank_vector_pdf(tmp_path / "c2_mix.pdf", pages=1)
    rows = [
        ("Sr", "Sector", "State", "Cluster", (0.98, 0.98, 0.98, 0.98)),
        ("1", "Foundry", "Punjab", "Batala", (0.98, 0.98, 0.98, 0.98)),
        ("2", "Foundry", "Punjab", "Ludhiana", (0.98, 0.98, 0.98, 0.98)),
        ("3", "Foundry", "Punjab", "Jalandhar", (0.98, 0.98, 0.98, 0.98)),
        ("4", "Foundry", "Puniab", "Amritsar", (0.62, 0.98, 0.96, 0.98)),
    ]
    cells = [
        OcrResult(
            text=val,
            bbox=(20.0 + c_i * 90.0, 20.0 + r_i * 22.0, 100.0 + c_i * 90.0, 36.0 + r_i * 22.0),
            confidence=conf,
        )
        for r_i, (*vals, confs) in enumerate(rows)
        for c_i, (val, conf) in enumerate(zip(vals, confs, strict=True))
    ]
    cascade = OcrCascade(primary=_StubEngine("rapidocr", cells), fallback=_StubEngine("doctr", []))
    monkeypatch.setattr("src.docintel.api.create_cascade", lambda: cascade)
    monkeypatch.setattr("src.docintel.api.should_preprocess", lambda _d, _s: False)

    artifacts = run_layer2_pipeline(pdf_path, DocType.POLICY)
    assert len(artifacts.escalations) >= 1
    clause_esc = next(e for e in artifacts.escalations if e.clause_id is not None)
    assert any("confidence" in f and "[rapidocr]" in f for f in clause_esc.primary_failures)
    assert not any(f.startswith(("B1:", "B2:", "B3:")) for f in clause_esc.primary_failures)
    assert any(
        "Puniab" in lw and lw.startswith(("B1:", "B2:")) for lw in clause_esc.lexical_warnings
    )


def test_c3_cross_engine_selection_rule_pins_rank_and_records_reason() -> None:
    p_res = [
        OcrResult(text="RB1/2025-26/206", bbox=(10.0, 10.0, 200.0, 28.0), confidence=0.95),
        OcrResult(text="weak", bbox=(10.0, 35.0, 100.0, 52.0), confidence=0.58),
    ]
    f_res = [
        OcrResult(text="RBI/2025-26/206", bbox=(10.0, 10.0, 200.0, 28.0), confidence=0.99),
        OcrResult(text="weak1", bbox=(10.0, 35.0, 100.0, 52.0), confidence=0.61),
        OcrResult(text="weak2", bbox=(10.0, 60.0, 100.0, 77.0), confidence=0.62),
    ]
    cascade = OcrCascade(
        primary=_StubEngine("rapidocr", p_res),
        fallback=_StubEngine("doctr", f_res),
    )
    out = cascade.run(np.zeros((100, 100, 3), dtype=np.uint8), (0.0, 0.0, 100.0, 100.0))
    # Fallback has 2 low-conf lines vs 1, yet wins on clean ID (identifier_warnings 0 < 1).
    assert out.engine_name == "doctr"
    assert "doctr" in out.selection_reason
    assert "identifier_warnings" in out.selection_reason


def test_c4_currency_sanity_flags_bare_and_corrupted_amounts_without_repair() -> None:
    samples = [
        OcrResult(
            text="loans up to 20 lakh extended to units",
            bbox=(10.0, 10.0, 300.0, 25.0),
            confidence=0.97,
        ),
        OcrResult(
            text="up to R25 lakh as per internal policy",
            bbox=(10.0, 30.0, 300.0, 45.0),
            confidence=0.96,
        ),
        OcrResult(
            text="clean limit up to ₹20 lakh and Rs.10 crore plus 5 lakh units",
            bbox=(10.0, 50.0, 400.0, 65.0),
            confidence=0.99,
        ),
    ]
    warns = check_identifier_sanity(samples)
    assert len(warns) == 2
    assert any("'20 lakh'" in w and "currency marker" in w for w in warns)
    assert any("'R25 lakh'" in w and "corrupted currency prefix" in w for w in warns)
    assert samples[0].text == "loans up to 20 lakh extended to units"
    assert samples[1].text == "up to R25 lakh as per internal policy"


def test_c5_conditional_fallback_skips_confidence_only_and_triggers_on_recoverable_checks() -> None:
    low_only = [OcrResult(text="single weak cell", bbox=(10.0, 10.0, 150.0, 25.0), confidence=0.68)]
    gate_low = quality_gate(low_only)
    run_fb, reason_skip = should_run_fallback(low_only, gate_low)
    assert run_fb is False
    assert "confidence_only" in reason_skip

    primary = _StubEngine("rapidocr", low_only)
    fallback = _StubEngine(
        "doctr", [OcrResult(text="never called", bbox=(0.0, 0.0, 50.0, 20.0), confidence=0.99)]
    )
    cascade = OcrCascade(primary=primary, fallback=fallback)
    res, eng = cascade.run(np.zeros((100, 100, 3), dtype=np.uint8), (0.0, 0.0, 100.0, 100.0))
    assert primary.calls == 1
    assert fallback.calls == 0
    assert eng == "rapidocr"
    assert res == low_only

    # Recoverable failure (identifier confusion) triggers fallback once.
    bad_id = [OcrResult(text="RB1/2025-26/206", bbox=(10.0, 10.0, 150.0, 25.0), confidence=0.97)]
    good_id = [OcrResult(text="RBI/2025-26/206", bbox=(10.0, 10.0, 150.0, 25.0), confidence=0.99)]
    p2 = _StubEngine("rapidocr", bad_id)
    f2 = _StubEngine("doctr", good_id)
    c2 = OcrCascade(primary=p2, fallback=f2)
    res2, eng2 = c2.run(np.zeros((100, 100, 3), dtype=np.uint8), (0.0, 0.0, 100.0, 100.0))
    assert p2.calls == 1
    assert f2.calls == 1
    assert eng2 == "doctr"
    assert res2 == good_id


def test_c6_scanned_document_replaces_filename_placeholder_with_extracted_title(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pdf_path = _make_blank_vector_pdf(tmp_path / "rbi_msme_amendment_2026_scanned.pdf", pages=1)
    ocr_lines = [
        OcrResult(text="HRA Ryd do :", bbox=(100.0, 20.0, 260.0, 38.0), confidence=0.61),
        OcrResult(text="RESERVE BANK OF INDIA", bbox=(80.0, 42.0, 320.0, 58.0), confidence=1.0),
        OcrResult(text="www.rbi.org.in", bbox=(140.0, 60.0, 260.0, 74.0), confidence=0.99),
        OcrResult(text="RBI/2025-26/206", bbox=(50.0, 80.0, 200.0, 96.0), confidence=0.99),
        OcrResult(
            text="FIDD.MSME & NFS.BC.No.12/06.02.31/2025-26 February 09, 2026",
            bbox=(50.0, 100.0, 360.0, 118.0),
            confidence=0.96,
        ),
        OcrResult(
            text="Lending to Micro, Small & Medium Enterprises (MSME) Sector (Amendment)",
            bbox=(50.0, 122.0, 380.0, 140.0),
            confidence=0.99,
        ),
        OcrResult(text="Directions, 2026", bbox=(50.0, 142.0, 180.0, 158.0), confidence=1.0),
    ]
    cascade = OcrCascade(
        primary=_StubEngine("doctr", ocr_lines), fallback=_StubEngine("rapidocr", [])
    )
    engine = create_engine(f"sqlite:///{(tmp_path / 'c6.db').as_posix()}")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as sess:
            l1 = ingest_manual_pdf(pdf_path, DocType.CIRCULAR, session=sess, storage_dir=tmp_path)
            assert l1.title == "rbi_msme_amendment_2026_scanned"
            monkeypatch.setattr("src.docintel.api.create_cascade", lambda: cascade)
            monkeypatch.setattr("src.docintel.api.should_preprocess", lambda _d, _s: False)
            enriched, _ = process_ingested_document(l1, session=sess, persist=True)
            expected_title = (
                "Lending to Micro, Small & Medium Enterprises (MSME) Sector "
                "(Amendment) Directions, 2026"
            )
            assert enriched.title == expected_title
    finally:
        engine.dispose()


def test_p13_build_context_pack_carries_review_state_clean_flagged_mixed_missing_empty() -> None:
    clean_f = TextFragment(
        text="Clean clause text.",
        page=1,
        bbox=(10.0, 20.0, 200.0, 38.0),
        source=SourceKind.NATIVE,
        confidence=1.0,
        ocr_engine=None,
        block_index=0,
    )
    flagged_f = TextFragment(
        text="Puniab",
        page=2,
        bbox=(10.0, 50.0, 100.0, 68.0),
        source=SourceKind.OCR,
        confidence=0.933,
        ocr_engine="rapidocr",
        block_index=1,
        warnings=("B1:closed_set(indian_states_and_uts) 'Puniab' not in vocabulary",),
        lexical_doubt=True,
        lexical_checks=("B1",),
    )
    clean_c = Clause(
        clause_id="DOC-1::1",
        document_id="DOC-1",
        heading_path=("1.",),
        text=clean_f.text,
        fragments=(clean_f,),
        char_start=0,
        char_end=len(clean_f.text),
        page_start=1,
        page_end=1,
    )
    flagged_c = Clause(
        clause_id="DOC-1::2",
        document_id="DOC-1",
        heading_path=("2.",),
        text=flagged_f.text,
        fragments=(flagged_f,),
        char_start=len(clean_f.text) + 1,
        char_end=len(clean_f.text) + 1 + len(flagged_f.text),
        page_start=2,
        page_end=2,
    )
    reg = ClauseRegistry(
        document_id="DOC-1",
        clauses=[clean_c, flagged_c],
        full_text=f"{clean_c.text} {flagged_c.text}",
    )

    clean_pack = build_context_pack(reg, ["DOC-1::1"])
    assert clean_pack.requires_review is False
    assert clean_pack.review_reasons == []

    flagged_pack = build_context_pack(reg, ["DOC-1::2"])
    assert flagged_pack.requires_review is True
    assert flagged_pack.review_reasons
    assert flagged_pack.target_clauses[0].requires_review is True
    assert flagged_pack.target_clauses[0].fragments[0].groundable is False
    assert flagged_pack.target_clauses[0].fragments[0].confidence == pytest.approx(0.933)

    mixed_pack = build_context_pack(reg, ["DOC-1::1", "DOC-1::2"])
    assert mixed_pack.requires_review is True
    assert [c.requires_review for c in mixed_pack.target_clauses] == [False, True]

    empty_pack = build_context_pack(reg, [])
    assert empty_pack.target_clauses == []
    assert empty_pack.neighbour_clauses == []
    assert empty_pack.requires_review is False

    with pytest.raises(DocIntelError):
        build_context_pack(reg, ["DOC-1::missing"])


def test_p14_fresh_process_json_serialization_roundtrip_preserves_types_and_tuples(
    tmp_path: Path,
) -> None:
    frag = TextFragment(
        text="Kamataka",
        page=25,
        bbox=(10.0, 20.0, 120.0, 36.0),
        source=SourceKind.OCR,
        confidence=0.9958,
        ocr_engine="rapidocr",
        block_index=0,
        warnings=("B1:closed_set",),
        low_confidence=False,
        lexical_doubt=True,
        lexical_checks=("B1",),
    )
    clause = Clause(
        clause_id="KVB-TEST::annex",
        document_id="KVB-TEST",
        heading_path=("Annexure", "Clusters"),
        text="Kamataka",
        fragments=(frag,),
        char_start=0,
        char_end=8,
        page_start=25,
        page_end=25,
    )
    reg = ClauseRegistry(document_id="KVB-TEST", clauses=[clause], full_text="Kamataka")
    rec = DocumentRecord(
        document_id="KVB-TEST",
        doc_type=DocType.POLICY,
        circular_no=None,
        dept_code=None,
        dept_ref=None,
        title="MSME Policy",
        issue_date="2026-09",
        issue_date_precision="month",
        issue_date_source_text="September - 2026",
        effective_date=None,
        source_url=None,
        pdf_sha256="a" * 64,
        storage_path="storage/test.pdf",
        relation=RelationKind.NEW,
        relates_to=[],
        page_count=25,
        ocr_page_count=1,
        is_scanned_doc=False,
        ingested_at=datetime(2026, 9, 1, tzinfo=UTC),
    )
    pack = build_context_pack(reg, ["KVB-TEST::annex"])

    rec_p = tmp_path / "rec.json"
    reg_p = tmp_path / "reg.json"
    pack_p = tmp_path / "pack.json"
    rec_p.write_text(rec.model_dump_json(), encoding="utf-8")
    reg_p.write_text(reg.model_dump_json(), encoding="utf-8")
    pack_p.write_text(pack.model_dump_json(), encoding="utf-8")

    code = f"""
import json
from pathlib import Path
from src.contracts import ClauseRegistry, ContextPack, DocumentRecord

rec = DocumentRecord.model_validate_json(Path(r"{rec_p}").read_text(encoding="utf-8"))
reg = ClauseRegistry.model_validate_json(Path(r"{reg_p}").read_text(encoding="utf-8"))
pack = ContextPack.model_validate_json(Path(r"{pack_p}").read_text(encoding="utf-8"))
c = reg.clauses[0]
f = c.fragments[0]
assert isinstance(c.heading_path, tuple)
assert isinstance(c.fragments, tuple)
assert isinstance(c.review_reasons, tuple)
assert isinstance(f.warnings, tuple)
assert isinstance(f.lexical_checks, tuple)
assert rec.issue_date == "2026-09"
assert rec.issue_date_precision == "month"
assert pack.requires_review is True
assert f.groundable is False
print("ROUNDTRIP_OK")
"""

    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "ROUNDTRIP_OK" in proc.stdout


def test_p15_contract_surface_only_subprocess_imports_and_runs() -> None:
    script = f"""
from src.contracts import Clause, ClauseRegistry, ContextPack, DocType, DocumentRecord, TextFragment
from src.docintel.api import build_context_pack, process_document

rec, reg = process_document(r"{_DIGITAL_AMEND}", DocType.CIRCULAR)
assert isinstance(rec, DocumentRecord)
assert isinstance(reg, ClauseRegistry)
assert len(reg.clauses) >= 1
pack = build_context_pack(reg, [reg.clauses[0].clause_id])
assert isinstance(pack, ContextPack)
print("SEAM_SURFACE_OK", len(reg.clauses), pack.pack_id)
"""
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "SEAM_SURFACE_OK" in proc.stdout


def test_p16_cold_cache_ocr_determinism_across_two_subprocesses(tmp_path: Path) -> None:
    cache1 = tmp_path / "cold1"
    cache2 = tmp_path / "cold2"
    script = f"""
import json
from src.contracts import DocType
from src.docintel.api import process_document

rec, reg = process_document(r"{_SCANNED_SAMPLE}", DocType.CIRCULAR)
payload = {{
    "document_id": rec.document_id,
    "clauses": [
        {{
            "clause_id": c.clause_id,
            "text": c.text,
            "char_start": c.char_start,
            "char_end": c.char_end,
            "confs": [round(f.confidence, 6) for f in c.fragments],
        }}
        for c in reg.clauses
    ],
}}
print(json.dumps(payload))
"""
    env1 = {**os.environ, "OCR_CACHE_DIR": str(cache1)}
    env2 = {**os.environ, "OCR_CACHE_DIR": str(cache2)}
    out1 = json.loads(
        subprocess.run(
            [sys.executable, "-c", script],
            cwd=_ROOT,
            env=env1,
            capture_output=True,
            text=True,
            check=True,
        )
        .stdout.strip()
        .splitlines()[-1]
    )
    out2 = json.loads(
        subprocess.run(
            [sys.executable, "-c", script],
            cwd=_ROOT,
            env=env2,
            capture_output=True,
            text=True,
            check=True,
        )
        .stdout.strip()
        .splitlines()[-1]
    )
    assert out1 == out2
    assert len(out1["clauses"]) >= 1


def test_p17_ingest_order_invariance_scanned_before_digital(tmp_path: Path) -> None:
    from src.docintel import api as api_mod

    md_pdf = _make_text_pdf(
        tmp_path / "md.pdf",
        [
            "RESERVE BANK OF INDIA",
            "RBI/FIDD/2017-2018/56",
            "Master Direction FIDD.MSME & NFS.12/06.02.31/2017-18 July 24, 2017",
            "Master Direction - Lending to Micro, Small & Medium Enterprises (MSME) Sector",
        ],
    )
    dig_amd = _make_text_pdf(
        tmp_path / "amd_digital.pdf",
        [
            "RESERVE BANK OF INDIA",
            "RBI/2025-26/206",
            "FIDD.MSME & NFS.BC.No.12/06.02.31/2025-26 February 09, 2026",
            (
                "Lending to Micro, Small & Medium Enterprises (MSME) Sector "
                "(Amendment) Directions, 2026"
            ),
            (
                "Please refer to the Master Direction - Lending to Micro, Small & Medium "
                "Enterprises (MSME) Sector (Updated as on July 23, 2025) "
                "(hereinafter referred to as 'the Directions')."
            ),
            "2. The Amendment Directions modify the Directions below.",
        ],
    )
    scan_amd = _make_blank_vector_pdf(tmp_path / "amd_scanned.pdf", pages=1)
    scan_ocr = [
        OcrResult(text="RESERVE BANK OF INDIA", bbox=(50.0, 40.0, 350.0, 58.0), confidence=0.99),
        OcrResult(text="RBI/2025-26/206", bbox=(50.0, 62.0, 200.0, 78.0), confidence=0.98),
        OcrResult(
            text="FIDD.MSME & NFS.BC.No.12/06.02.31/2025-26 February 09, 2026",
            bbox=(50.0, 84.0, 360.0, 100.0),
            confidence=0.97,
        ),
        OcrResult(
            text=(
                "Lending to Micro, Small & Medium Enterprises (MSME) Sector "
                "(Amendment) Directions, 2026"
            ),
            bbox=(50.0, 104.0, 380.0, 122.0),
            confidence=0.98,
        ),
        OcrResult(
            text=(
                "Please refer to the Master Direction - Lending to Micro, Small & Medium "
                "Enterprises (MSME) Sector (hereinafter referred to as 'the Directions')."
            ),
            bbox=(50.0, 128.0, 380.0, 150.0),
            confidence=0.98,
        ),
        OcrResult(
            text="2. The Amendment Directions modify the Directions below.",
            bbox=(50.0, 156.0, 360.0, 174.0),
            confidence=0.98,
        ),
    ]
    # Reversed order: MD -> Scanned Amendment -> Digital Amendment
    eng = create_engine(f"sqlite:///{(tmp_path / 'p17.db').as_posix()}")
    Base.metadata.create_all(eng)
    orig_create = api_mod.create_cascade
    orig_prep = api_mod.should_preprocess
    try:
        with Session(eng) as sess:
            r_md, _ = process_ingested_document(
                ingest_manual_pdf(md_pdf, DocType.CIRCULAR, session=sess, storage_dir=tmp_path),
                session=sess,
            )
            api_mod.create_cascade = lambda: OcrCascade(  # type: ignore[assignment]
                primary=_StubEngine("doctr", scan_ocr),
                fallback=_StubEngine("rapidocr", []),
            )
            api_mod.should_preprocess = lambda _d, _s: False  # type: ignore[assignment]
            r_scan, _ = process_ingested_document(
                ingest_manual_pdf(scan_amd, DocType.CIRCULAR, session=sess, storage_dir=tmp_path),
                session=sess,
            )
            api_mod.create_cascade = orig_create  # type: ignore[assignment]
            api_mod.should_preprocess = orig_prep  # type: ignore[assignment]
            r_dig, _ = process_ingested_document(
                ingest_manual_pdf(dig_amd, DocType.CIRCULAR, session=sess, storage_dir=tmp_path),
                session=sess,
            )
            assert r_md.relation is RelationKind.NEW
            assert r_scan.relation is RelationKind.AMENDED
            assert r_scan.relates_to == [r_md.document_id]
            assert r_dig.relation is RelationKind.AMENDED
            assert r_dig.relates_to == [r_md.document_id]
            assert r_scan.document_id not in r_dig.relates_to
            assert r_dig.document_id not in r_scan.relates_to
        eng.dispose()
    finally:
        api_mod.create_cascade = orig_create  # type: ignore[assignment]
        api_mod.should_preprocess = orig_prep  # type: ignore[assignment]


def test_standalone_contract_validator_passes_valid_and_rejects_violations(tmp_path: Path) -> None:
    frag = TextFragment(
        text="Puniab",
        page=25,
        bbox=(10.0, 20.0, 90.0, 36.0),
        source=SourceKind.OCR,
        confidence=0.933,
        ocr_engine="rapidocr",
        block_index=0,
        warnings=("B1:closed_set",),
        low_confidence=False,
        lexical_doubt=True,
        lexical_checks=("B1",),
    )
    clause = Clause(
        clause_id="DOC-VAL-1::annex",
        document_id="DOC-VAL-1",
        heading_path=("Annexure",),
        text="Puniab",
        fragments=(frag,),
        char_start=0,
        char_end=6,
        page_start=25,
        page_end=25,
    )
    reg = ClauseRegistry(document_id="DOC-VAL-1", clauses=[clause], full_text="Puniab")
    rec = DocumentRecord(
        document_id="DOC-VAL-1",
        doc_type=DocType.POLICY,
        circular_no=None,
        dept_code=None,
        title="Sample Policy",
        issue_date="2026-09",
        issue_date_precision="month",
        issue_date_source_text="September - 2026",
        effective_date=None,
        source_url=None,
        pdf_sha256="b" * 64,
        storage_path="storage/p.pdf",
        relation=RelationKind.NEW,
        relates_to=[],
        page_count=1,
        ocr_page_count=1,
        is_scanned_doc=True,
        ingested_at=datetime(2026, 9, 1, tzinfo=UTC),
    )
    rec_file = tmp_path / "record.json"
    reg_file = tmp_path / "registry.json"
    rec_json_orig = rec.model_dump_json(indent=2)
    reg_json_orig = reg.model_dump_json(indent=2)
    rec_file.write_text(rec_json_orig, encoding="utf-8")
    reg_file.write_text(reg_json_orig, encoding="utf-8")

    ok = subprocess.run(
        [sys.executable, "-m", "scripts.validate_track_a_output", str(rec_file), str(reg_file)],
        cwd=_ROOT,
        capture_output=True,
        text=True,
    )
    assert ok.returncode == 0, ok.stdout + ok.stderr
    assert "RESULT: PASS" in ok.stdout
    assert rec_file.read_text(encoding="utf-8") == rec_json_orig
    assert reg_file.read_text(encoding="utf-8") == reg_json_orig

    # Tamper 1: illegal enum string "ocr:rapidocr" on fragment source.
    bad_reg = json.loads(reg_json_orig)
    bad_reg["clauses"][0]["fragments"][0]["source"] = "ocr:rapidocr"
    bad_reg_file = tmp_path / "bad_enum_reg.json"
    bad_reg_file.write_text(json.dumps(bad_reg), encoding="utf-8")
    fail_enum = subprocess.run(
        [sys.executable, "-m", "scripts.validate_track_a_output", str(rec_file), str(bad_reg_file)],
        cwd=_ROOT,
        capture_output=True,
        text=True,
    )
    assert fail_enum.returncode == 1
    assert "[FAIL] enum_values" in fail_enum.stdout

    # Tamper 2: low_confidence unset despite lowered confidence + requires_review cleared.
    bad_frag = json.loads(reg_json_orig)
    bad_frag["clauses"][0]["fragments"][0]["confidence"] = 0.80
    bad_frag["clauses"][0]["fragments"][0]["groundable"] = True
    bad_frag["clauses"][0]["requires_review"] = False
    bad_frag_file = tmp_path / "bad_frag_reg.json"
    bad_frag_file.write_text(json.dumps(bad_frag), encoding="utf-8")
    fail_frag = subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.validate_track_a_output",
            str(rec_file),
            str(bad_frag_file),
        ],
        cwd=_ROOT,
        capture_output=True,
        text=True,
    )
    assert fail_frag.returncode == 1
    assert "[FAIL] fragment_flagging_and_confidence" in fail_frag.stdout
    assert "[FAIL] clause_review_flags" in fail_frag.stdout

    # Tamper 3: offset mismatch & broken clause_id prefix.
    bad_off = json.loads(reg_json_orig)
    bad_off["clauses"][0]["char_end"] = 4
    bad_off["clauses"][0]["clause_id"] = "OTHER-DOC::annex"
    bad_off_file = tmp_path / "bad_off_reg.json"
    bad_off_file.write_text(json.dumps(bad_off), encoding="utf-8")
    fail_off = subprocess.run(
        [sys.executable, "-m", "scripts.validate_track_a_output", str(rec_file), str(bad_off_file)],
        cwd=_ROOT,
        capture_output=True,
        text=True,
    )
    assert fail_off.returncode == 1
    assert "[FAIL] clause_id_prefix" in fail_off.stdout
    assert "[FAIL] offset_round_trip" in fail_off.stdout

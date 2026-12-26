"""Tests P180-P189 for Work Order B: ocria-nano OcrEngine integration."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pymupdf
import pytest
from pydantic import ValidationError

from src.audit.c6 import AuditLog
from src.checks.c1_grounding import ground
from src.contracts.enums import DocType, SourceKind
from src.contracts.fragment import TextFragment
from src.docintel.api import (
    Layer2Artifacts,
    process_document,
    run_layer2_pipeline,
    track_a_audit_context,
)
from src.docintel.merge import join_text, merge_page
from src.docintel.ocr.base import OcrResult, assemble_ocr_table
from src.docintel.ocr.cascade import create_cascade
from src.docintel.ocr.ocria import (
    OCRIA_NANO_SHA256,
    OcriaEngine,
    OcriaUnavailableError,
    check_ocria_weights,
    text_items_to_fragments,
    text_items_to_ocr_results,
)
from src.docintel.ocr.rapid import RapidEngine
from src.docintel.preprocess import render
from src.docintel.router import measure_and_route_document

# Work Order C baseline SHA-256 digests (docs/remove-paddle-report.md Proof 5).
WORK_ORDER_C_BASELINES: list[tuple[str, str, DocType, str, int]] = [
    (
        "rbi_msme_amendment_2026",
        "tests/fixtures/track_a/pdfs/rbi_msme_amendment_2026.pdf",
        DocType.CIRCULAR,
        # Updated for PR #54 (splits untitled sequential para ::4; full_text byte-identical)
        "9ac86ba30ca47c6f649a644d197e3c9d7363e550ac85e2e178a363d04e3d0b30",
        30128,
    ),
    (
        "rbi_ucb_credit_facilities_2026",
        "tests/fixtures/track_a/pdfs/rbi_ucb_credit_facilities_2026.pdf",
        DocType.CIRCULAR,
        # Updated for PR #54 (splits untitled sequential para ::4; full_text byte-identical)
        "0ed32955175af37aeae15dfcf1fcf4226b3eb91be966f9fa3519e1d769e7f17f",
        58703,
    ),
    (
        "rbi_msme_amendment_2026_scanned",
        "tests/fixtures/track_a/pdfs/rbi_msme_amendment_2026_scanned.pdf",
        DocType.CIRCULAR,
        "00ec696af012e8390de518a2dea6254bef06bd7f4017a7292c8c4a7debf46992",
        30061,
    ),
    (
        "rbi_msme_master_direction_2026",
        "tests/fixtures/track_a/pdfs/rbi_msme_master_direction_2026.pdf",
        DocType.CIRCULAR,
        "63257165692038ec53c571ed06db42d802d3085df61ec22106e32d3d958283e0",
        396570,
    ),
    (
        "kvb_msme_policy",
        "tests/fixtures/track_a/pdfs/kvb_msme_policy.pdf",
        DocType.POLICY,
        # Updated for PR #54 (splits part-b-framework-for-revival-and::9; 118 clauses, zero text loss)
        "755de8f5042ec738554d71ec06cbf55583db62dc62c7a98f801b7090b990b7b2",
        834025,
    ),
    (
        "scanned_sample",
        "tests/fixtures/track_a/pdfs/scanned_sample.pdf",
        DocType.CIRCULAR,
        "1111927a5ed6327ca879602da82bd751f0a749f7686a3fe25bda855508253f36",
        26167,
    ),
    (
        "rbi_prepayment_charges",
        "tests/fixtures/track_a/pdfs/rbi_prepayment_charges.pdf",
        DocType.CIRCULAR,
        "575cc24af7595819f1569ff957647e89cfdb02d73659a413b823f62a892b304c",
        3830197,
    ),
]

CANONICAL_R3_QUOTES = [
    (
        "Banks are mandated not to accept collateral security in the case of "
        "loans up to ₹20 lakh extended to units in the MSE sector."
    ),
    (
        "Banks are also advised to extend collateral-free loans up to ₹20 lakh "
        "to all units financed under the Prime Minister Employment Generation "
        "Programme (PMEGP) administered by KVIC."
    ),
    (
        "Banks may, on the basis of good track record and financial position of "
        "the MSE units, increase the limit to dispense with the collateral "
        "requirement for loans up to ₹25 lakh as per their internal policy."
    ),
    "(c) Banks may avail the benefit of Credit Guarantee Scheme cover, where applicable.",
    (
        "(d) However, accepting gold and silver as collateral pledged voluntarily "
        "by borrowers for loans sanctioned by the banks upto the collateral free "
        "limit, will not be construed as a violation of the above mandate”."
    ),
    "Paragraph 6.5 shall stand deleted.",
    (
        "The above amendment shall come into force for all loans to MSE "
        "borrowers sanctioned or renewed on or after April 01, 2026."
    ),
]


def _require_ocria_weights() -> None:
    avail = check_ocria_weights()
    if not avail.available:
        pytest.skip(f"not_run_missing_dependency: {avail.reason}")


def _make_clean_scanned_pdf(tmp_path: Path, name: str = "scanned_unit.pdf") -> Path:
    """Create a 1-page image-only PDF containing sharp dark text readable by RapidOCR."""
    src = pymupdf.open()
    pg = src.new_page(width=595, height=400)
    pg.insert_text(
        (50, 80),
        "Banks may avail the benefit of Credit Guarantee Scheme cover.",
        fontsize=14,
    )
    pix = pg.get_pixmap(matrix=pymupdf.Matrix(200 / 72, 200 / 72), alpha=False)
    png_bytes = pix.tobytes("png")
    src.close()

    out_pdf = tmp_path / name
    img_doc = pymupdf.open()
    out_pg = img_doc.new_page(width=595, height=400)
    out_pg.insert_image(pymupdf.Rect(0, 0, 595, 400), stream=png_bytes)
    out_pdf.write_bytes(img_doc.tobytes())
    img_doc.close()
    return out_pdf


def _canonical_record_registry_bytes(record, registry) -> bytes:
    rec_dict = record.model_dump(mode="json")
    rec_dict.pop("ingested_at", None)
    reg_dict = registry.model_dump(mode="json")
    payload = {"record_excl_ingested_at": rec_dict, "registry": reg_dict}
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, indent=2).encode("utf-8")


@pytest.fixture(scope="module")
def rapid_artifacts_by_slug() -> dict[str, Layer2Artifacts]:
    out: dict[str, Layer2Artifacts] = {}
    for slug, rel_path, doc_type, _, _ in WORK_ORDER_C_BASELINES:
        out[slug] = run_layer2_pipeline(rel_path, doc_type, ocr_primary="rapidocr")
    return out


@pytest.fixture(scope="module")
def ocria_artifacts_by_slug() -> dict[str, Layer2Artifacts]:
    _require_ocria_weights()
    out: dict[str, Layer2Artifacts] = {}
    for slug, rel_path, doc_type, _, _ in WORK_ORDER_C_BASELINES:
        out[slug] = run_layer2_pipeline(rel_path, doc_type, ocr_primary="ocria-nano")
    return out


def test_p180_adapter_maps_text_items_to_fragments_with_extra_forbid() -> None:
    items = [
        SimpleNamespace(
            text="Classification | PUBLIC",
            x=31.44,
            y=15.96,
            width=100.55,
            height=11.04,
            font_name="Calibri",
            confidence=None,
        ),
        SimpleNamespace(
            text="   ",
            x=10.0,
            y=20.0,
            width=15.0,
            height=10.0,
            font_name="OCR",
            confidence=0.95,
        ),
        SimpleNamespace(
            text="Sr. No.",
            x=84.9,
            y=85.5,
            width=26.1,
            height=8.6,
            font_name="OCR",
            confidence=0.974,
        ),
        SimpleNamespace(
            text="55",
            x=92.2,
            y=630.6,
            width=10.8,
            height=9.9,
            font_name="OCR",
            confidence=0.828,
        ),
    ]

    ocr_results = text_items_to_ocr_results(
        items, offset_x=5.0, offset_y=2.0, page_size=(612.0, 792.0)
    )
    assert len(ocr_results) == 2
    assert ocr_results[0].text == "Sr. No."
    assert ocr_results[0].bbox == (89.9, 87.5, 116.0, 96.1)
    assert ocr_results[0].confidence == pytest.approx(0.974)

    frags = text_items_to_fragments(
        items, page=25, offset_x=5.0, offset_y=2.0, page_size=(612.0, 792.0)
    )
    assert len(frags) == 2
    assert all(f.source is SourceKind.OCR and f.ocr_engine == "ocria-nano" for f in frags)
    assert frags[0].groundable is True
    assert frags[0].confidence == pytest.approx(0.974)
    assert frags[1].low_confidence is True
    assert frags[1].groundable is False

    # TextFragment maintains extra="forbid".
    with pytest.raises(ValidationError):
        TextFragment(
            text="test",
            page=1,
            bbox=(0.0, 0.0, 10.0, 10.0),
            source=SourceKind.OCR,
            confidence=0.91,
            ocr_engine="ocria-nano",
            block_index=0,
            unexpected_field="boom",  # type: ignore[call-arg]
        )

    # OCR TextItem with None confidence fails loudly.
    with pytest.raises(OcriaUnavailableError):
        text_items_to_ocr_results(
            [
                SimpleNamespace(
                    text="broken",
                    x=1.0,
                    y=1.0,
                    width=10.0,
                    height=10.0,
                    font_name="OCR",
                    confidence=None,
                )
            ]
        )

    casc = create_cascade(ocr_primary="ocria-nano", use_cache=False)
    assert casc.primary.name == "ocria-nano"
    assert casc.fallback.name == "rapidocr"


def test_p181_weights_absent_falls_back_to_rapidocr_and_audits_reason(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    empty_local = tmp_path / "empty_localappdata"
    empty_local.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(empty_local))

    avail = check_ocria_weights()
    assert avail.available is False
    assert avail.reason is not None and "absent" in avail.reason

    pdf_path = _make_clean_scanned_pdf(tmp_path, "p181_absent.pdf")
    audit_log = AuditLog(db_path=tmp_path / "p181_audit.db")
    with track_a_audit_context(audit_log, "tr-p181"):
        artifacts = run_layer2_pipeline(pdf_path, DocType.CIRCULAR, ocr_primary="ocria-nano")

    traces = artifacts.ocr_traces[1]
    assert traces[0].fell_back is True
    assert traces[0].engine == "rapidocr"
    assert any("weights absent" in msg for msg in traces[0].gate_failures)
    assert any(w for w in artifacts.record.warnings if "weights absent" in w and "rapidocr" in w)

    events = audit_log.list_events("tr-p181")
    fallback_events = [ev for ev in events if ev["action"] == "ocr" and ev["outcome"] == "fallback"]
    assert len(fallback_events) == 1
    assert fallback_events[0]["span_id"] == "tracka-p1"
    assert "weights absent" in str(fallback_events[0]["payload"].get("detail", ""))
    assert "rapidocr" in str(fallback_events[0]["payload"].get("detail", ""))
    ocr_checks = [ev for ev in events if ev["action"] == "ocr_region_check"]
    assert ocr_checks and ocr_checks[0]["payload"]["fell_back"] is True
    assert ocr_checks[0]["payload"]["engine"] == "rapidocr"
    audit_log.close()


def test_p182_checksum_mismatch_falls_back_to_rapidocr_and_audits_reason(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_model_dir = tmp_path / "liteparse" / "models" / "ocria-nano"
    fake_model_dir.mkdir(parents=True)
    for rel in OCRIA_NANO_SHA256:
        fp = fake_model_dir / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        if rel == "manifest.json":
            fp.write_text('{"onnxruntime":"1.31.1","package":"ocria-nano","version":"1.5.0"}')
        else:
            fp.write_bytes(b"corrupted-or-stub")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))  # the same folder, elsewhere than Windows

    avail = check_ocria_weights()
    assert avail.available is False
    assert avail.reason is not None and "checksum mismatch" in avail.reason

    pdf_path = _make_clean_scanned_pdf(tmp_path, "p182_checksum.pdf")
    audit_log = AuditLog(db_path=tmp_path / "p182_audit.db")
    with track_a_audit_context(audit_log, "tr-p182"):
        artifacts = run_layer2_pipeline(pdf_path, DocType.CIRCULAR, ocr_primary="ocria-nano")

    traces = artifacts.ocr_traces[1]
    assert traces[0].fell_back is True
    assert traces[0].engine == "rapidocr"
    assert any("checksum mismatch" in msg for msg in traces[0].gate_failures)
    assert any(
        w for w in artifacts.record.warnings if "checksum mismatch" in w and "rapidocr" in w
    )

    events = audit_log.list_events("tr-p182")
    fallback_events = [ev for ev in events if ev["action"] == "ocr" and ev["outcome"] == "fallback"]
    assert len(fallback_events) == 1
    assert fallback_events[0]["span_id"] == "tracka-p1"
    assert "checksum mismatch" in str(fallback_events[0]["payload"].get("detail", ""))
    audit_log.close()


@pytest.mark.ocria_weights
def test_p183_kvb_p25_ocria_nano_matches_rapidocr_table_and_delimiters(
    rapid_artifacts_by_slug: dict[str, Layer2Artifacts],
    ocria_artifacts_by_slug: dict[str, Layer2Artifacts],
) -> None:
    _require_ocria_weights()
    kvb_rapid = rapid_artifacts_by_slug["kvb_msme_policy"]
    kvb_ocria = ocria_artifacts_by_slug["kvb_msme_policy"]

    c_rapid = next(c for c in kvb_rapid.registry.clauses if c.page_end == 25)
    c_ocria = next(c for c in kvb_ocria.registry.clauses if c.page_end == 25)

    assert c_ocria.text.count("\n") == 60
    assert c_ocria.text.count(" | ") == c_rapid.text.count(" | ")

    # Direct OCR-only crop assembly yields exact (61, 4) table and delimiter parity.
    doc = pymupdf.open("tests/fixtures/track_a/pdfs/kvb_msme_policy.pdf")
    try:
        _, decs = measure_and_route_document(doc)
        region = decs[24].ocr_regions[0]
        img = render(doc[24], dpi=300)
    finally:
        doc.close()

    ocria_res = OcriaEngine().run(img, region)
    rapid_res = RapidEngine().run(img, region)
    tbl = assemble_ocr_table(ocria_res)
    assert tbl is not None
    assert (tbl.row_count, tbl.col_count) == (61, 4)

    ocria_joined = join_text(
        merge_page(
            [],
            [
                TextFragment(
                    text=r.text,
                    page=25,
                    bbox=r.bbox,
                    source=SourceKind.OCR,
                    confidence=r.confidence,
                    ocr_engine="ocria-nano",
                    block_index=i,
                )
                for i, r in enumerate(ocria_res)
            ],
        )
    )
    rapid_joined = join_text(
        merge_page(
            [],
            [
                TextFragment(
                    text=r.text,
                    page=25,
                    bbox=r.bbox,
                    source=SourceKind.OCR,
                    confidence=r.confidence,
                    ocr_engine="rapidocr",
                    block_index=i,
                )
                for i, r in enumerate(rapid_res)
            ],
        )
    )
    assert ocria_joined.count(" | ") == rapid_joined.count(" | ") == 183
    assert ocria_joined.count("\n") == 60


@pytest.mark.ocria_weights
def test_p184_rbi_msme_scanned_grounds_all_7_canonical_quotes(
    ocria_artifacts_by_slug: dict[str, Layer2Artifacts],
) -> None:
    _require_ocria_weights()
    r3 = ocria_artifacts_by_slug["rbi_msme_amendment_2026_scanned"]
    ocr_engines = {
        f.ocr_engine for c in r3.registry.clauses for f in c.fragments if f.source is SourceKind.OCR
    }
    assert ocr_engines == {"ocria-nano"}

    for quote in CANONICAL_R3_QUOTES:
        assert len(r3.registry.find_quote(quote)) >= 1, f"find_quote missed: {quote}"
        assert ground(quote, r3.registry).grounded is True, f"C1 failed: {quote}"


@pytest.mark.ocria_weights
def test_p185_ocria_nano_clause_offsets_byte_exact_on_p183_and_p184(
    ocria_artifacts_by_slug: dict[str, Layer2Artifacts],
) -> None:
    _require_ocria_weights()
    for slug in ("kvb_msme_policy", "rbi_msme_amendment_2026_scanned"):
        reg = ocria_artifacts_by_slug[slug].registry
        assert len(reg.clauses) > 0
        for clause in reg.clauses:
            assert reg.full_text[clause.char_start : clause.char_end] == clause.text


@pytest.mark.ocria_weights
def test_p186_ocria_nano_confidences_never_one_or_none(
    ocria_artifacts_by_slug: dict[str, Layer2Artifacts],
) -> None:
    _require_ocria_weights()
    for slug in ("kvb_msme_policy", "rbi_msme_amendment_2026_scanned"):
        ocr_frags = [
            f
            for c in ocria_artifacts_by_slug[slug].registry.clauses
            for f in c.fragments
            if f.source is SourceKind.OCR
        ]
        assert len(ocr_frags) > 0
        assert sum(1 for f in ocr_frags if f.confidence is None) == 0
        assert sum(1 for f in ocr_frags if f.confidence == 1.0) == 0


@pytest.mark.ocria_weights
def test_p187_windows_same_process_ort_coexistence_ocria_then_rapidocr() -> None:
    _require_ocria_weights()

    class _FailSecondPageOcria:
        name = "ocria-nano"

        def __init__(self) -> None:
            self._real = OcriaEngine()
            self.calls = 0

        def run(
            self,
            img: np.ndarray,
            region: tuple[float, float, float, float],
        ) -> list[OcrResult]:
            self.calls += 1
            if self.calls == 1:
                return self._real.run(img, region)
            raise OcriaUnavailableError(
                "simulated page-2 unavailability for same-process ORT proof"
            )

    doc = pymupdf.open("tests/fixtures/track_a/pdfs/rbi_msme_amendment_2026_scanned.pdf")
    try:
        _, decs = measure_and_route_document(doc)
        img1 = render(doc[0], dpi=300)
        img2 = render(doc[1], dpi=300)
        reg1 = decs[0].ocr_regions[0]
        reg2 = decs[1].ocr_regions[0]
    finally:
        doc.close()

    cascade = create_cascade(ocr_primary="ocria-nano", use_cache=False)
    cascade.primary = _FailSecondPageOcria()

    # Page 1 executes LiteParse's bundled runtime/onnxruntime.dll.
    results1, eng1 = cascade.run(img1, reg1)
    assert eng1 == "ocria-nano"
    assert len(results1) > 0

    # Page 2 falls back in the EXACT SAME Python process to pip onnxruntime==1.32.0 via RapidEngine.
    results2, eng2 = cascade.run(img2, reg2)
    assert eng2 == "rapidocr"
    assert cascade.last_trace is not None and cascade.last_trace.fell_back is True
    assert len(results2) > 0


def test_p188_rapidocr_primary_matches_c_baseline_7_of_7_byte_identical(
    rapid_artifacts_by_slug: dict[str, Layer2Artifacts],
) -> None:
    for slug, _, _, expected_sha, expected_bytes in WORK_ORDER_C_BASELINES:
        art = rapid_artifacts_by_slug[slug]
        raw = _canonical_record_registry_bytes(art.record, art.registry)
        actual_sha = hashlib.sha256(raw).hexdigest()
        assert len(raw) == expected_bytes, f"{slug}: {len(raw)} B != {expected_bytes} B"
        assert actual_sha == expected_sha, f"{slug}: {actual_sha} != {expected_sha}"


@pytest.mark.ocria_weights
def test_p189_ocria_primary_keeps_native_pages_identical_and_changes_only_ocr_pages(
    rapid_artifacts_by_slug: dict[str, Layer2Artifacts],
    ocria_artifacts_by_slug: dict[str, Layer2Artifacts],
) -> None:
    _require_ocria_weights()
    changed_pages: list[tuple[str, int]] = []
    for slug, _, _, _, _ in WORK_ORDER_C_BASELINES:
        r_art = rapid_artifacts_by_slug[slug]
        o_art = ocria_artifacts_by_slug[slug]
        assert len(r_art.decisions) == len(o_art.decisions)
        for dec in r_art.decisions:
            pno = dec.page
            r_frags = [f.model_dump(mode="json") for f in r_art.page_fragments[pno]]
            o_frags = [f.model_dump(mode="json") for f in o_art.page_fragments[pno]]
            if not dec.ocr_regions:
                assert o_frags == r_frags, f"{slug} native page {pno} differed under ocria-nano!"
            else:
                changed_pages.append((slug, pno))
                assert len(o_frags) > 0

    # Confirm expected OCR-routed pages in the 7-document set.
    assert changed_pages == [
        ("rbi_msme_amendment_2026_scanned", 1),
        ("rbi_msme_amendment_2026_scanned", 2),
        ("kvb_msme_policy", 25),
        ("scanned_sample", 1),
    ]
    # Note: process_document wrapper also honors OCR_PRIMARY cleanly.
    _ = process_document

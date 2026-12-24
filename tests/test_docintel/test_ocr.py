from pathlib import Path

import numpy as np
import pymupdf
import pytest

from src.docintel.ocr.base import OcrResult, assemble_ocr_table
from src.docintel.ocr.cascade import (
    GateResult,
    OcrCascade,
    create_cascade,
    quality_gate,
)
from src.docintel.ocr.doctr import DoctrEngine
from src.docintel.ocr.rapid import RapidEngine
from src.docintel.preprocess import render
from src.docintel.router import route
from src.docintel.signals import measure

FIXTURE_KVB = Path("tests/fixtures/track_a/pdfs/kvb_msme_policy.pdf")
FIXTURE_SCANNED = Path("tests/fixtures/track_a/pdfs/scanned_sample.pdf")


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
        return self._results


def test_quality_gate_checks_all_four_conditions() -> None:
    good_table = [
        OcrResult(
            text="1 | Brass | Haryana | Jagadhari",
            bbox=(0.0, 0.0, 400.0, 200.0),
            confidence=0.95,
            is_table=True,
            cells=[
                ["Sr. No.", "Sector", "State", "Cluster"],
                ["1", "Brass", "Haryana", "Jagadhari"],
                ["2", "Foundry", "Punjab", "Batala"],
                ["3", "Textile", "Haryana", "Panipat"],
            ],
        )
    ]
    ok = quality_gate(good_table)
    assert isinstance(ok, GateResult)
    assert ok.passed is True
    assert ok.failures == []

    # 1. Confidence < 0.85 fails.
    low_conf = [good_table[0].model_copy(update={"confidence": 0.72})]
    r_conf = quality_gate(low_conf)
    assert r_conf.passed is False
    assert any("confidence" in f for f in r_conf.failures)

    # 2. Inconsistent table column counts fail.
    bad_grid = [
        good_table[0].model_copy(
            update={
                "cells": [
                    ["Sr. No.", "Sector", "State", "Cluster"],
                    ["1", "Brass", "Haryana"],
                    ["2", "Foundry", "Punjab", "Batala"],
                ]
            }
        )
    ]
    r_grid = quality_gate(bad_grid)
    assert r_grid.passed is False
    assert any("cell_grid" in f for f in r_grid.failures)

    # 3. Sequence skip (1, 2, 4) or duplicate (1, 2, 2) fails.
    bad_seq = [
        good_table[0].model_copy(
            update={
                "cells": [
                    ["Sr. No.", "Sector", "State", "Cluster"],
                    ["1", "Brass", "Haryana", "Jagadhari"],
                    ["2", "Foundry", "Punjab", "Batala"],
                    ["4", "Textile", "Haryana", "Panipat"],
                ]
            }
        )
    ]
    r_seq = quality_gate(bad_seq)
    assert r_seq.passed is False
    assert any("sequence" in f for f in r_seq.failures)

    # 4. Junk share > 0.25 fails.
    junk = [
        OcrResult(
            text="abc \ufffd\ufffd\ufffd\ufffd\ufffd\ufffd\ufffd\ufffd\ufffd\ufffd",
            bbox=(0.0, 0.0, 100.0, 20.0),
            confidence=0.92,
        )
    ]
    r_junk = quality_gate(junk)
    assert r_junk.passed is False
    assert any("junk" in f for f in r_junk.failures)


def test_cascade_runs_fallback_once_and_escalates_on_double_failure() -> None:
    # Include a recoverable failure (junk ratio > 0.25) so conditional fallback runs once.
    bad_res = [
        OcrResult(
            text="blurry \ufffd\ufffd\ufffd\ufffd\ufffd\ufffd\ufffd\ufffd\ufffd\ufffd",
            bbox=(0.0, 0.0, 100.0, 20.0),
            confidence=0.50,
        )
    ]
    good_res = [
        OcrResult(
            text="clear clause text",
            bbox=(0.0, 0.0, 100.0, 20.0),
            confidence=0.94,
        )
    ]

    primary = _StubEngine("stub-structured", bad_res)
    fallback = _StubEngine("rapidocr", good_res)
    cascade = OcrCascade(primary=primary, fallback=fallback)

    dummy_img = np.zeros((100, 100, 3), dtype=np.uint8)
    result = cascade.run(dummy_img, (0.0, 0.0, 100.0, 100.0))
    out, engine_name = result
    assert out == good_res
    assert engine_name == "rapidocr"
    assert result.gate_passed is True
    assert primary.calls == 1
    assert fallback.calls == 1

    # Both fail -> return non-raising CascadeResult with gate_passed=False and trace failures.
    primary2 = _StubEngine("stub-structured", bad_res)
    fallback2 = _StubEngine("rapidocr", bad_res)
    cascade2 = OcrCascade(primary=primary2, fallback=fallback2)
    result2 = cascade2.run(dummy_img, (0.0, 0.0, 100.0, 100.0))

    assert result2.gate_passed is False
    assert result2.gate_result.passed is False
    assert result2.trace.fell_back is True
    assert result2.trace.primary_failures
    assert result2.trace.fallback_failures
    assert primary2.calls == 1
    assert fallback2.calls == 1


def test_create_cascade_swaps_engines_by_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OCR_BACKEND", raising=False)
    monkeypatch.delenv("OCR_PRIMARY", raising=False)
    default_cascade = create_cascade()
    assert default_cascade.primary.name == "ocria-nano"
    assert default_cascade.fallback.name == "rapidocr"

    rapid_first = create_cascade(ocr_primary="rapidocr")
    assert rapid_first.primary.name == "rapidocr"
    assert rapid_first.fallback.name == "doctr"

    doctr_first = create_cascade(ocr_primary="doctr")
    assert doctr_first.primary.name == "doctr"
    assert doctr_first.fallback.name == "rapidocr"


def test_kvb_page_25_recovers_4x60_table() -> None:
    doc = pymupdf.open(FIXTURE_KVB)
    try:
        page = doc[24]
        sig = measure(page)
        decision = route(sig, page)
        assert len(decision.ocr_regions) == 1
        region = decision.ocr_regions[0]
        img = render(page, dpi=300)
    finally:
        doc.close()

    cascade = OcrCascade(primary=RapidEngine(), fallback=_StubEngine("stub-structured", []))
    results, engine_name = cascade.run(img, region)
    assert engine_name == "rapidocr"
    assert quality_gate(results).passed is True

    table_res = next(r for r in results if r.is_table)
    assert table_res.cells is not None
    assert all(len(row) == 4 for row in table_res.cells)

    data_rows = [row for row in table_res.cells if row[0].strip().isdigit()]
    assert len(data_rows) == 60
    assert data_rows[0] == ["1", "Brass", "Haryana", "Jagadhari"]
    assert data_rows[-1] == ["60", "Textile", "Haryana", "Panipat"]


def test_scanned_sample_recovers_prose_not_table() -> None:
    doc = pymupdf.open(FIXTURE_SCANNED)
    try:
        page = doc[0]
        sig = measure(page)
        decision = route(sig, page)
        region = decision.ocr_regions[0]
        img = render(page, dpi=300)
    finally:
        doc.close()

    cascade = OcrCascade(primary=RapidEngine(), fallback=_StubEngine("stub-structured", []))
    results, engine_name = cascade.run(img, region)
    assert engine_name == "rapidocr"
    assert len(results) > 10
    assert all(not r.is_table for r in results)
    joined = " ".join(r.text for r in results)
    assert "Credit" in joined
    assert "CGTMSE" in joined or "cGTMsE" in joined


def test_quality_gate_fails_on_single_low_confidence_line_despite_high_mean() -> None:
    lines = [
        OcrResult(
            text=f"Clean clause line {i + 1}",
            bbox=(10.0, 20.0 + i * 15.0, 400.0, 32.0 + i * 15.0),
            confidence=0.97,
        )
        for i in range(20)
    ]
    lines.append(
        OcrResult(
            text="Garbled identifier fragment",
            bbox=(10.0, 340.0, 300.0, 355.0),
            confidence=0.55,
        )
    )

    res = quality_gate(lines)
    assert res.mean_confidence >= 0.94
    assert res.checks["confidence"] is False
    assert res.passed is False
    assert len(res.low_confidence_lines) == 1
    assert res.low_confidence_lines[0].text == "Garbled identifier fragment"
    assert res.low_confidence_lines[0].confidence == 0.55
    assert res.low_confidence_lines[0].bbox == (10.0, 340.0, 300.0, 355.0)

    # Low-confidence lines are still reported even if a tolerant max_low_fraction passes.
    res_tolerant = quality_gate(lines, max_low_fraction=0.10)
    assert res_tolerant.passed is True
    assert len(res_tolerant.low_confidence_lines) == 1
    assert res_tolerant.low_confidence_lines[0].text == "Garbled identifier fragment"


def test_quality_gate_flags_ocr_identifier_confusion() -> None:
    confused = [
        OcrResult(
            text="RB1/2025-26/206",
            bbox=(40.0, 80.0, 180.0, 95.0),
            confidence=0.97,
        ),
        OcrResult(
            text="D0R.CRE.REC.30/07-01-005/2026-27",
            bbox=(40.0, 100.0, 260.0, 115.0),
            confidence=0.96,
        ),
    ]
    res = quality_gate(confused)
    assert res.checks["identifier_sanity"] is False
    assert res.passed is False
    assert any("RB1/2025-26/206" in w for w in res.identifier_warnings)
    assert any("D0R" in w for w in res.identifier_warnings)


def test_quality_gate_fails_on_single_low_confidence_cell_in_fifty_cell_stub() -> None:
    headers = ["Sr", "Sector", "State", "Cluster", "Code"]
    cells: list[OcrResult] = []
    for c_idx, h in enumerate(headers):
        cells.append(
            OcrResult(
                text=h,
                bbox=(10.0 + c_idx * 90.0, 20.0, 90.0 + c_idx * 90.0, 34.0),
                confidence=0.97,
            )
        )
    for r_idx in range(1, 10):
        row_vals = [str(r_idx), "Brass", "Haryana", f"Cluster-{r_idx}", f"C{r_idx}"]
        for c_idx, val in enumerate(row_vals):
            # Exactly one cell out of 50 at 0.60; 49 at 0.97.
            conf = 0.60 if (r_idx == 6 and c_idx == 2) else 0.97
            y0 = 20.0 + r_idx * 20.0
            cells.append(
                OcrResult(
                    text=val,
                    bbox=(10.0 + c_idx * 90.0, y0, 90.0 + c_idx * 90.0, y0 + 14.0),
                    confidence=conf,
                )
            )

    assert len(cells) == 50
    stub = _StubEngine("rapidocr", cells)
    empty_fb = _StubEngine("stub-structured", [])
    cascade = OcrCascade(primary=stub, fallback=empty_fb)

    dummy_img = np.zeros((300, 500, 3), dtype=np.uint8)
    result = cascade.run(dummy_img, (0.0, 0.0, 500.0, 300.0))

    assert result.gate_passed is False
    assert result.gate_result.passed is False
    assert any("1/50" in f and "0.600" in f for f in result.trace.primary_failures)
    assembled = assemble_ocr_table(cells)
    assert assembled is not None
    assert assembled.row_count == 10
    assert assembled.col_count == 5
    assert assembled.rows[6][2] is cells[32]
    assert assembled.rows[6][2].confidence == 0.60


def test_doctr_engine_fallback_runs_without_crashing_on_scanned_sample() -> None:
    doc = pymupdf.open(FIXTURE_SCANNED)
    try:
        page = doc[0]
        sig = measure(page)
        decision = route(sig, page)
        region = decision.ocr_regions[0]
        img = render(page, dpi=300)
    finally:
        doc.close()

    cascade = OcrCascade(primary=_StubEngine("rapidocr", []), fallback=DoctrEngine())
    results, engine_name = cascade.run(img, region)
    assert engine_name == "doctr"
    assert len(results) >= 20
    assert quality_gate(results).passed is True

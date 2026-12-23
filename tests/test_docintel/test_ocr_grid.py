"""Tests for Milestone D5: scoped cell-level OCR grid detection & OCR backend switch."""

from __future__ import annotations

import cv2
import numpy as np

from src.docintel.ocr.base import OcrResult
from src.docintel.ocr.cascade import create_cascade
from src.docintel.ocr.grid import (
    COLUMN_DISAGREEMENT_REASON,
    INSUFFICIENT_RESOLUTION_REASON,
    extract_ocr_grid,
)


def _draw_table_image(cols: int, width: int = 400, height: int = 200) -> np.ndarray:
    img = np.full((height, width, 3), 255, dtype=np.uint8)
    step = (width - 40) // cols
    for i in range(cols + 1):
        x = 20 + i * step
        cv2.line(img, (x, 20), (x, height - 20), (0, 0, 0), 2)
    for y in (20, 70, 120, height - 20):
        cv2.line(img, (20, y), (20 + cols * step, y), (0, 0, 0), 2)
    return img


def _make_cells(cols: int, rows: int = 2, width: int = 400) -> list[OcrResult]:
    step = (width - 40) / cols
    out: list[OcrResult] = []
    for r in range(rows):
        y0 = 30.0 + r * 50.0
        for c in range(cols):
            x0 = 25.0 + c * step
            x1 = x0 + step - 10.0
            out.append(
                OcrResult(
                    text=f"R{r}C{c}",
                    bbox=(x0, y0, x1, y0 + 20.0),
                    confidence=0.96,
                )
            )
    return out


def test_dpi_gate_refuses_below_minimum_resolution():
    img = _draw_table_image(cols=4)
    cells = _make_cells(cols=4)
    res = extract_ocr_grid(img, cells, page=25, dpi=100, min_dpi=150)

    assert res.status == "refused"
    assert res.structure_confidence == "none"
    assert res.reason == INSUFFICIENT_RESOLUTION_REASON
    assert res.rows == []
    assert res.fallback_lines == cells


def test_matching_column_counts_accept_grid_and_preserve_bbox_and_page():
    img = _draw_table_image(cols=4)
    cells = _make_cells(cols=4, rows=2)
    res = extract_ocr_grid(img, cells, page=25, dpi=300)

    assert res.status == "extracted"
    assert res.structure_confidence == "high"
    assert res.line_col_count == 4
    assert res.text_col_count == 4
    assert len(res.rows) == 2
    assert all(len(r) == 4 for r in res.rows)
    for row in res.rows:
        for cell in row:
            assert cell.page == 25
            assert len(cell.bbox) == 4
            assert cell.bbox[2] > cell.bbox[0]


def test_disagreeing_column_counts_refuse_grid_with_low_confidence():
    # Image has 4 vertical columns, text clustering has 6 columns (hallucinated split).
    img = _draw_table_image(cols=4)
    cells = _make_cells(cols=6, rows=2)
    res = extract_ocr_grid(img, cells, page=25, dpi=300)

    assert res.status == "fallback_lines"
    assert res.structure_confidence == "low"
    assert res.reason is not None and COLUMN_DISAGREEMENT_REASON in res.reason
    assert res.line_col_count == 4
    assert res.text_col_count == 6
    assert res.rows == []
    assert res.fallback_lines == cells


def test_ocr_backend_rapidocr_env_switch_works(monkeypatch):
    monkeypatch.setenv("OCR_BACKEND", "rapidocr")
    cascade = create_cascade()
    assert cascade.primary.name == "rapidocr"
    assert cascade.fallback.name == "doctr"

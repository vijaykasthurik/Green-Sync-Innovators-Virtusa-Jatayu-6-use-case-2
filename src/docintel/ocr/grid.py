"""Scoped cell-level OCR table grid detection and cell assignment.

Scope (intentionally narrow):
- Grid detection and cell assignment ONLY.
- NOT merged cells, NOT nested tables, NOT rotated tables.

Safety gates:
1. Resolution gate first: below ``min_dpi``, refuse without attempting a grid and
   report ``table_not_extracted: insufficient_resolution``.
2. Two-method column count corroboration: vertical line detection and
   text-alignment clustering MUST agree before a grid is accepted. On
   disagreement, refuse the grid and fall back to plain line text with
   ``structure_confidence="low"``.
3. Every extracted cell preserves its ``bbox`` and ``page`` for quote grounding.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

import cv2
import numpy as np

from src.docintel.ocr.base import OcrResult

DEFAULT_MIN_DPI = 150
INSUFFICIENT_RESOLUTION_REASON = "table_not_extracted: insufficient_resolution"
COLUMN_DISAGREEMENT_REASON = "table_not_extracted: column_count_disagreement"

StructureConfidence = Literal["high", "low", "none"]
GridStatus = Literal["extracted", "fallback_lines", "refused"]


@dataclass(frozen=True)
class GridCell:
    """Single assigned OCR cell preserving exact bbox and page number."""

    row: int
    col: int
    text: str
    confidence: float
    bbox: tuple[float, float, float, float]
    page: int


@dataclass(frozen=True)
class GridExtractionResult:
    """Outcome of gated cell-level OCR grid detection."""

    status: GridStatus
    structure_confidence: StructureConfidence
    page: int
    reason: str | None = None
    line_col_count: int | None = None
    text_col_count: int | None = None
    rows: list[list[GridCell]] = field(default_factory=list)
    fallback_lines: list[OcrResult] = field(default_factory=list)


def detect_column_count_by_lines(img: np.ndarray) -> int | None:
    """Estimate column count by detecting continuous vertical ruling lines."""
    if img is None or img.size == 0:
        return None
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    h, w = gray.shape[:2]
    if h < 20 or w < 20:
        return None

    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    kernel_len = max(15, h // 4)
    vert_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, kernel_len))
    vert_lines = cv2.morphologyEx(binary, cv2.MORPH_OPEN, vert_kernel)

    col_profile = (vert_lines > 0).sum(axis=0)
    active = np.where(col_profile >= max(10, int(h * 0.4)))[0]
    if active.size == 0:
        return None

    # Group contiguous active x-positions into distinct vertical borders.
    xs: list[int] = []
    start = int(active[0])
    prev = int(active[0])
    for x in active[1:]:
        xi = int(x)
        if xi <= prev + 3:
            prev = xi
        else:
            xs.append((start + prev) // 2)
            start = xi
            prev = xi
    xs.append((start + prev) // 2)

    if len(xs) < 2:
        return None
    # N vertical borders define N-1 columns.
    return len(xs) - 1


def _cluster_positions(values: Sequence[float], tol: float) -> list[float]:
    if not values:
        return []
    ordered = sorted(values)
    clusters: list[list[float]] = [[ordered[0]]]
    for v in ordered[1:]:
        if v - clusters[-1][-1] <= tol:
            clusters[-1].append(v)
        else:
            clusters.append([v])
    return [sum(c) / len(c) for c in clusters]


def detect_column_count_by_text_alignment(
    results: Sequence[OcrResult],
    *,
    x_tol: float = 20.0,
) -> tuple[int | None, list[float]]:
    """Estimate column count by clustering left-edges / x-centers of OCR results."""
    if not results:
        return None, []
    centers = [(r.bbox[0] + r.bbox[2]) / 2.0 for r in results]
    centers_clustered = _cluster_positions(centers, tol=x_tol)
    if len(centers_clustered) < 1:
        return None, []
    return len(centers_clustered), centers_clustered


def _group_rows(
    results: Sequence[OcrResult],
    *,
    y_tol: float = 12.0,
) -> list[list[OcrResult]]:
    if not results:
        return []
    ordered = sorted(results, key=lambda r: ((r.bbox[1] + r.bbox[3]) / 2.0, r.bbox[0]))
    rows: list[list[OcrResult]] = [[ordered[0]]]
    row_ys: list[float] = [(ordered[0].bbox[1] + ordered[0].bbox[3]) / 2.0]
    for res in ordered[1:]:
        yc = (res.bbox[1] + res.bbox[3]) / 2.0
        if abs(yc - row_ys[-1]) <= y_tol:
            rows[-1].append(res)
            row_ys[-1] = sum((item.bbox[1] + item.bbox[3]) / 2.0 for item in rows[-1]) / len(
                rows[-1]
            )
        else:
            rows.append([res])
            row_ys.append(yc)
    for row in rows:
        row.sort(key=lambda r: r.bbox[0])
    return rows


def extract_ocr_grid(
    img: np.ndarray,
    results: Sequence[OcrResult],
    *,
    page: int,
    dpi: int,
    min_dpi: int = DEFAULT_MIN_DPI,
    x_tol: float = 20.0,
    y_tol: float = 12.0,
) -> GridExtractionResult:
    """Detect a simple rectangular OCR grid with DPI and two-method column gates."""
    if dpi < min_dpi:
        return GridExtractionResult(
            status="refused",
            structure_confidence="none",
            page=page,
            reason=INSUFFICIENT_RESOLUTION_REASON,
            fallback_lines=list(results),
        )

    line_cols = detect_column_count_by_lines(img)
    text_cols, col_centers = detect_column_count_by_text_alignment(results, x_tol=x_tol)

    if line_cols is None or text_cols is None or line_cols != text_cols or line_cols < 2:
        return GridExtractionResult(
            status="fallback_lines",
            structure_confidence="low",
            page=page,
            reason=(
                f"{COLUMN_DISAGREEMENT_REASON} "
                f"(line_detection={line_cols}, text_alignment={text_cols})"
            ),
            line_col_count=line_cols,
            text_col_count=text_cols,
            fallback_lines=list(results),
        )

    grouped_rows = _group_rows(results, y_tol=y_tol)
    grid_rows: list[list[GridCell]] = []
    for r_idx, row in enumerate(grouped_rows):
        assigned: list[GridCell] = []
        for item in row:
            xc = (item.bbox[0] + item.bbox[2]) / 2.0
            c_idx = min(range(len(col_centers)), key=lambda i: abs(col_centers[i] - xc))
            assigned.append(
                GridCell(
                    row=r_idx,
                    col=c_idx,
                    text=item.text,
                    confidence=item.confidence,
                    bbox=item.bbox,
                    page=page,
                )
            )
        assigned.sort(key=lambda c: c.col)
        grid_rows.append(assigned)

    return GridExtractionResult(
        status="extracted",
        structure_confidence="high",
        page=page,
        line_col_count=line_cols,
        text_col_count=text_cols,
        rows=grid_rows,
    )

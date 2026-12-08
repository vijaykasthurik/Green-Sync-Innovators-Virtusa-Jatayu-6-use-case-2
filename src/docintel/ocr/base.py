from collections import Counter
from dataclasses import dataclass
from typing import Protocol

import cv2
import numpy as np
from pydantic import BaseModel


class OcrResult(BaseModel):
    """Structured OCR output for one recognised text unit (prose line or table cell)."""

    text: str
    bbox: tuple[float, float, float, float]
    confidence: float
    is_table: bool = False
    cells: list[list[str]] | None = None


@dataclass(frozen=True)
class OcrTableStructure:
    """Table grid assembled post-recognition by referencing per-cell OcrResult units."""

    bbox: tuple[float, float, float, float]
    rows: list[list[OcrResult]]

    @property
    def row_count(self) -> int:
        return len(self.rows)

    @property
    def col_count(self) -> int:
        return max((len(r) for r in self.rows), default=0)

    def to_text_grid(self) -> list[list[str]]:
        return [[cell.text for cell in row] for row in self.rows]


def assemble_ocr_table(results: list[OcrResult]) -> OcrTableStructure | None:
    """Reconstruct table grid structure from recognised per-cell OcrResult bboxes."""
    if not results:
        return None

    legacy = next((r for r in results if r.is_table and r.cells), None)
    if legacy is not None and legacy.cells is not None:
        legacy_rows = [
            [OcrResult(text=cell, bbox=legacy.bbox, confidence=legacy.confidence) for cell in row]
            for row in legacy.cells
        ]
        return OcrTableStructure(bbox=legacy.bbox, rows=legacy_rows)

    if len(results) < 6:
        return None

    heights = [max(1.0, r.bbox[3] - r.bbox[1]) for r in results]
    row_tol = max(4.0, float(np.median(heights)) * 0.7)
    ordered = sorted(results, key=lambda r: (r.bbox[1] + r.bbox[3]) / 2.0)

    rows: list[list[OcrResult]] = []
    current_row: list[OcrResult] = []
    current_y: float | None = None

    for res in ordered:
        cy = (res.bbox[1] + res.bbox[3]) / 2.0
        if current_y is None or abs(cy - current_y) <= row_tol:
            current_row.append(res)
            current_y = sum((x.bbox[1] + x.bbox[3]) / 2.0 for x in current_row) / len(current_row)
        else:
            rows.append(sorted(current_row, key=lambda x: x.bbox[0]))
            current_row = [res]
            current_y = cy
    if current_row:
        rows.append(sorted(current_row, key=lambda x: x.bbox[0]))

    if len(rows) < 3:
        return None

    col_counts = Counter(len(row) for row in rows)
    dominant_cols, dominant_rows = col_counts.most_common(1)[0]
    if dominant_cols < 2 or (dominant_rows / len(rows)) < 0.75:
        return None

    table_bbox = (
        min(r.bbox[0] for r in results),
        min(r.bbox[1] for r in results),
        max(r.bbox[2] for r in results),
        max(r.bbox[3] for r in results),
    )
    return OcrTableStructure(bbox=table_bbox, rows=rows)


class OcrEngine(Protocol):
    """Protocol implemented by primary and fallback OCR engines."""

    name: str

    def run(
        self,
        img: np.ndarray,
        region: tuple[float, float, float, float],
    ) -> list[OcrResult]: ...


def extract_region_crop(
    img: np.ndarray,
    region: tuple[float, float, float, float],
    default_dpi: int = 300,
) -> tuple[np.ndarray, float, float]:
    """Slice img to the target PDF-point region and return (rgb_crop, scale_x, scale_y)."""
    rx0, ry0, rx1, ry1 = region
    rw = max(1e-6, rx1 - rx0)
    rh = max(1e-6, ry1 - ry0)
    ih, iw = img.shape[:2]

    # Case 1: pixel-sized synthetic image matching region dimensions.
    if abs(rw - iw) <= 2.0 and abs(rh - ih) <= 2.0 and rx0 <= 2.0 and ry0 <= 2.0:
        crop = img
        sx = iw / rw
        sy = ih / rh
    else:
        default_scale = default_dpi / 72.0
        fits_full_page = (
            rx1 * default_scale <= iw + 2.0
            and ry1 * default_scale <= ih + 2.0
            and (
                (rx0 > 2.0 and (iw / rw) > default_scale * 1.05)
                or (ry0 > 2.0 and (ih / rh) > default_scale * 1.05)
                or (rx0 <= 2.0 and ry0 <= 2.0)
            )
        )
        if fits_full_page:
            x0 = max(0, int(np.floor(rx0 * default_scale)))
            y0 = max(0, int(np.floor(ry0 * default_scale)))
            x1 = min(iw, int(np.ceil(rx1 * default_scale)))
            y1 = min(ih, int(np.ceil(ry1 * default_scale)))
            crop = img[y0:y1, x0:x1]
            sx = default_scale
            sy = default_scale
        else:
            # Image is already pre-cropped to the region at some DPI.
            crop = img
            sx = iw / rw
            sy = ih / rh

    if crop.size == 0:
        crop = img
        sx = iw / rw
        sy = ih / rh

    if crop.ndim == 2:
        crop = cv2.cvtColor(crop, cv2.COLOR_GRAY2RGB)
    elif crop.shape[2] == 4:
        crop = cv2.cvtColor(crop, cv2.COLOR_RGBA2RGB)

    return np.ascontiguousarray(crop), sx, sy

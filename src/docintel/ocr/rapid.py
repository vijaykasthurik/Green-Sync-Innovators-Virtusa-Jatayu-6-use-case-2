from collections import Counter
from functools import lru_cache

import numpy as np
from rapidocr_onnxruntime import RapidOCR

from src.docintel.ocr.base import OcrResult, extract_region_crop


@lru_cache(maxsize=1)
def _get_rapid_ocr() -> RapidOCR:
    return RapidOCR()


class RapidEngine:
    """CPU-light ONNX OCR engine with geometric table grid reconstruction."""

    name: str = "rapidocr"

    def run(
        self,
        img: np.ndarray,
        region: tuple[float, float, float, float],
    ) -> list[OcrResult]:
        crop, sx, sy = extract_region_crop(img, region)
        rx0, ry0, _, _ = region
        raw_res, _ = _get_rapid_ocr()(crop)
        if not raw_res:
            return []

        items: list[tuple[float, float, float, float, str, float]] = []
        for quad, text, conf in raw_res:
            cleaned = str(text).strip()
            if not cleaned:
                continue
            xs = [float(pt[0]) for pt in quad]
            ys = [float(pt[1]) for pt in quad]
            items.append(
                (
                    min(xs),
                    min(ys),
                    max(xs),
                    max(ys),
                    cleaned,
                    float(conf),
                )
            )

        if not items:
            return []

        heights = [y1 - y0 for _, y0, _, y1, _, _ in items]
        row_tol = max(4.0, float(np.median(heights)) * 0.7)
        items.sort(key=lambda it: (it[1] + it[3]) / 2.0)

        rows: list[list[tuple[float, float, float, float, str, float]]] = []
        current_row: list[tuple[float, float, float, float, str, float]] = []
        current_y: float | None = None

        for it in items:
            cy = (it[1] + it[3]) / 2.0
            if current_y is None or abs(cy - current_y) <= row_tol:
                current_row.append(it)
                current_y = sum((x[1] + x[3]) / 2.0 for x in current_row) / len(current_row)
            else:
                rows.append(sorted(current_row, key=lambda x: x[0]))
                current_row = [it]
                current_y = cy
        if current_row:
            rows.append(sorted(current_row, key=lambda x: x[0]))

        # Detect regular multi-column tables purely from row-column geometry,
        # but always emit one OcrResult per recognised unit (cell for tables, line for prose).
        if len(rows) >= 3:
            col_counts = Counter(len(r) for r in rows)
            dominant_cols, dominant_rows = col_counts.most_common(1)[0]
            if dominant_cols >= 2 and (dominant_rows / len(rows)) >= 0.75:
                return [
                    OcrResult(
                        text=cell[4],
                        bbox=(
                            rx0 + cell[0] / sx,
                            ry0 + cell[1] / sy,
                            rx0 + cell[2] / sx,
                            ry0 + cell[3] / sy,
                        ),
                        confidence=cell[5],
                        is_table=False,
                        cells=None,
                    )
                    for row in rows
                    for cell in row
                ]

        results: list[OcrResult] = []
        for row in rows:
            row_text = " ".join(cell[4] for cell in row)
            x0 = min(cell[0] for cell in row)
            y0 = min(cell[1] for cell in row)
            x1 = max(cell[2] for cell in row)
            y1 = max(cell[3] for cell in row)
            row_conf = sum(cell[5] for cell in row) / len(row)
            results.append(
                OcrResult(
                    text=row_text,
                    bbox=(rx0 + x0 / sx, ry0 + y0 / sy, rx0 + x1 / sx, ry0 + y1 / sy),
                    confidence=row_conf,
                    is_table=False,
                    cells=None,
                )
            )
        return results

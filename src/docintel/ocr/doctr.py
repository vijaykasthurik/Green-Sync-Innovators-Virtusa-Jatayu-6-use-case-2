from collections import Counter
from functools import lru_cache

import numpy as np

from src.docintel.ocr.base import OcrResult, extract_region_crop


@lru_cache(maxsize=1)
def _get_doctr_predictor():
    # Ensure torch loads cleanly before any OpenMP conflicts; docTR runs CPU inference via PyTorch.
    from doctr.models import ocr_predictor

    return ocr_predictor(pretrained=True)


class DoctrEngine:
    """PyTorch docTR OCR fallback engine emitting per-line (prose) or per-cell (table) units."""

    name: str = "doctr"

    def run(
        self,
        img: np.ndarray,
        region: tuple[float, float, float, float],
    ) -> list[OcrResult]:
        crop, sx, sy = extract_region_crop(img, region)
        rx0, ry0, _, _ = region
        ch, cw = crop.shape[:2]
        if ch <= 0 or cw <= 0:
            return []

        predictor = _get_doctr_predictor()
        doc_out = predictor([crop])
        if not doc_out.pages:
            return []

        items: list[tuple[float, float, float, float, str, float]] = []
        for block in doc_out.pages[0].blocks:
            for line in block.lines:
                if not line.words:
                    continue
                txt = " ".join(w.value.strip() for w in line.words if w.value.strip())
                if not txt:
                    continue
                confs = [float(w.confidence) for w in line.words]
                line_conf = sum(confs) / len(confs)
                xs = [float(pt[0]) * cw for w in line.words for pt in w.geometry]
                ys = [float(pt[1]) * ch for w in line.words for pt in w.geometry]
                items.append((min(xs), min(ys), max(xs), max(ys), txt, line_conf))

        if not items:
            return []

        heights = [max(1.0, y1 - y0) for _, y0, _, y1, _, _ in items]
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

        # Emit one OcrResult per cell for multi-column tables, else one OcrResult per visual line.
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

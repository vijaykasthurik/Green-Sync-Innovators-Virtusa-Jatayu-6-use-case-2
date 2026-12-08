import os
from functools import lru_cache

import numpy as np
from bs4 import BeautifulSoup

from src.docintel.ocr.base import OcrResult, extract_region_crop


@lru_cache(maxsize=1)
def _get_ppstructure():
    # Import torch before paddleocr on Windows to avoid OpenMP/shm.dll conflicts.
    try:
        import torch  # noqa: F401
    except ImportError:
        pass

    os.environ.setdefault("FLAGS_use_mkldnn", "0")
    from paddleocr import PPStructure

    return PPStructure(show_log=False, lang="en", enable_mkldnn=False)


def _parse_html_table(html: str) -> list[list[str]]:
    soup = BeautifulSoup(html, "lxml")
    rows: list[list[str]] = []
    for tr in soup.find_all("tr"):
        cells = [cell.get_text(" ", strip=True) for cell in tr.find_all(["th", "td"])]
        if cells:
            rows.append(cells)
    return rows


class PaddleEngine:
    """PaddleOCR PP-StructureV3 engine for table-cell and prose extraction."""

    name: str = "paddle-ppstructure-v3"

    def run(
        self,
        img: np.ndarray,
        region: tuple[float, float, float, float],
    ) -> list[OcrResult]:
        crop, sx, sy = extract_region_crop(img, region)
        rx0, ry0, _, _ = region
        engine = _get_ppstructure()
        raw_items = engine(crop)

        results: list[OcrResult] = []
        for item in raw_items or []:
            item_type = item.get("type", "")
            raw_bbox = item.get("bbox") or (0.0, 0.0, float(crop.shape[1]), float(crop.shape[0]))
            pdf_bbox = (
                rx0 + float(raw_bbox[0]) / sx,
                ry0 + float(raw_bbox[1]) / sy,
                rx0 + float(raw_bbox[2]) / sx,
                ry0 + float(raw_bbox[3]) / sy,
            )
            res = item.get("res")

            if item_type == "table" and isinstance(res, dict):
                cells = _parse_html_table(res.get("html", ""))
                cell_entries = [line for line in res.get("cell_bbox", []) if isinstance(line, dict)]
                scores = [
                    float(line["confidence"]) for line in cell_entries if "confidence" in line
                ]
                fallback_conf = sum(scores) / len(scores) if scores else 0.90
                flat_cells = [txt for row in cells for txt in row]

                nrows = max(1, len(cells))
                tx0, ty0, tx1, ty1 = pdf_bbox
                row_h = max(1.0, (ty1 - ty0) / nrows)
                flat_idx = 0

                for r_idx, row in enumerate(cells):
                    ncols = max(1, len(row))
                    col_w = max(1.0, (tx1 - tx0) / ncols)
                    for c_idx, cell_txt in enumerate(row):
                        entry = (
                            cell_entries[flat_idx]
                            if len(cell_entries) == len(flat_cells) and flat_idx < len(cell_entries)
                            else None
                        )
                        flat_idx += 1
                        if not cell_txt.strip():
                            continue
                        cell_conf = (
                            float(entry["confidence"])
                            if entry is not None and "confidence" in entry
                            else fallback_conf
                        )
                        raw_cbox = entry.get("bbox") if entry is not None else None
                        if isinstance(raw_cbox, list | tuple) and len(raw_cbox) >= 4:
                            cbbox = (
                                rx0 + float(raw_cbox[0]) / sx,
                                ry0 + float(raw_cbox[1]) / sy,
                                rx0 + float(raw_cbox[2]) / sx,
                                ry0 + float(raw_cbox[3]) / sy,
                            )
                        else:
                            cbbox = (
                                tx0 + c_idx * col_w,
                                ty0 + r_idx * row_h,
                                tx0 + (c_idx + 1) * col_w,
                                ty0 + (r_idx + 1) * row_h,
                            )
                        results.append(
                            OcrResult(
                                text=cell_txt,
                                bbox=cbbox,
                                confidence=cell_conf,
                                is_table=False,
                                cells=None,
                            )
                        )
            elif isinstance(res, list):
                for line in res:
                    if not isinstance(line, dict):
                        continue
                    txt = str(line.get("text", "")).strip()
                    if not txt:
                        continue
                    conf = float(line.get("confidence", 0.0))
                    tbox = line.get("text_region")
                    if tbox and len(tbox) >= 4:
                        xs = [float(p[0]) for p in tbox]
                        ys = [float(p[1]) for p in tbox]
                        lbbox = (
                            rx0 + min(xs) / sx,
                            ry0 + min(ys) / sy,
                            rx0 + max(xs) / sx,
                            ry0 + max(ys) / sy,
                        )
                    else:
                        lbbox = pdf_bbox
                    results.append(
                        OcrResult(
                            text=txt,
                            bbox=lbbox,
                            confidence=conf,
                            is_table=False,
                            cells=None,
                        )
                    )
        return results

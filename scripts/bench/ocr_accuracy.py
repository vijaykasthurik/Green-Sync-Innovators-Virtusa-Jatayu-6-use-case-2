"""Part 3 OCR Accuracy Benchmark: OCRia-nano vs RapidOCR across L0-L5 degradation ladder.

Standalone benchmark script (never imported by src/).
Freezes configuration from scripts/bench/ocr_accuracy_config.json before execution.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pymupdf
from rapidfuzz.distance import Levenshtein

from src.checks.c1_grounding import ground
from src.contracts.enums import SourceKind
from src.contracts.fragment import TextFragment
from src.docintel.layout import extract_native_fragments_with_styles
from src.docintel.merge import merge_page
from src.docintel.ocr.base import OcrResult, assemble_ocr_table
from src.docintel.ocr.ocria import (
    OCRIA_MODEL_VERSION,
    OCRIA_NANO_SHA256,
    OcriaEngine,
    check_ocria_weights,
)
from src.docintel.ocr.rapid import RapidEngine
from src.docintel.preprocess import render
from src.docintel.router import measure_and_route_document
from src.docintel.segment import segment

CONFIG_PATH = Path(__file__).with_name("ocr_accuracy_config.json")
IMAGES_ROOT = Path("storage/bench/ocr_images")
RESULTS_JSON_PATH = Path("docs/ocr-accuracy-results.json")
REPORT_MD_PATH = Path("docs/ocr-accuracy-report.md")

_NUMERIC_RE = re.compile(r"\d[\d,.\-/]*")
_AMEND_PDF = "tests/fixtures/track_a/pdfs/rbi_msme_amendment_2026.pdf"
_UCB_PDF = "tests/fixtures/track_a/pdfs/rbi_ucb_credit_facilities_2026.pdf"
_MD_PDF = "tests/fixtures/track_a/pdfs/rbi_msme_master_direction_2026.pdf"

# 19 single-page canonical quotes verified against PyMuPDF embedded text of benchmark pages.
CANONICAL_BENCH_QUOTES: list[dict[str, Any]] = [
    {
        "id": "amend-p1-20l",
        "pdf": _AMEND_PDF,
        "page": 1,
        "quote": (
            "Banks are mandated not to accept collateral security in the case "
            "of loans up to ₹20 lakh extended to units in the MSE sector."
        ),
    },
    {
        "id": "amend-p1-pmegp",
        "pdf": _AMEND_PDF,
        "page": 1,
        "quote": (
            "Banks are also advised to extend collateral-free loans up to ₹20 lakh "
            "to all units financed under the Prime Minister Employment Generation "
            "Programme (PMEGP) administered by KVIC."
        ),
    },
    {
        "id": "amend-p1-25l",
        "pdf": _AMEND_PDF,
        "page": 1,
        "quote": (
            "Banks may, on the basis of good track record and financial position "
            "of the MSE units, increase the limit to dispense with the collateral "
            "requirement for loans up to ₹25 lakh as per their internal policy."
        ),
    },
    {
        "id": "amend-p1-cgtmse",
        "pdf": _AMEND_PDF,
        "page": 1,
        "quote": "Banks may avail the benefit of Credit Guarantee Scheme cover, where applicable.",
    },
    {
        "id": "amend-p2-gold",
        "pdf": _AMEND_PDF,
        "page": 2,
        "quote": (
            "However, accepting gold and silver as collateral pledged voluntarily "
            "by borrowers for loans sanctioned by the banks upto the collateral free "
            "limit, will not be construed as a violation of the above mandate"
        ),
    },
    {
        "id": "amend-p2-p65",
        "pdf": _AMEND_PDF,
        "page": 2,
        "quote": "Paragraph 6.5 shall stand deleted.",
    },
    {
        "id": "amend-p2-eff",
        "pdf": _AMEND_PDF,
        "page": 2,
        "quote": (
            "The above amendment shall come into force for all loans to MSE borrowers "
            "sanctioned or renewed on or after April 01, 2026."
        ),
    },
    {
        "id": "ucb-p1-mora1",
        "pdf": _UCB_PDF,
        "page": 1,
        "quote": (
            "Moratorium period in housing loans may be permitted upto the date of "
            "completion of construction, subject to a maximum of 24 months from "
            "the date of first disbursement of the loan."
        ),
    },
    {
        "id": "ucb-p2-mora2",
        "pdf": _UCB_PDF,
        "page": 2,
        "quote": (
            "Moratorium may be allowed only in cases of housing loans extended for "
            "under construction houses."
        ),
    },
    {
        "id": "ucb-p2-mora3",
        "pdf": _UCB_PDF,
        "page": 2,
        "quote": (
            "Consequently, moratorium shall not be allowed in loans for acquisition "
            "of completed houses."
        ),
    },
    {
        "id": "ucb-p2-dep1",
        "pdf": _UCB_PDF,
        "page": 2,
        "quote": (
            "A UCB shall have a Board approved policy on granting credit facilities "
            "against deposits, which shall specify inter alia, the margin required "
            "against such facilities at all times."
        ),
    },
    {
        "id": "ucb-p2-dep2",
        "pdf": _UCB_PDF,
        "page": 2,
        "quote": (
            "A UCB shall not sanction credit facility against fixed deposit / "
            "term deposit receipts of other banks."
        ),
    },
    {
        "id": "md-p3-20pct",
        "pdf": _MD_PDF,
        "page": 3,
        "quote": "20 per cent year-on-year growth in credit to micro and small enterprises",
    },
    {
        "id": "md-p3-10pct",
        "pdf": _MD_PDF,
        "page": 3,
        "quote": "10 per cent annual growth in the number of micro enterprise accounts",
    },
    {
        "id": "md-p4-60pct",
        "pdf": _MD_PDF,
        "page": 4,
        "quote": (
            "60 per cent of total lending to MSE sector as of the corresponding "
            "quarter of the previous year to micro enterprises."
        ),
    },
    {
        "id": "md-p4-20l",
        "pdf": _MD_PDF,
        "page": 4,
        "quote": (
            "Banks are mandated not to accept collateral security in the case "
            "of loans up to ₹20 lakh extended to units in the MSE sector."
        ),
    },
    {
        "id": "md-p4-25l",
        "pdf": _MD_PDF,
        "page": 4,
        "quote": (
            "Banks may, on the basis of good track record and financial position "
            "of the MSE units, increase the limit to dispense with the collateral "
            "requirement for loans up to ₹25 lakh as per their internal policy."
        ),
    },
    {
        "id": "md-p7-norm",
        "pdf": _MD_PDF,
        "page": 7,
        "quote": (
            "Banks shall, within the Board approved sanction time norms, convey to the "
            "MSME borrowers in writing the main reason/reasons which, in the opinion "
            "of the bank after due consideration, have led to rejection of the loan "
            "applications."
        ),
    },
    {
        "id": "md-p7-pmis",
        "pdf": _MD_PDF,
        "page": 7,
        "quote": (
            "Banks shall implement a system-driven comprehensive performance "
            "management information system (MIS) at branches and supervisory levels "
            "(region, zone, head office)."
        ),
    },
]


def load_config(config_path: Path = CONFIG_PATH) -> dict[str, Any]:
    return json.loads(config_path.read_text(encoding="utf-8"))


def _group_visual_lines(units: list[tuple[str, tuple[float, float, float, float]]]) -> list[str]:
    """Group (text, bbox) items into visual reading-order lines symmetrically."""
    cleaned = [(t.strip(), b) for t, b in units if t and t.strip()]
    if not cleaned:
        return []
    heights = [max(1.0, b[3] - b[1]) for _, b in cleaned]
    row_tol = max(4.0, float(np.median(heights)) * 0.7)
    ordered = sorted(cleaned, key=lambda it: (it[1][1] + it[1][3]) / 2.0)

    rows: list[list[tuple[str, tuple[float, float, float, float]]]] = []
    cur: list[tuple[str, tuple[float, float, float, float]]] = []
    cur_y: float | None = None
    for item in ordered:
        cy = (item[1][1] + item[1][3]) / 2.0
        if cur_y is None or abs(cy - cur_y) <= row_tol:
            cur.append(item)
            cur_y = sum((x[1][1] + x[1][3]) / 2.0 for x in cur) / len(cur)
        else:
            rows.append(sorted(cur, key=lambda x: x[1][0]))
            cur = [item]
            cur_y = cy
    if cur:
        rows.append(sorted(cur, key=lambda x: x[1][0]))
    return [" ".join(cell[0] for cell in r) for r in rows]


def extract_ground_truth(page_spec: dict[str, Any]) -> dict[str, Any]:
    """Extract PyMuPDF ground-truth text, numbers, currency counts, lines, and tables."""
    pdf_path = Path(page_spec["pdf"])
    pno = int(page_spec["page"])
    doc = pymupdf.open(str(pdf_path))
    try:
        page = doc[pno - 1]
        rect = page.rect
        raw_text = page.get_text("text") or ""
        native_frags, _ = extract_native_fragments_with_styles(page)
        gt_lines = _group_visual_lines([(f.text, f.bbox) for f in native_frags])
        if not gt_lines and raw_text.strip():
            gt_lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]

        is_scanned_table = pdf_path.name == "kvb_msme_policy.pdf" and pno == 25
        if is_scanned_table:
            _, decs = measure_and_route_document(doc)
            ocr_region = decs[pno - 1].ocr_regions[0]
            gt_tables = [{"rows": 61, "cols": 4, "cells": 244, "source": "known_cluster_annexure"}]
        else:
            ocr_region = (float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1))
            gt_tables = []
            try:
                for tbl in page.find_tables().tables:
                    gt_tables.append(
                        {
                            "rows": int(tbl.row_count),
                            "cols": int(tbl.col_count),
                            "cells": int(tbl.row_count * tbl.col_count),
                            "source": "pymupdf_find_tables",
                        }
                    )
            except Exception:
                pass
    finally:
        doc.close()

    gt_joined = " ".join(gt_lines) if gt_lines else " ".join(raw_text.split())
    return {
        "slug": page_spec["slug"],
        "pdf": page_spec["pdf"],
        "page": pno,
        "stratum": page_spec["stratum"],
        "is_scanned_embedded_table": is_scanned_table,
        "ocr_region": list(ocr_region),
        "raw_embedded_text": raw_text,
        "gt_text": " ".join(gt_joined.split()),
        "gt_lines": gt_lines,
        "gt_line_count": len(gt_lines),
        "gt_num_tokens": sorted(set(_NUMERIC_RE.findall(raw_text))),
        "gt_rupee_count": raw_text.count("₹"),
        "gt_tables": gt_tables,
    }


def _apply_jpeg(rgb: np.ndarray, quality: int) -> np.ndarray:
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    ok, enc = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
    if not ok:
        raise RuntimeError("JPEG encode failed")
    dec = cv2.imdecode(enc, cv2.IMREAD_COLOR)
    if dec is None:
        raise RuntimeError("JPEG decode failed")
    return cv2.cvtColor(dec, cv2.COLOR_BGR2RGB)


def _rotate_image(rgb: np.ndarray, angle_deg: float) -> np.ndarray:
    h, w = rgb.shape[:2]
    mat = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), float(angle_deg), 1.0)
    return cv2.warpAffine(
        rgb,
        mat,
        (w, h),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(255, 255, 255),
    )


def _encode_image_bytes(rgb: np.ndarray, fmt: str, jpeg_quality: int | None) -> bytes:
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    if fmt == "jpg":
        ok, buf = cv2.imencode(
            ".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), int(jpeg_quality or 60)]
        )
    else:
        ok, buf = cv2.imencode(".png", bgr)
    if not ok:
        raise RuntimeError(f"Failed encoding image format={fmt}")
    return buf.tobytes()


def generate_degraded_levels_for_page(
    pdf_path: str | Path,
    page_num: int,
    *,
    levels: list[dict[str, Any]],
    seed: int,
    page_index: int,
) -> dict[str, tuple[np.ndarray, bytes, str]]:
    """Deterministically generate L0-L5 RGB arrays and encoded bytes for one page."""
    doc = pymupdf.open(str(pdf_path))
    try:
        pg = doc[page_num - 1]
        base_by_dpi: dict[int, np.ndarray] = {}
        for lv in levels:
            d = int(lv["dpi"])
            if d not in base_by_dpi:
                base_by_dpi[d] = render(pg, dpi=d)
    finally:
        doc.close()

    outputs: dict[str, tuple[np.ndarray, bytes, str]] = {}
    l2_base: np.ndarray | None = None
    l3_base: np.ndarray | None = None
    l4_base: np.ndarray | None = None

    for lv_idx, lv in enumerate(levels):
        lid = lv["id"]
        dpi = int(lv["dpi"])
        fmt = str(lv["format"])
        q = lv.get("jpeg_quality")
        rot = float(lv.get("rotation_deg", 0.0))
        sigma = float(lv.get("gaussian_sigma", 0.0))
        contrast = float(lv.get("contrast", 1.0))
        brightness = float(lv.get("brightness", 0.0))

        if lid in ("L0", "L1"):
            img = base_by_dpi[dpi].copy()
            enc_fmt = fmt
        elif lid == "L2":
            img = _apply_jpeg(base_by_dpi[dpi], int(q or 60))
            l2_base = img
            enc_fmt = "jpg"
        elif lid == "L3":
            src = l2_base if l2_base is not None else _apply_jpeg(base_by_dpi[dpi], int(q or 60))
            img = _rotate_image(src, rot)
            l3_base = img
            enc_fmt = "png"
        elif lid == "L4":
            src = l3_base if l3_base is not None else _rotate_image(
                _apply_jpeg(base_by_dpi[dpi], int(q or 60)), rot
            )
            rng = np.random.default_rng(int(seed) + page_index * 100 + lv_idx)
            noise = rng.normal(0.0, sigma, size=src.shape)
            img = np.clip(src.astype(np.float32) + noise, 0.0, 255.0).astype(np.uint8)
            l4_base = img
            enc_fmt = "png"
        elif lid == "L5":
            src = l4_base
            if src is None:
                base_l3 = _rotate_image(_apply_jpeg(base_by_dpi[dpi], int(q or 60)), rot)
                rng = np.random.default_rng(int(seed) + page_index * 100 + (lv_idx - 1))
                src = np.clip(
                    base_l3.astype(np.float32) + rng.normal(0.0, sigma, size=base_l3.shape),
                    0.0,
                    255.0,
                ).astype(np.uint8)
            img = np.clip(src.astype(np.float32) * contrast + brightness, 0.0, 255.0).astype(
                np.uint8
            )
            enc_fmt = "png"
        else:
            raise ValueError(f"Unknown level {lid!r}")

        raw_bytes = _encode_image_bytes(img, enc_fmt, int(q) if q else None)
        outputs[lid] = (img, raw_bytes, enc_fmt)
    return outputs


def _evaluate_ocr_output(
    ocr_results: list[OcrResult],
    gt: dict[str, Any],
    *,
    engine_name: str,
) -> dict[str, Any]:
    pred_lines = _group_visual_lines([(r.text, r.bbox) for r in ocr_results])
    pred_text = " ".join(" ".join(pred_lines).split())
    pred_raw_nl = "\n".join(pred_lines)

    gt_text = gt["gt_text"]
    gt_tokens = gt_text.split()
    pred_tokens = pred_text.split()

    cer = Levenshtein.distance(gt_text, pred_text) / max(1, len(gt_text))
    wer = Levenshtein.distance(gt_tokens, pred_tokens) / max(1, len(gt_tokens))

    gt_nums = set(gt["gt_num_tokens"])
    pred_nums = set(_NUMERIC_RE.findall(pred_raw_nl))
    num_hits = len(gt_nums & pred_nums)
    num_acc = (num_hits / len(gt_nums)) if gt_nums else None

    gt_rupees = int(gt["gt_rupee_count"])
    pred_rupees = pred_raw_nl.count("₹")
    rupee_recall = (min(pred_rupees, gt_rupees) / gt_rupees) if gt_rupees > 0 else None

    gt_line_count = int(gt["gt_line_count"])
    pred_line_count = len(pred_lines)
    line_ret = (pred_line_count / gt_line_count) if gt_line_count > 0 else None

    tbl = assemble_ocr_table(ocr_results)
    tbl_shape = [int(tbl.row_count), int(tbl.col_count)] if tbl is not None else None

    frags = [
        TextFragment(
            text=r.text,
            page=int(gt["page"]),
            bbox=r.bbox,
            source=SourceKind.OCR,
            confidence=min(1.0, max(0.0, float(r.confidence))),
            ocr_engine=engine_name,
            block_index=i,
        )
        for i, r in enumerate(ocr_results)
    ]
    merged = merge_page([], frags)
    reg = segment(merged, document_id=f"{gt['slug']}-p{gt['page']}-{engine_name}")

    quote_checks = []
    for qinfo in CANONICAL_BENCH_QUOTES:
        if qinfo["pdf"] == gt["pdf"] and int(qinfo["page"]) == int(gt["page"]):
            q = qinfo["quote"]
            fq_hits = len(reg.find_quote(q))
            g_res = ground(q, reg)
            quote_checks.append(
                {
                    "id": qinfo["id"],
                    "find_quote_hits": fq_hits,
                    "grounded": bool(g_res.grounded),
                    "reason": g_res.reason,
                }
            )

    return {
        "pred_line_count": pred_line_count,
        "pred_rupee_count": pred_rupees,
        "pred_num_token_count": len(pred_nums),
        "num_hits": num_hits,
        "gt_num_count": len(gt_nums),
        "m1_cer": round(cer, 6),
        "m2_wer": round(wer, 6),
        "m3_numeric_acc": round(num_acc, 6) if num_acc is not None else None,
        "m4_currency_recall": round(rupee_recall, 6) if rupee_recall is not None else None,
        "m7_line_retention": round(line_ret, 6) if line_ret is not None else None,
        "m6_assembled_table": tbl_shape,
        "quote_checks": quote_checks,
    }


def aggregate_metrics(
    records: list[dict[str, Any]],
    gt_by_key: dict[tuple[str, int], dict[str, Any]],
    levels: list[dict[str, Any]],
    engines: list[str],
) -> dict[str, Any]:
    """Compute M1-M7 and timing aggregates per engine and level, plus §3.7 verdict."""
    by_level_engine: dict[str, dict[str, dict[str, Any]]] = {}
    for lv in levels:
        lid = lv["id"]
        by_level_engine[lid] = {}
        for eng in engines:
            rows = [r for r in records if r["level"] == lid and r["engine"] == eng]
            embed_rows = [
                r
                for r in rows
                if not gt_by_key[(r["pdf"], int(r["page"]))]["is_scanned_embedded_table"]
            ]

            tot_gt_chars = sum(
                len(gt_by_key[(r["pdf"], int(r["page"]))]["gt_text"]) for r in embed_rows
            )
            tot_char_ed = sum(
                round(
                    r["metrics"]["m1_cer"]
                    * len(gt_by_key[(r["pdf"], int(r["page"]))]["gt_text"])
                )
                for r in embed_rows
            )
            tot_gt_words = sum(
                len(gt_by_key[(r["pdf"], int(r["page"]))]["gt_text"].split()) for r in embed_rows
            )
            tot_word_ed = sum(
                round(
                    r["metrics"]["m2_wer"]
                    * len(gt_by_key[(r["pdf"], int(r["page"]))]["gt_text"].split())
                )
                for r in embed_rows
            )
            tot_num_hits = sum(r["metrics"]["num_hits"] for r in embed_rows)
            tot_num_gt = sum(r["metrics"]["gt_num_count"] for r in embed_rows)

            tot_rupee_gt = sum(
                gt_by_key[(r["pdf"], int(r["page"]))]["gt_rupee_count"] for r in embed_rows
            )
            tot_rupee_matched = sum(
                min(
                    r["metrics"]["pred_rupee_count"],
                    gt_by_key[(r["pdf"], int(r["page"]))]["gt_rupee_count"],
                )
                for r in embed_rows
            )
            tot_lines_in = sum(
                gt_by_key[(r["pdf"], int(r["page"]))]["gt_line_count"] for r in embed_rows
            )
            tot_lines_out = sum(r["metrics"]["pred_line_count"] for r in embed_rows)

            all_q = [qc for r in rows for qc in r["metrics"]["quote_checks"]]
            q_grounded = sum(1 for qc in all_q if qc["grounded"])
            q_fq = sum(1 for qc in all_q if qc["find_quote_hits"] > 0)

            tbl_rows = [
                r for r in rows if gt_by_key[(r["pdf"], int(r["page"]))]["stratum"] == "table_heavy"
            ]
            kvb_row = next(
                (r for r in tbl_rows if r["slug"] == "kvb_policy" and int(r["page"]) == 25),
                None,
            )
            native_tbl_detected = sum(
                1
                for r in tbl_rows
                if not gt_by_key[(r["pdf"], int(r["page"]))]["is_scanned_embedded_table"]
                and r["metrics"]["m6_assembled_table"] is not None
            )
            native_tbl_total = sum(
                1
                for r in tbl_rows
                if not gt_by_key[(r["pdf"], int(r["page"]))]["is_scanned_embedded_table"]
            )

            times_ms = [float(r["elapsed_ms"]) for r in rows]
            by_level_engine[lid][eng] = {
                "pages_evaluated": len(rows),
                "embedded_gt_pages": len(embed_rows),
                "m1_cer_weighted": round(tot_char_ed / max(1, tot_gt_chars), 4),
                "m1_cer_mean": round(
                    statistics.mean(r["metrics"]["m1_cer"] for r in embed_rows), 4
                ),
                "m2_wer_weighted": round(tot_word_ed / max(1, tot_gt_words), 4),
                "m2_wer_mean": round(
                    statistics.mean(r["metrics"]["m2_wer"] for r in embed_rows), 4
                ),
                "m3_numeric_acc": round(tot_num_hits / max(1, tot_num_gt), 4),
                "m3_hits": tot_num_hits,
                "m3_gt_total": tot_num_gt,
                "m4_currency_recall": round(tot_rupee_matched / max(1, tot_rupee_gt), 4),
                "m4_matched": tot_rupee_matched,
                "m4_gt_total": tot_rupee_gt,
                "m5_c1_grounding_rate": round(q_grounded / max(1, len(all_q)), 4),
                "m5_grounded": q_grounded,
                "m5_find_quote": q_fq,
                "m5_total_quotes": len(all_q),
                "m6_kvb_p25_shape": kvb_row["metrics"]["m6_assembled_table"] if kvb_row else None,
                "m6_native_tables_detected": native_tbl_detected,
                "m6_native_tables_total": native_tbl_total,
                "m7_line_retention": round(tot_lines_out / max(1, tot_lines_in), 4),
                "m7_lines_out": tot_lines_out,
                "m7_lines_in": tot_lines_in,
                "speed_ms_median": round(statistics.median(times_ms), 2) if times_ms else 0.0,
                "speed_ms_max": round(max(times_ms), 2) if times_ms else 0.0,
            }

    # §3.7 Decision Rule
    checks: list[dict[str, Any]] = []
    passed_all = True
    for lid in ("L0", "L1", "L2"):
        om3 = by_level_engine[lid]["ocria-nano"]["m3_numeric_acc"]
        rm3 = by_level_engine[lid]["rapidocr"]["m3_numeric_acc"]
        ok_m3 = om3 >= rm3
        om4 = by_level_engine[lid]["ocria-nano"]["m4_currency_recall"]
        rm4 = by_level_engine[lid]["rapidocr"]["m4_currency_recall"]
        ok_m4 = om4 >= rm4
        checks.append(
            {
                "level": lid,
                "rule": "M3(ocria) >= M3(rapid)",
                "ocria": om3,
                "rapid": rm3,
                "pass": ok_m3,
            }
        )
        checks.append(
            {
                "level": lid,
                "rule": "M4(ocria) >= M4(rapid)",
                "ocria": om4,
                "rapid": rm4,
                "pass": ok_m4,
            }
        )
        if not (ok_m3 and ok_m4):
            passed_all = False

    for lid in ("L3", "L4", "L5"):
        om3 = by_level_engine[lid]["ocria-nano"]["m3_numeric_acc"]
        rm3 = by_level_engine[lid]["rapidocr"]["m3_numeric_acc"]
        diff = round(om3 - rm3, 4)
        ok_drop = diff >= -0.10
        checks.append(
            {
                "level": lid,
                "rule": "M3(ocria) >= M3(rapid) - 0.10",
                "ocria": om3,
                "rapid": rm3,
                "delta": diff,
                "pass": ok_drop,
            }
        )
        if not ok_drop:
            passed_all = False

    verdict = "KEEP_OCRIA_NANO_DEFAULT" if passed_all else "ESCALATE_TO_LEAD"
    return {"by_level_engine": by_level_engine, "decision": {"verdict": verdict, "checks": checks}}


def render_markdown_report(
    config: dict[str, Any],
    gt_list: list[dict[str, Any]],
    agg: dict[str, Any],
    *,
    total_wall_s: float,
) -> str:
    ble = agg["by_level_engine"]
    dec = agg["decision"]
    levels = [lv["id"] for lv in config["levels"]]

    lines: list[str] = [
        "# OCR Accuracy Benchmark Report — OCRia-nano vs RapidOCR (`L0`–`L5`)",
        "",
        f"**Date:** {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}  ",
        f"**Total Benchmark Runtime:** {total_wall_s:.2f} s ({total_wall_s / 60:.1f} min)  ",
        f"**Verdict (§3.7 Decision Rule):** **`{dec['verdict']}`**",
        "",
        "---",
        "",
        "## 1. Frozen Configuration (Committed Before Run per §3.5)",
        "- **Config file:** `scripts/bench/ocr_accuracy_config.json`",
        f"- **Seed:** `{config['seed']}`",
        f"- **Preprocessing:** `{config['preprocessing']}`",
        "- **Engines:**",
        (
            f"  - `ocria-nano`: `OcriaEngine(dpi={config['ocria_internal_pdf_dpi']})`, "
            f"`liteparse==2.23.4`, `ocria-nano@{OCRIA_MODEL_VERSION}` "
            f"(pinned `OCRIA_NANO_SHA256`, 21 files verified; "
            f"`manifest.json` `{OCRIA_NANO_SHA256['manifest.json'][:16]}...`)"
        ),
        "  - `rapidocr`: `RapidEngine()`, `rapidocr-onnxruntime==1.4.4`, `onnxruntime==1.32.0`",
        (
            "- **KVB p25 OCR region:** Track A router region `decision.ocr_regions[0]` "
            "(excluding native chrome banner); all 39 remaining pages use full page `page.rect`."
        ),
        "- **Levels:**",
    ]
    for lv in config["levels"]:
        lines.append(f"  - `{lv['id']}`: {lv['description']}")

    lines.extend(
        [
            "",
            "## 2. Stratified 40-Page Corpus",
            "",
            (
                "| # | Stratum | PDF | Page | Embedded Chars | `₹` | Num Tokens | GT Lines |"
            ),
            "|---:|---|---|---:|---:|---:|---:|---:|",
        ]
    )
    for idx, gt in enumerate(gt_list, 1):
        note = (
            " *(scanned table p25; M6 grid 61×4)*"
            if gt["is_scanned_embedded_table"]
            else ""
        )
        lines.append(
            f"| {idx} | {gt['stratum']} | `{Path(gt['pdf']).name}` | {gt['page']}{note} | "
            f"{len(gt['gt_text'])} | {gt['gt_rupee_count']} | "
            f"{len(gt['gt_num_tokens'])} | {gt['gt_line_count']} |"
        )

    lines.extend(
        [
            "",
            "## 3. M3 — Numeric Token Accuracy (Headline Metric, Order-Independent)",
            "",
            "| Level | `ocria-nano` | `rapidocr` | Delta (`ocria - rapid`) |",
            "|---|---:|---:|---:|",
        ]
    )
    for lid in levels:
        om = ble[lid]["ocria-nano"]
        rm = ble[lid]["rapidocr"]
        o = om["m3_numeric_acc"]
        r = rm["m3_numeric_acc"]
        lines.append(
            f"| {lid} | {o:.4f} ({om['m3_hits']}/{om['m3_gt_total']}) | "
            f"{r:.4f} ({rm['m3_hits']}/{rm['m3_gt_total']}) | {o - r:+.4f} |"
        )

    lines.extend(
        [
            "",
            "## 4. M4 — Currency Symbol (`₹`) Recall",
            "",
            "| Level | `ocria-nano` | `rapidocr` | Delta (`ocria - rapid`) |",
            "|---|---:|---:|---:|",
        ]
    )
    for lid in levels:
        om = ble[lid]["ocria-nano"]
        rm = ble[lid]["rapidocr"]
        o = om["m4_currency_recall"]
        r = rm["m4_currency_recall"]
        lines.append(
            f"| {lid} | {o:.4f} ({om['m4_matched']}/{om['m4_gt_total']}) | "
            f"{r:.4f} ({rm['m4_matched']}/{rm['m4_gt_total']}) | {o - r:+.4f} |"
        )

    lines.extend(
        [
            "",
            "## 5. M5, M6, M7 — Grounding Rate, Table Recovery, and Line Retention",
            "",
            "### M5 — C1 Grounding Rate (19 Canonical Quotes across Corpus Pages)",
            (
                "| Level | `ocria-nano` C1 Grounded (`find_quote`) | "
                "`rapidocr` C1 Grounded (`find_quote`) |"
            ),
            "|---|---|---|",
        ]
    )
    for lid in levels:
        om = ble[lid]["ocria-nano"]
        rm = ble[lid]["rapidocr"]
        lines.append(
            f"| {lid} | {om['m5_c1_grounding_rate']:.4f} "
            f"({om['m5_grounded']}/{om['m5_total_quotes']}, fq={om['m5_find_quote']}) | "
            f"{rm['m5_c1_grounding_rate']:.4f} "
            f"({rm['m5_grounded']}/{rm['m5_total_quotes']}, fq={rm['m5_find_quote']}) |"
        )

    lines.extend(
        [
            "",
            "### M6 — Table Cell Recovery (KVB p25 & 9 Born-Digital Table Pages)",
            (
                "| Level | `ocria-nano` KVB p25 (Rows×Cols) | `rapidocr` KVB p25 (Rows×Cols) | "
                "`ocria-nano` Native Tables | `rapidocr` Native Tables |"
            ),
            "|---|---|---|---:|---:|",
        ]
    )
    for lid in levels:
        om = ble[lid]["ocria-nano"]
        rm = ble[lid]["rapidocr"]
        lines.append(
            f"| {lid} | {om['m6_kvb_p25_shape']} | {rm['m6_kvb_p25_shape']} | "
            f"{om['m6_native_tables_detected']}/{om['m6_native_tables_total']} | "
            f"{rm['m6_native_tables_detected']}/{rm['m6_native_tables_total']} |"
        )

    lines.extend(
        [
            "",
            "### M7 — Line Retention (`lines_out / lines_in`)",
            "| Level | `ocria-nano` | `rapidocr` |",
            "|---|---:|---:|",
        ]
    )
    for lid in levels:
        om = ble[lid]["ocria-nano"]
        rm = ble[lid]["rapidocr"]
        lines.append(
            f"| {lid} | {om['m7_line_retention']:.4f} "
            f"({om['m7_lines_out']}/{om['m7_lines_in']}) | "
            f"{rm['m7_line_retention']:.4f} "
            f"({rm['m7_lines_out']}/{rm['m7_lines_in']}) |"
        )

    lines.extend(
        [
            "",
            "## 6. M1 & M2 — CER and WER (Reading-Order Caveat Attached)",
            (
                "> **Reading-order caveat:** M1 (CER) and M2 (WER) are reading-order sensitive. "
                "Where an OCR engine emits multi-column or header blocks in a different "
                "vertical/horizontal grouping order than PyMuPDF's embedded stream, CER and WER "
                "inflate even when every token is exact. Treat M3–M7 above as decisive."
            ),
            "",
            (
                "| Level | `ocria-nano` M1 CER (Weighted) | `rapidocr` M1 CER (Weighted) | "
                "`ocria-nano` M2 WER (Weighted) | `rapidocr` M2 WER (Weighted) |"
            ),
            "|---|---:|---:|---:|---:|",
        ]
    )
    for lid in levels:
        om = ble[lid]["ocria-nano"]
        rm = ble[lid]["rapidocr"]
        lines.append(
            f"| {lid} | {om['m1_cer_weighted']:.4f} | {rm['m1_cer_weighted']:.4f} | "
            f"{om['m2_wer_weighted']:.4f} | {rm['m2_wer_weighted']:.4f} |"
        )

    lines.extend(
        [
            "",
            "## 7. Speed Table (ms/page across 40 Pages per Level)",
            "",
            (
                "| Level | `ocria-nano` Median (ms/p) | `ocria-nano` Max (ms/p) | "
                "`rapidocr` Median (ms/p) | `rapidocr` Max (ms/p) |"
            ),
            "|---|---:|---:|---:|---:|",
        ]
    )
    for lid in levels:
        om = ble[lid]["ocria-nano"]
        rm = ble[lid]["rapidocr"]
        lines.append(
            f"| {lid} | {om['speed_ms_median']:.1f} | {om['speed_ms_max']:.1f} | "
            f"{rm['speed_ms_median']:.1f} | {rm['speed_ms_max']:.1f} |"
        )

    lines.extend(
        [
            "",
            "## 8. Pre-Registered §3.7 Decision Rule Verdict",
            "",
            f"**Verdict:** **`{dec['verdict']}`**",
            "",
            "| Level | Rule | `ocria-nano` | `rapidocr` | Pass |",
            "|---|---|---:|---:|---|",
        ]
    )
    for chk in dec["checks"]:
        status = "PASS" if chk["pass"] else "FAIL"
        lines.append(
            f"| {chk['level']} | {chk['rule']} | {chk['ocria']:.4f} | "
            f"{chk['rapid']:.4f} | {status} |"
        )

    lines.extend(
        [
            "",
            "## 9. What This Does Not Prove",
            "",
            "These are SIMULATED degradations of born-digital pages, not real scans.",
            "L3-L5 approximate skew, noise and photocopy loss; they do not reproduce",
            "generational photocopy artefacts, bleed-through, handwriting, stamps or",
            "staple shadows. Real degraded RBI circulars remain the outstanding item.",
            "",
            "## 10. Unexpected Findings During Integration & Benchmarking",
            (
                "- `test_stage4_seam.py`, `test_stage5_review_gates.py`, and "
                "`test_events_and_inspector.py` previously asserted broken `rapidocr`/`doctr` "
                "outputs or hardcoded `OCR (rapidocr)` on default settings; flipping the "
                "default exposed those test assumptions cleanly (resolved via "
                "`OCR_BACKEND=rapidocr` on the synthetic-failure tests and dynamic provenance "
                "assertion in `test_events_and_inspector.py`)."
            ),
            (
                "- `kvb_msme_policy.pdf` page 25 is a raster table embedded on an otherwise "
                "born-digital page (only 3 chrome lines exist in PyMuPDF's embedded layer), so "
                "M1–M4/M7 are computed over the 39 full embedded-text pages while KVB p25 is "
                "evaluated directly in M6 (`61×4` reference grid)."
            ),
            (
                "- `OcrCascade._run_engine()` currently checks `OcrCache` before calling "
                "`engine.run()`; in a multi-run environment where weights were removed after an "
                "earlier run, `OcrCache` must be isolated (`OCR_CACHE_DIR`) or cleared to "
                "trigger live fallback."
            ),
        ]
    )
    return "\n".join(lines) + "\n"


def run_benchmark(config_path: Path = CONFIG_PATH) -> dict[str, Any]:
    config = load_config(config_path)
    avail = check_ocria_weights()
    if not avail.available:
        raise RuntimeError(
            f"Cannot run accuracy benchmark without ocria-nano weights: {avail.reason}"
        )

    pages = config["pages"]
    levels = config["levels"]
    seed = int(config["seed"])

    gt_list = [extract_ground_truth(p) for p in pages]
    gt_by_key = {(g["pdf"], int(g["page"])): g for g in gt_list}

    ocria_engine = OcriaEngine(dpi=int(config["ocria_internal_pdf_dpi"]))
    rapid_engine = RapidEngine()
    engines_map = {"ocria-nano": ocria_engine, "rapidocr": rapid_engine}

    records: list[dict[str, Any]] = []
    t_bench_start = time.perf_counter()

    for page_idx, gt in enumerate(gt_list):
        rendered = generate_degraded_levels_for_page(
            gt["pdf"],
            int(gt["page"]),
            levels=levels,
            seed=seed,
            page_index=page_idx,
        )
        region = tuple(float(v) for v in gt["ocr_region"])
        for lv in levels:
            lid = lv["id"]
            img, raw_bytes, ext = rendered[lid]
            img_dir = IMAGES_ROOT / lid
            img_dir.mkdir(parents=True, exist_ok=True)
            img_file = img_dir / f"{gt['slug']}_p{gt['page']}.{ext}"
            img_file.write_bytes(raw_bytes)
            img_sha = hashlib.sha256(raw_bytes).hexdigest()

            for eng_name, eng in engines_map.items():
                t0 = time.perf_counter()
                ocr_res = eng.run(img, region)
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                metrics = _evaluate_ocr_output(ocr_res, gt, engine_name=eng_name)
                records.append(
                    {
                        "stratum": gt["stratum"],
                        "slug": gt["slug"],
                        "pdf": gt["pdf"],
                        "page": int(gt["page"]),
                        "level": lid,
                        "engine": eng_name,
                        "image_sha256": img_sha,
                        "elapsed_ms": round(elapsed_ms, 2),
                        "ocr_unit_count": len(ocr_res),
                        "metrics": metrics,
                    }
                )
        print(
            f"[{page_idx + 1:2d}/{len(gt_list)}] {gt['slug']} p{gt['page']} "
            f"({gt['stratum']}) complete",
            flush=True,
        )

    total_wall_s = round(time.perf_counter() - t_bench_start, 2)
    agg = aggregate_metrics(records, gt_by_key, levels, ["ocria-nano", "rapidocr"])
    payload = {
        "config": config,
        "total_wall_seconds": total_wall_s,
        "ground_truth_summary": [
            {
                "stratum": g["stratum"],
                "slug": g["slug"],
                "pdf": g["pdf"],
                "page": g["page"],
                "is_scanned_embedded_table": g["is_scanned_embedded_table"],
                "gt_char_len": len(g["gt_text"]),
                "gt_line_count": g["gt_line_count"],
                "gt_num_count": len(g["gt_num_tokens"]),
                "gt_rupee_count": g["gt_rupee_count"],
                "gt_tables": g["gt_tables"],
            }
            for g in gt_list
        ],
        "aggregates": agg,
        "records": records,
    }

    RESULTS_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_JSON_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    md = render_markdown_report(config, gt_list, agg, total_wall_s=total_wall_s)
    REPORT_MD_PATH.write_text(md, encoding="utf-8")
    verdict = agg["decision"]["verdict"]
    print(
        f"Wrote {RESULTS_JSON_PATH} and {REPORT_MD_PATH} "
        f"in {total_wall_s:.2f}s. Verdict={verdict}"
    )
    return payload


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    args = parser.parse_args()
    run_benchmark(args.config)


if __name__ == "__main__":
    main()

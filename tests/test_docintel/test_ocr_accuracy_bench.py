"""Part 4 benchmark test suite (P200-P214) for scripts/bench/ocr_accuracy.py."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from scripts.bench.ocr_accuracy import (
    CANONICAL_BENCH_QUOTES,
    CONFIG_PATH,
    REPORT_MD_PATH,
    RESULTS_JSON_PATH,
    aggregate_metrics,
    extract_ground_truth,
    generate_degraded_levels_for_page,
    load_config,
)


def _load_results() -> dict[str, Any]:
    assert RESULTS_JSON_PATH.is_file(), (
        f"Missing benchmark results {RESULTS_JSON_PATH}; run scripts/bench/ocr_accuracy.py first."
    )
    return json.loads(RESULTS_JSON_PATH.read_text(encoding="utf-8"))


def _assert_level_evaluated(level_id: str) -> None:
    payload = _load_results()
    records = [r for r in payload["records"] if r["level"] == level_id]
    assert len(records) == 80, f"{level_id} expected 80 records (40 pages x 2 engines)"
    ble = payload["aggregates"]["by_level_engine"][level_id]
    for eng in ("ocria-nano", "rapidocr"):
        eng_recs = [r for r in records if r["engine"] == eng]
        assert len(eng_recs) == 40
        m = ble[eng]
        assert m["pages_evaluated"] == 40
        assert m["embedded_gt_pages"] == 39
        for key in (
            "m1_cer_weighted",
            "m2_wer_weighted",
            "m3_numeric_acc",
            "m4_currency_recall",
            "m5_c1_grounding_rate",
            "m7_line_retention",
        ):
            assert m[key] is not None
        assert "m6_kvb_p25_shape" in m
        if eng == "ocria-nano":
            assert m["m6_kvb_p25_shape"] is not None


def test_p200_ground_truth_extraction_matches_manual_read() -> None:
    """P200: PyMuPDF embedded text on 3 known pages matches manual read."""
    cfg = load_config(CONFIG_PATH)
    by_slug_page = {(p["slug"], int(p["page"])): p for p in cfg["pages"]}

    gt_amend = extract_ground_truth(by_slug_page[("rbi_msme_amend", 1)])
    assert "₹20 lakh" in gt_amend["raw_embedded_text"]
    assert "₹25 lakh" in gt_amend["raw_embedded_text"]
    assert gt_amend["gt_rupee_count"] >= 3
    assert "20" in gt_amend["gt_num_tokens"]
    assert "25" in gt_amend["gt_num_tokens"]

    gt_ucb = extract_ground_truth(by_slug_page[("rbi_ucb", 1)])
    assert "24 months" in gt_ucb["gt_text"]
    assert "Urban Co-operative Banks" in gt_ucb["gt_text"]
    assert "24" in gt_ucb["gt_num_tokens"]

    gt_kvb = extract_ground_truth(by_slug_page[("kvb_policy", 4)])
    assert len(gt_kvb["gt_num_tokens"]) > 0
    assert gt_kvb["gt_line_count"] >= 5


def test_p201_degradation_ladder_is_deterministic() -> None:
    """P201: Same seed produces byte-identical L0-L5 encoded images twice."""
    cfg = load_config(CONFIG_PATH)
    seed = int(cfg["seed"])
    levels = cfg["levels"]

    for slug, page_no in (
        ("rbi_msme_amend", 1),
        ("kvb_policy", 25),
    ):
        page_idx, spec = next(
            (i, p)
            for i, p in enumerate(cfg["pages"])
            if p["slug"] == slug and int(p["page"]) == page_no
        )
        run1 = generate_degraded_levels_for_page(
            spec["pdf"], int(spec["page"]), levels=levels, seed=seed, page_index=page_idx
        )
        run2 = generate_degraded_levels_for_page(
            spec["pdf"], int(spec["page"]), levels=levels, seed=seed, page_index=page_idx
        )
        assert list(run1.keys()) == [lv["id"] for lv in levels]
        for lid in run1:
            sha1 = hashlib.sha256(run1[lid][1]).hexdigest()
            sha2 = hashlib.sha256(run2[lid][1]).hexdigest()
            assert sha1 == sha2, f"Non-deterministic image bytes at {slug} p{page_no} {lid}"


def test_p202_l0_both_engines_all_40_pages() -> None:
    """P202: L0 M1-M7 evaluated for both engines across all 40 pages."""
    _assert_level_evaluated("L0")


def test_p203_l1_both_engines_all_40_pages() -> None:
    """P203: L1 M1-M7 evaluated for both engines across all 40 pages."""
    _assert_level_evaluated("L1")


def test_p204_l2_both_engines_all_40_pages() -> None:
    """P204: L2 M1-M7 evaluated for both engines across all 40 pages."""
    _assert_level_evaluated("L2")


def test_p205_l3_both_engines_all_40_pages() -> None:
    """P205: L3 (§4.4 rotation probe) M1-M7 evaluated across all 40 pages."""
    _assert_level_evaluated("L3")


def test_p206_l4_both_engines_all_40_pages() -> None:
    """P206: L4 (Gaussian noise) M1-M7 evaluated across all 40 pages."""
    _assert_level_evaluated("L4")


def test_p207_l5_both_engines_all_40_pages() -> None:
    """P207: L5 (photocopy simulation) M1-M7 evaluated across all 40 pages."""
    _assert_level_evaluated("L5")


def test_p208_m3_numeric_accuracy_curve_reported() -> None:
    """P208: M3 numeric accuracy curve present in results and headline report section."""
    payload = _load_results()
    ble = payload["aggregates"]["by_level_engine"]
    for lid in ("L0", "L1", "L2", "L3", "L4", "L5"):
        for eng in ("ocria-nano", "rapidocr"):
            val = ble[lid][eng]["m3_numeric_acc"]
            assert 0.0 <= val <= 1.0
    md = REPORT_MD_PATH.read_text(encoding="utf-8")
    assert "## 3. M3 — Numeric Token Accuracy" in md


def test_p209_m4_currency_recall_reported() -> None:
    """P209: M4 currency symbol recall measured across L0-L5 for both engines."""
    payload = _load_results()
    ble = payload["aggregates"]["by_level_engine"]
    for lid in ("L0", "L1", "L2", "L3", "L4", "L5"):
        for eng in ("ocria-nano", "rapidocr"):
            m = ble[lid][eng]
            assert m["m4_gt_total"] > 0
            assert 0.0 <= m["m4_currency_recall"] <= 1.0
    md = REPORT_MD_PATH.read_text(encoding="utf-8")
    assert "## 4. M4 — Currency Symbol (`₹`) Recall" in md


def test_p210_m5_c1_grounding_rate_reported() -> None:
    """P210: M5 C1 grounding rate measured on all 19 canonical quotes across levels."""
    payload = _load_results()
    ble = payload["aggregates"]["by_level_engine"]
    for lid in ("L0", "L1", "L2", "L3", "L4", "L5"):
        for eng in ("ocria-nano", "rapidocr"):
            m = ble[lid][eng]
            assert m["m5_total_quotes"] == len(CANONICAL_BENCH_QUOTES)
            assert 0.0 <= m["m5_c1_grounding_rate"] <= 1.0


def test_p211_m6_kvb_p25_table_shape_across_all_levels() -> None:
    """P211: M6 records KVB page 25 rows x cols recovery across L0-L5."""
    payload = _load_results()
    for lid in ("L0", "L1", "L2", "L3", "L4", "L5"):
        for eng in ("ocria-nano", "rapidocr"):
            kvb = next(
                r
                for r in payload["records"]
                if r["level"] == lid
                and r["engine"] == eng
                and r["slug"] == "kvb_policy"
                and int(r["page"]) == 25
            )
            shape = kvb["metrics"]["m6_assembled_table"]
            assert "m6_assembled_table" in kvb["metrics"]
            if eng == "ocria-nano":
                assert isinstance(shape, list) and len(shape) == 2
                assert shape[0] >= 1 and shape[1] >= 1
            elif shape is not None:
                assert isinstance(shape, list) and len(shape) == 2
                assert shape[0] >= 1 and shape[1] >= 1


def test_p212_m7_line_retention_across_all_levels() -> None:
    """P212: M7 records line retention across L0-L5 for both engines."""
    payload = _load_results()
    ble = payload["aggregates"]["by_level_engine"]
    for lid in ("L0", "L1", "L2", "L3", "L4", "L5"):
        for eng in ("ocria-nano", "rapidocr"):
            m = ble[lid][eng]
            assert m["m7_lines_in"] > 0
            assert m["m7_lines_out"] >= 0
            assert m["m7_line_retention"] >= 0.0


def test_p213_speed_ms_per_page_recorded() -> None:
    """P213: Speed median and max ms/page recorded for both engines and all levels."""
    payload = _load_results()
    ble = payload["aggregates"]["by_level_engine"]
    for lid in ("L0", "L1", "L2", "L3", "L4", "L5"):
        for eng in ("ocria-nano", "rapidocr"):
            m = ble[lid][eng]
            assert m["speed_ms_median"] > 0.0
            assert m["speed_ms_max"] >= m["speed_ms_median"]


def test_p214_decision_rule_applied_deterministically_and_verdict_stated() -> None:
    """P214: §3.7 decision rule is recomputed cleanly and §5.9 verbatim text is present."""
    payload = _load_results()
    cfg = payload["config"]
    gt_list = [extract_ground_truth(p) for p in cfg["pages"]]
    gt_by_key = {(g["pdf"], int(g["page"])): g for g in gt_list}
    recomputed = aggregate_metrics(
        payload["records"], gt_by_key, cfg["levels"], ["ocria-nano", "rapidocr"]
    )
    assert recomputed["decision"] == payload["aggregates"]["decision"]
    assert recomputed["decision"]["verdict"] in {
        "KEEP_OCRIA_NANO_DEFAULT",
        "ESCALATE_TO_LEAD",
    }

    md = REPORT_MD_PATH.read_text(encoding="utf-8")
    assert recomputed["decision"]["verdict"] in md
    verbatim = (
        "These are SIMULATED degradations of born-digital pages, not real scans.\n"
        "L3-L5 approximate skew, noise and photocopy loss; they do not reproduce\n"
        "generational photocopy artefacts, bleed-through, handwriting, stamps or\n"
        "staple shadows. Real degraded RBI circulars remain the outstanding item."
    )
    assert verbatim in md

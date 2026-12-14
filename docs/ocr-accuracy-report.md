# OCR Accuracy Benchmark Report — OCRia-nano vs RapidOCR (`L0`–`L5`)

**Date:** 2026-12-14 08:02 UTC  
**Total Benchmark Runtime:** 2464.30 s (41.1 min)  
**Verdict (§3.7 Decision Rule):** **`KEEP_OCRIA_NANO_DEFAULT`**

---

## 1. Frozen Configuration (Committed Before Run per §3.5)
- **Config file:** `scripts/bench/ocr_accuracy_config.json`
- **Seed:** `20261214`
- **Preprocessing:** `none (raw degraded RGB uint8 array passed identically to OcriaEngine and RapidEngine)`
- **Engines:**
  - `ocria-nano`: `OcriaEngine(dpi=200)`, `liteparse==2.23.4`, `ocria-nano@1.5.0` (pinned `OCRIA_NANO_SHA256`, 21 files verified; `manifest.json` `141e74c4b8bf7f79...`)
  - `rapidocr`: `RapidEngine()`, `rapidocr-onnxruntime==1.4.4`, `onnxruntime==1.32.0`
- **KVB p25 OCR region:** Track A router region `decision.ocr_regions[0]` (excluding native chrome banner); all 39 remaining pages use full page `page.rect`.
- **Levels:**
  - `L0`: 300 DPI, PNG, no degradation
  - `L1`: 200 DPI, PNG
  - `L2`: 150 DPI, JPEG quality 60
  - `L3`: L2 + rotation 0.8 deg
  - `L4`: L3 + Gaussian noise sigma=6
  - `L5`: L4 + contrast x0.75, brightness +12 (photocopy simulation)

## 2. Stratified 40-Page Corpus

| # | Stratum | PDF | Page | Embedded Chars | `₹` | Num Tokens | GT Lines |
|---:|---|---|---:|---:|---:|---:|---:|
| 1 | text_heavy_prose | `rbi_msme_master_direction_2026.pdf` | 2 | 1909 | 0 | 14 | 32 |
| 2 | text_heavy_prose | `rbi_msme_master_direction_2026.pdf` | 3 | 2157 | 6 | 22 | 32 |
| 3 | text_heavy_prose | `rbi_msme_master_direction_2026.pdf` | 4 | 2299 | 4 | 15 | 35 |
| 4 | text_heavy_prose | `rbi_msme_master_direction_2026.pdf` | 5 | 2627 | 1 | 13 | 38 |
| 5 | text_heavy_prose | `rbi_msme_master_direction_2026.pdf` | 6 | 2739 | 1 | 11 | 37 |
| 6 | text_heavy_prose | `rbi_msme_master_direction_2026.pdf` | 7 | 2628 | 0 | 7 | 38 |
| 7 | text_heavy_prose | `rbi_msme_master_direction_2026.pdf` | 8 | 3020 | 0 | 7 | 38 |
| 8 | text_heavy_prose | `rbi_msme_master_direction_2026.pdf` | 9 | 2569 | 0 | 8 | 36 |
| 9 | text_heavy_prose | `rbi_msme_master_direction_2026.pdf` | 10 | 2203 | 1 | 15 | 35 |
| 10 | text_heavy_prose | `rbi_msme_master_direction_2026.pdf` | 11 | 1239 | 0 | 10 | 18 |
| 11 | text_heavy_prose | `rbi_ucb_credit_facilities_2026.pdf` | 1 | 1748 | 0 | 19 | 28 |
| 12 | text_heavy_prose | `rbi_ucb_credit_facilities_2026.pdf` | 2 | 1842 | 0 | 14 | 30 |
| 13 | text_heavy_prose | `rbi_prepayment_charges.pdf` | 3 | 1860 | 0 | 13 | 30 |
| 14 | text_heavy_prose | `rbi_prepayment_charges.pdf` | 81 | 2235 | 1 | 10 | 32 |
| 15 | text_heavy_prose | `rbi_prepayment_charges.pdf` | 85 | 2448 | 1 | 13 | 33 |
| 16 | table_heavy | `kvb_msme_policy.pdf` | 2 | 1541 | 0 | 35 | 43 |
| 17 | table_heavy | `kvb_msme_policy.pdf` | 10 | 1956 | 0 | 18 | 38 |
| 18 | table_heavy | `kvb_msme_policy.pdf` | 11 | 2329 | 0 | 11 | 38 |
| 19 | table_heavy | `kvb_msme_policy.pdf` | 14 | 2717 | 0 | 14 | 42 |
| 20 | table_heavy | `kvb_msme_policy.pdf` | 25 *(scanned table p25; M6 grid 61×4)* | 101 | 0 | 2 | 3 |
| 21 | table_heavy | `rbi_prepayment_charges.pdf` | 97 | 1544 | 0 | 22 | 36 |
| 22 | table_heavy | `rbi_prepayment_charges.pdf` | 98 | 1071 | 6 | 71 | 30 |
| 23 | table_heavy | `rbi_prepayment_charges.pdf` | 99 | 1550 | 0 | 39 | 30 |
| 24 | table_heavy | `rbi_prepayment_charges.pdf` | 132 | 599 | 6 | 9 | 35 |
| 25 | table_heavy | `rbi_prepayment_charges.pdf` | 133 | 493 | 3 | 10 | 28 |
| 26 | number_dense | `rbi_msme_amendment_2026.pdf` | 1 | 1476 | 3 | 14 | 26 |
| 27 | number_dense | `rbi_ucb_credit_facilities_2026.pdf` | 3 | 755 | 3 | 13 | 15 |
| 28 | number_dense | `kvb_msme_policy.pdf` | 4 | 2594 | 19 | 16 | 44 |
| 29 | number_dense | `kvb_msme_policy.pdf` | 5 | 2475 | 2 | 11 | 42 |
| 30 | number_dense | `kvb_msme_policy.pdf` | 6 | 2634 | 2 | 16 | 42 |
| 31 | number_dense | `kvb_msme_policy.pdf` | 7 | 2435 | 6 | 19 | 39 |
| 32 | number_dense | `kvb_msme_policy.pdf` | 22 | 2570 | 0 | 22 | 40 |
| 33 | number_dense | `kvb_msme_policy.pdf` | 24 | 1197 | 0 | 12 | 23 |
| 34 | number_dense | `rbi_prepayment_charges.pdf` | 29 | 1911 | 4 | 19 | 34 |
| 35 | number_dense | `rbi_prepayment_charges.pdf` | 160 | 1251 | 4 | 11 | 39 |
| 36 | mixed_headers | `rbi_msme_master_direction_2026.pdf` | 1 | 1399 | 0 | 23 | 26 |
| 37 | mixed_headers | `rbi_msme_amendment_2026.pdf` | 2 | 430 | 0 | 4 | 9 |
| 38 | mixed_headers | `kvb_msme_policy.pdf` | 1 | 155 | 0 | 3 | 7 |
| 39 | mixed_headers | `rbi_prepayment_charges.pdf` | 1 | 2257 | 0 | 25 | 26 |
| 40 | mixed_headers | `rbi_prepayment_charges.pdf` | 2 | 466 | 0 | 5 | 6 |

## 3. M3 — Numeric Token Accuracy (Headline Metric, Order-Independent)

| Level | `ocria-nano` | `rapidocr` | Delta (`ocria - rapid`) |
|---|---:|---:|---:|
| L0 | 0.9763 (618/633) | 0.8768 (555/633) | +0.0995 |
| L1 | 0.9779 (619/633) | 0.8784 (556/633) | +0.0995 |
| L2 | 0.9810 (621/633) | 0.8120 (514/633) | +0.1690 |
| L3 | 0.9795 (620/633) | 0.8199 (519/633) | +0.1596 |
| L4 | 0.9779 (619/633) | 0.9336 (591/633) | +0.0443 |
| L5 | 0.9826 (622/633) | 0.9084 (575/633) | +0.0742 |

## 4. M4 — Currency Symbol (`₹`) Recall

| Level | `ocria-nano` | `rapidocr` | Delta (`ocria - rapid`) |
|---|---:|---:|---:|
| L0 | 0.9452 (69/73) | 0.0000 (0/73) | +0.9452 |
| L1 | 0.9452 (69/73) | 0.0000 (0/73) | +0.9452 |
| L2 | 0.9452 (69/73) | 0.0000 (0/73) | +0.9452 |
| L3 | 0.9452 (69/73) | 0.0000 (0/73) | +0.9452 |
| L4 | 0.9315 (68/73) | 0.0000 (0/73) | +0.9315 |
| L5 | 0.9041 (66/73) | 0.0000 (0/73) | +0.9041 |

## 5. M5, M6, M7 — Grounding Rate, Table Recovery, and Line Retention

### M5 — C1 Grounding Rate (19 Canonical Quotes across Corpus Pages)
| Level | `ocria-nano` C1 Grounded (`find_quote`) | `rapidocr` C1 Grounded (`find_quote`) |
|---|---|---|
| L0 | 0.9474 (18/19, fq=18) | 0.4737 (9/19, fq=9) |
| L1 | 1.0000 (19/19, fq=19) | 0.4211 (8/19, fq=8) |
| L2 | 1.0000 (19/19, fq=19) | 0.0000 (0/19, fq=0) |
| L3 | 1.0000 (19/19, fq=19) | 0.0000 (0/19, fq=0) |
| L4 | 1.0000 (19/19, fq=19) | 0.6316 (12/19, fq=12) |
| L5 | 1.0000 (19/19, fq=19) | 0.6316 (12/19, fq=12) |

### M6 — Table Cell Recovery (KVB p25 & 9 Born-Digital Table Pages)
| Level | `ocria-nano` KVB p25 (Rows×Cols) | `rapidocr` KVB p25 (Rows×Cols) | `ocria-nano` Native Tables | `rapidocr` Native Tables |
|---|---|---|---:|---:|
| L0 | [61, 4] | [61, 4] | 1/9 | 1/9 |
| L1 | [64, 4] | [64, 4] | 1/9 | 1/9 |
| L2 | [64, 4] | [64, 4] | 1/9 | 1/9 |
| L3 | [62, 6] | [30, 2] | 0/9 | 1/9 |
| L4 | [61, 6] | None | 1/9 | 1/9 |
| L5 | [63, 6] | [28, 2] | 1/9 | 1/9 |

### M7 — Line Retention (`lines_out / lines_in`)
| Level | `ocria-nano` | `rapidocr` |
|---|---:|---:|
| L0 | 0.9951 (1224/1230) | 0.9309 (1145/1230) |
| L1 | 0.9951 (1224/1230) | 0.9415 (1158/1230) |
| L2 | 0.9951 (1224/1230) | 0.9163 (1127/1230) |
| L3 | 0.8821 (1085/1230) | 0.8846 (1088/1230) |
| L4 | 0.8805 (1083/1230) | 0.9089 (1118/1230) |
| L5 | 0.8789 (1081/1230) | 0.9195 (1131/1230) |

## 6. M1 & M2 — CER and WER (Reading-Order Caveat Attached)
> **Reading-order caveat:** M1 (CER) and M2 (WER) are reading-order sensitive. Where an OCR engine emits multi-column or header blocks in a different vertical/horizontal grouping order than PyMuPDF's embedded stream, CER and WER inflate even when every token is exact. Treat M3–M7 above as decisive.

| Level | `ocria-nano` M1 CER (Weighted) | `rapidocr` M1 CER (Weighted) | `ocria-nano` M2 WER (Weighted) | `rapidocr` M2 WER (Weighted) |
|---|---:|---:|---:|---:|
| L0 | 0.0264 | 0.1621 | 0.0240 | 0.2603 |
| L1 | 0.0268 | 0.1533 | 0.0245 | 0.3170 |
| L2 | 0.0267 | 0.2494 | 0.0256 | 0.8536 |
| L3 | 0.0813 | 0.2399 | 0.0855 | 0.8513 |
| L4 | 0.0797 | 0.1003 | 0.0836 | 0.1306 |
| L5 | 0.0853 | 0.0928 | 0.0908 | 0.1637 |

## 7. Speed Table (ms/page across 40 Pages per Level)

| Level | `ocria-nano` Median (ms/p) | `ocria-nano` Max (ms/p) | `rapidocr` Median (ms/p) | `rapidocr` Max (ms/p) |
|---|---:|---:|---:|---:|
| L0 | 1590.5 | 3547.1 | 10732.9 | 17084.6 |
| L1 | 1303.5 | 2138.4 | 9321.7 | 15886.5 |
| L2 | 1249.8 | 2442.2 | 9302.1 | 15466.7 |
| L3 | 1237.5 | 2192.8 | 8723.7 | 13295.8 |
| L4 | 1251.8 | 2038.8 | 8448.9 | 15362.7 |
| L5 | 1293.9 | 1901.5 | 7628.4 | 12719.6 |

## 8. Pre-Registered §3.7 Decision Rule Verdict

**Verdict:** **`KEEP_OCRIA_NANO_DEFAULT`**

| Level | Rule | `ocria-nano` | `rapidocr` | Pass |
|---|---|---:|---:|---|
| L0 | M3(ocria) >= M3(rapid) | 0.9763 | 0.8768 | PASS |
| L0 | M4(ocria) >= M4(rapid) | 0.9452 | 0.0000 | PASS |
| L1 | M3(ocria) >= M3(rapid) | 0.9779 | 0.8784 | PASS |
| L1 | M4(ocria) >= M4(rapid) | 0.9452 | 0.0000 | PASS |
| L2 | M3(ocria) >= M3(rapid) | 0.9810 | 0.8120 | PASS |
| L2 | M4(ocria) >= M4(rapid) | 0.9452 | 0.0000 | PASS |
| L3 | M3(ocria) >= M3(rapid) - 0.10 | 0.9795 | 0.8199 | PASS |
| L4 | M3(ocria) >= M3(rapid) - 0.10 | 0.9779 | 0.9336 | PASS |
| L5 | M3(ocria) >= M3(rapid) - 0.10 | 0.9826 | 0.9084 | PASS |

## 9. What This Does Not Prove

These are SIMULATED degradations of born-digital pages, not real scans.
L3-L5 approximate skew, noise and photocopy loss; they do not reproduce
generational photocopy artefacts, bleed-through, handwriting, stamps or
staple shadows. Real degraded RBI circulars remain the outstanding item.

## 10. Unexpected Findings During Integration & Benchmarking
- `test_stage4_seam.py`, `test_stage5_review_gates.py`, and `test_events_and_inspector.py` previously asserted broken `rapidocr`/`doctr` outputs or hardcoded `OCR (rapidocr)` on default settings; flipping the default exposed those test assumptions cleanly (resolved via `OCR_BACKEND=rapidocr` on the synthetic-failure tests and dynamic provenance assertion in `test_events_and_inspector.py`).
- `kvb_msme_policy.pdf` page 25 is a raster table embedded on an otherwise born-digital page (only 3 chrome lines exist in PyMuPDF's embedded layer), so M1–M4/M7 are computed over the 39 full embedded-text pages while KVB p25 is evaluated directly in M6 (`61×4` reference grid).
- `OcrCascade._run_engine()` currently checks `OcrCache` before calling `engine.run()`; in a multi-run environment where weights were removed after an earlier run, `OcrCache` must be isolated (`OCR_CACHE_DIR`) or cleared to trigger live fallback.

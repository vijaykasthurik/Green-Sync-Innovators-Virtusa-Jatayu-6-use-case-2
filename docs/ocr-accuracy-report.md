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
- **Freeze verification (§3.5 / §3.1):** Frozen commit `a9fc67f`; verified `git diff a9fc67f HEAD -- scripts/bench/` is empty (zero post-freeze edits to benchmark config or code).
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

> **Exact defect measurement:** RapidOCR does not emit `U+20B9` (`₹`) at all (`0/73` recovered across every level `L0`–`L5`, even on clean 300 DPI renders where its M3 numeric accuracy is `0.8768`). Rather than degrading gradually on `₹`, it substitutes `"R"` or drops the symbol entirely. Measured across 40 pages and 6 degradation levels (`0/73` at all levels), this confirms by systematic measurement the defect previously observed anecdotally on `rbi_msme_amendment_2026_scanned.pdf`. (`ocria-nano` recovers `69/73` [`0.9452`] at `L0`–`L3`, `68/73` [`0.9315`] at `L4`, and `66/73` [`0.9041`] at `L5`.)

| Level | `ocria-nano` | `rapidocr` (`U+20B9` emission) | Delta (`ocria - rapid`) |
|---|---:|---:|---:|
| L0 | 0.9452 (69/73) | 0.0000 (0/73 — never emitted) | +0.9452 |
| L1 | 0.9452 (69/73) | 0.0000 (0/73 — never emitted) | +0.9452 |
| L2 | 0.9452 (69/73) | 0.0000 (0/73 — never emitted) | +0.9452 |
| L3 | 0.9452 (69/73) | 0.0000 (0/73 — never emitted) | +0.9452 |
| L4 | 0.9315 (68/73) | 0.0000 (0/73 — never emitted) | +0.9315 |
| L5 | 0.9041 (66/73) | 0.0000 (0/73 — never emitted) | +0.9041 |

## 5. M5, M6, M7 — Grounding Rate, Table Recovery, and Line Retention

### M5 — C1 Grounding Rate (19 Canonical Quotes across Corpus Pages)

> **RapidOCR M5 marked `UNRELIABLE` (excluded from engine comparison):** RapidOCR's C1 grounding curve is non-monotonic (`L0: 9/19`, `L1: 8/19`, `L2: 0/19`, `L3: 0/19`, `L4: 12/19`, `L5: 12/19`), grounding *more* quotes after Gaussian noise (`L4`) and contrast/brightness loss (`L5`) than at clean 300 DPI (`L0`). In [ocr-accuracy-results.json](docs/ocr-accuracy-results.json), RapidOCR's weighted `M2` WER spikes from `0.2603` (`L0`) and `0.3170` (`L1`) to `0.8536` (`L2`) and `0.8513` (`L3`) — for example `rbi_msme_amend` p2 jumps from `0.1714` WER (`L0`/`L1`) to `0.8857`/`0.9429` (`L2`/`L3`) then drops to `0.0286`/`0.0143` at `L4`/`L5` — while `ocr_unit_count` stays comparable (`25` at `L0` vs `22–28` at `L2`–`L5`). Because raw recognized text strings were not persisted in `ocr-accuracy-results.json` and no re-measurement is permitted post-freeze, the exact `L2`/`L3` tokenization failure is not verified from saved strings; per grading correction §2.1, RapidOCR M5 is flagged **`UNRELIABLE`** and excluded from comparison. (`ocria-nano` M5 grounds `18/19` at `L0` — missing `amend-p1-25l` — and `19/19` across `L1`–`L5`.)

| Level | `ocria-nano` C1 Grounded (`find_quote`) | `rapidocr` C1 Grounded (UNRELIABLE / Excluded) |
|---|---|---|
| L0 | 0.9474 (18/19, fq=18) | *(UNRELIABLE — 0.4737, 9/19)* |
| L1 | 1.0000 (19/19, fq=19) | *(UNRELIABLE — 0.4211, 8/19)* |
| L2 | 1.0000 (19/19, fq=19) | *(UNRELIABLE — 0.0000, 0/19; M2 WER 0.8536)* |
| L3 | 1.0000 (19/19, fq=19) | *(UNRELIABLE — 0.0000, 0/19; M2 WER 0.8513)* |
| L4 | 1.0000 (19/19, fq=19) | *(UNRELIABLE — 0.6316, 12/19)* |
| L5 | 1.0000 (19/19, fq=19) | *(UNRELIABLE — 0.6316, 12/19)* |

### M6 — Table Cell Recovery (KVB p25 `(61, 4)` Reference & 9 Born-Digital Table Pages)

> **Honest capability statement:** Neither engine preserves table structure under degradation. **Table extraction from degraded scans is NOT a solved capability in this system.**
> - **`ocria-nano`:** **Only `L0` (`[61, 4]`) is structurally exact (`= ground truth`).** `L1`–`L2` over-segment rows (`[64, 4]` vs `61`). From `L3` onward (`[62, 6]`, `[61, 6]`, `[63, 6]`), `ocria-nano` **hallucinates 6 columns where there are 4**, which **misaligns cells** and places numeric values under wrong headings — a silent-corruption risk that `C2` can read twice and agree on.
> - **`rapidocr`:** Over-segments rows at `L1`–`L2` (`[64, 4]`) and then collapses structurally at `L3`–`L5` (`[30, 2]` at `L3`, `None` / no table assembled at `L4`, `[28, 2]` at `L5`).
> - On the 9 born-digital table pages, the OCR heuristic `assemble_ocr_table` fires on only `0–1/9` pages for both engines.

| Level | `ocria-nano` KVB p25 (Ref `61×4`) | `rapidocr` KVB p25 (Ref `61×4`) | `ocria-nano` Native Tables | `rapidocr` Native Tables |
|---|---|---|---:|---:|
| L0 | [61, 4] *(exact)* | [61, 4] *(exact)* | 1/9 | 1/9 |
| L1 | [64, 4] *(+3 rows)* | [64, 4] *(+3 rows)* | 1/9 | 1/9 |
| L2 | [64, 4] *(+3 rows)* | [64, 4] *(+3 rows)* | 1/9 | 1/9 |
| L3 | [62, 6] *(+2 cols hallucinated; cell shift)* | [30, 2] *(collapsed)* | 0/9 | 1/9 |
| L4 | [61, 6] *(+2 cols hallucinated; cell shift)* | None *(no table)* | 1/9 | 1/9 |
| L5 | [63, 6] *(+2 cols hallucinated; cell shift)* | [28, 2] *(collapsed)* | 1/9 | 1/9 |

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

> **Measured vs. published speed:** Measured `ocria-nano` throughput here is **`1237.5–1590.5 ms/page`** median (~`0.63–0.81 pages/s`), which is **8–30× slower** than published figures (`5.24–26 pages/s`, `38–190 ms/page`). While `ocria-nano` remains **6–7.5× faster** than `rapidocr` (`7628.4–10732.9 ms/page` median), this is a second demonstration that published benchmarks do not transfer directly to this environment. Part of the overhead may be the crop -> 1-page PDF -> LiteParse round trip (LiteParse accepts images directly); left unchanged here and deferred to a later round.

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
- RapidOCR `M5` non-monotonicity (`9/19 -> 8/19 -> 0/19 -> 0/19 -> 12/19 -> 12/19`, matching a sharp `M2` WER spike to `0.85+` on `L2`/`L3` without line drop) requires preserving raw OCR output strings in future benchmark JSONs if root-cause text forensics are desired later without re-running engines.

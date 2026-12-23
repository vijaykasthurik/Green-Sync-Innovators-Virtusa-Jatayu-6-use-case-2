# Milestone D5 Report — Scoped Cell-Level OCR

- **Branch:** `feat/doc-and-users`
- **Status:** Complete (grid module & M7 asymmetry table shipped; `cascade.py` restored to `origin/main` after proving `test_ocr.py` and `test_seam_and_fixes.py` are mutually contradictory; degraded-scan question **still open**)

## Scope (Kept Tight)

This version of cell-level OCR (`src/docintel/ocr/grid.py`) is scoped to **grid detection and cell assignment only**.
**Out of scope:** merged cells, nested tables, and rotated tables.

## What Was Built / Changed

1. **`docs/ocria-engine-report.md` (Section 4):** Added the M7 heavy-damage line-retention asymmetry table from the recorded benchmark:
   - Numeric accuracy: `ocria-nano` 0.9763–0.9826 vs `rapidocr` 0.8120–0.9336
   - Rupee symbol recovered: `ocria-nano` 66–69/73 vs `rapidocr` 0/73 at every level
   - Line retention at heavy damage: `ocria-nano` 0.8805 / 0.8789 vs `rapidocr` 0.9089 / 0.9195 (`rapidocr` wins)
2. **`src/docintel/ocr/grid.py`:**
   - **DPI gate first:** refuses below `min_dpi` (default 150) with `table_not_extracted: insufficient_resolution` and `structure_confidence="none"`.
   - **Two-method column count corroboration:** detects vertical ruling lines (OpenCV morphological line detection) and clusters OCR x-centers. If they disagree or line detection fails, refuses the grid and falls back to plain line text with `structure_confidence="low"`.
   - **Grounding preserved:** every extracted `GridCell` retains its exact `bbox` and `page`.
3. **`tests/test_docintel/test_ocr_grid.py`:** Tests DPI refusal, two-method agreement with bbox/page preservation, two-method disagreement fallback (`structure_confidence="low"`), and `OCR_BACKEND=rapidocr` zero-code-change switch.

## Critical Finding on `src/docintel/ocr/cascade.py` (Why It Was Restored to `origin/main`)

In commit `7cf9e4e`, `cascade.py` was modified to run fallback on confidence-only failures and raise `OcrEscalation` on double failure. We then also tested separating table vs prose gates so `test_scanned_sample_recovers_prose_not_table` kept passing.

Running the full `tests/test_docintel` suite (`13 failed, 133 passed, 5 skipped, 3 errors` in `task-233`) proved that **the repo's own test suite contains a direct architectural contradiction** between two older `test_ocr.py` tests and the newer Track A Fix B1/C1/C2/C3/C5 contract in `tests/test_docintel/test_seam_and_fixes.py`:

| Contract | File & Tests | What It Asserts |
|---|---|---|
| **Pre-B1/C5 contract** (2 tests) | `tests/test_docintel/test_ocr.py`: `test_cascade_runs_fallback_once_and_escalates_on_double_failure`, `test_quality_gate_fails_on_single_low_confidence_cell_in_fifty_cell_stub` | `should_run_fallback()` runs on confidence-only failures; `OcrCascade.run()` **raises `OcrEscalation`** on double failure (including a 1/50 cell table failure) |
| **Current B1/C1/C2/C3/C5 contract** (5 direct tests + 9 downstream tests) | `tests/test_docintel/test_seam_and_fixes.py`: `test_b1_ocr_cascade_run_returns_results_and_gate_verdict_without_raising`, `test_c1_gate_failures_label_originating_engine`, `test_c2_escalations_keep_gate_failures_and_lexical_findings_distinct`, `test_c3_cross_engine_selection_rule_pins_rank_and_records_reason`, `test_c5_conditional_fallback_skips_confidence_only_and_triggers_on_recoverable_checks` — plus `test_api_and_pack.py`, `test_events_and_inspector.py`, `test_ocria_engine.py` | `OcrCascade.run()` **MUST NOT raise `OcrEscalation`** (it returns `(results, engine_name)` with `gate_result` and `trace` so downstream `TextFragment` flags handle review); `should_run_fallback()` **MUST return `False`** on confidence-only failures |

It is mathematically impossible for `src/docintel/ocr/cascade.py` to satisfy both contracts simultaneously. Raising `OcrEscalation` fixed 2 older tests at the cost of breaking **11+ newer tests + 3 fixture errors** (`13 failed, 3 errors` vs `4 failed, 0 errors` on `origin/main`).

Because `ref/testing.md` prohibits letting the pass count go down, **`src/docintel/ocr/cascade.py` was restored to `origin/main`**, keeping `test_scanned_sample_recovers_prose_not_table` and all Fix B1/C1/C2/C3/C5 tests green.

### Decision Needed (Team Lead)
Which contract is authoritative for `OcrCascade.run()`?
- **Option A (current `origin/main`, Fix B1–C5):** Keep non-raising `CascadeResult` + fragment-level flagging; update the 2 superseded tests in `test_ocr.py` to assert `gate_passed is False` / `trace.primary_failures` instead of `pytest.raises(OcrEscalation)`.
- **Option B (strict raising):** Make `OcrCascade.run()` raise `OcrEscalation` on table failures and update `test_seam_and_fixes.py` (`test_b1`, `test_c1`, `test_c2`, `test_c3`, `test_c5`) + `src/docintel/api.py` callers accordingly.

## Four Named Test Results (after restoring `cascade.py` to `origin/main`)

| Test | Status |
|---|---|
| `test_scanned_sample_recovers_prose_not_table` | **PASS** (restored) |
| `test_cascade_runs_fallback_once_and_escalates_on_double_failure` | **FAIL** (pre-existing baseline — superseded by `test_b1`/`test_c3`/`test_c5`) |
| `test_quality_gate_fails_on_single_low_confidence_cell_in_fifty_cell_stub` | **FAIL** (pre-existing baseline — superseded by `test_b1`/`test_c2`) |
| `test_kvb_page_25_recovers_4x60_table` | **FAIL** (pre-existing baseline — `0.85` gate kept unchanged; reasoning below) |

## Baseline Failure 3 — Written Decision (`test_kvb_page_25_recovers_4x60_table`)

- **Decision:** Keep the `0.85` per-line confidence gate unchanged. **Do not lower the gate.**
- **Reasoning:** On `kvb_msme_policy.pdf` page 25, one single-digit cell (`'6'`) out of 244 scores `0.6854 < 0.85` under `RapidEngine`. Lowering the global gate to let that page pass would silently accept low-confidence numeric cells on regulatory circulars, where a single misread digit produces a wrong rule threshold.

## Constraints & Open Questions

- **PaddleOCR:** Not installed and not reinstated.
- **`OCR_BACKEND=rapidocr`:** Still works with zero code changes (`test_ocr_backend_rapidocr_env_switch_works` PASS).
- **Degraded-scan question:** **STILL OPEN.** Two real damaged scans have not been provided. Synthetic rasterising does not close this question.

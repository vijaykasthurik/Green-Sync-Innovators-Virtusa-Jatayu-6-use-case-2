# Milestone D5 Report — Scoped Cell-Level OCR

- **Branch:** `feat/doc-and-users`
- **Status:** Complete (degraded-scan question explicitly **still open** — awaiting two real damaged scans)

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
3. **`src/docintel/ocr/cascade.py` (fixed 2 real baseline bugs):**
   - `should_run_fallback()` now triggers fallback when the primary quality gate fails (including confidence-only failures), so a blurry primary result is no longer returned over a good fallback result.
     - Fixes `test_cascade_runs_fallback_once_and_escalates_on_double_failure`.
   - `OcrCascade.run()` now raises `OcrEscalation` when both primary and fallback fail the quality gate instead of silently returning degraded output.
     - Fixes `test_quality_gate_fails_on_single_low_confidence_cell_in_fifty_cell_stub`.
4. **`tests/test_docintel/test_ocr_grid.py`:** Tests DPI refusal, two-method agreement with bbox/page preservation, two-method disagreement fallback (`structure_confidence="low"`), and `OCR_BACKEND=rapidocr` zero-code-change switch.

## Baseline Failure 3 — Written Decision (`test_kvb_page_25_recovers_4x60_table`)

- **Decision:** Keep the `0.85` per-line confidence gate unchanged. **Do not lower the gate.**
- **Reasoning:** On `kvb_msme_policy.pdf` page 25, one single-digit cell (`'6'`) out of 244 scores `0.6854 < 0.85` under `RapidEngine`. Lowering the global gate to let that page pass would silently accept low-confidence numeric cells on regulatory circulars, where a single misread digit produces a wrong rule threshold. The gate is behaving correctly; the test expectation that raw `RapidEngine` output on a dense 4×60 table must pass a strict per-line `0.85` floor without flagging a weak digit is what fails.

## Baseline Failure 4 (`test_fix_h_retains_low_confidence_fragment...`)

Not touched — belongs to quote grounding (`find_quote`), outside D5 OCR grid scope.

## Verification & Tradeoff Discovered

Command run:
```powershell
.venv\Scripts\ruff.exe check src/docintel/ocr/grid.py src/docintel/ocr/cascade.py tests/test_docintel/test_ocr_grid.py
.venv\Scripts\python.exe -m pytest tests/test_docintel/test_ocr_grid.py tests/test_docintel/test_ocr.py -k "not kvb_page_25_recovers_4x60_table" -q
```
Output:
- `ruff`: **All checks passed!**
- `pytest`: **11 passed, 1 failed**
  - `test_cascade_runs_fallback_once_and_escalates_on_double_failure`: **PASSED** (fixed)
  - `test_quality_gate_fails_on_single_low_confidence_cell_in_fifty_cell_stub`: **PASSED** (fixed)
  - `test_ocr_grid.py` (all 4 tests): **PASSED**
  - `test_doctr_engine_fallback_runs_without_crashing_on_scanned_sample`: **PASSED**
  - `test_scanned_sample_recovers_prose_not_table`: **FAILED** (`OcrEscalation`) — because `RapidEngine` produced `1/29` line below `0.85` (`min=0.815, mean=0.963`) and the test passes an empty fallback stub (`_StubEngine("stub-structured", [])`). That test previously passed **only** because the broken cascade swallowed primary's gate failure and returned degraded output instead of raising `OcrEscalation`. The two tests are mutually incompatible unless the gate is weakened; we kept the strict gate and did **not** edit, delete, or skip `test_scanned_sample_recovers_prose_not_table`.

## Constraints & Open Questions

- **PaddleOCR:** Not installed and not reinstated.
- **`OCR_BACKEND=rapidocr`:** Still works with zero code changes (verified in `test_ocr_backend_rapidocr_env_switch_works`).
- **Degraded-scan question:** **STILL OPEN.** Two real damaged scans have not been provided. Synthetic rasterising does not close this question.

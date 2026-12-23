# Held-Out Source Checksum Investigation

**Status:** Investigation only — **no file under `evaluation/` was modified, regenerated, re-downloaded, or reformatted.**  
**Git working tree check:** `git status --porcelain evaluation/` returned empty (clean).  
**Manifest last commit:** `f5d3039 2026-12-08 feat(integration): merge Track A docintel/ingestion into Track B across Stages 0-6`  
**`core.autocrlf`:** `true`  
**`.gitattributes`:** absent (`False`)

---

## 1. Correction to Previous Report

In `docs/reports/akash-sm-rule-core.md`, `tests/eval/test_held_out_reproducibility.py::test_held_out_benchmark_manifest_checksums_and_offline_reproducibility` was reported as a mismatch on `gold_dataset`.

- **Why the traceback stopped at line 21 (`gold_dataset`) on Windows:** `core.autocrlf=true` checks out LF blobs with CRLF (`0d 0a`), and the test calls `read_bytes()` directly.
- **When compared against git blob / LF bytes, all four top-level entries MATCH 100%:**

| Entry | Manifest SHA-256 | Git blob (LF) SHA-256 | Disk raw (CRLF) SHA-256 | Git blob matches? |
|---|---|---|---|---|
| `gold_dataset` | `65431bab917892f190e0093b9119af3e3fdfd7b05e3f385e4f6f91365c7f24c0` | `65431bab917892f190e0093b9119af3e3fdfd7b05e3f385e4f6f91365c7f24c0` | `32096e66416828fe4dc7a8d0af5ff16372dfcab98704efd557fc0217262fc482` | **MATCH** |
| `clauses_dataset` | `95fc5e965eac0280c2372ffb06c65d84a142abb66bb095befa76566effa40f42` | `95fc5e965eac0280c2372ffb06c65d84a142abb66bb095befa76566effa40f42` | `52d68f4b12603e5aea23851845d4fee4f83ed874a1853637cf1afdddf6c05bc9` | **MATCH** |
| `frozen_prompt` | `ed2369736e988905ad0a6daee8e249051258e4219c24a17aab32a2c976276e04` | `ed2369736e988905ad0a6daee8e249051258e4219c24a17aab32a2c976276e04` | `3b2c894d2f7e38f5310fb869e84b8427e9e30750e5dd456887f6f6e1d97671d7` | **MATCH** |
| `evaluator` | `98f4ced6c15479b9c4e5154bc42f0afe7ff232165c89963013ebf6d1d99c2090` | `98f4ced6c15479b9c4e5154bc42f0afe7ff232165c89963013ebf6d1d99c2090` | `95d83a8dcc697e7b447d7a04a0c8ae72bbca66b8913782ee72b8aba84836eba2` | **MATCH** |

The **real** content mismatch (beyond Windows CRLF checkout) is in the **`circular_sources` loop (line 34)** for the three HTML files below.

---

## 2. The Three `circular_sources` HTML Files

| File | Manifest `source_sha256` | Current disk raw (CRLF) SHA-256 | Current disk LF / Git blob SHA-256 |
|---|---|---|---|
| `evaluation/held_out/rbi/sources/RBI_2023_24_53_penal_charges.html` | `5550fdfbdac4d11ee68b0bb2d0a548dfc258239459ea9bc5956d0851738db6aa` | `0ab1f2eca338327c6856855bcb8c519e60fb1277f7500c5d9cd6da5419ca08fb` | `45466b3a9527f2e72fbcec722525d3170b26351db696c680a075d7a83537b3b7` |
| `evaluation/held_out/rbi/sources/RBI_2023_24_55_floating_rate_emi.html` | `90370a2fa081ff2997e952442f0b6d464ad15e33fa54d77d4532fa2a57eaa35b` | `c08573559b993925d28a1c334b0653c0d1678b54be2dc7fd942f65eb5625c7a5` | `8ab8e5a3f968e3a8666ed928c85275ce9dfc89791b6e400c634abb3d92415552` |
| `evaluation/held_out/rbi/sources/RBI_2023_24_40_compromise_settlements.html` | `3cf5a34ec738bf9d1a892bf820693b2ede02aeb0e80f1bef149c3d647c7b731b` | `01c55ce31265297041020b147e104b63420d4f58172f22d08993db1d1df0fcf4` | `d3e53658d093b1d83a259596133459dcc98bdeedeb37e59b1346aae3e6d07ad0` |

---

## 3. Full Git History of Each HTML File

Each of the three files has **exactly 1 commit** in repository history:

- **Commit:** `4afd08844f63ccee6d6f9f26001182739442ec68` (`2026-12-07`, `fix(track-b): Round 2 fixes`)

| File | Committed blob (LF) SHA-256 | Matches manifest (raw / LF / CRLF)? |
|---|---|---|
| `RBI_2023_24_53_penal_charges.html` | `45466b3a9527f2e72fbcec722525d3170b26351db696c680a075d7a83537b3b7` | **NO** (raw: no, LF: no, CRLF: no) |
| `RBI_2023_24_55_floating_rate_emi.html` | `8ab8e5a3f968e3a8666ed928c85275ce9dfc89791b6e400c634abb3d92415552` | **NO** (raw: no, LF: no, CRLF: no) |
| `RBI_2023_24_40_compromise_settlements.html` | `d3e53658d093b1d83a259596133459dcc98bdeedeb37e59b1346aae3e6d07ad0` | **NO** (raw: no, LF: no, CRLF: no) |

---

## 4. Conclusion: **Possibility (B)**

**Possibility (B) is proven:** the manifest's `source_sha256` values **never matched any committed version** of the three HTML files — not raw bytes, not LF-normalised bytes, and not CRLF-normalised bytes. Each file has only a single commit (`4afd088`, 2026-12-07) and has never been modified in git since it was committed.

---

## 5. Line-Ending Finding

- `core.autocrlf` is `true` and there is no `.gitattributes` file in the repo root.
- **First 200 bytes (hex) of `RBI_2023_24_53_penal_charges.html` on Windows disk (CRLF `0d 0a`):**
  ```text
  0d 0a 3c 21 44 4f 43 54 59 50 45 20 68 74 6d 6c 20 50 55 42 4c 49 43 20 22 2d 2f 2f 57 33 43 2f 2f 44 54 44 20 58 48 54 4d 4c 20 31 2e 30 20 54 72 61 6e 73 69 74 69 6f 6e 61 6c 2f 2f 45 4e 22 20 22 68 74 74 70 3a 2f 2f 77 77 77 2e 77 33 2e 6f 72 67 2f 54 52 2f 78 68 74 6d 6c 31 2f 44 54 44 2f 78 68 74 6d 6c 31 2d 74 72 61 6e 73 69 74 69 6f 6e 61 6c 2e 64 74 64 22 3e 0d 0a 3c 68 74 6d 6c 20 6c 61 6e 67 3d 22 65 6e 22 20 78 6d 6c 6e 73 3d 22 68 74 74 70 3a 2f 2f 77 77 77 2e 77 33 2e 6f 72 67 2f 31 39 39 39 2f 78 68 74 6d 6c 22 3e 0d 0a 3c 68 65 61 64 3e 0d 0a 20 20 20 20 3c 6d 65 74 61 20 63 68
  ```
- **First 200 bytes (hex) of the same file in git `HEAD` blob (LF `0a`):**
  ```text
  0a 3c 21 44 4f 43 54 59 50 45 20 68 74 6d 6c 20 50 55 42 4c 49 43 20 22 2d 2f 2f 57 33 43 2f 2f 44 54 44 20 58 48 54 4d 4c 20 31 2e 30 20 54 72 61 6e 73 69 74 69 6f 6e 61 6c 2f 2f 45 4e 22 20 22 68 74 74 70 3a 2f 2f 77 77 77 2e 77 33 2e 6f 72 67 2f 54 52 2f 78 68 74 6d 6c 31 2f 44 54 44 2f 78 68 74 6d 6c 31 2d 74 72 61 6e 73 69 74 69 6f 6e 61 6c 2e 64 74 64 22 3e 0a 3c 68 74 6d 6c 20 6c 61 6e 67 3d 22 65 6e 22 20 78 6d 6c 6e 73 3d 22 68 74 74 70 3a 2f 2f 77 77 77 2e 77 33 2e 6f 72 67 2f 31 39 39 39 2f 78 68 74 6d 6c 22 3e 0a 3c 68 65 61 64 3e 0a 20 20 20 20 3c 6d 65 74 61 20 63 68 61 72 73 65
  ```
- Line endings explain **why the four top-level entries failed on Windows disk** (all four match their git LF blobs). Line endings do **NOT** explain the three `circular_sources` HTML mismatches — neither LF nor CRLF matches `source_sha256` for any of the three.

---

## 6. What Was NOT Done

- Did **not** regenerate `benchmark_manifest.json`.
- Did **not** edit, re-save, re-download, or normalise any file under `evaluation/`.
- Did **not** open or read the contents of the gold dataset (only computed SHA-256 over its raw bytes).
- Did **not** modify `tests/eval/test_held_out_reproducibility.py`.

## Part A — `ocria` extra verification

Installed `pip install -e ".[dev,ocr,ocria,api]"` (`liteparse-2.23.4`) and re-ran:
```text
pytest tests/test_docintel/test_ocria_engine.py tests/test_docintel/test_ocr_default_flip.py -q
...............                                                          [100%]
```
**15 passed, 0 failed, 0 skipped** (`8m4s`). All three previous failures (`test_p190`, `test_p181`, `test_p182`) now pass, dropping the full-suite failure count from **8 → 5** (4 pre-existing OCR baselines + 1 held-out checksum mismatch above). No code was changed.

---

## Repair Applied (Commit 1: `850d111`, Commit 2: manifest correction)

### 1. `.gitattributes` added (Commit 1: `850d111`)
```gitattributes
# Held-out evaluation assets are checksummed byte-for-byte by
# tests/eval/test_held_out_reproducibility.py via Path.read_bytes().
# Git must never rewrite their line endings on any platform.
evaluation/held_out/** -text
src/agents/prompts/a1_extractor.md -text
tests/eval/run.py -text
```
**Decision on JSON / other checksummed files:** Protected `evaluation/held_out/**` (covers the HTML sources **plus** `held_out_gold.json` and `held_out_clauses.json`), `src/agents/prompts/a1_extractor.md` (`frozen_prompt`), and `tests/eval/run.py` (`evaluator`) because `tests/eval/test_held_out_reproducibility.py` hashes all of them directly with `Path.read_bytes()`. Without `-text`, Windows (`core.autocrlf=true`) rewrites all four to CRLF and fails even before reaching `circular_sources`.

Re-checkout applied cleanly to those paths only (preserving unrelated working-tree files), and `git status --porcelain evaluation/` was empty.

### 2. Disk vs `4afd0884` blob verification (all 3 HTML files)
| File | Disk SHA-256 | `git show 4afd0884:<path>` SHA-256 | Equal? |
|---|---|---|---|
| `RBI_2023_24_53_penal_charges.html` | `45466b3a9527f2e72fbcec722525d3170b26351db696c680a075d7a83537b3b7` | `45466b3a9527f2e72fbcec722525d3170b26351db696c680a075d7a83537b3b7` | **True** |
| `RBI_2023_24_55_floating_rate_emi.html` | `8ab8e5a3f968e3a8666ed928c85275ce9dfc89791b6e400c634abb3d92415552` | `8ab8e5a3f968e3a8666ed928c85275ce9dfc89791b6e400c634abb3d92415552` | **True** |
| `RBI_2023_24_40_compromise_settlements.html` | `d3e53658d093b1d83a259596133459dcc98bdeedeb37e59b1346aae3e6d07ad0` | `d3e53658d093b1d83a259596133459dcc98bdeedeb37e59b1346aae3e6d07ad0` | **True** |

All four top-level entries (`gold_dataset`, `clauses_dataset`, `frozen_prompt`, `evaluator`) also verified `match=True` on raw Windows disk.

### 3. Old vs new `source_sha256` values in `benchmark_manifest.json`
| File | Previous `source_sha256` (preserved in `source_sha256_corrected.previous`) | Corrected `source_sha256` (`4afd0884` blob) |
|---|---|---|
| `RBI_2023_24_53_penal_charges.html` | `5550fdfbdac4d11ee68b0bb2d0a548dfc258239459ea9bc5956d0851738db6aa` | `45466b3a9527f2e72fbcec722525d3170b26351db696c680a075d7a83537b3b7` |
| `RBI_2023_24_55_floating_rate_emi.html` | `90370a2fa081ff2997e952442f0b6d464ad15e33fa54d77d4532fa2a57eaa35b` | `8ab8e5a3f968e3a8666ed928c85275ce9dfc89791b6e400c634abb3d92415552` |
| `RBI_2023_24_40_compromise_settlements.html` | `3cf5a34ec738bf9d1a892bf820693b2ede02aeb0e80f1bef149c3d647c7b731b` | `d3e53658d093b1d83a259596133459dcc98bdeedeb37e59b1346aae3e6d07ad0` |

### 4. Test results
- `pytest tests/eval/test_held_out_reproducibility.py -q` → **`. [100%]` (passed)**
- Full suite (`pytest tests -q`, `22m58s`, `--basetemp=D:/tmp/pytest-after-repair`):
  ```text
  ........................................................................ [ 16%]
  ........................................................................ [ 33%]
  ...........................F.................................F.F...F.... [ 50%]
  ........................................................................ [ 67%]
  ........................................................................ [ 84%]
  ...................................................................      [100%]
  ```
  **427 collected — 423 passed, 4 failed, 0 skipped.**
  ```text
  FAILED tests/test_docintel/test_api_and_pack.py::test_fix_h_retains_low_confidence_fragment_marks_clause_review_and_blocks_grounding
  FAILED tests/test_docintel/test_ocr.py::test_cascade_runs_fallback_once_and_escalates_on_double_failure
  FAILED tests/test_docintel/test_ocr.py::test_kvb_page_25_recovers_4x60_table
  FAILED tests/test_docintel/test_ocr.py::test_quality_gate_fails_on_single_low_confidence_cell_in_fifty_cell_stub
  ```
  All 4 failures are the exact pre-existing OCR baselines. **Zero** extra failures, **zero** skips.

### 5. Empty content diff proof
`git diff 4afd08844f63ccee6d6f9f26001182739442ec68 HEAD -- evaluation/held_out/rbi/sources/` returned **empty** (0 bytes changed).

### 6. What was NOT done
- Did **not** re-download, edit, reformat, re-save, or normalise any HTML source file.
- Did **not** open or read the contents of `held_out_gold.json`.
- Did **not** modify `tests/eval/test_held_out_reproducibility.py`.
- Did **not** touch `gold_dataset`, `clauses_dataset`, `frozen_prompt`, or `evaluator` entries in `benchmark_manifest.json`.
- Did **not** fix the 4 pre-existing OCR baseline failures.

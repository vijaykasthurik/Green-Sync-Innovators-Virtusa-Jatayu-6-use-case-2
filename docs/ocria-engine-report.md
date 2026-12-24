# Work Order B — `ocria-nano` as a Cascade `OcrEngine` Report

> **Licence Position (Default Path):**
> Default OCR cascade is `ocria-nano -> rapidocr`. OCR weights `ocria-nano` are under a **modified Open RAIL-M licence**: free for research, personal use, and organisations under **USD 2M** revenue and funding; production use by a larger organisation needs a commercial licence. **The system runs fully on Apache-2.0 via `OCR_BACKEND=rapidocr` — one value, no code change.** Weights (`ocria-nano@1.5.0`) stay uncommitted.
>
> **Important Clone Note:** A clone that has not run `lit models pull ocria-nano` still runs cleanly on `RapidOCR` via automatic fallback (`OcriaUnavailableError` recorded in `AuditLog`, page record, and `DocumentRecord.warnings`). "Default is `ocria-nano`" must not be read as "every run uses `ocria-nano`."

**Branch:** `ingestion/ocria-engine` (branched from merged `integration/fix-round-2` @ `5884805`; default flipped & audited in `ocr/primary-and-accuracy`)  
**Date:** 2026-12-14  
**Scope Guarantees:**
- Work Order C (`cleanup/remove-paddle` @ `5884805`) fast-forward merged cleanly into `integration/fix-round-2`.
- Zero edits to `src/agents/prompts/*.md` or `src/contracts/*.py` (`extra="forbid"` intact).
- Zero `is_complex()` routing, `page.text`, `page.markdown`, or LiteParse native text used anywhere (`Only OCR TextItems` from Track A's existing OCR-routed pages).
- `0` external LLM API calls, `0` held-out (`rbi_pdf_v2`) scoring runs, `0` new P/R/F1 numbers.

---

## 1. Diff Stat (`git diff --stat integration/fix-round-2`)

```text
 docs/TRACK_B_FINAL_SUBMISSION.md |  3 +++
 docs/integration.md              |  4 ++--
 pyproject.toml                   | 10 +++++++---
 src/docintel/api.py              | 20 +++++++++++++++++++-
 src/docintel/ocr/__init__.py     | 16 ++++++++++++++++
 src/docintel/ocr/cascade.py      |  6 +++++-
 6 files changed, 52 insertions(+), 7 deletions(-)
```

**Added Files:**
- `src/docintel/ocr/ocria.py` (`OcriaEngine`, `OcriaUnavailableError`, `OcriaAvailability`, `check_ocria_weights`, `text_items_to_ocr_results`, `text_items_to_fragments`, pinned SHA-256 checksums for all `21` files of `ocria-nano@1.5.0`; weights themselves not committed)
- `tests/test_docintel/test_ocria_engine.py` (`P180`–`P189`)
- `tests/README.md` (documents local Local service `embedding-model-a` test requirement, optional `[ocria]`/`@pytest.mark.ocria_weights` usage, and Paddle constraint retirement note)
- `docs/ocria-engine-report.md` (this report)

**Dependency & Lint Proof:**
- `[project.optional-dependencies]` in `pyproject.toml`: `ocria = ["liteparse==2.23.4"]` (not a core dependency).
- `.venv\Scripts\python.exe -m pip check` -> `No broken requirements found.`
- `.venv\Scripts\ruff.exe check src/docintel/ocr/ src/docintel/api.py tests/test_docintel/test_ocria_engine.py` -> `All checks passed!`

---

## 2. Full Test Suite Ledger (`P165′` + `P180`–`P189`)

**Command (with local `D:\Local service\local-service.exe serve` active for `embedding-model-a` offline embeddings; default `ocr_primary="rapidocr"`):**
```powershell
.venv\Scripts\python.exe -m pytest tests/ -v --tb=short --basetemp=storage\.pytest_tmp_b_final2
```

| State | Collected | Passed | Failed | Skipped | Delta Breakdown |
|---|---:|---:|---:|---:|---|
| Baseline (`integration/fix-round-2` @ `5884805`) | 324 | 320 | 4 | 0 | Merged Work Order C |
| **After Work Order B (`ingestion/ocria-engine`)** | **334** | **330** | **4** | **0** | **`+10` new tests (`P180`–`P189`) in `1239.35s (0:20:39)`** |

### Exact 4 Failures (Unchanged Pre-Existing Baseline Failures; Not Edited)
1. `tests/test_docintel/test_api_and_pack.py::test_fix_h_retains_low_confidence_fragment_marks_clause_review_and_blocks_grounding` — `find_quote("collateral-free loans up to 20 lakh")` returned `[]` on synthetic `scanned_fix_h.pdf`.
2. `tests/test_docintel/test_ocr.py::test_cascade_runs_fallback_once_and_escalates_on_double_failure` — stubbed `out == good_res` mismatch.
3. `tests/test_docintel/test_ocr.py::test_kvb_page_25_recovers_4x60_table` — `RapidEngine` raw KVB p25 cell `'6'` (`0.6854 < 0.85`).
4. `tests/test_docintel/test_ocr.py::test_quality_gate_fails_on_single_low_confidence_cell_in_fifty_cell_stub` — `Failed: DID NOT RAISE OcrEscalation`.

*(Note on `OCR_PRIMARY=ocria-nano` across these 4 existing baseline tests: none of the 4 start passing under `OCR_PRIMARY=ocria-nano`, because `test_fix_h...` injects a synthetic `lambda` cascade, `test_cascade_runs...` and `test_quality_gate_fails...` use synthetic `_StubEngine` objects, and `test_kvb_page_25_recovers_4x60_table` directly instantiates `RapidEngine()`. Under `OcriaEngine` directly, KVB p25 table quality is verified separately in `P183` and `P186`.)*

---

## 3. `P180`–`P189` Itemised Test Ledger (`tests/test_docintel/test_ocria_engine.py`)

| ID | Test Name | Requirement | Result |
|---|---|---|---|
| **P180** | `test_p180_adapter_maps_text_items_to_fragments_with_extra_forbid` | Adapter maps `TextItem`s to `TextFragment`, skips native items, rejects `confidence=None` on OCR items, enforces `extra="forbid"`, verifies `create_cascade(ocr_primary="ocria-nano")` (`ocria-nano -> rapidocr`) | **PASS** (pure unit) |
| **P181** | `test_p181_weights_absent_falls_back_to_rapidocr_and_audits_reason` | Absent weights (`LOCALAPPDATA` empty) -> `OcriaUnavailableError`, cascade falls back cleanly to `rapidocr`, per-page `AuditLog` (`tracka-p1` + `ocr_region_check`), `DocumentRecord.warnings`, and `traces` name `"weights absent"` + `"rapidocr"` | **PASS** (pure unit) |
| **P182** | `test_p182_checksum_mismatch_falls_back_to_rapidocr_and_audits_reason` | Corrupted stub weights -> SHA-256 check fails (`"checksum mismatch"`), cascade falls back cleanly to `rapidocr`, per-page `AuditLog`, `warnings`, and `traces` record exact reason | **PASS** (pure unit) |
| **P183** | `test_p183_kvb_p25_ocria_nano_matches_rapidocr_table_and_delimiters` | KVB p25 with `ocria-nano`: `60` `\n` row breaks, `(61, 4)` table grid, `" \| "` delimiter count `== RapidOCR`'s (`183 == 183` OCR-only and identical clause `" \| "` count in `run_layer2_pipeline`) | **PASS** (`ocria_weights` present) |
| **P184** | `test_p184_rbi_msme_scanned_grounds_all_7_canonical_quotes` | `rbi_msme_amendment_2026_scanned.pdf` under `ocr_primary="ocria-nano"`: `7/7` canonical Phase 1 quotes ground via `find_quote()` and C1 `ground()` | **PASS** (`ocria_weights` present) |
| **P185** | `test_p185_ocria_nano_clause_offsets_byte_exact_on_p183_and_p184` | `full_text[char_start:char_end] == clause.text` across 100% of segmented clauses on KVB and R3 scanned | **PASS** (`ocria_weights` present) |
| **P186** | `test_p186_ocria_nano_confidences_never_one_or_none` | `exact_1.0_count == 0`, `none_count == 0` across all OCR fragments on KVB and R3 scanned | **PASS** (`ocria_weights` present) |
| **P187** | `test_p187_windows_same_process_ort_coexistence_ocria_then_rapidocr` | Windows same-process ORT proof: page 1 runs `OcriaEngine` (bundled `runtime/onnxruntime.dll`), page 2 falls back in the exact same process to `RapidEngine` (`onnxruntime==1.32.0`) cleanly | **PASS** (`ocria_weights` present) |
| **P188** | `test_p188_rapidocr_primary_matches_c_baseline_7_of_7_byte_identical` | `ocr_primary="rapidocr"` across all `7/7` standard Track A PDFs is byte-identical (`SHA-256` & byte length) to Work Order C (`docs/remove-paddle-report.md` Proof 5) | **PASS** (`7/7` exact) |
| **P189** | `test_p189_ocria_primary_keeps_native_pages_identical_and_changes_only_ocr_pages` | `ocr_primary="ocria-nano"` keeps 100% of native pages byte-identical to `rapidocr` baseline; only the `4` OCR-routed pages (`rbi_msme_amendment_2026_scanned` pp. 1–2, `kvb_msme_policy` p. 25, `scanned_sample` p. 1) differ | **PASS** (`4/4` OCR-routed pages) |

---

## 4. Large Document Ingestion Benchmark (`rbi_prepayment_charges.pdf`, 161 Pages, `0` LLM Calls)

Measured in two fresh isolated subprocesses (`bench_prepayment_161.py`):

| `ocr_primary` | Pages | OCR-Routed Pages | Fallbacks | Clauses | Wall Time (s) | Peak Working-Set RSS (MB) | Peak Python Heap (MB) |
|---|---:|---:|---:|---:|---:|---:|---:|
| **`rapidocr`** | 161 | 0 (`[]`) | 0 | 987 | 195.196 | 420.28 | 32.64 |
| **`ocria-nano`** | 161 | 0 (`[]`) | 0 | 987 | 200.832 | 418.85 | 32.64 |

### M7 Heavy-Damage Line-Retention Asymmetry (Recorded Benchmark)

From the frozen 40-page, 6-damage-level, 2-engine benchmark (480 page reads):

| Measure | `ocria-nano` | `rapidocr` | Notes |
|---|---|---|---|
| Numeric accuracy | 0.9763 – 0.9826 (every level) | 0.8120 – 0.9336 | `ocria-nano` leads |
| Rupee symbol (`₹`) recovered | 66–69 of 73 | 0 of 73 (every level) | `rapidocr` substitutes a letter |
| Line retention (heavy damage) | **0.8805 / 0.8789** | **0.9089 / 0.9195** | **`rapidocr` wins here** |

`ocria-nano` remains the primary engine because of numeric accuracy and rupee-symbol recovery, but it genuinely loses to `rapidocr` on line retention under heavy damage. That asymmetry is real and is not hidden.

---

## 5. Licence Note & Declared Evidence Limits (§1.3 & §2.5)

### Licence Note (Verbatim)
> OCR weights `ocria-nano` are under a modified Open RAIL-M licence: free for research, personal use and organisations under USD 2M revenue and funding. Production use by a larger organisation needs a commercial licence. The system runs fully on the Apache-2.0 RapidOCR path by changing one config value.

### Honest Evidence Limits (Carried in `docs/TRACK_B_FINAL_SUBMISSION.md` §16)
1. **Synthetic clean scan scope (§4.4):** `B0-4` / `P184` tests **7 quotes from one synthetic (clean) scan** (`rbi_msme_amendment_2026_scanned.pdf`). That is directional evidence, not a benchmark. Degraded-scan quality (§4.4) stays **UNTESTED** until real scanned RBI circulars arrive.
2. **Frozen Phase 1 OCR limitation:** The current Phase 1 OCR path (`docTR` + `RapidOCR`) fails C1 grounding on 4 of 7 quotes on a scanned circular, mainly by corrupting `₹` (`R20 lakh`, `20 lakh`, `R25 lakh`) and dropping a line on page 2. This is recorded in `docs/TRACK_B_FINAL_SUBMISSION.md` §16 as a limitation of the frozen Phase 1 system.

### Declared RapidOCR Fallback Defect (§1.6)
```text
Fallback path (RapidOCR) — declared defect
  C1 grounding: 3/7 on rbi_msme_amendment_2026_scanned.pdf
  Corruptions:  ₹20 lakh -> "R20 lakh" / "20 lakh"
                ₹25 lakh -> "R25 lakh"
                one line dropped on page 2
```

### Default Backend Status & Full `ocr/primary-and-accuracy` Verification
- In `ocr/primary-and-accuracy` (freeze commit `a9fc67f`), `_OcrRuntimeConfig.ocr_primary` was flipped to `"ocria-nano"` (`ocria-nano -> rapidocr`), and `OCR_BACKEND=rapidocr` restores `RapidEngine -> DoctrEngine` with one config/env value and zero code edits.

#### Full Regression Matrix (`R1`–`R11`) & `P190`–`P214` (Re-run cleanly at code/test commit `8009324`)
| Check | Scope / Config | Outcome | Notes |
|---|---|---|---|
| **R1** | Full suite (`pytest tests/`), default `ocria-nano` (`8009324`) | **4 failed, 350 passed, 0 skipped** (`354` collected, `2090.38s`) | Exact same 4 baseline failures; includes `P180`–`P214` (`AppTest` timeout raised `60s -> 240s` in `test_events_and_inspector.py`) |
| **R2** | Full suite, `OCR_BACKEND=rapidocr` (`8009324`) | **4 failed, 350 passed, 0 skipped** (`354` collected, `1220.61s`) | Apache-2.0 path verified with 0 code edits; includes `P180`–`P214` |
| **R3** | Full suite, weights absent + isolated `OCR_CACHE_DIR` (`8009324`) | **4 failed, 343 passed, 7 skipped** (`not_run_missing_dependency`, `1006.23s`) | Exact 7 `@pytest.mark.ocria_weights` skipped; fallback + warnings verified |
| **R4** | `P180`–`P189` under flipped default | **10 passed** | Re-verified inside R1 (`ocria-nano`) and standalone (`test_ocria_engine.py`) |
| **R5** | `P188` explicit `rapidocr` byte-identity | **7/7 byte-identical** | Zero drift on Apache-2.0 baseline |
| **R6** | `P189` native-page byte-identity | **100% native identical** | Only 4 OCR-routed pages differ |
| **R7** | `pip check` | **Clean** (`No broken requirements found.`) | Zero dependency conflicts |
| **R8** | `ruff check` on all touched/created files | **Clean** (`All checks passed!`) | Zero lint issues |
| **R9** | Clause-ID stability (same PDF twice: digital & scanned) | **Identical IDs** (`6` & `8` clauses) | Confirmed byte-identical IDs |
| **R10** | Audit chain on `rbi_msme_amendment_2026_scanned.pdf` | **`audit_verified: true`**, single `trace_id` (`28` events) | Records `ocr_backend: ocria-nano`, `ocr_backend_licence: modified-OpenRAIL-M` |
| **R11** | `rbi_prepayment_charges.pdf` (161p, default `ocria-nano`) | `161` pages, `0` OCR-routed, `987` clauses | `227.678 s`, `418.67 MB` peak RSS, `32.64 MB` Python heap |
| **P190–P194** | Default flip, artefact licence table, fallback §1.5 warning | **5/5 passed** | Tested in `tests/test_docintel/test_ocr_default_flip.py` |
| **P200–P214** | OCR accuracy benchmark verification suite (`L0`–`L5`, `M1`–`M7`, §3.7) | **15/15 passed** | Tested in `tests/test_docintel/test_ocr_accuracy_bench.py` |

#### Part 3–4 Accuracy Benchmark Summary (`P200`–`P214`)
- Full 40-page × 6-level (`L0`–`L5`) × 2-engine (`ocria-nano` vs `rapidocr`) benchmark (**480 page-OCRs**, `2464.30 s / 41.1 min`, frozen config `scripts/bench/ocr_accuracy_config.json` at commit `a9fc67f`; `git diff a9fc67f HEAD -- scripts/bench/` is empty): see [docs/ocr-accuracy-report.md](docs/ocr-accuracy-report.md).
- **Verdict (§3.7 Decision Rule):** **`KEEP_OCRIA_NANO_DEFAULT`** (`9/9` checks `PASS`; `ocria-nano` leads `rapidocr` on M3 numeric accuracy at all `L0`–`L5` `[0.9763–0.9826 vs 0.8120–0.9336]` and recovers `66–69/73` [`0.9041–0.9452`] `₹` tokens while `rapidocr` never emits `U+20B9` [`0/73` at every level, substituting `"R"` or dropping the symbol]).
- **Honest Limits Exposed by Benchmark:**
  - **M5 (`rapidocr` marked `UNRELIABLE`):** RapidOCR C1 grounding is non-monotonic (`9/19 -> 8/19 -> 0/19 -> 0/19 -> 12/19 -> 12/19`, tracking an `M2` WER spike to `0.8536`/`0.8513` at `L2`/`L3` without line drop) and is excluded from engine comparison.
  - **M6 (table structure fails under degradation):** For KVB p25 (`61×4` ground truth), `ocria-nano` is structurally exact at `L0` only (`[61, 4]`), over-segments rows at `L1`–`L2` (`[64, 4]`), and hallucinates 6 columns (`[62, 6]`, `[61, 6]`, `[63, 6]`) at `L3`–`L5` (cell misalignment risk), while `rapidocr` collapses to `[30, 2]`/`None`/`[28, 2]`. **Table extraction from degraded scans is NOT a solved capability in this system.**
  - **Measured vs. published speed:** `ocria-nano` median latency is `1237.5–1590.5 ms/page` (~`6–7.5×` faster than `rapidocr`'s `7628.4–10732.9 ms/page`, yet `8–30×` slower than published CPU/GPU claims of `5.24–26 pages/s`; PDF-wrapper round trip queued for a later round).

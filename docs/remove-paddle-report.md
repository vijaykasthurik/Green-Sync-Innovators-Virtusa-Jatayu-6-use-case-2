# Work Order C — Remove PaddleOCR / `PaddleEngine` / `OCR_ENABLE_PADDLE` Report

**Branch:** `cleanup/remove-paddle` (branched cleanly from `integration/fix-round-2` @ `d24861f`)  
**Date:** 2026-12-13 / 2026-12-14  
**Scope Guarantees:**
- Zero commits to `integration/fix-round-2` (`d24861f` untouched) and zero mixing with `ingestion/liteparse` (`8ce91a6` untouched).
- Zero edits to `src/agents/prompts/*.md`.
- Zero edits to `src/contracts/*.py` (`extra="forbid"` unchanged).
- Zero live external LLM API calls (`0` calls).
- Zero held-out (`rbi_pdf_v2`) scoring or inspection.

---

## Proof 1 — Deleted Files, Diffs, and Zero Code References

### Removed & Modified Files
| File | Action | Summary of Change |
|---|---|---|
| `src/docintel/ocr/paddle.py` | **Deleted** (`git rm -f`) | Removed `PaddleEngine` and `_get_ppstructure` / `_parse_html_table` (`145` lines deleted). |
| `src/docintel/ocr/__init__.py` | **Modified** (`-2` lines) | Removed `from src.docintel.ocr.paddle import PaddleEngine` and `"PaddleEngine"` from `__all__`. |
| `src/docintel/ocr/cascade.py` | **Modified** (`+3 / -24` lines) | Removed `PaddleEngine` import, `_OcrRuntimeConfig.ocr_enable_paddle`, `enable_paddle` param, `OCR_ENABLE_PADDLE` env lookup, `"paddle"` / `"paddleocr"` / `"paddle-ppstructure-v3"` dispatch branch, and `PaddleEngine` fallback branch. `create_cascade()` now swaps only between `RapidEngine()` and `DoctrEngine()` (default `rapidocr` primary, `doctr` fallback). |
| `pyproject.toml` | **Modified** (`-2` lines) | Removed `# WARNING: paddlepaddle==2.6.2 constrains protobuf<=3.20.2 ... Keep OCR_ENABLE_PADDLE off.` comments under `[project.optional-dependencies]`. |
| `tests/test_docintel/test_harden.py` | **Modified** (`+3 / -3` lines) | Renamed synthetic stub engine label `"paddle-ppstructure-v3"` to `"stub-structured"` in 2 tests. |
| `tests/test_docintel/test_numbers.py` | **Modified** (`+2 / -2` lines) | Renamed synthetic stub engine label `"paddle-ppstructure-v3"` to `"stub-structured"` in 1 test. |
| `tests/test_docintel/test_ocr.py` | **Modified** (`+12 / -17` lines) | Renamed `"paddle-ppstructure-v3"` stub labels to `"stub-structured"`; updated `test_create_cascade_swaps_engines_by_flag` to assert `default` (`rapidocr`/`doctr`), `ocr_primary="rapidocr"` (`rapidocr`/`doctr`), and `ocr_primary="doctr"` (`doctr`/`rapidocr`); deleted obsolete `test_create_cascade_uses_doctr_fallback_by_default_and_gates_paddle`. |

### Zero-Reference & Lint Verification
```powershell
git grep -n -i "paddle" -- src/ tests/ scripts/ pyproject.toml
# Exit code: 1 (0 matches in code, tests, scripts, and packaging config)

.venv\Scripts\ruff.exe check src/docintel/__init__.py src/docintel/ocr/ src/docintel/api.py tests/test_docintel/test_ocr.py tests/test_docintel/test_harden.py tests/test_docintel/test_numbers.py
# All checks passed!
```
*(Historical integration records and frozen diff archives under `docs/` and `integration/` retain archival mentions untouched.)*

---

## Proof 2 — Test Updates Without Weakening Assertions

| Test File & Case | Change | Property Preserved |
|---|---|---|
| `tests/test_docintel/test_harden.py::test_ocr_cache_key_and_warm_hit_skips_engine` | Stub engine name `"paddle-ppstructure-v3"` -> `"stub-structured"` (2 occurrences) | Verifies distinct cache keys per engine name and warm cache hit skipping engine calls. |
| `tests/test_docintel/test_harden.py::test_per_page_watchdog_skips_slow_page_and_continues` | Stub fallback engine name -> `"stub-structured"` | Verifies per-page OCR timeout escalation without halting remaining pages. |
| `tests/test_docintel/test_numbers.py::test_double_read_disagree_routes_to_human_regardless_of_confidence` | Stub engine name -> `"stub-structured"` (2 occurrences) | Verifies double-read numerical disagreement always escalates regardless of which engine holds higher confidence. |
| `tests/test_docintel/test_ocr.py::test_cascade_runs_fallback_once_and_escalates_on_double_failure` | Stub primary engine name -> `"stub-structured"` (2 occurrences) | Verifies fallback runs once on quality-gate failure and raises `OcrEscalation` when both fail. |
| `tests/test_docintel/test_ocr.py::test_kvb_page_25_recovers_4x60_table` | Stub unused fallback -> `"stub-structured"` | Preserves exact `RapidEngine` primary table recovery and quality-gate check on KVB page 25. |
| `tests/test_docintel/test_ocr.py::test_scanned_sample_recovers_prose_not_table` | Stub unused fallback -> `"stub-structured"` | Preserves exact `RapidEngine` prose recovery and `quality_gate` pass on `scanned_sample.pdf`. |
| `tests/test_docintel/test_ocr.py::test_quality_gate_fails_on_single_low_confidence_cell_in_fifty_cell_stub` | Stub unused fallback -> `"stub-structured"` | Preserves exact 50-cell low-confidence escalation threshold check. |
| `tests/test_docintel/test_ocr.py::test_create_cascade_swaps_engines_by_flag` | Switched second assertion from `ocr_primary="paddle"` to default + `ocr_primary="doctr"` | Verifies `create_cascade()` flag-driven swapping between the two supported engines (`rapidocr` and `doctr`). |
| `tests/test_docintel/test_ocr.py::test_create_cascade_uses_doctr_fallback_by_default_and_gates_paddle` | **Deleted** (`-1` test) | Tested removed `enable_paddle=True` flag on `create_cascade()`. |

---

## Proof 3 — Full Test Suite Before / After Ledger

**Command (with local `local-service serve` on `127.0.0.1:11434` for offline `embedding-model-a` embeddings; `0` live LLM calls):**
```powershell
.venv\Scripts\python.exe -m pytest tests/ -v --tb=short --basetemp=storage\.pytest_tmp_c3
```

| State | Collected | Passed | Failed | Skipped | Delta Breakdown |
|---|---:|---:|---:|---:|---|
| Baseline (`d24861f` on `integration/fix-round-2`) | 325 | 321 | 4 | 0 | Baseline reference |
| After Paddle Removal (`cleanup/remove-paddle`) | 324 | 320 | 4 | 0 | `-1` (`test_create_cascade_uses_doctr_fallback_by_default_and_gates_paddle` deleted); `989.16s (0:16:29)` |

### Exact 4 Failures (Unchanged Pre-Existing Track A Baseline Failures)
1. `tests/test_docintel/test_api_and_pack.py::test_fix_h_retains_low_confidence_fragment_marks_clause_review_and_blocks_grounding` — `find_quote("collateral-free loans up to 20 lakh")` returned `[]` on synthetic `scanned_fix_h.pdf` image.
2. `tests/test_docintel/test_ocr.py::test_cascade_runs_fallback_once_and_escalates_on_double_failure` — stubbed `out == good_res` assertion failed cleanly (`blurry` result mismatch).
3. `tests/test_docintel/test_ocr.py::test_kvb_page_25_recovers_4x60_table` — `quality_gate(results).passed is False` (`confidence: 1/244 line(s) below 0.85 (min=0.685, mean=0.988)`).
4. `tests/test_docintel/test_ocr.py::test_quality_gate_fails_on_single_low_confidence_cell_in_fifty_cell_stub` — `Failed: DID NOT RAISE OcrEscalation`.

*(Note: An intermediate verification run performed before starting the local Local service daemon produced `5 failed, 317 passed, 2 skipped` solely because `test_layer5_policy_topic_guard_prevents_prepayment_mismatch` failed to connect to `http://localhost:11434` and 2 `@pytest.mark.live_local` tests skipped. With `D:\Local service\local-service.exe serve` active, all 3 Local service-dependent tests pass.)*

---

## Proof 4 — Fresh Virtual Environment & Dependency Health

A clean virtual environment (`fresh_c_venv`) was created outside the repository and installed editable directly from the updated `pyproject.toml` (`pip install --cache-dir storage\.pip_cache -e .`):

```text
pip check                               -> No broken requirements found.
python -m streamlit --version           -> Streamlit, version 1.68.0
protobuf                                -> 7.37.0 (> 3.20.2, no Paddle conflict)
streamlit                               -> 1.68.0
onnxruntime                             -> 1.32.0
numpy                                   -> 2.4.6
pymupdf                                 -> 2.2
rapidocr-onnxruntime                    -> 1.4.4
python-doctr                            -> 1.2.0
torch                                   -> 2.15.0 (2.15.0+cpu)
standard chat API                                  -> 3.68.0
pydantic                                -> 2.14.4
```
Active repo `.venv` was also verified (`pip check` -> `No broken requirements found.`; `protobuf 7.36.2`, `streamlit 1.68.0`, `onnxruntime 1.32.0`).

---

## Proof 5 — Byte-Identical Track A Outputs Across All 7 Standard PDFs

Running `process_document(rel_path, doc_type)` across all 7 PDFs under `tests/fixtures/track_a/pdfs/` before (`d24861f`) and after (`cleanup/remove-paddle`) edits, serializing `{"record_excl_ingested_at": rec_dict, "registry": reg_dict}` with `json.dumps(..., sort_keys=True, ensure_ascii=False, indent=2)` (`ingested_at` timestamp excluded as volatile wall-clock metadata):

`ALL_BYTE_IDENTICAL = True` (7 / 7 exact SHA-256 and byte-length matches)

| PDF Fixture | Bytes | Before SHA-256 (`d24861f`) | After SHA-256 (`cleanup/remove-paddle`) | Match |
|---|---:|---|---|---|
| `rbi_msme_amendment_2026.pdf` | 29,723 | `647f1c9c1f66a9c5a24a9c888438491ae18d0cdda5c332675459c12ffa0cac59` | `647f1c9c1f66a9c5a24a9c888438491ae18d0cdda5c332675459c12ffa0cac59` | Exact |
| `rbi_ucb_credit_facilities_2026.pdf` | 58,284 | `81d90d4f121bce75e775521f1f50eb15c1fbeafb6a954f0a6e36c77be274a928` | `81d90d4f121bce75e775521f1f50eb15c1fbeafb6a954f0a6e36c77be274a928` | Exact |
| `rbi_msme_amendment_2026_scanned.pdf` | 30,061 | `00ec696af012e8390de518a2dea6254bef06bd7f4017a7292c8c4a7debf46992` | `00ec696af012e8390de518a2dea6254bef06bd7f4017a7292c8c4a7debf46992` | Exact |
| `rbi_msme_master_direction_2026.pdf` | 396,570 | `63257165692038ec53c571ed06db42d802d3085df61ec22106e32d3d958283e0` | `63257165692038ec53c571ed06db42d802d3085df61ec22106e32d3d958283e0` | Exact |
| `kvb_msme_policy.pdf` | 833,847 | `0200c67632242c183662f9e0c3f4a4bf73649945c2d9586151ae6305579df7ca` | `0200c67632242c183662f9e0c3f4a4bf73649945c2d9586151ae6305579df7ca` | Exact |
| `scanned_sample.pdf` | 26,167 | `1111927a5ed6327ca879602da82bd751f0a749f7686a3fe25bda855508253f36` | `1111927a5ed6327ca879602da82bd751f0a749f7686a3fe25bda855508253f36` | Exact |
| `rbi_prepayment_charges.pdf` | 3,830,197 | `575cc24af7595819f1569ff957647e89cfdb02d73659a413b823f62a892b304c` | `575cc24af7595819f1569ff957647e89cfdb02d73659a413b823f62a892b304c` | Exact |

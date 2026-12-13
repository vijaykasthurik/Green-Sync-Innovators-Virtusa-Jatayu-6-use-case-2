# Track A + Track B Integration Log

**Target Base:** Track B (`D:\Virtusa\Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2`, branched from `track-b/fix-round-3` @ `dce9183` onto `integration/track-a-b`)  
**Track A Source:** `D:\Virtusa\Jatayu_UC2_Susai (2)\Jatayu_UC2_Susai (2)` (branch `track-a/final` @ `29868ab`)

---

## Stage 0 — Inventory (Completed)

- **Git state recorded:**
  - Track A (`track-a/final` @ `29868ab`): `29868ab test(docintel): add permanent Part 5 close-out tests...`, `2918405 fix(docintel,ocr): fix B1/B5 and C1-C5...`, `677ba6d fix(ingestion,docintel)...`, `eefbdd9 fix(contracts,pack,tables)...`, `59795d9 docs(track-a): add Round 3 fixes...` (plus untracked docs/PDFs inside folder).
  - Track B (`integration/track-a-b` created from `track-b/fix-round-3` @ `dce9183`): `dce9183` (Round 3), `4afd088` (Round 2), `b029db1` (Layer 3–5 flow), `2b41e55` (conflict before diff), `4ba6cc1` (ground A2 quotes).
- **Contract & Doc Diffs Saved:**
  - Staged `integration/contracts_a/{enums,fragment,clause,document,context}.py` and `integration/contracts_b/{enums,fragment,clause,document,context}.py`.
  - Staged `integration/interface_contract_a.md`, `integration/interface_contract_b.md`, `integration/pyproject_a.toml`, and `integration/pyproject_b.toml`.
  - Generated full comparison and diff in [`integration/contract_diff.md`](../integration/contract_diff.md). Zero changes made under `src/`.
- **Additional overlap discovered:** `context.py` (`requires_review`, `review_reasons`, `_sync_review_flags`), `settings.py` (Track A `src/contracts/settings.py` vs Track B `config/settings.py`), and `src/contracts/__init__.py` also differed beyond the initial 4 files.
- **Note on external docs:** `RUN_INTEGRATION_test.md` was searched across `D:\Virtusa` and was not present in either repository.
- **Exit Gate 0:** PASSED (`integration/contract_diff.md` created cleanly; `src/` unmodified).

---

## Stage 1 — Dependencies (Completed)

- Installed `python-doctr>=1.0` (`1.2.0`) alongside explicit three-way constraints `numpy==2.4.6`, `onnxruntime==1.32.0`, `streamlit==1.68.0`, `protobuf==7.36.2`, and `torch==2.15.0`, excluding `paddlepaddle` / `paddleocr` (`paddlepaddle==2.6.2` forces `protobuf<=3.20.2`, breaking `streamlit` / `onnxruntime`).
- Updated `pyproject.toml` with explicit `numpy>=1.26,<3`, `onnxruntime>=1.20`, and `python-doctr>=1.0` (removed Paddle from active `ocr` extra with warning comment; `OCR_ENABLE_PADDLE` source comment will be added when `src/docintel/ocr/cascade.py` is imported in Stage 3). *(Note: `"OCR_ENABLE_PADDLE must stay off"` constraint retired 14 Dec 2026 — Paddle removed, protobuf unpinned in `cleanup/remove-paddle` @ `5884805`.)*
- **Resolved pinned versions in merged `.venv`:**
  `PyMuPDF==2.2`, `rapidocr-onnxruntime==1.4.4`, `python-doctr==1.2.0`, `torch==2.15.0`, `torchvision==0.29.2`, `onnx==1.23.2`, `onnxruntime==1.32.0`, `numpy==2.4.6`, `protobuf==7.36.2`, `openai==3.65.0`, `streamlit==1.68.0`, `pydantic==2.14.4`, `pydantic-settings==2.16.4`, `SQLAlchemy==2.1.10`, `httpx==0.29.0`, `tenacity==9.2.1`, `sentence-transformers==6.3.0`, `feedparser==6.0.14`, `beautifulsoup4==4.15.0`, `lxml==6.2.1`, `opencv-python-headless==5.1.0.95`.
- **Exit Gate 1:** PASSED (`pip check` -> `No broken requirements found.`; `import fitz, rapidocr_onnxruntime, doctr, torch, openai, streamlit, onnxruntime, numpy` -> `ALL IMPORTS OK`).

---

## Stage 2 — Reconcile `src/contracts/` & `docs/INTERFACE_CONTRACT.md` (Completed)

### Field & Model Resolutions
| File / Field | Track A | Track B | Kept / Reconciled Outcome & Rationale |
|---|---|---|---|
| `enums.py` (`PageBucket`) | `TEXT_ONLY`, `HYBRID`, `OCR_NEEDED`, `EMPTY` (lowercase) | `NATIVE`, `MIXED`, `OCR`, `SCANNED` | Kept Track A's lowercase `PageBucket` (`TEXT_ONLY`/`HYBRID`/`OCR_NEEDED`/`EMPTY`); repo-wide grep confirmed Track B never references `PageBucket`, whereas Track A uses it in `router.py`, `api.py`, `inspector.py`, `preprocess.py`, and tests. |
| `enums.py` (`SourceKind`, `RelationKind`, `DocType`) | Lowercase values + docstrings | Identical values | Kept with docstrings. |
| `fragment.py` (`TextFragment.model_config`) | `ConfigDict(frozen=True)` | `ConfigDict(extra="forbid")` | Combined as `ConfigDict(frozen=True, extra="forbid")` so fragments are both hashable for Track A and strict against undeclared seam fields (`§2.4`). |
| `fragment.py` (new fields & bounds) | `warnings`, `lexical_checks`, `block_index: int = Field(ge=0)` | `groundable`, `low_confidence`, `lexical_doubt` | Kept all Track A verification fields + `ge=0` bound on `block_index`. |
| `fragment.py` (validators) | Native forbids doubt/low_conf; auto-sets `groundable=False` when low_conf/lexical_doubt/warnings | Native requires `confidence == 1.0`, `ocr_engine is None`; OCR requires `confidence < 1.0`, non-empty `ocr_engine.strip()` | Merged all checks into `_validate_source_invariants`. |
| `clause.py` (`Clause.model_config`, containers) | `frozen=True`, `heading_path: tuple`, `fragments: tuple`, `review_reasons`, `_sync_review_flags` | `extra="forbid"`, `min_confidence` empty guard, `has_non_groundable`, `has_lexical_doubt`, `needs_human_review` | Kept `ConfigDict(frozen=True, extra="forbid")`, Track A tuple containers + `_sync_review_flags` + `review_reasons`, and all Track B property helpers & empty-list `min_confidence` guard. |
| `clause.py` (`ClauseRegistry`) | `find_quote` (raw offset, suppresses `groundable=False` spans) | `extra="forbid"`, `find_quote_spans` + `find_quote` | Set `extra="forbid"`; `find_quote_spans()` returns all exact raw spans (enabling C1 to emit `fragment_not_groundable` distinct from `quote_not_present_in_source`), while `find_quote()` uses shared `_raw_fragment_spans()` and suppresses hits touching `groundable=False` fragments. |
| `document.py` (`DocumentRecord`) | `dept_ref`, `issue_date: date \| str \| None`, `issue_date_precision`, `issue_date_source_text`, `failed_page_count`, `failed_pages`, `warnings`, `_sync_issue_date_precision` | `extra="forbid"`, `= None` defaults on nullable metadata fields | Kept `extra="forbid"`, all Track A provenance/partial-date/failed-page fields + validator, and `= None` defaults on nullable fields so Track B fixtures construct cleanly. |
| `context.py` (`ContextPack`) | `requires_review`, `review_reasons`, `_sync_review_flags` | `extra="forbid"` | Kept `ConfigDict(extra="forbid")` + Track A's `requires_review`, `review_reasons`, and `_sync_review_flags`. |
| `settings.py` | Defined `Settings` & `settings` in `src/contracts/settings.py` | Defined identical `Settings` & `settings` in `config/settings.py` | Kept `Settings` definition in `src/contracts/settings.py` and re-exported from `config/settings.py` (single source of truth). |
| `obligation.py`, `envelope.py` | Absent | Present | Preserved intact. |

### Stage 2 Test Failure Observed & Root Cause
- **`test_change_intent_exposes_human_review_required_and_reasons`** (`tests/test_e2e/test_track_b_round3_fixes.py`) failed (`blocked=True, findings=[]`) when first run against the merged contracts.
  - **Cause:** Its test fixture constructed a fragment with `confidence=0.72, low_confidence=True, lexical_doubt=True, groundable=True`. Under Track A's reconciled `TextFragment._validate_source_invariants`, `low_confidence=True` or `lexical_doubt=True` forces `groundable=False`, so C1 blocked the quote (`fragment_not_groundable`) before reaching Layer 5.
  - **Fix:** Updated that test fixture to a contract-consistent `groundable=True` OCR clause (`confidence=0.91`, `ocr_engine="doctr"`, `requires_review=True`), which reaches Layer 5 and verifies `human_review_required=True` + `has_ocr` + `requires_review` on `ChangeIntent`.

- **Exit Gate 2:** PASSED (`ruff check` clean, `ruff format --check` clean across 15 files, `pytest -ra` -> **`163 passed`** including `test_interface_contract_doc_matches_src_contracts_models_and_enums` and `extra="forbid"` checks).

---

## Stage 3 — Import Track A Packages & Run Both Suites (Completed)

- Copied Track A packages & tests into Track B without overwriting Track B files:
  - `src/docintel/*` and `src/ingestion/*`
  - `tests/test_docintel/*`, `tests/test_ingestion/*`, `scripts/susai_{inspector,make_fixtures}.py`, `scripts/validate_track_a_output.py`, `scripts/make_scanned_variant.py`
  - Fixtures isolated in `tests/fixtures/track_a/{pdfs,registries,packs}/` (preserving Track B's own `tests/fixtures/packs/CP-rbi-prepayment-0001.json` and synthetic registries); updated `tests/fixtures/__init__.py` to check `track_a/` when loading Track A registries/packs.
  - Isolated Track A storage in `src/ingestion/config.py` (`sqlite:///storage/track_a/pipeline.db`, `Path("./storage/track_a")`) and `src/docintel/ocr/cache.py` (`settings.ocr_cache_dir / "track_a"`).
  - Added warning comments at `OCR_ENABLE_PADDLE` / `ocr_enable_paddle` in `src/docintel/ocr/cascade.py` explaining the `protobuf` incompatibility with Streamlit/ONNXRuntime. *(Constraint retired 14 Dec 2026 — Paddle removed, protobuf unpinned; see `docs/remove-paddle-report.md`.)*
- **Standalone Track A run on real PDF (`tests/fixtures/track_a/pdfs/rbi_msme_amendment_2026.pdf`):**
  - Produced `DocumentRecord(document_id='RBI-MSME-AMENDMENT-2026-8bc69adf', doc_type=DocType.CIRCULAR, page_count=2, ocr_page_count=0, failed_pages=[])` and `ClauseRegistry` with `6` clauses and `1907` chars (`full_text`), validated against the reconciled contracts.
- **Stage 3 Integration Findings (4 new failures diagnosed and resolved; 4 Track A pre-existing baseline failures preserved):**
  1. **Real live OCR confidence `== 1.0` (`test_c6_scanned_document_replaces_filename_placeholder_with_extracted_title`):** RapidOCR on scanned RBI headers emitted unmodified `res.confidence == 1.0`, triggering `ValidationError: OCR TextFragment requires confidence < 1.0, got 1.0` inside `src/docintel/api.py:524`. Reconciled `src/contracts/fragment.py` and `docs/INTERFACE_CONTRACT.md` so `SourceKind.OCR` permits unmodified `[0.0, 1.0]` scores (while keeping `NATIVE == 1.0`, `ocr_engine is None` for native, non-empty `ocr_engine` for OCR, and `can_auto_pass()` checks intact).
  2. **UI fixture path (`test_streamlit_extracted_text_tab_digital_and_scanned_pdfs`):** Updated `_FIXTURES_DIR` and `_UPLOAD_CACHE_DIR` in `scripts/susai_inspector.py` to `tests/fixtures/track_a/pdfs` and `storage/track_a/inspector_uploads`.
  3. **Knowledge loader tests (`test_load_policy_uses_docintel_api_seam`, `test_e_load_policy_missing_track_a_api_raises_explicit_error`):** Previously asserted `ModuleNotFoundError` because `src/docintel/api.py` did not exist yet; updated tests to test real missing-file `DocIntelError("[load] file not found: dummy.pdf")` AND `monkeypatch.setitem(sys.modules, "src.docintel.api", None)` for the missing-module path.
  4. **Four pre-existing Track A baseline failures preserved unmodified (not weakened/skipped per §2):**
     - `test_fix_h_retains_low_confidence_fragment_marks_clause_review_and_blocks_grounding`: Final C5 flags `20 lakh` missing currency marker, marking the fragment ungroundable (`find_quote` returns `[]`).
     - `test_cascade_runs_fallback_once_and_escalates_on_double_failure`: Final B1 `should_run_fallback` keeps primary on confidence-only failure and returns `CascadeResult` rather than falling back or raising `OcrEscalation`.
     - `test_kvb_page_25_recovers_4x60_table`: Raw KVB page 25 cell `'6'` scores `0.6854 < 0.85` (`quality_gate(results).passed is False`).
     - `test_quality_gate_fails_on_single_low_confidence_cell_in_fifty_cell_stub`: Final B1 `OcrCascade.run()` returns `CascadeResult(gate_passed=False)` instead of raising `OcrEscalation`.
- **Exit Gate 3:** PASSED (`pytest -ra` combined run -> **`290 passed, 4 failed, 0 skipped`** in `850.60s`; `0` Track B failures, `0` contract failures, all 4 failures are the exact pre-existing Track A Final B1/C5 architectural-shift tests).

---

## Stage 4 — Seam Swap & Side-by-Side Comparisons (Completed)

- **Seam wiring:**
  - Wired `src.docintel.api.build_context_pack` as the default `ContextPack` builder in `src/orchestrator/machine.py` (`_resolve_default_pack_builder()`), keeping `_default_pack_builder` and all fixture registries intact (`PipelineMachine(..., pack_builder=_default_pack_builder)`).
  - `src/knowledge/loader.py` delegates `load_policy()` to `src.docintel.api.process_document`.
  - Updated `src/agents/a2_verifier.py` (`A2BlindVerifier.run()`) to surface `pack.requires_review`, `pack.review_reasons`, and per-clause `[REVIEW REQUIRED]` tags inside A2's prompt payload whenever Track A marks a target clause/fragment for review (without altering any `.md` system prompt).

### Stage 4.1 — Real Registry (`process_document`) vs Fixture (`registry_rbi_amendment.json`)
| Dimension | Real PDF (`rbi_msme_amendment_2026.pdf`) | Fixture (`registry_rbi_amendment.json`) |
|---|---|---|
| `document_id` | `RBI-MSME-AMENDMENT-2026-8bc69adf` | `RBI-2025-26-206` |
| `clauses` count | `6` | `7` |
| `full_text` length | `1907` chars | `1050` chars (abbreviated paraphrase) |
| Clause IDs | `::preamble`, `::3-the-amendment-directions-modify-the`, `::3-...::a..d` | `::preamble`, `::para-4-1::a..d`, `::para-deletion`, `::effective-date` |
| Fragment count per clause | `2` to `15` (`38` total) | `1` per clause (`7` total) |
| `DocumentRecord.effective_date` | `2026-04-01` (extracted deterministically) | `None` (carried in clause text) |

- **Real wording & metadata finding:** The real PDF states `"Banks are mandated not to accept collateral security..."` (using `₹20 lakh` / `₹25 lakh`), and places paragraph 6.5 deletion inside `::3-...::d` and effective date inside `::preamble` (`15` fragments) rather than separate top-level clauses. Track A's `extract_document_meta()` set `document_meta["subject"] = "www.rbi.org.in"` from the RBI header fragment.

### Stage 4.2 — Pack Comparison (`_default_pack_builder` vs Track A `build_context_pack`)
| Field | `_default_pack_builder` | Track A `build_context_pack` |
|---|---|---|
| `pack_id` | `CP-RBI-MSME-AMENDMENT-2026-8bc69adf-0001` | `CP-rbi-msme-amendment-2026-8bc69adf-4537` (hash-suffixed) |
| `target_clauses` | `1` (`::a`) | `1` (`::a`) |
| `neighbour_clauses` | `0` (`[]`) | `2` (`::3-the-amendment-directions-modify-the`, `::b`) |
| `defined_terms` | `{}` | `{}` (or extracted definitions in full circulars) |
| `document_meta` | `{'document_id': '...'}` | `{'circular_no': 'RBI/2025-26/206', 'dept_code': 'FIDD', 'issue_date': 'February 09, 2026', 'subject': 'www.rbi.org.in'}` |
| Review propagation (scanned circular) | Preserves clause flags via `ContextPack._sync_review_flags` | Sets `requires_review=True` & `review_reasons=['confidence: 0.6112 below 0.85']` on `rbi_msme_amendment_2026_scanned.pdf` (`3/8` flagged clauses) |

- **Gap fixed during Stage 4.2:** Before integration, `A2BlindVerifier.run()` serialized `document_meta`, `defined_terms`, `neighbour_clauses`, and `target_clauses`, discarding `pack.requires_review` and `pack.review_reasons`. Adding `REVIEW WARNINGS:` and per-clause `[REVIEW REQUIRED]` markers inside `A2BlindVerifier.run()` closes the seam blind spot.
- **Exit Gate 4:** PASSED (`tests/test_orchestrator/test_stage4_seam.py` passed in `48.73s` alongside `112` Track B orchestrator/agent/e2e/knowledge tests; `ruff check` & `ruff format --check` clean).

---

## Stage 5 — Enforce Review & Provenance Markings (Completed)

- Implemented and verified all three boundary protections:
  1. **Real Track A non-groundable rejection (`C1`):** Verified on `tests/fixtures/track_a/pdfs/rbi_msme_amendment_2026_scanned.pdf` that fragments flagged by Track A's OCR confidence floor (`< 0.85`) carry `groundable=False` and fail `ground()` with `reason="fragment_not_groundable"`.
  2. **Review-marked clause escalation & auto-pass block:** Verified `can_auto_pass()` returns `False` for `requires_review=True` clauses, added a Layer 3 finalizer check in `src/orchestrator/machine.py` ensuring any clause with `needs_human_review=True` raises an explicit `Escalation(kind="low_confidence", check_failed="requires_review")` even if unextracted or disputed, and verified `ChangeIntent.human_review_required=True`.
  3. **New `failed_pages` gate (`src/checks/c4_applicability.py`, `src/orchestrator/pipeline.py`):** Added `clause_on_failed_page(clause, record)`, blocked `can_auto_pass()` when intersecting `DocumentRecord.failed_pages`, and halted Layer 5 `ChangeIntent` generation with an explicit `Escalation(check_failed="failed_pages")` and `AuditEvent(action="failed_pages_gate")` for any clause on a failed page while letting unaffected pages proceed cleanly.
- Added dedicated tests in `tests/test_orchestrator/test_stage5_review_gates.py`.
- **Exit Gate 5:** PASSED (`ruff format`, `ruff check`, `pytest -ra tests/test_orchestrator/test_stage5_review_gates.py tests/test_checks/ tests/test_orchestrator/` -> **`42 passed in 68.91s`**).

---

## Stage 6 — End-to-End Integration Verification & Unseen PDF Held-Out Benchmark (Completed)

- **Integrated CLI & fixes implemented without modifying any `.md` prompt:**
  - Created [`scripts/run_pipeline.py`](../scripts/run_pipeline.py) (`python -m scripts.run_pipeline <pdf> --profile <profile.json>`) orchestrating Track A `process_document` -> Layer 3 `PipelineMachine` -> Layers 4–6 `TrackBOrchestrator` -> C6 audit verification.
  - Added `_resolve_document_effective_date(registry, record)` in [`src/orchestrator/machine.py`](../src/orchestrator/machine.py) so `DocumentRecord.effective_date` (or commencement clause dates parsed by Track A) propagates to `verified_obligations`, `disputed_obligations`, and `Escalation.deadline` / `sla_status`, restoring active SLA computation (`sla_tier` populated on findings).
  - Updated `_serialize_models()` in [`scripts/run_pipeline.py`](../scripts/run_pipeline.py) to compute `a1_a2_same_family` and `a3_a4_same_family` across `all_resolved` models mid-run rather than only the last call.
  - Added `batch_size: int = 8` chunking in [`src/knowledge/loader.py`](../src/knowledge/loader.py)::extract_policy_forms and semantic retrieval via `HybridIndex(OllamaLocalEmbedder("bge-m3"))` in [`scripts/run_pipeline.py`](../scripts/run_pipeline.py) so full multi-page policies (`kvb_msme_policy.pdf`, `25` pages, `117` clauses, `57,193` chars) do not overflow extraction prompts.
  - Added [`tests/test_orchestrator/test_stage6_cli_and_effective_date.py`](../tests/test_orchestrator/test_stage6_cli_and_effective_date.py) (`4 passed` in `6.57s`).
- **Live end-to-end runs on real PDFs (no fixture registries):**
  - **Bare circular CLI run** (`storage/runs/stage6_rbi_amendment_bare.json`, `trace_id=run-20261208T084713Z`):
    - Input: `tests/fixtures/track_a/pdfs/rbi_msme_amendment_2026.pdf` + `tests/fixtures/standalone/bank_profile.json`.
    - Outcome: `clause_count=6`, `blocked=False`, `c3_summary="Partial verification: 4 agreed, 1 escalated"`, `findings=7`, `escalations=1`, `rejected_quotes=0`, `audit_verified=True`, `elapsed_ms=154646.97`, `http_429_count=1`, `a1.used_fallback=True` (`minimaxai/minimax-m3.1-flash`, `poolside/laguna-xs-2.1`), `a1_a2_same_family=False`, `a3_a4_same_family=False`. All `7` findings carry `effective_date="2026-04-01"`, `sla_tier="exception_record"`, source `page`, `bbox`, and traceable `fragments`.
  - **Full circular + 25-page bank policy PDF + rule repo run** (`storage/runs/stage6_rbi_with_real_policy.json`, `trace_id=run-20261208T085957Z`):
    - Input: `rbi_msme_amendment_2026.pdf` + `tests/fixtures/track_a/pdfs/kvb_msme_policy.pdf` + `tests/fixtures/standalone/rule_repository.json`.
    - Track A policy record: `KVB-MSME-POLICY-f10c4a56`, `page_count=25`, `ocr_page_count=1`, `failed_pages=[]`, surfaced page 25 OCR & lexical warnings (`confidence: 0.6854 below 0.85`, `Kamataka`, `Stee| re-rolling`, `Puniab`).
    - Outcome: `blocked=False`, `audit_verified=True`, `elapsed_ms=174220.99`; `F-001` and `F-003` produced `policy_redraft` `ChangeIntent` records targeting `KVB-MSME-POLICY-f10c4a56::part-a-policy-of-msme-credit::9-concessions-to-msmes::{c,d}`.
- **Held-out benchmark relabelling & new frozen unseen PDF evaluation (`rbi_held_out_pdf_v2`):**
  - Relabelled [`evaluation/held_out/rbi/benchmark_manifest.json`](../evaluation/held_out/rbi/benchmark_manifest.json) (`rbi_held_out_gold_v1`) as `"split": "in_sample_calibrated"`.
  - Built and froze [`evaluation/held_out/rbi_pdf_v2/`](../evaluation/held_out/rbi_pdf_v2/) (`14` gold obligations across `7` target clauses from unseen `rbi_ucb_credit_facilities_2026.pdf` and `rbi_msme_master_direction_2026.pdf`) with [`scripts/run_held_out_pdf_v2.py`](../scripts/run_held_out_pdf_v2.py).
  - Scored **once** end-to-end from raw PDFs with `use_cache=False` (`run_id=heldout-pdf-v2-20261208T094526Z`, `audit_verified=True`, zero prompt edits afterward):
    - **`verified_only` metrics:** `Precision = 1.0000` (`1/1`), `Recall = 0.0714` (`1/14`), `F1 = 0.1333`, `threshold_exact_match = 0.0000` (`0/6`; `matched_threshold_exact_match = 1.0` on `0/0` thresholded verified predictions).
    - **`verified_plus_disputed` metrics:** `Precision = 1.0000` (`8/8`), `Recall = 0.5714` (`8/14`), `F1 = 0.7273`, `threshold_exact_match = 0.3333` (`2/6`), `matched_threshold_exact_match = 1.0000` (`2/2` on matched threshold-bearing clauses).
    - `disputed_count = 7`, `rejected_quotes = 0`, `c2_checks = 1` (`agree_no_threshold`).
- **Final combined test suite (`pytest -ra --tb=short tests`):** **`298 passed, 4 failed, 0 skipped`** in `929.51s` (`0` Track B failures, `0` contract failures, `0` Stage 4/5/6 failures; the `4` failures are strictly the pre-existing Track A `track-a/final` Final B1/C5 baseline tests). All `src/`, `config/`, `scripts/`, and Stage 4–6 tests pass `ruff check` and `ruff format --check` cleanly (pre-existing style lints remain only in untouched `tests/test_e2e/test_track_b_standalone_fixes.py` and line 108 of `tests/test_docintel/test_events_and_inspector.py`).

---

## Integration Discoveries & Final Critical Review

### Surprises Revealed by Combining Track A and Track B
1. **Unmodified `confidence == 1.0` on live OCR:** RapidOCR emits `confidence == 1.0` on sharp scanned headers, violating Track B's initial `confidence < 1.0` validator assumption until reconciled to `[0.0, 1.0]`.
2. **Real 25-page policy volume:** `kvb_msme_policy.pdf` segmented into `117` clauses (`57,193` chars), which exceeded single-call prompt handling in `extract_policy_forms()` until batched (`batch_size=8`) and pre-filtered by `HybridIndex`.
3. **Document-level `effective_date` drop:** Track A extracted `effective_date = 2026-04-01` into `DocumentRecord`, whereas Track B Layer 3 only inspected per-clause LLM `obligation.effective_date`, leaving `sla_tier` inert until `_resolve_document_effective_date()` propagated it.
4. **Structural clause ID mismatch against static `rule_repository.json`:** Track A generates deterministic structural IDs (`KVB-MSME-POLICY-f10c4a56::part-a-...`), whereas Track B's `rule_repository.json` is keyed by handcrafted fixture IDs (`RBI-2025-26-206::para-4-1::a`). Consequently `rule_forms.get(cid)` returned `None`, forcing `circular_vs_rule_status = "not_compared_missing_rule"` and `policy_vs_rule_status = "not_compared_missing_rule"`.
5. **`ContextPack` review metadata visibility:** Track A attached `requires_review` and `review_reasons` on `ContextPack`, which `A2BlindVerifier.run()` previously omitted from its serialized prompt payload until Stage 4 wired explicit warnings.
6. **Generalization gap on unseen multi-clause RBI PDFs:** Scoring `rbi_held_out_pdf_v2` once from raw PDFs without prompt tuning revealed that `7/8` accurately extracted obligations (`verified_plus_disputed` recall `0.5714`, F1 `0.7273`) landed in `disputed_obligations` due to A1/A2 structural/field disagreements across dense multi-sentence RBI prose (`verified_only` recall `0.0714`), with `6/14` gold obligations missed.

### Single Result Least Confident Is Correct
- **`F-001` `policy_redraft` target classification & skipped rule drift in `stage6_rbi_with_real_policy.json`** ([artifact](../storage/runs/stage6_rbi_with_real_policy.json)): `F-001` (`action=prohibit` for collateral up to ₹20 lakh) matched `KVB-MSME-POLICY-f10c4a56::part-a-policy-of-msme-credit::9-concessions-to-msmes::c` where `extract_policy_forms` classified KVB's existing clause as `action=require` (emitting `action_differs`) rather than comparing thresholds/actions with full confidence, AND `circular_vs_rule_status` / `policy_vs_rule_status` stayed `not_compared_missing_rule` because `rule_repository.json` uses fixture clause IDs instead of structural Track A IDs. On top of that, `rbi_held_out_pdf_v2`'s `0.0714` verified-only recall (with `7` items routed to `disputed_obligations` rather than consensus) shows multi-sentence real-PDF maker-checker agreement still requires human escalation review on unseen circulars.


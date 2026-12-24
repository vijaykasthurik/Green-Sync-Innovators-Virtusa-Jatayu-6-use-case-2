# Setup Report — Vijay Kasthuri K

## Environment

- **Operating System:** Microsoft Windows NT 10.0.26300.0
- **Python:** 3.11.4 (`.venv` created from `python -m venv .venv`)
- **Node:** v24.9.0 (note: setup guide suggested Node 22; `npm install` and `npm run build` succeeded on v24.9.0)
- **Git:** 2.50.0.windows.1
- **Remote:** `https://github.com/vijaykasthurik/Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2.git`

## Installation

Commands run:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev,ocr,ocria,api]"
.\.venv\Scripts\python.exe -c "import fastapi, argon2; print('ok')"
```

- Import check printed `ok`.
- PaddleOCR was **not** installed.
- `pip check` reported: `No broken requirements found.`

Web build:

```powershell
cd web
npm install
npm run build
```

- `npm install` and `tsc -b && vite build` succeeded (`web/dist` created in 14.72s).

## Environment File & Gitignore

- `.env` was created in the repository root with `API_SECURE_COOKIES=false` appended. No key values are printed or committed.
- `git check-ignore .env` returned `.env`.
- `git log --all --full-history -- .env` returned empty output.

## Optional Local Service (Local service)

- Local service **was found** at `http://127.0.0.1:11434` (HTTP 200).
- `local-service pull embedding-model-a` succeeded (1.2 GB downloaded and verified).

## Baseline Checks & Tests

- `pip check`: clean (`No broken requirements found.`).
- `ruff check .`: **13 pre-existing errors** on `main` (in `src/api/studio.py`, `tests/test_api/test_studio.py`, and `tests/test_e2e/test_track_b_standalone_fixes.py`). Not modified.
- `python -m pytest tests/test_api -q`: **49 passed, 0 failed**.
  - Note: invoking bare `.venv\Scripts\pytest.exe tests/test_api -q` failed collection with `ModuleNotFoundError: No module named 'tests'` because `tests` was not on `sys.path`; `python -m pytest` resolves it cleanly.
- `python -m pytest tests -q` (full suite, 57m46s): **403 total — 389 passed, 7 failed, 7 skipped**.
  - The 7 skipped tests correspond to uncached OCR weights.
  - Pre-existing OCR failures (4, documented in `ref/testing.md`, left untouched):
    1. `tests/test_docintel/test_api_and_pack.py::test_fix_h_retains_low_confidence_fragment_marks_clause_review_and_blocks_grounding`
    2. `tests/test_docintel/test_ocr.py::test_cascade_runs_fallback_once_and_escalates_on_double_failure`
    3. `tests/test_docintel/test_ocr.py::test_kvb_page_25_recovers_4x60_table`
    4. `tests/test_docintel/test_ocr.py::test_quality_gate_fails_on_single_low_confidence_cell_in_fifty_cell_stub`
  - Additional failures (3):
    5. `tests/eval/test_held_out_reproducibility.py::test_held_out_benchmark_manifest_checksums_and_offline_reproducibility` (SHA-256 mismatch reported by pytest; nothing under `evaluation/held_out/` was opened).
    6. `tests/test_e2e/test_track_b_round3_fixes.py::test_layer5_policy_topic_guard_prevents_prepayment_mismatch` (Local service read timeout at the 30s hardcoded embedder timeout).
    7. `tests/test_knowledge/test_embedders.py::test_live_local_embedding_model_a_hybrid_index_persistence_and_retrieval` (Local service read timeout at the 30s hardcoded embedder timeout).

## Known Broken References Confirmed (Not Modified)

- `e2e/live.spec.ts` does not exist (`make e2e-live` reference).
- `tests/perf/golden/` does not exist (`tests/perf/test_golden.py` reference).
- `docker-compose.yml` was not modified.
- `src/api/config.py` reference fixture paths were not moved.

## Health Check & Admin Login

- `python -m src.api.app` started cleanly.
- `GET http://127.0.0.1:8000/api/health` returned **HTTP 200**:
  `{"ok":true,"storage_writable":true,"worker_supervisor_alive":true,"queued":0,"running":0}`
- Local admin user creation (`python -m src.api.users add me@example.com --name "Me" --role admin`) was **not completed non-interactively** because `src/api/users.py` prompts for a password (or reads `API_NEW_PASSWORD`) and setup rules forbid inventing or printing credentials. Run it locally with your own password before interactive browser sign-in.

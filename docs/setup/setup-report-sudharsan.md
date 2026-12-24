# Setup report: Sudharsan E

Written 24 December 2026, on branch `feat/rollout-engine`.

## Environment

| | |
|---|---|
| Operating system | Windows 11 Home Single Language |
| Python | 3.11.15 |
| Node | 24.11.0. The pack asks for 22; the web build and typecheck passed on 24. |
| Local service | not running |
| Optional document-reading model files | not present |
| Docker | not installed |
| `.env` | None in this working copy. `git check-ignore .env` prints `.env`; the git history has no `.env`. |

## Install

The virtual environment already existed and was reused. It was missing one of the four extras, `ocria`,
which was added with:

```
uv pip install --python <venv python> "liteparse==2.23.4"
```

All packages of all four extras (`dev`, `ocr`, `ocria`, `api`) are now present. The pack's own command,
`pip install -e ".[dev,ocr,ocria,api]"`, was **not run**.

| Check | Result |
|---|---|
| `import fastapi, argon2` | ok |
| `uv pip check` (this environment has no `pip`) | all installed packages are compatible |
| `npm install` | **not run**. The packages of another working copy with the same lock file were used. |
| `npm run build` | passed, `web/dist` created in a throwaway copy |

## Tests

| | Collected | Passed | Failed | Skipped |
|---|---|---|---|---|
| `main` at `0dbdab1` | 403 | 388 | 6 | 9 |
| `feat/rollout-engine` at `24db09b` | 519 | 501 | 5 | 13 |

`tests/test_api` on the branch: 57 passed, 1 skipped.

**The four documented failures** were seen on both sides:

- `test_api_and_pack.py::test_fix_h_retains_low_confidence_fragment_marks_clause_review_and_blocks_grounding`
- `test_ocr.py::test_cascade_runs_fallback_once_and_escalates_on_double_failure`
- `test_ocr.py::test_kvb_page_25_recovers_4x60_table`
- `test_ocr.py::test_quality_gate_fails_on_single_low_confidence_cell_in_fifty_cell_stub`

**Others:**

- `test_track_b_round3_fixes.py::test_layer5_policy_topic_guard_prevents_prepayment_mismatch`, on both sides, because Local service was not running.
- `test_held_out_reproducibility.py::test_held_out_benchmark_manifest_checksums_and_offline_reproducibility`, on `main` at `0dbdab1` only. Akash S M has since fixed it.

`ruff check .` reports 13 errors, all in files this branch did not change: `src/api/studio.py`,
`tests/test_api/test_studio.py` and `tests/test_e2e/test_track_b_standalone_fixes.py`.

## Running the server

Started with `python -m src.api.app` on throwaway data, with a throwaway admin login, then stopped.

| Request | Result |
|---|---|
| `GET /api/health` | 200, worker supervisor alive |
| `GET /` | 200 |
| `POST /api/auth/login` | 200 |
| `GET /api/rollout/{rule_id}` without a login | 401 |

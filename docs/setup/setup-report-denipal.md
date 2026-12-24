# Setup Report — Denipal

- **Date:** 2026-12-23
- **Operating System:** Windows (Windows PowerShell 5.1)
- **Repository:** `https://github.com/vijaykasthurik/Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2.git`
- **Base Branch:** `main` (all 22 remote branches fetched)

## Environment Versions & Deviations

- **Python:** Virtual environment `.venv` uses **Python 3.11.15** (installed via `uv`).
  - *Deviation:* `pyproject.toml` requires `>=3.11,<3.12`. System Python on this machine is **3.12.3** (with 3.10.11 also present), so `.venv` was built with `uv` at **3.11.15**.
- **Node / npm:** **Node v25.2.0**, **npm 11.6.2**.
  - *Deviation:* `1_SETUP.md` specifies **Node 22**. This machine has **v25.2.0**, and `npm install && npm run build` (`tsc -b && vite build`) succeeded with exit code 0 in 47.37s.
- **Git:** `git version 2.50.1.windows.1`

## Install Command That Worked

```powershell
uv python install 3.11
uv venv --python 3.11 .venv --seed
uv pip install --python .venv\Scripts\python.exe -e ".[dev,ocr,ocria,api]"
```

Verification:
- `.venv\Scripts\python.exe -c "import fastapi, argon2; print('ok')"` → `ok`
- `.venv\Scripts\python.exe -m pip check` → `No broken requirements found.`
- `liteparse==2.23.4` installed via the `ocria` extra.
- `paddlepaddle` / PaddleOCR was **not** installed.

Web build:
```powershell
Set-Location web
npm install
npm run build
```
Result: succeeded, created `web/dist`.

## Environment File & Optional Services

- `.env` is in place at `d:\maadu virutusa\repo\.env` with `API_SECURE_COOKIES=false`.
- `git check-ignore .env` → `.env`
- `git log --all --full-history -- .env` → empty (no commits contain `.env`).
- **local-service:** Not running at `http://127.0.0.1:11434`. Policy comparison is expected to report as skipped.
- **OCR weights (`ocria-nano`):** Local availability not yet confirmed until the full `pytest tests -q` run finishes.

## Baseline Checks & Tests

- `python -m pytest tests/test_api -q`: **49 passed, 0 failed** (100%).
- `ruff check .`: **13 pre-existing errors** (2 in `src/api/studio.py`, 3 in `tests/test_api/test_studio.py`, 8 in `tests/test_e2e/test_track_b_standalone_fixes.py`). Left untouched.
- `pip check`: **No broken requirements found.**
- `python -m pytest tests -q`: **Running in the background** at the time this report was written. Exact collected / passed / failed / skipped counts and any failures beyond the 4 documented OCR baselines have not yet been recorded.

## Server & Health Check

- Backend started via `.venv\Scripts\python.exe -m src.api.app` serving `web/dist` on `http://127.0.0.1:8000`.
- `GET http://127.0.0.1:8000/api/health` → **HTTP 200**:
  `{"ok":true,"storage_writable":true,"worker_supervisor_alive":true,"queued":0,"running":0}`
- Admin login created via `python -m src.api.users add me@example.com --name "Me" --role admin` (password provided via `API_NEW_PASSWORD` and cleared immediately; never stored in any file).
- `POST http://127.0.0.1:8000/api/auth/login` → **HTTP 200** verified.

## Known Pre-existing Issues Observed

Not modified during setup:
- `make e2e-live` refers to missing `e2e/live.spec.ts`.
- `tests/perf/test_golden.py` refers to missing `tests/perf/golden/`.
- `docker-compose.yml` references an undefined `local-service` service.
- `src/api/config.py` points live reference data at `tests/fixtures/` (left untouched).
- Running `pytest.exe` directly fails to import `tests.test_api.conftest`; running `python -m pytest` puts the repo root on `sys.path` and passes.

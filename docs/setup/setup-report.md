# Setup Report — Akash S

- **Date:** 2026-12-23
- **OS:** Windows (`win32`)
- **Repository:** `https://github.com/vijaykasthurik/Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2.git`
- **Remote check:** Both `fetch` and `push` point to the canonical URL.
- **Branch at setup:** `main` (up to date with `origin/main`).

## Runtime Versions

- **Python:** Python 3.14 (`py -0p` reports `-V:3.14 * C:\Users\AKASH S\AppData\Local\Python\pythoncore-3.14-64\python.exe`). **Python 3.11 is NOT installed.** `pyproject.toml` requires `>=3.11,<3.12`.
- **Node:** `v24.14.0` (setup specifies Node 22). Note: `npm.ps1` is blocked by PowerShell execution policy; `npm.cmd` is used instead.
- **Git:** `2.55.0.windows.4`

## Python Environment & Backend Tests

- **Did not run:** `.venv` creation, `pip install -e ".[dev,ocr,ocria,api]"`, `pytest tests/test_api -q`, `pytest tests -q`, `ruff check .`, `pip check`, `python -m src.api.users add ...`, and `python -m src.api.app` did not run because **Python 3.11 is not installed** on this machine (only Python 3.14 is present).
- **Note:** Akash S's task (`2_TASK.md`) is React UI only (no Python).

## Environment File (`.env`)

- Placed at `<repo>/.env` with `API_SECURE_COOKIES=false`.
- `git check-ignore .env` printed `.env`.
- `git log --all --full-history -- .env` printed nothing.
- No keys are printed, logged, or committed.

## Optional Local Service (Ollama)

- Checked `http://127.0.0.1:11434/api/tags`: **returned HTTP 200 (running)**.
- `ollama pull bge-m3` was not run during initial setup.

## Web Build

- `npm.cmd install --no-audit --no-fund` succeeded (656 packages added; first attempt hit a transient `ECONNRESET`).
- `npm.cmd run build` (`tsc -b && vite build`) succeeded in 26.67s and generated `web/dist/`.

## Known Broken Items (Not Fixed)

- `make e2e-live` refers to `e2e/live.spec.ts`, which does not exist.
- `tests/perf/test_golden.py` refers to `tests/perf/golden/`, which does not exist.
- `docker-compose.yml` references an `ollama` service it does not define.
- `src/api/config.py` points API reference data at files inside `tests/fixtures/`.
- PaddleOCR was NOT installed.

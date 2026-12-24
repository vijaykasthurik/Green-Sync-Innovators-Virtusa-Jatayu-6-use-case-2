# Setup Report — Akash S M

## Environment
- **OS:** Windows (PowerShell 5.1)
- **Python:** `3.11.9` (`.venv` in repository root)
- **Node.js:** `v23.3.0`
- **Install command used:** `pip install -e ".[dev,ocr,api]"` (with `setuptools<80` + `wheel` and `langdetect` installed `--no-build-isolation`; caches kept on `D:` drive)
- **`pip check`:** `No broken requirements found.`
- **`.env`:** Present locally and gitignored (`API_SECURE_COOKIES=false`). Never committed.
- **local-service:** Installed on `D:\Local service` (`LOCAL_SERVICE_MODELS=D:\Local service\models`) with `embedding-model-a` downloaded. (Daemon not running during the latest offline commit pass.)

## Verification Numbers
- **`ruff check` (all files touched on `feat/rule-core`):** `All checks passed!`
- **`pytest tests/test_rules tests/test_api/test_rules_api.py tests/test_contracts -q`:** `30 passed` (includes hash-chain tamper test)
- **`pytest tests/test_api -q`:** `50 passed` (48s)
- **Full `pytest tests -q`:** Not re-run in this branch pass; see `ref/testing.md` for the four known pre-existing OCR baseline failures (`test_api_and_pack.py::test_fix_h_...` and 3 tests in `test_ocr.py`), which were not modified.
- **Health check (`http://127.0.0.1:8000/api/health`):** Previously confirmed `200` when the server was running before the earlier restart; server is currently stopped.

## Notes
- PaddleOCR was **never** installed.
- `tests/fixtures/` reference paths were **not** moved.
- Work caches and temp directories (`PIP_CACHE_DIR`, `TEMP`, `TMP`, `--basetemp`) were kept on `D:`.
- Stray local `C:\Users\akash s.m\AppData\Local\Programs\Python\Python311\py.py` shadows `py`, so pytest is invoked via `python -c "... import pytest; raise SystemExit(pytest.main([...]))"`.

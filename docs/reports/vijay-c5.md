# Milestone C5 Report — Admin Backend & Live Event Stream

**Branch:** `feat/ui-main`  
**Status:** Implemented and tested.

## What Changed

- **`src/api/admin.py`**:
  - `GET /api/admin/dashboard`: Aggregates `pending_updates`, `rollout`, `open_issues`, `gate2`, and `monitors` in one call.
    - `pending_updates` reads live from `src/rulebook/`.
    - Sections whose owning packages (`src/rollout/`, `src/issues/`, `src/gate2/`) are not yet merged onto `origin/main` return `{"value": None, "reason": "..."}` — never a misleading empty list or object.
  - `GET /api/admin/events`: SSE endpoint reusing the `StreamingResponse` pattern in `src/api/app.py` (`text/event-stream`, keepalive `: ping`, `Last-Event-ID` support, `Cache-Control: no-store`). Subscribes to Rulebook change callbacks via `register_change_listener`.
- **`src/api/app.py`**: Mounted `admin.router`.
- **Tests:** `tests/test_api/test_admin.py` (auth 401, live pending updates, `null` + reason for unavailable sections).

## Verified

- `ruff check src/api/admin.py src/api/app.py tests/test_api/test_admin.py` → clean
- `python -m pytest tests/test_rulebook tests/test_api -q` → **57 passed, 0 failed**

## Not Verified Yet

- `rollout`, `open_issues`, `gate2`, and `monitors` currently return `{"value": None, "reason": "not available — ... is not yet merged onto main"}` because Sudharsan E's and Denipal's branches have not yet landed on `origin/main`.
- End-to-end SSE streaming against a live browser client has not been exercised yet.

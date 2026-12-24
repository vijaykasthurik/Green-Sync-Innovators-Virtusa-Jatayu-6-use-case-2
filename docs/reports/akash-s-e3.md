# Milestone Report — E3: Rollout Status Strip (`feat/ui-reviewer`)

## What Was Built
- `web/src/components/RolloutStrip.tsx`
- Rendered on all demo routes (`/dashboard`, `/admin`, `/users`) via `DemoRolloutStrip` in `web/src/shell/Shell.tsx` and `web/src/App.tsx`.
- Read-only strip displaying rule id, version, four-dot track (`5 / 25 / 50 / 100`), user count, and monitor dot.
- Subscribes over SSE to `GET /api/admin/events` (no polling).
- Monitor dot renders neutral (`bg-foam`) for `unknown` (never green), green (`bg-compliant-fg`) for `green`, red (`bg-action-fg`) for `red`, with hover `Tip` naming the monitor and state.
- Shows a dismissible rollback banner naming the restored version.

## Verified
- `npm.cmd run typecheck` → exit 0
- `npm.cmd run lint` (`--max-warnings 0`) → exit 0
- `npm.cmd run test -- --run` → `tests/rolloutStrip.test.tsx` (2 tests: read-only unknown monitor & rollback dismiss, live SSE event update via `MockEventSource` and cleanup on unmount)
- `npm.cmd run build` → exit 0

## Not Verified (and Why)
- `GET /api/admin/events` **exists on `main`** (merged via PR #1 `src/api/admin.py`). Live SSE verification against the local FastAPI backend is blocked by Windows Application Control blocking unsigned `.pyd` DLLs (`pymupdf._mupdf`, `_argon2_cffi_bindings._ffi`) inside `.venv`.

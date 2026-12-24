# Milestone Report — E1: Users Page (`feat/ui-reviewer`)

## What Was Built
- `web/src/scenes/users/UsersPage.tsx`, `UsersRoute.tsx`, `types.ts`, `index.ts`
- Mounted at `/users` in `web/src/App.tsx` with a `Users` link in `web/src/shell/Shell.tsx`.
- Renders all five borrower accounts side by side with clear `IN COHORT` vs `CONTROL` visual contrast, rule version chip, decision line, and verbatim circular quote + source line using Vijay's `EvidenceCard`.
- Invalidates the TanStack Query `['demo-users']` cache when `rolloutStage` changes.
- Animates only cards whose cohort membership changed (`data-stage-changed="true"`, 520ms, opacity/transform, respects `prefers-reduced-motion`).
- When `decision === null`, renders `unavailableReason` or `NOT_REPORTED` in neutral assessing colour.

## Verified
- `npm.cmd run typecheck` → exit 0
- `npm.cmd run lint` (`--max-warnings 0`) → exit 0
- `npm.cmd run test -- --run` → `tests/usersPage.test.tsx` (3 tests: cohort split/quotes, stage-change animation flag, API failure message)
- `npm.cmd run build` → exit 0

## Not Verified (and Why)
- `GET /api/demo/users` **exists on `main`** (merged via PR #4 `src/api/users_demo.py`). Live browser verification against the local FastAPI backend is blocked on this Windows machine because Windows Application Control blocks unsigned `.pyd` DLLs (`pymupdf._mupdf`, `_argon2_cffi_bindings._ffi`) inside `.venv`.

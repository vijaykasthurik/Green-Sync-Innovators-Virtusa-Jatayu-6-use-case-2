# Milestone Report — E1: Users Page (`feat/ui-reviewer`)

## What Was Built
- `web/src/scenes/users/UsersPage.tsx`, `types.ts`, `index.ts`
- Renders all five borrower accounts side by side with clear `IN COHORT` vs `CONTROL` visual contrast, rule version chip, decision line, and verbatim circular quote + source line using Vijay's `EvidenceCard`.
- Invalidates the TanStack Query `['demo-users']` cache when `rolloutStage` changes.
- Animates only cards whose cohort membership changed (520ms, opacity/transform, respects `prefers-reduced-motion`).
- When `decision === null`, renders `unavailableReason` or `NOT_REPORTED` in neutral assessing colour.

## Verified
- `npm.cmd run typecheck` → exit 0
- `npm.cmd run test -- --run` → `tests/usersPage.test.tsx` passed (part of 9 files / 40 tests)
- `npm.cmd run build` → exit 0

## Not Verified (and Why)
- Live backend `GET /api/demo/users` was not verified because the endpoint does not exist yet on `main` and Python 3.11 is not installed locally. Built against documented shape in `2_TASK.md` / `ref/demo_project.md`.
- Playwright E2E spec did not run (requires live backend endpoints).

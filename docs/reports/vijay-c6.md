# Milestone C6 Report — Demo Dashboard & Admin Authorisation Screens

**Branch:** `feat/ui-main`  
**Status:** Implemented and unit-tested.

## What Changed

- **`web/src/scenes/DemoDashboard.tsx`** (`/dashboard`):
  - Aggregates state from `GET /api/admin/dashboard` and subscribes to live updates via `EventSource('/api/admin/events', { withCredentials: true })`.
  - Centrepiece is `StageTrack` (one connected rollout track, 520ms transform-only sliding fill; blocked stages disabled with 409 gate tooltip).
  - Embeds `ThreeWayCompare` showing honest `not_compared_*` statuses when policy or rule is unavailable (never `aligned` or `failed`).
  - Displays `"not available — ..."` reason strings whenever backend sections return `value: null`.
- **`web/src/scenes/AdminPage.tsx`** (`/admin`):
  - Compact 3-band layout (Pending Update, Rollout, Issues Queue) designed to fit above the fold on desktop.
  - `Reject` and `Roll back` use `HoldButton` (700ms press-and-hold; single click never executes).
  - When a critical issue is open, `Roll back` turns armed red and the issue pins to the top of the queue (**armed, never automatic**).
  - Every backend refusal is shown verbatim in `role="alert"` (never generic `"Error"`).
  - `Approve` creates a draft only (`creates draft only` chip).
  - Subscribes to `GET /api/admin/events` SSE stream for live updates.
- **`web/src/App.tsx`** & **`web/src/shell/Shell.tsx`**: Registered `/dashboard` and `/admin` routes and added `Dashboard` / `Admin` links in `TopBar`.
- **`web/tests/adminDashboard.test.tsx`**: Tests honest `not available` rendering, `StageTrack`, `Rollback Armed` state, and single-click refusal on `Reject` and `Roll back`.

## Verified

Ran in `web/`:
- `npm run typecheck` → passed
- `npm run lint` → passed (0 warnings)
- `npm run test -- --run` → **7/7 files, 37/37 tests passed**
- `npm run build` → passed in 17.17s

## Not Verified Yet

- Full Playwright E2E run across all 9 specs (`npx playwright test`) and visual inspection of all 13 existing scenes after re-skin have **not been run** in this session.
- `rollout`, `open_issues`, `gate2`, and `monitors` sections show `"not available — ... is not yet merged onto main"` against the live API until Sudharsan E's and Denipal's branches merge onto `origin/main`.
- `web/openapi.json` and `web/src/api/schema.d.ts` were not edited by hand.

# Integration Report — Akash S (`feat/ui-reviewer`)

- **Date:** 2026-12-24
- **Branch:** `feat/ui-reviewer`
- **Merged into `main`:** PR #6 (`2507a37`)
- **Open PR:** PR #9 (route wiring, navigation, shared `RolloutStrip`, expanded tests, Playwright spec, updated reports)

## What Landed on `main` That E1–E4 Depend On

- **PR #1 (`feat/ui-main`):** Ivory design system, `EvidenceCard`, `HoldButton`, `src/api/admin.py` (`GET /api/admin/events`), `DemoDashboard`, `AdminPage`.
- **PR #2 (`feat/rule-core`):** `RuleStore`, `src/api/rules.py`, `web/openapi.json`, `web/src/api/schema.d.ts`.
- **PR #4 (`feat/doc-and-users`):** `src/api/users_demo.py` (`GET /api/demo/users`), `src/api/issues.py` (`POST /api/issues`, `GET /api/issues`, `PATCH /api/issues/{id}/action`).
- **PR #7 (`feat/rollout-engine`):** `RuleStore` rollout operations, server-side gate verification, `IssueStore` lifespan registration.

## Gaps Closed in PR #9

1. **Navigation & Shared Strip:** Added `Users` link to `TopBar` and mounted `DemoRolloutStrip` across `/dashboard`, `/admin`, and `/users` in `web/src/shell/Shell.tsx` and `web/src/App.tsx`. Removed duplicate strip from `UsersRoute.tsx`.
2. **Expanded Unit Tests:** Added Vitest coverage for stage-change animation flags, API failure messages, keyboard `Space` press-and-hold completion (`IssueReportForm` and `IssueQueue`), and live SSE updates (`RolloutStrip`).
3. **Playwright E2E Spec:** Added `e2e/users-issues-rollout.spec.ts` covering `/users` → report critical issue (press-and-hold) → `/admin` queue → 50% advance refused with gate named.
4. **Reports Updated:** Updated `akash-s-e1.md`–`e4.md` to reflect that the backend endpoints exist on `main`.

## Not Verified (and Why)

- **Live Playwright run (`e2e/users-issues-rollout.spec.ts`):** Written and committed, but **not executed** locally because Windows Application Control blocks unsigned `.pyd` DLLs (`pymupdf._mupdf`, `_argon2_cffi_bindings._ffi`) inside `.venv`, preventing `src.api.app` from starting on this machine. Run in WSL2/Linux/Docker or after allowing `.venv` in Windows Security.

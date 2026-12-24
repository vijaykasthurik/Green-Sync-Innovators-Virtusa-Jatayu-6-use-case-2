# UI & Responsive Audit — Akash S M (`feat/handover-integration`)

## What Was Checked

1. **Design system & tokens**
   - Light ivory palette (`#FAFAF7` base, `#F0F0EB` raised surfaces), self-hosted fonts (`Cabinet Grotesk`, `Switzer`, `JetBrains Mono` in `web/public/fonts/`), status dots, and `HoldButton` primitives are verified by `web/tests/designSystem.test.tsx` (9/9 passed).
2. **Scanning view honesty audit (`web/src/scenes/LiveWorkbench.tsx`)**
   - Confirmed `SingleLineTicker`, `DebateWorkbench`, and `GapWorkbench` are driven **solely by real `UiEvent` streams** (`seq`, `ts`, `kind`, `clause`, `message`) — zero fabricated progress timers.
   - `SingleLineTicker` shows `"Waiting for events…"` when no event has arrived yet (verified by `web/tests/workbenchTicker.test.tsx` and `web/tests/liveViews.test.tsx`).
3. **Top bar overlap below `1230px` (`web/src/shell/Shell.tsx`)**
   - Fixed: hid `PageTitle` and its vertical divider below `xl` (`1280px`), changed container padding/gap to `gap-2 px-4 xl:gap-4 xl:px-10`, and added `shrink-0` to the left wordmark group so the **VINCARA OS** wordmark has clean breathing room at `1024px`.
4. **Admin queue honesty fix (`web/src/scenes/AdminPage.tsx`, `web/src/scenes/DemoDashboard.tsx`)**
   - Removed the fallback that stamped `new Date().toISOString()` and `v0 / stage 0%` onto open issues when no rollout is active; issues now display their real `rule_id`, `rule_version`, `stage`, and `reported_at` from `list_open_issues_summary`.

## Responsive Verification & Playwright Results
- Existing Playwright Chromium baseline covered `1280x720`, `1280x800`, `1440x900`, `1920x1080`, and `125%`/`150%` scaling: **41 passed, 2 failed, 2 skipped**.
- **Screenshots at 1024 / 1280 / 1440:** Not captured interactively in this handover turn (we verified the Tailwind breakpoint fix statically and via `npm run build` / `vitest`).

## Still Open / Not Right
- `e2e/edge-hover-label.spec.ts:80:7` failed once at `1280x720` (`33.4s`) while passing at `1440x900` and `1920x1080`.
- `e2e/users-issues-rollout.spec.ts:23:7` still fails at line 52 because `e2e/seed_api_data.py` does not seed an active rollout.
- No UI screens exist yet for **Gate 2 signatures**, **Shadow start**, or **Backtest run** (API-only via `src/api/lifecycle.py`).
- Screens narrower than `1024px` were not tested.

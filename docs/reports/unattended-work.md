# Unattended Work Report — VINCARA OS

**Date:** 2026-12-25  
**Final `main` before this report:** `051c535` (PR #40)

---

## Explicitly Blocked Items (Not Attempted)

1. **Live Postgres migration:** Left unrun pending team hosting decision (how five developers without Docker each get a Postgres instance). No `DATABASE_URL` requested, Postgres not installed, `src/api/config.py` defaults untouched, `storage/` untouched.
2. **Visual redesign:** Not attempted. All new screens use existing design tokens (`rounded-card`, `border-line`, `Label`, `Mono`, `Chip`, `Btn`).

---

## Phase 1 — Merged Existing PRs

| PR | Title | Merge Commit |
|---|---|---|
| **#36** | `feat(policy): content-hashed PolicyStore cache and admin Bank Policies UI` | `c229d80beba21b7eb48d006f569c503d31a6e557` |
| **#37** | `feat(db): add ADR-0007, Postgres schema with triggers, and read-only migration script` | `e00d8ce6244aa0666c9de39d85a90a88761de0ce` |

---

## Phase 2 — Four Backend & Auth Defects (**PR #38**, `16ea8b98361bd76cc62d5328f360e5f853ca0eeb`)

Each defect was fixed as its own commit:
1. **`src/api/rulebook.py` forged actor (`origin/fix/rulebook-actor`, `ed8b1bf`):** Removed `actor` from `DecisionIn` with `extra="forbid"` (`422` on spoofed actor); server uses `ctx.user.id`. Verified in `tests/test_api/test_rulebook_api.py`.
2. **Viewer could post page reviews (`8d20be4`):** `POST /api/studio/runs/{run_id}/reviews` now uses `require("analyst")`. Added `tests/test_api/test_review_rbac.py` (`403` for `viewer`, `200` for `analyst`).
3. **`web/src/auth/AuthContext.tsx` broken `can()` (`5016114`):** Fixed `can()` so non-privileged roles are no longer granted higher access. Subsequently superseded in Phase 3 by `roleCan(user.role, action)` from `access.ts` (permission is not a ladder).
4. **`web/src/scenes/AdminPage.tsx` wrong rollback target (`cc8bd9f`):** Routed issue `action === 'roll_back'` through `sendIssueAction(issueId, 'roll_back', ...)` so the issue's **own** rule is rolled back and the issue status updates.

**Phase 2 verification:** `ruff check` passed; `pytest tests/test_api -q` **87/87 passed**; `web` `typecheck`/`lint`/`56/56 vitest`/`build` passed.

---

## Phase 3 — Role-Aware Flow (**PR #39**, `28fde2c26bc3a8342fa05b41cedfec2b1f2fde81`)

- Merged `origin/feat/role-flow` (`69e2dbc`): `docs/design/flow.md`, `web/src/auth/access.json`, `web/src/auth/access.ts`, `tests/test_api/test_access_mirror.py`, `Guard.tsx`, `NotYourArea.tsx`, `App.tsx`, `e2e/role-guard.spec.ts`, updated `e2e/seed_api_data.py` & `e2e/users-issues-rollout.spec.ts`.
- Resolved `AuthContext.tsx` conflict in favor of `roleCan(user.role, action)`.
- Updated `web/src/shell/Shell.tsx` (`8eac28c`) so navigation hides links each role cannot use:
  - Signers (`compliance`, `risk`, `it`): `Home` only (no RunSwitcher, no ⌘K, no Dashboard/Users/Admin/New analysis).
  - `Dashboard`: non-signers.
  - `Users`: `can('report_issue')`.
  - `Admin`: `can('move_rollout')`.
  - `New analysis`: `can('start_run')`.
  - `Design`: removed from top bar (still reachable by URL).

**Phase 3 verification:** `pytest tests/test_api/test_access_mirror.py -q` **passed** (all 7 roles); `web` `typecheck`/`lint`/`13 files, 73/73 vitest`/`build` passed.

---

## Phases 4 & 5 — Missing Screens (**PR #40**, `051c535f652b3fd396d064d4f9ea200a040ddbee`)

1. **`GET /api/gate2/waiting`** (`src/api/lifecycle.py`): Read-only endpoint (any signed-in user) listing all `draft` and `shadow` versions whose Gate 2 is still open (`status != "passed"`), with `live_dsl`, `source_circular`, `source_quote`, `change_intent`, `has_backtest`, `backtest_summary`, and `gate2` state. Tested in `tests/test_api/test_gate2_waiting.py`.
2. **Gate 2 Signing Screen** (`web/src/scenes/SignGate2Page.tsx`, `/sign` and `/sign/:rule/:version`, guarded by `area="sign"`): Shows live vs proposed rule, circular quote/source, backtest result (loud warning if missing — warns, never blocks), signatures so far, and only the leg matching the caller's role. Rejection requires a reason and destination.
3. **Approver Cross-Run List** (`web/src/scenes/ApproverHome.tsx`): Completed runs across the workspace, separating the approver's own runs (`another approver must decide`).
4. **Role-aware Home** (`HomeRoute` in `web/src/App.tsx`): `compliance`/`risk`/`it` → `SignGate2Page`; `approver` → `ApproverHome`; `admin` → `/admin`; `viewer`/`analyst` → `CommandCenter`.
5. **Rule Drafts & Backtest Screen** (`web/src/scenes/DraftsPage.tsx`, `/drafts`, guarded by `area="drafts"`): Creates draft rule versions recording `change_intent` and runs `POST /api/backtest/{rule_id}/{version}`. Added `Drafts` nav link in `Shell.tsx`.

**Phase 4/5 verification:** `ruff check` passed; `pytest tests/test_api/test_gate2_waiting.py tests/test_api/test_access_mirror.py -q` **2/2 passed**; `web` `typecheck`/`lint`/`13 files, 73/73 vitest`/`build` passed.

---

## Remaining Notes / Not Run in This Pass

- Full 25-minute Python test suite (`pytest tests -q`) and full Playwright Chromium suite (`npx playwright test -c e2e/playwright.config.ts --project=chromium`) were **not re-run** in this unattended pass (targeted suites passed after every phase).
- Admin screen ordering (`AdminPage.tsx`) already places `Issues Queue` below `Rollout` and `Pending Rulebook Updates` — reordering those bands to put open critical issues strictly above `Rollout` was left untouched to avoid risking `adminDashboard.test.tsx` selectors during the parallel visual redesign (`origin/design/redesign-foundations`).
- Command palette (`⌘K`) hiding for signers is already complete (`!isSigner` hides the button in `Shell.tsx`).
- Live Postgres migration and visual redesign remain stopped as instructed.

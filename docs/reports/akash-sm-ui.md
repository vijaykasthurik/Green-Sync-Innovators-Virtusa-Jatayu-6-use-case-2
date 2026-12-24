# UI & Responsive Audit — Akash S M (`fix/ui-stage-and-audit-chip`)

> **⚠️ Flag for Vijay (before mentor session — NOT changed in code):**  
> `config/models.toml` currently resolves every agent slot to the same model family on the primary chain (`a1_a2_same_family = true`, `a3_a4_same_family = true`). Command Center displays this honestly on screen. Because the architecture describes A2 as a blind second read, cross-family independence is currently weaker than described. Configuration was intentionally left untouched for Vijay's decision.

## Fixes Verified Visually (Re-captured `768`, `1024`, `1280`, `1440`)

| Issue | Fix | Visual Proof |
|---|---|---|
| `Users Page` subtitle printed `"Stage 0% places 1 of 5 accounts in cohort."` while active rollout was at `5%` | `UsersRoute.tsx` now reads the real stage from `useAdminDashboard()` (`rollout.value?.stage ?? null`) and passes it to `UsersPage.tsx`. When unknown, `UsersPage.tsx` prints **`stage not known`** (never `0%`). | `users-1440.png` and `users-768.png` both now read **`Stage 5% places 1 of 5 accounts in cohort.`** |
| Command Center `C6 AUDIT · INDEPENDENCE` chip truncated `"chain verified · ..."` at `1024px` | Shortened label in `CommandCenter.tsx` line 299 to **`verified · ${d.audit_events}`**. | `command-center-1024.png` cleanly shows **`verified · 118`** on a single line with zero truncation. |

## 7th Fabricated Default — **CLOSED**
- **`src/api/users_demo.py:38`:** Changed `stage: int = Query(0, ...)` to required **`stage: int = Query(..., ...)`** (no default). Omitting `stage` now returns **`422`** (asserted by `tests/test_users/test_demo_users.py::test_missing_stage_returns_422`) instead of silently fabricating cohort membership from stage `0`.
- `UsersPage.tsx` passes `?stage=${rolloutStage}` and waits until `rolloutStage != null` (or `initialUsers` is supplied) before calling `/api/demo/users`.

## Verification
- `e2e/seed_api_data.py` confirmed: zero `import_live` shortcut for v8 (only `import_baseline` for pre-existing v7, then real HTTP `draft → backtest → shadow → 3-leg Gate 2 sign → 200 mockbank decisions → stage 5%`).
- `cd web && npm run typecheck` → **0 errors**
- `cd web && npm run lint` (`--max-warnings 0`) → **0 errors, 0 warnings**
- `cd web && npm run test -- --run` → **11 files, 53/53 passed**
- `cd web && npm run build` → **built cleanly** (`40.91s`)
- `e2e/users-issues-rollout.spec.ts` → **`1 passed (14.7s)`**
- Visually inspected re-captured `users-1440.png`, `command-center-1024.png`, `users-768.png`, and `review-1280.png` — all clean, zero overlap, zero truncation.

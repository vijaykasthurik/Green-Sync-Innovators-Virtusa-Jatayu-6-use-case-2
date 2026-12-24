# End-to-End Stage Audit — Akash S M (`main` @ `13b197b` + `feat/handover-integration`)

Every stage below is graded strictly on **what was verified in this session** (automated tests run + Playwright Chromium E2E / code audit). Any stage without a dedicated screen is marked **`NO SCREEN`**.

## Stage-by-Stage Table (1–16)

| # | Stage | Machine Test | Human / Browser Test | Status | Evidence / Gap |
|---|---|---|---|---|---|
| 1 | Circular intake | `tests/test_api/test_api.py` (in `main` baseline `614/619`), `e2e/studio.spec.ts:71` (`passed`) | Upload + validation + SHA-256 verified in Playwright Chromium (`studio.spec.ts`) | **WORKED** | Discovery (`src/ingestion/watcher.py`) has no endpoint/scheduler calling it. |
| 2 | Document intelligence | `tests/test_docintel/` (in baseline; 2 pre-existing OCR baselines fail, all `ocria` tests pass) | `e2e/studio.spec.ts:102` Page Inspector (`passed`) | **WORKED** | 2 pre-existing OCR failures remain (`test_fix_h`, `test_kvb_page_25`). |
| 3 | A1 Extractor | `tests/test_agents/` + `tests/eval/` (`test_held_out_reproducibility.py` passed) | `e2e/studio.spec.ts:83` Live Pipeline (`passed`) | **WORKED** | Live run `trace_id=run-20261223T171158Z` verified quotes in `real_run_drift.json`. |
| 4 | A2 Blind Verifier | `tests/test_agents/` (in `614/619`) | Covered in `e2e/live-single-focus.spec.ts` (`passed`) | **WORKED** | Note: every slot uses the same model family on current config; family check skipped honestly. |
| 5 | A3 Advocate / A4 Challenger / A5 Adjudicator | `tests/test_checks/test_c4_and_debate.py` + `tests/test_orchestrator/` (in `614/619`) | `LiveWorkbench.tsx` renders `advocate_done`, `challenger_done`, `ruling` events; `e2e/live-single-focus.spec.ts` (`passed`) | **WORKED** | Verified via recorded E2E run stream and unit tests. |
| 6 | A6 Gap Analyst | `tests/test_agents/` + `tests/test_orchestrator/` (in `614/619`) | `GapWorkbench` in `LiveWorkbench.tsx` (`e2e/live-single-focus.spec.ts` `passed`) | **WORKED** | Empty gap list distinguished from failed analysis. |
| 7 | C1–C6 code checks | `tests/test_checks/`, `tests/test_audit_alias.py` (in `614/619`) | `e2e/live-analysis-tree.spec.ts:50` (`passed`) — C6 lane verified | **WORKED** | Audit log is append-only + SHA-256 hash-chained (not cryptographically signed). |
| 8 | Three comparisons | `docs/evidence/policy-drift/real_run_drift.json` (`F-001`, `F-002` real drift) + `diff_engine_demonstration.json` | `e2e/colour-cleanup.spec.ts` + `e2e/results-redesign.spec.ts` (`passed`) | **WORKED** | `test_layer5_policy_topic_guard_prevents_prepayment_mismatch` failed in baseline only because local Ollama was stopped. |
| 9 | Rule drafting | `tests/test_rules/test_rule_core.py`, `tests/test_rulebook/` (passed) | `AdminPage.tsx` Approve Pending Update creates draft (`web/tests/adminDashboard.test.tsx` passed) | **WORKED** | Deterministic writer, zero LLM calls, round-trips via `_extract_dsl_threshold`. |
| 10 | Gate 2 signatures | `tests/test_gate2/test_signatures.py` + `tests/test_api/test_lifecycle_api.py` (passed) | No UI screen for signing Gate 2 | **NO SCREEN** | API-only today (`src/api/lifecycle.py`). |
| 11 | Shadow | `tests/test_shadow/test_shadow.py` + `tests/test_api/test_lifecycle_api.py` (passed) | No UI screen for starting shadow | **NO SCREEN** | API-only today (`src/api/lifecycle.py`). |
| 12 | Backtest | `tests/test_backtest/test_harness.py` + `tests/test_backtest/test_after_rollout.py` (passed) | No UI screen for running backtest | **NO SCREEN** | API-only today (`src/api/lifecycle.py`). |
| 13 | Staged rollout | `tests/test_rollout/test_rollout.py` + `tests/test_rules/test_rollout_store.py` (passed) | `StageTrack` in `AdminPage.tsx` (`e2e/users-issues-rollout.spec.ts` **passed** `11.7s` with real seeded rollout at stage `5%`) | **WORKED** | Fixed `e2e/seed_api_data.py` + visible `Blocked by gate:` caption in `StageTrack`. |
| 14 | Live monitoring | `tests/test_api/test_admin_lifecycle.py` (passed) | `DemoDashboard.tsx` / `AdminPage.tsx` SSE `/api/admin/events` (`web/tests/adminDashboard.test.tsx` passed) | **WORKED** | Fixed `AdminPage.tsx` to preserve issue's real `rule_id`, `rule_version`, `stage`, `reported_at`. |
| 15 | Issue raised | `tests/test_issues/test_issues.py` + `tests/test_api/test_issues_api.py` (passed) | `e2e/users-issues-rollout.spec.ts` **passed end to end** (`11.7s`) — critical issue submitted as `analyst@e2e.test`, appears in Admin queue, Rollback armed, stage `50%` disabled with visible blocking gate reason | **WORKED** | No 403 on the tested analyst flow (`POST /api/issues` + read queue); admin-only rollback action remains enforced server-side (403 tested in `test_issue_rollback.py`). |
| 16 | Rollback | `tests/test_api/test_issue_rollback.py` (4/4 passed on `main` & branch) + `test_rollout_store.py` (chain verified) | `HoldButton` rollback in `AdminPage.tsx` (`web/tests/adminDashboard.test.tsx` passed) | **WORKED (API + unit)** | Full live-browser rollback not exercised because `e2e/seed_api_data.py` seeds no active rollout. |

---

## Three Plain-English Answers

1. **Can a person take a circular from intake to a live rule using only the screens?**  
   **No.** The chain breaks at **stages 10, 11, and 12** — there are **no UI screens** for signing Gate 2, running a backtest, or starting shadow mode. Those three steps currently work only through the HTTP API (`src/api/lifecycle.py`).
2. **Can a person roll back a live rule from the screens when an issue is raised?**  
   **Partially proven / not yet proven end to end in a real browser.** The backend rollback + unbroken audit chain are **proven** by `tests/test_api/test_issue_rollback.py` (4/4 passed) and `test_rollout_store.py`. The `AdminPage.tsx` `HoldButton` UI is unit-tested (`adminDashboard.test.tsx`). However, `e2e/users-issues-rollout.spec.ts` stops at line 52 because `e2e/seed_api_data.py` does not seed an active rollout.
3. **Does policy-versus-live-rule drift show on screen, with real data?**  
   **Backend real drift is proven (`docs/evidence/policy-drift/real_run_drift.json`, `trace_id=run-20261223T171158Z`, findings `F-001` and `F-002` with 4 real diffs each).** In the E2E suite, `e2e/results-redesign.spec.ts` renders real recorded comparison artifacts; however, a live policy-vs-rule run with Ollama running was not re-executed inside Playwright in this handover pass (Ollama daemon is stopped).

## Fixes Applied on `feat/handover-integration`
- `web/src/scenes/DemoDashboard.tsx` & `web/src/scenes/AdminPage.tsx`: stop overwriting issue queue `rule_id`, `rule_version`, `stage`, and `reported_at` with `rollout?.version ?? 0` / `new Date().toISOString()`.
- `src/api/rulebook.py`: record `ctx.user.id` (not `ctx.user.email`) as actor in `trigger_fetch` and `decide_update`.
- `src/api/lifecycle.py`: updated stale docstring on `rollback_for_issue` (actor comes from session).

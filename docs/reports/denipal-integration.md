# Denipal — Integration Report

- **Branch:** `feat/doc-and-users`
- **Repository:** `https://github.com/vijaykasthurik/Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2.git`
- **Integrated From:** `origin/main` @ `7e69726` (PRs #1–#7 all merged!)
- **Date:** 2026-12-24

## What Landed on `origin/main`

All five team branches have now merged to `origin/main`:
- **PR #1 (`feat/ui-main` — Vijay):** Rulebook, Admin dashboard, UI design system re-skin, auth required on `/api/issues`.
- **PR #2 (`feat/rule-core` — Akash S M):** Milestone 0a contracts, `RuleStore`, `/api/rules`, `evaluate()`, validators, `.gitattributes`, held-out checksum investigation & fix.
- **PR #3 (`setup/vijay` — Vijay):** Setup report.
- **PR #4 (`feat/doc-and-users` — Denipal):** Our D1–D5 work (`db65b17`).
- **PR #5 (`setup/denipal` — Denipal):** Our setup report (`ce98a0a`).
- **PR #6 (`feat/ui-reviewer` — Akash S):** `UsersPage`, `IssueReportForm`, `RolloutStrip`, `IssueQueue`.
- **PR #7 (`feat/rollout-engine` — Sudharsan):** `src/rollout/`, `src/mockbank/`, `src/backtest/`, `src/impact/`, `src/gate2/`, `src/shadow/`, `src/api/lifecycle.py` (`7e69726`).

## Integration Status

- `src/users/store.py` already imports `src.rollout.cohorts.DEMO_COHORTS` dynamically — now resolves to the **real** `src/rollout/cohorts.py` on `main`.
- `src/rollout/issues_adapter.py` calls our **real** `src.issues` (`get_default_store()`, `has_open_critical(rule_id, version, store=store)`, `verify_chain()`, `iter_events()`, `list()`).
- `src/api/issues.py` now enforces auth (`analyst` on POST, authenticated session on GET, `admin` on PATCH action) from `origin/feat/doc-and-users` (`1e081ee`).
- `src/docintel/ocr/cascade.py` matches `origin/main` byte-for-byte.
- Merge of `origin/main` (`7e69726`) into `feat/doc-and-users` succeeded with **zero conflicts**.

## Verification

```powershell
.venv\Scripts\python.exe -m pytest tests/test_users tests/test_issues tests/test_knowledge/test_closure.py tests/test_knowledge/test_confirm.py tests/test_docintel/test_ocr_grid.py tests/test_rollout tests/test_mockbank tests/test_api/test_issues_api.py -q
```
Output: **100 passed, 1 skipped, 0 failed** (`21s`).

## Remaining Open Items (Honest Status)

- Stand-in hooks `set_decision_fetcher` (`src/api/users_demo.py`) and `set_rollback_caller` (`src/api/issues.py`) are ready for live runtime wiring when the demo app mounts `mockbank` and `lifecycle` together.
- The 4 pre-existing OCR baseline tests and `cascade.py` contract decision remain documented in `docs/reports/denipal-d5.md`.
- Two real damaged scans are still needed to close the degraded-scan question.

# Denipal — Integration Report

- **Branch:** `feat/doc-and-users`
- **Repository:** `https://github.com/vijaykasthurik/Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2.git`
- **Integrated From:** `origin/main` @ `12742fe` (PR #2 `feat/rule-core`, PR #3 `setup/vijay`)
- **Date:** 2026-12-24

## What Landed on `origin/main`

- **PR #2 (`feat/rule-core` — Akash S M):**
  - Milestone 0a contract types (`src/contracts/rule.py`), `RuleStore` (`src/store/rules.py`), `/api/rules` (`src/api/rules.py`), `evaluate()`, `validators.py`, and reserved `artifact.json` keys.
  - `.gitattributes` preserving LF bytes on `evaluation/held_out/**`, `src/agents/prompts/a1_extractor.md`, and `tests/eval/run.py`.
  - Held-out source checksum investigation (`docs/reports/heldout-source-checksum-investigation.md`) and manifest correction for the three `circular_sources` HTML files.
- **PR #3 (`setup/vijay` — Vijay):**
  - Setup report (`docs/setup/setup-report.md`).

## Conflict Resolved

- **`src/api/app.py`:** Kept `studio.router`, `rules.router` (`origin/main`), `users_demo.router` (D1), and `issues.router` (D2) mounted together.
- **`src/docintel/ocr/cascade.py`:** Matches `origin/main` byte-for-byte.

## Stand-Ins Replaced / Still Pending

- **Still using stand-in hooks:**
  - `src/api/users_demo.py`: `set_decision_fetcher` still awaits Sudharsan's `/api/mockbank/user/{id}/current` (`origin/feat/rollout-engine` is pushed as a branch but not yet merged into `origin/main`).
  - `src/api/issues.py`: `set_rollback_caller` still awaits Sudharsan's `POST /api/rollout/{rule_id}/rollback`.
  - `src/users/store.py`: `get_cohorts()` reads `src.rollout.cohorts.DEMO_COHORTS` dynamically once merged; currently uses the spec ladder fallback.
- **Note on `git push`:** Used a merge commit (`git merge origin/main`) instead of pushing a rebase, keeping `origin/feat/doc-and-users` strictly fast-forward with **no** `git push --force`.

## Verification After Integration

Tests run right after merging `origin/main`:
- `tests/test_users`
- `tests/test_issues`
- `tests/test_knowledge/test_closure.py`
- `tests/test_knowledge/test_confirm.py`
- `tests/test_docintel/test_ocr_grid.py`
- `tests/eval/test_held_out_reproducibility.py`
- `tests/test_api`

(Exact results recorded in the commit / final message.)

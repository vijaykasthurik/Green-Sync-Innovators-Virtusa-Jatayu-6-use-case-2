# Milestone D1 Report — Five Demo Users

- **Branch:** `feat/doc-and-users`
- **Status:** Complete (verified against a stand-in decision fetcher until Sudharsan's decision endpoint lands on `main`)

## What Was Built

- `data/demo/users.json`: Deterministic fixture containing the five demo borrower accounts (`user-1` Asha Menon / `CUST-10001`, `user-2` Rahul Iyer / `CUST-10002`, `user-3` Fatima Sheikh / `CUST-10003`, `user-4` Joseph Thomas / `CUST-10004`, `user-5` Priya Nair / `CUST-10005`, all segment `MSE`). Separate from staff logins in `src/api/users.py`.
- `src/users/models.py`: Typed Pydantic models (`DemoUser`, `DecisionView`, `SourceView`, `DemoUserSummary`, `DemoUserState`).
- `src/users/store.py`: Idempotent SQLite seeding (`seed_demo_users`), deterministic reads (`list_demo_users`, `get_demo_user`), and `in_cohort(user_id, stage)` reading `DEMO_COHORTS` from `src.rollout.cohorts` when present, falling back to the specified ladder `{0: [], 5: ["user-1"], 25: ["user-1","user-2"], 50: ["user-1","user-2","user-3"], 100: ["user-1".."user-5"]}`.
- `src/api/users_demo.py`: Mounted in `src/api/app.py`.
  - `GET /api/demo/users?stage=<stage>`: Returns all five users with `in_cohort` and `current_stage`.
  - `GET /api/demo/users/{user_id}?stage=<stage>`: Returns `user_id`, `name`, `customer_id`, `segment`, `in_cohort`, `current_stage`, `decision`, `source`, and `reason`. When the decision engine is unavailable, returns `decision: null`, `source: null`, and `reason: "decision engine not available"`.
- `tests/test_users/test_demo_users.py`: Covers idempotent seeding, all 25 `(stage, user_id)` cohort assertions, missing decision engine (`null` + reason), source quote passthrough via stand-in fetcher, 404, and 422.

## Verification

Command run:
```powershell
.venv\Scripts\ruff.exe check src/users src/api/users_demo.py tests/test_users
.venv\Scripts\python.exe -m pytest tests/test_users tests/test_issues -q
```
Output: **38 passed** (combined D1 + D2 suites).

## Not Yet Verified (and Why)

- Live integration with Sudharsan's `/api/mockbank/user/{id}/current` decision endpoint was **not** verified because it has not landed on `origin/main` yet. Verified against an injected stand-in fetcher in unit tests; by default the endpoint honestly returns `decision: null`, `source: null`, `reason: "decision engine not available"`.
- Live integration with `src.rollout.cohorts.DEMO_COHORTS` was **not** verified because that module is not yet on `origin/main`.

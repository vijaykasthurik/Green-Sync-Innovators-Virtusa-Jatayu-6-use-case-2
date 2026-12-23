# Milestone C4 Report — Rulebook Backend

**Branch:** `feat/ui-main`  
**Status:** Implemented and tested against a **typed stand-in** for draft creation (`StandaloneDraftStandIn`), pending `feat/rule-core` merging onto `origin/main`.

## What Changed

- **`src/rulebook/`**:
  - `models.py`: `RulebookEntry`, `RulebookUpdate`, `DecisionIn`, `DraftVersionResult`.
  - `source.py`: `LocalRulebookSource` (seeded with `RULE-MSE-COLLATERAL-01` rev 7; `publish_revision()` helper for demos/tests).
  - `store.py`: SQLite `RulebookStore` with the exact two tables from `ref/demo_project.md` (`rulebook_entries`, `rulebook_updates`), explicit `BEGIN` / `COMMIT` / `ROLLBACK` transactions, `StandaloneDraftStandIn`, and C6 `AuditLog` integration.
  - `fetch.py`: `fetch_updates()` detects revision bumps idempotently (at most one pending update per revision).
- **`src/api/rulebook.py`**:
  - `GET /api/rulebook/entries`
  - `GET /api/rulebook/updates?decision=pending`
  - `POST /api/rulebook/fetch`
  - `PATCH /api/rulebook/updates/{update_id}/decision` (`{decision, reason, actor}`)
  - Carries `source_ref` and `source_quote`; refuses missing `source_quote` with 422; refuses already decided updates with 409; requires `admin` role for mutations.
- **`src/api/app.py`**: Mounted `rulebook.router` and added `PATCH` to CORS `allow_methods`.
- **Tests:** `tests/test_rulebook/test_rulebook.py` and `tests/test_api/test_rulebook_api.py`.

## Unbreakable Invariants Verified

- Approval creates a version with `status == "draft"` (never `live`), carrying `source_ref` and `source_quote`.
- Decision update and draft creation occur in **one SQLite transaction** — a failing draft creator rolls the decision back to `pending`.
- Rejection creates zero versions and stores `decision_reason`.
- All three actions (`rulebook.fetched`, `rulebook.update.approved`, `rulebook.update.rejected`) write hash-chained C6 audit events, and `audit.verify_chain()` returns `True`.
- API status codes verified: `200`, `401`, `403`, `404`, `409`, `422`.

## Stand-In Disclosure & Not Verified Against Real Integration

- **Draft creation stand-in:** `feat/rule-core` (`src/store/`, `POST /api/rules/{id}/versions`) is not yet merged onto `origin/main`. Draft creation was verified against `StandaloneDraftStandIn` implementing the `DraftCreator` protocol (`draft_backend: "stand_in_pending_rule_core_merge"`). When `feat/rule-core` lands on `origin/main`, Step 3 integration will replace it with Akash S M's `RuleStore`.
- Ruff clean across all C4 files. `python -m pytest tests/test_rulebook tests/test_api -q`: **57 passed, 0 failed**.

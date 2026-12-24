# Integration Report — `feat/ui-main` + `main` (`feat/rule-core`)

**Date:** 2026-12-24  
**Branch:** `feat/ui-main`  
**Merged from `origin/main`:**
- `7cf98b4` — PR #3 (`setup/vijay`): `docs/setup/setup-report.md`
- `12742fe` — PR #2 (`feat/rule-core` by Akash S M): `src/contracts/rule.py`, `src/store/rules.py`, `src/api/rules.py`, `src/rules/`, `src/validation/`, 8 reserved `artifact.json` keys, regenerated `web/openapi.json` & `web/src/api/schema.d.ts`, live `embedding-model-a` evidence, and held-out checksum fix.

## Conflict Resolution (No Force Push)

- `feat/ui-main` was already pushed to `origin/feat/ui-main`, so instead of rebasing published history and force-pushing, `origin/main` (`12742fe`) was merged cleanly into `feat/ui-main` (`4890420`).
- Conflict in `src/api/app.py` (two router blocks): kept `rules.router` alongside `rulebook.router` and `admin.router`.
- Zero edits made to `src/contracts/`, `web/openapi.json`, `web/src/api/schema.d.ts`, `evaluation/held_out/`, or any teammate-owned package.

## Stand-In Replaced

- **Replaced:** `StandaloneDraftStandIn` in `src/api/rulebook.py`
- **Now calls:** `RuleStoreDraftCreator` → Akash S M's real `src.store.rules.RuleStore.create_draft(rule, actor=..., role="admin")` writing to `data_path("rules.sqlite3")`.
- **Invariants enforced:**
  - Always writes `status=RuleStatus.DRAFT` and `share=None`.
  - Carries `source_circular` and `source_quote` verbatim (refuses missing `source_quote` with 422).
  - Returns `draft_backend: "rule_store"`.
  - Decision + draft creation stay transactional inside `RulebookStore.decide_update()`.
  - Both audit chains verify (`audit.verify_chain()` is `True`, and `RuleStore.verify_audit_chain()` is `(True, None)`).

## Verification Run

- `ruff check src/rulebook src/api/rulebook.py src/api/admin.py src/api/app.py tests/test_rulebook tests/test_api/test_rulebook_api.py tests/test_api/test_admin.py` → `All checks passed!`
- `python -m pytest tests/test_rulebook tests/test_rules tests/test_api -q` → **81 passed, 0 failed**
  - `tests/test_api/test_rulebook_api.py` now asserts end-to-end persistence via Akash's real `GET /api/rules/RULE-MSE-COLLATERAL-01/versions` endpoint and confirms `GET /api/rules/RULE-MSE-COLLATERAL-01` returns `404` (no live rule created).
- `cd web && npm run typecheck && npm run lint && npm run test -- --run && npm run build`:
  - `typecheck`: passed (0 errors)
  - `lint` (`--max-warnings 0`): passed (0 warnings)
  - `vitest`: **7/7 files, 37/37 passed**
  - `vite build`: passed (27.72s)

## Still Outstanding (Waiting on Teammate Merges to `main`)

- `src/rollout/` and `src/gate2/` (Sudharsan E, `origin/feat/rollout-engine` pushed, not yet merged to `main`) — `GET /api/admin/dashboard` honestly returns `{"value": null, "reason": "..."}` until merged.
- `src/issues/` (Denipal, `origin/feat/doc-and-users` pushed, not yet merged to `main`) — `open_issues` honestly returns `{"value": null, "reason": "..."}` until merged.
- Note: `src/rulebook/store.py` still keeps `StandaloneDraftStandIn` unused only as a reference class; unit tests in `tests/test_rulebook/test_rulebook.py` remain isolated, while `src/api/rulebook.py` and `tests/test_api/test_rulebook_api.py` run exclusively against the real `RuleStore`.

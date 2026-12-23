# Finding: the caller of the rule status endpoint supplies its own gate results

On `main` as of `12742fe`. Not fixed. The files belong to Akash S M, and a person needs to decide.

**Endpoint:** `PATCH /api/rules/{rule_id}/versions/{version}/status`

| Where | What |
|---|---|
| `src/api/rules.py:62` | `StatusPatchRequest.gates_passed` is supplied by the client |
| `src/api/rules.py:157` | It is passed straight to the store, unverified |
| `src/store/rules.py:330` | Draft to shadow: trusted as the result of `validators`, `backtest`, `selftest` and `impact` |
| `src/store/rules.py:345` | Shadow to live: trusted as the result of `gate2`, `shadow_coverage` and `no_unexplained_disagreement` |

**Effect.** A caller who sends every gate as `true` clears every gate. In two requests, a draft can go
live with no backtest, no shadow run and no signatures.

**What still holds.** The role check: draft to shadow needs an admin or compliance, and shadow to live
needs an admin. But the gates exist to bind an admin too.

**The audit does not show it.** The entry for the change (`src/store/rules.py:376`) records the old and
new status, the share and the reason. It does not record the gate results or that the caller supplied them.

**Evidence.** `tests/test_api/test_rules_api.py::test_rules_endpoints_status_matrix`, already on `main`,
takes a rule from draft to live this way, with no backtest or signature behind it, and passes. That test
relies on the current behaviour.

    python -m pytest -o addopts= tests/test_api/test_rules_api.py

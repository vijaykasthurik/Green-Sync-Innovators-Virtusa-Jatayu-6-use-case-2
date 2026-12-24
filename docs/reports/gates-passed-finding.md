# Finding: the caller of the rule status endpoint supplies its own gate results

**Status: fixed on `main` in `70d73f5`** (24 December 2026, Vijay). The endpoint now works out the gates from
recorded evidence and answers 422 if the caller sends any. The audit records the gates and their source.

**Left over.** `src/api/rules.py:103` compares the Gate 2 status with `"approved"`, but the status is `"passed"`
(`src/gate2/signatures.py`). So this endpoint refuses shadow to live even with all three signatures. It fails
safe, and the rollout route does not use it. The fix is that one word.

> **Correction, 24 December 2026. "The fix is that one word" was wrong.** That word was the only thing stopping this endpoint from
> taking a rule live without the rollout. The endpoint checked Gate 2 and shadow coverage, but not open critical
> issues, stage order or minimum time, and it gave the rule to everyone when no share was named. The word was
> changed in `b4b8c6c`, on my advice, and that opened a working bypass on `main`: one request by an admin put a
> signed shadow version live for every borrower. I should have listed what the endpoint did not check before
> calling the fix one word.
>
> **What replaced it:** pull request 15 (`e7f35c5`). The endpoint no longer promotes and answers
> `409 use_rollout`. The only way to go live is `PATCH /api/rollout/{rule_id}/stage`. See
> [ADR 0002](../adr/0002-promotion-only-through-rollout.md).

The finding as first written follows.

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

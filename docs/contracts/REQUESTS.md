# Requests to other branches

Raised by Sudharsan E from `feat/rollout-engine`. Nothing below was changed in the owner's code.

## 1. Done: the four rollout operations in `src/store/rules.py`

Added in `70d73f5`. Rollout and rollback now run on the real rule store.

## 2. Akash S M, `src/rules/writer.py`: a draft can say the opposite of the circular

`draft_from_change_intent` copies the obligation's comparator into the parent rule's condition
but keeps the parent's THEN clause. Reproduced with the fixture rule:

| | Rule text |
|---|---|
| Circular | no collateral for loans **up to** 20 lakh |
| Live rule | `... facility_amount > 500000 THEN require_collateral = TRUE` |
| Draft written | `... facility_amount <= INR 2000000 THEN require_collateral = TRUE` |
| Draft needed | `... facility_amount > 2000000 THEN require_collateral = TRUE` |

The draft would demand collateral from exactly the borrowers the regulator protects. The
backtest shows it (3,708 decisions stricter, 4,105 looser) and the impact gate blocks it. See
`test_a_draft_that_reverses_the_regulator_is_blocked`.

## 3. Vijay, `src/api/rules.py:103`: this route can never take a rule live

`_compute_server_gates` compares the Gate 2 status with `"approved"`. The status is `"passed"`
(`src/gate2/signatures.py`), so the gate is always reported as not passed. It fails safe, and the
rollout route is not affected. Please change that one word. The earlier problem, gate results sent by
the caller, is fixed.

## 4. Akash S M, `validate_v4_regression`

It passes whenever any backtest object is supplied, without reading it. The impact gate covers
the gap for now.

## 5. Denipal, issues and demonstration users

- **`actor` on `PATCH /api/issues/{id}/action`** is still whatever the caller writes. Please take it from
  the session (`ctx.user.id`). My rollback refuses a name that is not an admin, but one admin can still
  name another. The issue screen does not send `actor` at all, so every action there answers 422.
- **`/api/demo/users` needs no login.** I have therefore not connected `set_decision_fetcher`: it would show
  decisions to anyone who can reach the server. Add `Depends(current_session)` and I will connect it.
- **The borrower screen expects another shape.** `web/src/scenes/users/types.ts` reads an object with
  `ruleId`, `stage` and `users`; the API returns a plain list with names like `user_id`.
- **A health function for the issue list** would help, so my adapter does not have to work it out.

Done since the first request: the store is registered when the app starts, and `/api/issues` needs a login.

## 5a. Denipal, `evaluation/held_out/rbi/benchmark_manifest.json`: a fix was undone

Akash corrected three source checksums (blob `80e6cb5`, on `main` at `12742fe`). The merge `ecf361c` put the
old values back (blob `3d627ce`), and pull request 4 took that to `main`. So
`tests/eval/test_held_out_reproducibility.py` fails on `main` again. To restore it:

```
git checkout 12742fe -- evaluation/held_out/rbi/benchmark_manifest.json
```

## 6. Vijay and Akash S, `web/`

- Roles `compliance`, `risk`, `it` and `viewer` now exist in `src/api/auth.py`.
  `web/src/auth/AuthContext.tsx` lists only the three older roles in `can()`.
- `web/openapi.json` and `web/src/api/schema.d.ts` were regenerated with `gen:api`; typecheck passes.
- Show `blocked_by` and `coverage_reason` as they are. They are written for the reader.

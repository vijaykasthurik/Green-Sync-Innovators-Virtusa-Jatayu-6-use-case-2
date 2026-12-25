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

> **Done, 25 December 2026.** The writer now produces the draft needed above, or refuses and says why.
> The tests in `tests/test_rules/test_writer_outcomes.py` run the generated rule and check what it decides.

## 3. Vijay, `src/api/rules.py:103`: this route can never take a rule live

`_compute_server_gates` compares the Gate 2 status with `"approved"`. The status is `"passed"`
(`src/gate2/signatures.py`), so the gate is always reported as not passed. It fails safe, and the
rollout route is not affected. Please change that one word. The earlier problem, gate results sent by
the caller, is fixed.

> **Correction, 24 December 2026. Do not make the change requested above. It was wrong, and it was my request.**
>
> I saw that the wrong word made the route refuse, and called that safe. I did not say that it was also the only
> thing stopping the route from skipping the rollout. The route never checked for an open critical issue, the
> stage order or the minimum time per stage, and it gave a rule to everyone when no share was named. Vijay made the
> change I asked for in `b4b8c6c`. From then until pull request 15, an admin could put a signed shadow version
> live for every borrower in one request, even with a critical issue open.
>
> **What replaced it:** pull request 15 (`e7f35c5`, [ADR 0002](../adr/0002-promotion-only-through-rollout.md)).
> The route no longer promotes. It answers `409 use_rollout`, and `PATCH /api/rollout/{rule_id}/stage` is the
> only way to go live. Nothing is requested in `src/api/rules.py` now.

### 3a. Vijay: one line of ADR 0002 is out of date

It says promotion is refused until the issue list has recorded an issue. An empty list now passes if the app
registered it and its record is intact. The reason is recorded with each upward move. An issue list that is
missing, damaged or inconsistent still blocks. The ADR is yours, so I did not edit it.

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

## 7. Denipal & Akash S, `GET /api/demo/users` contract (settle before coding)

**Current mismatch (confirmed by Akash S's E2E spec):**
- Backend (`src/api/users_demo.py`) returns `list[DemoUserSummary]` (JSON array, snake_case): `user_id, name, customer_id, segment, in_cohort, current_stage`.
- Frontend (`web/src/scenes/users/types.ts`) expects a camelCase object: `{ ruleId, stage, activeVersion, previousVersion, users: DemoUser[] }` with nested `current: DemoUserDecision` containing `decision, unavailableReason, ruleId, ruleVersion, inCohort, stage, quote, sourceRef, page, charStart, charEnd`.
- Result: `query.data?.users` is `undefined` on an array, so `/users` always renders empty even on `200 OK`.
- Related: `src/api/users_demo.py::set_decision_fetcher` has no caller, so `GET /api/demo/users/{user_id}` always returns `decision: null` with `"decision engine not available"`.

**Akash S's proposal (open for Denipal's agreement before either edits code):**
1. **Array or wrapped object:** Keep `GET /api/demo/users` returning a JSON array of `DemoUserSummary` (matches the existing FastAPI/OpenAPI schema and Denipal's unit tests), OR wrap only if Denipal prefers a single-round-trip envelope with `rule_id`, `stage`, `active_version`, `previous_version`.
2. **Decision / quote / sourceRef:** Either include `decision`, `source`, `reason` directly on `DemoUserState` returned by `GET /api/demo/users` (avoids 5 extra requests and guarantees all 5 cards render decisions atomically on stage change), OR keep `GET /api/demo/users` as summary and have `UsersPage` call `GET /api/demo/users/{user_id}` per user with `useQueries`.
3. **Wire casing:** **`snake_case` over the wire** (matching every other router in `src/api/`) with a small typed mapper in `web/src/scenes/users/` to convert to the UI types.
4. **`set_decision_fetcher`:** Must be wired in `src/api/app.py` lifespan to the real decision engine if the contract carries decisions; otherwise `/users` will honestly render `"decision engine not available"` (not empty, not a placeholder).

No code edits made yet pending joint agreement.

## 8. `PATCH /api/issues/{issue_id}/action` — server-derived `actor` & `roll_back` action name

**Settled decision (same principle as `gates_passed`):**
- `actor` is **removed from `IssueActionIn`** (`extra="forbid"` returns **422** if a client tries to send it).
- `src/api/issues.py::action_issue` reads `actor = ctx.user.id` from the authenticated `SessionCtx` returned by `Depends(require("admin"))`.
- Action literal stays `acknowledge | hold | roll_back` (snake_case). `web/src/components/IssueQueue.tsx` updated from `'rollback'` to `'roll_back'`.

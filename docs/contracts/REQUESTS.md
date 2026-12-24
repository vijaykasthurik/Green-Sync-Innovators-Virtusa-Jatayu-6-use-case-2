# Requests to other branches

Raised by Sudharsan E from `feat/rollout-engine`. Nothing below was changed in the owner's code.

## 1. Akash S M, `src/store/rules.py`: rollout operations (blocks every rollout)

`set_status` cannot express three things a rollout needs:

| Needed | What happens today |
|---|---|
| Rollback: retired version back to live | `IllegalTransition: Retired versions cannot change status.` |
| Changing the share of a live version (5 to 25) | `IllegalTransition: Rule is already in status 'live'.` |
| Replacing the live version in one transaction | Two `set_status` calls, two commits. A failure between them leaves no live rule. |

Please add `promote_candidate`, `set_share`, `previous_stable` and `rollback_live`. The
signatures are in `src/rollout/lifecycle_store.py`. A ready patch is in
`docs/rollout-engine/patches/rules_store_rollout.patch` (`git apply` it from the repository root).
With the patch applied in a separate clone, the rollout, rule-core and lifecycle API tests
passed against the real store.

Until then `/api/rollout` answers 503 to every change. That is deliberate: a rule that cannot
be rolled back must not be rolled out.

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

## 3. Akash S M, `PATCH /api/rules/{id}/versions/{n}/status`: gates can be skipped

The endpoint takes `gates_passed` from the request body. An admin can send
`{"gate2": true, "shadow_coverage": true, "no_unexplained_disagreement": true}` and take a
shadow rule live with no signatures. Our own services read the recorded evidence and never
accept this from a caller, but this endpoint goes around them. Please refuse `gates_passed`
from the request, or restrict the endpoint to the moves that need no gate.

## 4. Akash S M, `validate_v4_regression`

It passes whenever any backtest object is supplied, without reading it. The impact gate covers
the gap for now.

## 5. Denipal, `src/issues` and `src/api/issues.py`

- **Register the store when the app starts.** `set_default_store` is called only in tests, and the API
  opens its own store for each request. `has_open_critical` therefore answers `(False, None)` in the
  running app even when a critical issue is open. My side reads this as "unknown" and blocks, so no
  rollout can start until it is registered. The line to add is in `docs/rollout-engine/HANDOVER.md`.
- **Require a login on `/api/issues`.** No endpoint checks a session, and `actor` is whatever the caller
  writes. Anyone who can reach the server can acknowledge a critical issue, which clears the rollout
  gate. `PATCH .../action` should require the admin role and take the actor from the session.
- **A health function would help**, so my adapter does not have to work it out.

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

## 8. `PATCH /api/issues/{issue_id}/action` — Server-Derived `actor` (Proposed)

- **Mismatch found on `main`:** `web/src/components/IssueQueue.tsx:62` sends `{ action, reason }`, while `src/issues/models.py::IssueActionIn` requires `actor: str = Field(min_length=1)` and `src/api/issues.py:145,150` reads `body.actor`. Every Acknowledge / Hold / Roll back from `IssueQueue` returns HTTP 422.
- **Decision (Denipal agrees):** **Drop `actor` from `IssueActionIn` and derive `actor` on the server from `ctx.user.id`** (matching `src/api/lifecycle.py:4,105-107`, which never trusts a client-supplied actor on an audited action).
  - `IssueActionIn` accepts `{ action, reason }` only (`extra="forbid"` rejects spoofed `actor` fields).
  - `src/api/issues.py::action_issue` passes `actor = ctx.user.id` (from `Depends(require("admin"))`) to both `_rollback_caller(...)` and `store.record_action(...)`.
  - No code changes until both sides confirm this section.
- **Second mismatch spotted on the same line:** `sendIssueAction(issueId, action, reason = '')` at `web/src/components/IssueQueue.tsx:58` defaults `reason` to `""`, while `IssueActionIn.reason` requires `min_length=1`. To avoid a second 422 on click, the UI should collect/pass a non-empty `reason` (recommended for audited admin actions) or settle explicitly whether `reason` may be empty.

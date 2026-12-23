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
`docs/contracts/proposed/rule-store-rollout.patch` (`git apply` it from the repository root).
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

## 5. Denipal, `src/issues`

Rollout calls `src.issues.has_open_critical(rule_id) -> str | None`, returning the id of an open
critical issue or None. Until the module exists the issue monitor reads "unknown", and a
rollout cannot move past its first stage.

## 6. Vijay and Akash S, `web/`

- Roles `compliance`, `risk`, `it` and `viewer` now exist in `src/api/auth.py`.
  `web/src/auth/AuthContext.tsx` lists only the three older roles in `can()`.
- `web/openapi.json` and `web/src/api/schema.d.ts` were regenerated with `gen:api`; typecheck passes.
- Show `blocked_by` and `coverage_reason` as they are. They are written for the reader.

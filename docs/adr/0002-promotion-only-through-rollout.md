# ADR 0002: a shadow rule goes live only through the staged rollout

Status: accepted

## Context

Two routes could move a shadow version to live:

| Route | Checked |
|---|---|
| `PATCH /api/rollout/{id}/stage` | open critical issues, Gate 2, shadow coverage, stage order, minimum time per stage, monitors |
| `PATCH /api/rules/{id}/versions/{n}/status` | Gate 2, shadow coverage, unexplained disagreements |

The second one defaulted `share` to 100. A rule the rollout route refused with
`open critical issue ISS-0001` could be put live for everyone through it in one request.

## Decision

The status route does not promote. Shadow -> live returns `409 use_rollout` and names the
rollout route. The status route no longer computes any promotion gate, so the rules for
going live exist once, in `src/rollout/service.py`.

Adding the missing issue check to the status route was rejected: it would still skip stage
order and minimum time, and it would be a second copy of the rules.

Two related changes to the same route:

- A request that names no `share` keeps the version's own share. It is never read as 100.
- Retiring the live version needs `withdraw_rule: true`, because it leaves the rule with no
  live version. This replaces `allow_supersede`, which is now rejected with 422.

## Consequences

- Promotion starts at 5% and moves 5 -> 25 -> 50 -> 100 with the minimum time at each stage.
- The issue list must have recorded at least one issue, or promotion is refused: an empty
  list cannot be told apart from one that was never set up.
- After a rule is withdrawn, a new version has no earlier one to serve the rest of the
  users during a partial rollout.
- Rollback is unchanged and still consults no gate.
- `RuleStore` and the offline baseline import (`src/mockbank/seed.py`) can still set a
  status directly. They are not reachable over HTTP as a promotion path.

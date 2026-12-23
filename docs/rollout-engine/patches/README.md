# Patch for the rule store: `rules_store_rollout.patch`

**For Akash S M.** It adds four methods to `RuleStore` in `src/store/rules.py`. It changes no
existing method, table or trigger. It has not been applied on this branch.

```
git apply docs/rollout-engine/patches/rules_store_rollout.patch
```

It was made against `feat/rule-core@4329dc5`. `src/store/rules.py` is the same at `2c1c47e`.

## Why they are needed

`set_status` refuses `retired` to `live` (a rollback) and `live` to `live` (a new share). It also
commits once per version, so replacing the live version takes two transactions, and a failure
between them leaves no live rule.

## What it adds

```python
def promote_candidate(self, rule_id, version, *, share, actor, actor_role,
                      gates_passed, reason) -> RuleVersion
    # shadow -> live at `share`; the current live version -> retired

def set_share(self, rule_id, version, *, share, expected_share, actor, actor_role,
              reason) -> RuleVersion
    # refused with IllegalTransition if the share is no longer `expected_share`

def previous_stable(self, rule_id) -> RuleVersion | None
    # the version the live one replaced, read from the audit

def rollback_live(self, rule_id, *, actor, actor_role, reason, issue_id) -> RuleVersion
    # live -> retired, previous -> live with the share it had
```

Each change is one transaction with one audit event (`rollout.advance`, `rollout.halt` or
`rollout.rollback`) and needs the `admin` role. `rollback_live` checks no gate, on purpose.

## Example

```python
store.promote_candidate("RULE-1", 8, share=5, actor="u-1", actor_role="admin",
                        gates_passed=gates, reason="start")
store.set_share("RULE-1", 8, share=25, expected_share=5, actor="u-1",
                actor_role="admin", reason="stage 2")
store.rollback_live("RULE-1", actor="u-1", actor_role="admin",
                    reason="wrong decisions", issue_id="ISS-0007")   # version 7 is live again
```

## Different names or inputs?

`supports_rollout` in `src/rollout/lifecycle_store.py` checks the names and parameters above before
every rollout action. If they match, rollout switches on with no change to my files. If they do
not, it stays off and says so.

# What the rollout engine calls in other people's code

Read on 24 December 2026. Nothing here was edited.

## Akash S M: rule store and rules (`feat/rule-core@2c1c47e`)

This branch starts from `feat/rule-core@4329dc5`. Nothing under `src/` changed between the two.

| Function | Where | Inputs | Output | What my code expects | Status |
|---|---|---|---|---|---|
| `evaluate` | `src/rules/evaluate.py` | `rule: RuleVersion, application: dict` | `Decision` | Pure; the only evaluator | present |
| `RuleStore.get_version` | `src/store/rules.py` | `rule_id, version` | `RuleVersion` or `None` | same | present |
| `RuleStore.get_live` | same | `rule_id` | `RuleVersion` or `None` | same | present |
| `RuleStore.list_versions` | same | `rule_id` | list, oldest first | same | present |
| `RuleStore.list_audit` | same | `rule_id` | list of audit rows, oldest first | same | present |
| `RuleStore.create_draft` | same | `rule, *, actor, role="analyst"` | `RuleVersion` | Raises `IllegalTransition` if not a draft | present |
| `RuleStore.set_status` | same | `rule_id, version, new_status, *, actor, actor_role, share, gates_passed, reason, allow_supersede` | `RuleVersion` | Raises `KeyError`, `NotAuthorised`, `GateBlocked`, `IllegalTransition` | present |
| `validate_v1` to `validate_v4` | `src/validation/validators.py` | rule, plus registry, live rules or backtest | `ValidationResult`, `passed` may be `None` | `None` blocks, like `False` | present |
| `RuleStore.promote_candidate` | same | see `src/rollout/lifecycle_store.py` | `RuleVersion` | Replace the live version in one transaction | present since `70d73f5` |
| `RuleStore.set_share` | same | see `src/rollout/lifecycle_store.py` | `RuleVersion` | Change the share of a live version | present since `70d73f5` |
| `RuleStore.previous_stable` | same | `rule_id` | `RuleVersion` or `None` | The version the live one replaced | present since `70d73f5` |
| `RuleStore.rollback_live` | same | see `src/rollout/lifecycle_store.py` | `RuleVersion` | Restore it in one transaction | present since `70d73f5` |

## Denipal: issue list (`feat/doc-and-users@1c62f46`)

| Function | Where | Inputs | Output | What my code expects | Status |
|---|---|---|---|---|---|
| `has_open_critical` | `src/issues/store.py` | `rule_id, version, *, store=None` | `(bool, issue_id or None)` | I had assumed `rule_id` in and an id out. The adapter now uses the real form. | different from what I assumed |
| `get_default_store` | same | none | `IssueStore` or `None` | `None` means not set up | present |
| `IssueStore.verify_chain` | same | none | `(ok, broken_index)` | Not ok means unknown | present |
| `IssueStore.iter_events` | same | none | list of recorded events | Compared with `list()` | present |
| `IssueStore.list` | same | `status=None` | list of `Issue` | same | present |
| A health or "is it set up" function | none | | | Would replace the checks in `issues_adapter.py` | **missing** |
| A call to `set_default_store` when the app starts | `src/api/app.py` | | | Without it the list is never seen | present since `70d73f5` |
| `set_rollback_caller` | `src/api/issues.py` | `(rule_id, reason, actor, issue_id)` | dict | Connected in `src/api/app.py` to `rollback_for_issue` | present |

`has_open_critical` answers `(False, None)` when no store is registered, the same as when nothing is open.
The adapter turns that case into UNKNOWN, which blocks.

All calls go through `src/rollout/issues_adapter.py`.

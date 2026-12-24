# B6: Rollout, cohorts and rollback

**State: done**, on the real rule store and the real issue list. The rule store received the four operations it
lacked in `70d73f5`.

Files: `src/rollout/`. API: `/api/rollout/{rule_id}`, with `/stage`, `/rollback` and `/cohort`.

## Verified on the real rule store and the real issue list

| Claim | Test |
|---|---|
| Draft, backtest, signatures, shadow, all stages, critical issue and rollback, over the API | `tests/test_api/test_lifecycle_api.py::test_the_demonstration_with_the_real_store_and_issue_list` |
| An admin can roll back from the issue itself, and a refused attempt changes nothing | `tests/test_api/test_issue_rollback.py` |
| The issue list registered when the app starts is the one the gate reads | same file |

## Verified on the real rule store, with a stand-in issue list

In `tests/test_rollout/test_rollout.py`:

| Claim | Test |
|---|---|
| Stages go up one at a time | `test_the_full_ladder_reaches_everyone_one_stage_at_a_time` |
| Only an admin changes the stage or rolls back | `test_only_an_admin_changes_the_stage_or_rolls_back` |
| An open critical issue blocks going up and arms rollback, but does not pull it | `test_an_open_critical_issue_blocks_going_up_and_only_arms_rollback` |
| Coming down is never gated | `test_coming_down_is_never_gated` |
| Rollback succeeds when everything tries to block it | `test_rollback_succeeds_when_everything_tries_to_block_it` |
| Promotion and rollback are one transaction | `test_promotion_and_rollback_are_one_transaction` |
| A store that cannot roll back cannot start a rollout | `test_a_store_that_cannot_roll_back_cannot_start_a_rollout` |

Cohorts are cumulative and the same after a restart, and nothing in the package can advance by itself. Those
tests are in the same file and use no stand-in.

## Not verified, and limits

- An issue list that has never recorded an issue counts as "unknown" and blocks. Record one issue first. This is
  a choice: `EMPTY_MEANS_UNKNOWN` in `src/rollout/issues_adapter.py`.
- The shortest time a stage must run is set for a demonstration, not for a bank. The full demonstration test
  sets it to zero.
- It has not been used through the screens.

**Update, 24 December 2026.** `EMPTY_MEANS_UNKNOWN` is gone: a registered, intact list that was never used passes, with
the reason recorded. The shortest time per stage is now set by `ROLLOUT_MIN_STAGE_SECONDS` (default 120). A rule at
100% can be rolled back from the dashboard, and each change is sent to the screens
(`tests/test_api/test_issue_rollback.py`).

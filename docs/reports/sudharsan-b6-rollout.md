# B6: Rollout, cohorts and rollback

**State: built, not available.** On the real rule store every stage change and rollback answers 503.
Proven against a stand-in only.

**Blocked on Akash S M:** `promote_candidate`, `set_share`, `previous_stable` and `rollback_live` are missing
from `RuleStore` in `src/store/rules.py`. They are not on `main` at `12742fe` either. A proposed patch is in
`docs/rollout-engine/patches/`.

Files: `src/rollout/`. API: `/api/rollout/{rule_id}`, with `/stage`, `/rollback` and `/cohort`.

## Verified without a stand-in

| Claim | Proof |
|---|---|
| Cohorts are cumulative across all four stage pairs | `tests/test_rollout/test_rollout.py::test_cohorts_are_cumulative` |
| Cohorts are the same after a restart | `::test_cohorts_are_the_same_after_a_restart` |
| Nothing in the package can advance by itself | `::test_nothing_in_the_package_can_advance_by_itself` |
| Monitors with nothing to measure say "unknown" and why | command in Section 6 of the [completion report](susai-rollout-engine-completion.md) |
| Rollout says it is unavailable on the real store | `tests/test_api/test_lifecycle_api.py::test_rollout_says_it_is_unavailable_while_the_store_lacks_it` |

## Verified against a stand-in only

| Claim | Test in `tests/test_rollout/test_rollout.py` |
|---|---|
| Stages go up one at a time | `test_the_full_ladder_reaches_everyone_one_stage_at_a_time` |
| Only an admin changes the stage or rolls back | `test_only_an_admin_changes_the_stage_or_rolls_back` |
| An open critical issue blocks going up and arms rollback, but does not pull it | `test_an_open_critical_issue_blocks_going_up_and_only_arms_rollback` |
| Coming down is never gated | `test_coming_down_is_never_gated` |
| Rollback succeeds when everything tries to block it | `test_rollback_succeeds_when_everything_tries_to_block_it` |
| Promotion and rollback are one transaction | `test_promotion_and_rollback_are_one_transaction` |

With the patch applied to the real store in a throwaway clone, the rollout, rule-core and lifecycle API tests
gave 65 passed, 6 skipped. The issue list was still a stand-in. The patch has not been reviewed.

## Not verified, and limits

- The issue list is not on this branch. Until it is merged and registered when the app starts, the check
  answers "unknown", which blocks every advance.
- An issue list that has never recorded an issue also counts as "unknown". That is this owner's choice.
- The shortest time a stage must run is set for a demonstration, not for a bank.

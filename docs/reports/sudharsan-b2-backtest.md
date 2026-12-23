# B2: Backtest and self-test

**State: done**, on the real `evaluate()` and rule store.

Files: `src/backtest/`. API: `POST` and `GET /api/backtest/{rule_id}/{version}`.

The self-test replays the recorded decisions first. If any one differs, `run_backtest` raises and scores nothing.

## Verified

In `tests/test_backtest/test_harness.py`:

| Claim | Test |
|---|---|
| All 45,000 recorded decisions are reproduced | `test_self_test_reproduces_the_committed_history` |
| One corrupted row fails and is named | `test_one_corrupted_row_fails_and_is_named` |
| The backtest raises when the self-test fails | `test_backtest_raises_when_the_self_test_fails` |
| Raising a limit moves only the rows between, one way | `test_raising_a_threshold_moves_exactly_the_rows_between_one_way` |
| An identical draft changes nothing | `test_an_identical_draft_changes_nothing_even_across_a_version_change` |
| A changed value for the same effect is counted | `test_a_changed_value_for_the_same_effect_is_not_reported_as_no_change` |

## Not verified, and limits

- Each recorded row is replayed with the rule version that decided it, not with today's version.
- After a rollout completes, the history has no decisions by the new version. The next backtest of that rule
  is refused until the history is regenerated.
- Results are not written to `artifact.json`. They are stored per rule version and served by the API.

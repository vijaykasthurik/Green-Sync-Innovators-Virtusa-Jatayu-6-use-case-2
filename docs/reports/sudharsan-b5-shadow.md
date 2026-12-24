# B5: Shadow

**State: done**, on the real rule store and the real `evaluate()`.

File: `src/shadow/service.py`. API: `POST /api/shadow/{rule_id}/{version}/start` and `GET /api/shadow/{rule_id}/{version}`.

Shadow has no clock. It needs a minimum number of applications and a minimum number near the threshold. Both
are set at the top of the file.

## Verified

In `tests/test_shadow/test_shadow.py`, on the real rule store:

| Claim | Test |
|---|---|
| The shadow result is recorded in full and never given to the borrower | `test_the_shadow_result_is_recorded_but_never_given_to_the_borrower` |
| Coverage says what is missing, and repeats do not count | `test_coverage_names_what_is_missing_and_repeats_do_not_count` |
| A difference the backtest did not predict is marked unexplained | `test_a_difference_the_backtest_did_not_predict_is_unexplained` |
| Shadow cannot start without a backtest | `test_shadow_needs_a_backtest_first` |
| An unexplained difference blocks promotion to live | `test_a_difference_the_backtest_did_not_predict_is_unexplained` |
| A check that could not run blocks | `test_a_validator_that_could_not_run_blocks_and_says_so` |

## Not verified, and limits

- If a record cannot be written, the borrower still gets a decision and the loss is only logged. A lost
  difference cannot be reviewed.
- It has seen only test applications, not real traffic.

**Update, 24 December 2026.** A lost record is no longer only logged. The decision says that it was not saved, and
the shadow result lists the application and blocks promotion until it is decided again
(`test_a_lost_evaluation_is_returned_and_blocks_until_decided_again`). If the loss itself cannot be written either, it
is kept in memory only, so a restart would forget it.

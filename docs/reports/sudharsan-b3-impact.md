# B3: Impact analysis

**State: done.** It uses no stand-in.

File: `src/impact/analysis.py`. The limits are in one block at the top, each with its reason. The result is
part of `GET /api/backtest/{rule_id}/{version}`.

## Verified

| Claim | Test |
|---|---|
| A small one-way change passes, with customers and segments counted | `tests/test_impact/test_analysis.py::test_a_small_one_way_change_passes` |
| Every block says why in words | `::test_a_block_says_why_in_words`, 4 cases |
| A change exactly at a limit is allowed | `::test_the_limits_themselves_are_allowed` |
| A draft that says the opposite of the circular is blocked | `tests/test_backtest/test_harness.py::test_a_draft_that_reverses_the_regulator_is_blocked` |

## Not verified, and limits

- The limits are those in the work order. No bank has confirmed them.
- A change that cannot be called stricter or looser blocks. That is this owner's choice, not in the work order.
- The last test covers one reproduced case. It does not prove that every reversed draft is caught.

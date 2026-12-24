# Overnight report, 24 December 2026

Sudharsan E, `feat/rollout-engine`.

**Rollout and rollback now run on the real rule store, and they pass.** All six items are finished. There are no
regressions.

## Needs you

1. **Open a new pull request.** Pull request 7 was merged at 02:06, before this work was pushed, so none of it is on
   `main`: [compare and open](https://github.com/vijaykasthurik/Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2/compare/main...feat/rollout-engine).
   I could not open one from this machine.
2. **Tell Denipal:** merging `feat/doc-and-users` undid Akash's checksum fix, so one held-out test fails on `main`.
   The one-line repair is in [REQUESTS.md](../contracts/REQUESTS.md), item 5a.
3. **Tell Vijay:** `src/api/rules.py:103` looks for the status `approved`, but Gate 2 says `passed`. That route can
   never take a rule live. It fails safe, and rollout does not use it.

   > **Correction, 24 December 2026. Item 3 was bad advice.** That mismatch was the only thing stopping the route from
   > skipping the critical-issue block, the stage order and the minimum time. Changing the word, in `b4b8c6c`,
   > opened that bypass on `main`. Pull request 15 closed it: the route now answers `409 use_rollout`, and only the
   > rollout route can take a rule live ([ADR 0002](../adr/0002-promotion-only-through-rollout.md)).

4. **Tell Akash S and Denipal:** the issue screen does not send `actor`, so acknowledging, holding or rolling back an
   issue from the screen answers 422.

## The six items

| # | Item | Result |
|---|---|---|
| 1 | Test report | Done: [test-report.md](../rollout-engine/test-report.md) |
| 2 | Setup report | Done: [setup-report-sudharsan.md](../setup/setup-report-sudharsan.md) |
| 3 | One report per milestone | Done: [index](sudharsan-rollout-engine.md) |
| 4 | Fill the reserved `artifact.json` keys | Done. No key was added. One change of shape is requested in [ARTIFACT_REQUESTS.md](../contracts/ARTIFACT_REQUESTS.md). |
| 5 | Route to revise a rejected version | Done. Vijay added one the same night. I kept its request shape and added checked fields, 404, and a clear error when two people revise at once. 401, 403 and success are tested. |
| 6 | Backtest after a completed rollout | Done. I chose **make it work**, because otherwise a rule could never be changed a second time. Vijay's version replays the older decisions. Mine adds every decision the bank has served since, so the new version is checked too. |

## The real rule store

`promote_candidate`, `set_share`, `previous_stable` and `rollback_live` reached `main` in `70d73f5`. I deleted
`tests/standin_rollout_store.py` and pointed every rollout and rollback test at the real `RuleStore`. All pass, and
no call failed.

| Checklist item | Now | Proof |
|---|---|---|
| 20. Advancing returns 409 and names the gate | **MET** | `test_the_demonstration_with_the_real_store_and_issue_list` |
| 21. Rollback is one transaction | **MET** | `test_promotion_and_rollback_are_one_transaction` |
| 22. Rollback is never gated | **MET** | `test_rollback_succeeds_when_everything_tries_to_block_it` |
| 25. The mock bank routes by cohort | **MET** | `test_the_demonstration_with_the_real_store_and_issue_list` |

The tests for 21 and 22 still use a stand-in issue list. The demonstration uses none.

**27 of 28 checklist items are met.** Item 27, no failures beyond the four baselines, is **NOT MET**: two more tests
fail, and both fail on `main` too.

## What the suite said

| | Collected | Passed | Failed | Skipped |
|---|---|---|---|---|
| `main` at `7e69726` | 581 | 563 | 7 | 11 |
| branch at `bbd763a` | 598 | 583 | 6 | 9 |

All six branch failures also fail on `main`: the four baselines, the embedding service that is not running here, and
the undone checksum fix. The seventh on `main` was a page timeout under load. It passes alone.

Web typecheck, lint, 44 unit tests and build pass.

## Also done

- **Roll back from an issue.** The issue list's "roll back" action was not connected to anything. It now calls the
  real rollback. Tested with the real rule store and the real issue list.
- **Admin dashboard.** The rollout, Gate 2 and monitor sections now have the functions `src/api/admin.py` looks for.

## Not finished, or not verified

- **Not connected:** the decisions shown for demonstration users. `/api/demo/users` needs no login, so connecting it
  would show decisions to anyone. It is one line once Denipal adds the login.
- **Not verified:** any of this in a browser. The users page, issue form, issue queue and rollout strip are not on
  a route in the web app yet.
- **Not verified:** the Docker image, tests that need the optional model files, and tests that need the embedding service.
- A new installation must record one issue before its first rollout. An issue list that was never used counts as not
  set up.

  > **Correction, 24 December 2026.** No longer true. An empty list passes if the app registered it and its record is intact.
- The document tests ran at `3070216`, not at the last commit. No file they test changed after that.

## The watch on `main`

Checked every 15 minutes until 07:02. The only new commit after pull request 7 was `e31658e`, a report by Vijay.
It is merged into this branch. It changed no code, so the suites were not run again for it.

# Rollout engine: milestones B1 to B7 (Sudharsan E)

Branch `feat/rollout-engine`. It starts from `origin/feat/rule-core`, not `main`, because
`evaluate()` and the rule store are not on `main` yet. `feat/rule-core` contains all of `main`.

**In short:** B1 to B5 work against the real rule store. B6 (rollout and rollback) and the
cohort routing in B7 are built and tested, but switched off in the running system until the
rule store gains the operations in `docs/contracts/REQUESTS.md` item 1.

## What was built

| | Where | Notes |
|---|---|---|
| B1 History | `src/mockbank/history.py`, `scripts/gen_history.py`, `data/history/` | 45,000 rows from the **real** `evaluate()`, no stand-in. 3,915 customers. Near-threshold share: collateral 27.7%, turnaround 20.1%, prepayment 2.2%. |
| B2 Backtest | `src/backtest/` | Refuses to score unless every recorded decision is reproduced. |
| B3 Impact | `src/impact/` | Limits in one block; `blocked_by` is a sentence. |
| B4 Gate 2 | `src/gate2/` | One signature per leg and per person, enforced by the database too. |
| B5 Shadow | `src/shadow/` | At least 200 applications, 50 of them near the threshold. |
| B6 Rollout | `src/rollout/` | The stage is the live version's share in the rule store; no copy is kept. |
| B7 Mock bank | `src/mockbank/app.py`, `seed.py` | Returns rule, version and source quote, or says there is no quote. |
| API | `src/api/lifecycle.py` | The gate 2, rollout and mock bank routes in the work order, plus `/api/backtest` and `/api/shadow`, without which those steps could not be reached. |

## Decisions a reviewer should know

- **Two earlier rule versions are synthetic.** The repository records when two rules changed but
  not what they said before. The manifest marks them. The collateral rule has one version in the
  window, because its last change was in 2024.
- **The self-test replays each row with the version that decided it.** Replaying today's rule over
  rows an older version decided could never match.
- **`Decision.outcome` names the effect, not its value**, so 14 days and 21 days look the same. The
  backtest compares the whole THEN clause, so such a change is counted.
- **"Stricter" means the rule now takes effect where it did not** (the reverse for `permit`). A
  change that cannot be ordered is "unclassified", and blocks.
- **An admin cannot sign any Gate 2 leg.** The acting person is always the signed-in user; an
  `actor` in the request must match.
- **Baseline import waives the gates**, since those rules were live before this system. The audit
  reason on every step says the gates were not run.
- **Demo values:** the minimum stage window is two minutes (`MIN_STAGE_WINDOW`).

## Verified against a stand-in, not the real thing

| Part | Stand-in | Also checked |
|---|---|---|
| Promotion, share change, rollback | `tests/standin_rollout_store.py`, on the real schema and triggers | The same methods applied to the real store as a patch, in a separate clone: tests passed |
| Open critical issues | `connect_issue_desk` in `tests/lifecycle_helpers.py` | Nothing: `src/issues` does not exist |

## Not done, or not verified

- No screen was built; `web/` belongs to others.
- The `backtest`, `impact`, `gate2`, `shadow` and `rollout` keys in `artifact.json` are still empty.
  Results are kept per rule version and served by the API.
- After a rollout completes, the history holds no decisions by the new live version, so the next
  backtest of that rule refuses until the history is regenerated.
- The Docker image was not built. `data/` was added to it because the API reads the history.
- Nothing was pushed and no pull request was opened.

## Test results

Python 3.11.15, Node 24.11.0 (the pack asks for 22), Windows 11. The local embedding service was
not running and the OCR weights were not installed. `pip check` did not run: the environment has no pip.

| Check | Result |
|---|---|
| New lifecycle tests (without the API tests) | all passed |
| `tests/test_api`, including the demonstration from draft to rollback | all passed |
| `ruff check` on every file this branch adds or changes | clean |
| `ruff check .` | 13 errors, all in three files this branch does not touch |
| Web typecheck with the regenerated API types | passed |
| Live server on throwaway data | health 200, decision served, rollback answered 503 as designed |

The suite was run in parallel parts. Failures outside the new tests:

| Test | Also failed before this branch? | Cause |
|---|---|---|
| three in `test_ocr.py` | yes | known, listed in the pack |
| `test_layer5_policy_topic_guard...` | yes | embedding service not running |
| `test_held_out_benchmark_manifest...` | yes | Windows line endings change the file checksum |
| `test_stage4_real_pdf...` | yes | not investigated |
| `test_dynamic_mode_model_ids...` | **no** | a page hit the 120 second OCR limit on an overloaded machine |
| `test_stage5_real_track_a...` | **no** | same limit, same warning in the log |

The last two still need a passing run on an idle machine: a re-run on its own hit its time limit
while other tests were using the processor. `tests/test_docintel` (without `test_ocr.py`) had not
finished when this was written, and its failures have not been compared. This branch changes
nothing in `src/docintel`, `src/agents` or `src/orchestrator`.

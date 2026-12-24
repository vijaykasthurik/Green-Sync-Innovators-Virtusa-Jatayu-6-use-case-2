# Test report: this branch against `main`

**No regressions.** Every test that fails on this branch also fails on `main`.

| | Collected | Passed | Failed | Skipped |
|---|---|---|---|---|
| `main` at `7e69726` | 581 | 563 | 7 | 11 |
| this branch at `bbd763a` | 598 | 583 | 6 | 9 |

Run on one Windows machine on 24 December 2026. Each suite ran in two halves that together are every test:
`tests/test_docintel`, and everything else. On the branch, the `test_docintel` half ran at `3070216`. No file it
tests changed between that commit and `bbd763a`.

## Failures

| Test | `main` | Branch | Cause |
|---|---|---|---|
| `tests/test_docintel/test_api_and_pack.py::test_fix_h_retains_low_confidence_fragment_marks_clause_review_and_blocks_grounding` | fails | fails | known baseline |
| `tests/test_docintel/test_ocr.py::test_cascade_runs_fallback_once_and_escalates_on_double_failure` | fails | fails | known baseline |
| `tests/test_docintel/test_ocr.py::test_kvb_page_25_recovers_4x60_table` | fails | fails | known baseline |
| `tests/test_docintel/test_ocr.py::test_quality_gate_fails_on_single_low_confidence_cell_in_fifty_cell_stub` | fails | fails | known baseline |
| `tests/test_e2e/test_track_b_round3_fixes.py::test_layer5_policy_topic_guard_prevents_prepayment_mismatch` | fails | fails | local embedding service not running |
| `tests/eval/test_held_out_reproducibility.py::test_held_out_benchmark_manifest_checksums_and_offline_reproducibility` | fails | fails | a checksum fix on `main` was undone, see below |
| `tests/test_orchestrator/test_stage4_seam.py::test_stage4_real_pdf_and_fixture_path_and_pack_review_markings` | fails | passes | a page timed out while other tests used the machine. It passes alone on `main`. |

**The checksum test.** Akash corrected three source checksums in `evaluation/held_out/rbi/benchmark_manifest.json`.
The merge `ecf361c` on `feat/doc-and-users` put the old values back, and pull request 4 took that to `main`. The
command to restore them is in [REQUESTS.md](../contracts/REQUESTS.md), item 5a. An old checkout with Windows line
endings also fails this test, at an earlier line.

## Tests that use a stand-in

The stand-in rule store is gone. All rollout and rollback tests use the real `RuleStore`.

30 test cases still use a stand-in **issue list** and carry `@pytest.mark.stub_dependency`. The real issue list is
covered by three tests in `test_issues_adapter.py`, by `tests/test_api/test_issue_rollback.py`, and by
`test_the_demonstration_with_the_real_store_and_issue_list`.

## Skipped

Nine: seven need optional model files and two need the local embedding service. `main` skips two more, which
waited for the rule store to lack the rollout functions. Here one was rewritten to run, and one was replaced.

## Web

Typecheck, lint, 44 unit tests and the build all pass, on the web files as they are in this branch.

---

# Update, 24 December 2026, 13:40: after merging `main` and the final fixes

> **Correction.** The results above are for older commits and are kept as they were. The table below replaces them.
> This report never recommended the change to `src/api/rules.py`, but it did not mention the risk either. Passing
> tests did not show that the change opened a bypass. See the correction in
> [gates-passed-finding.md](../reports/gates-passed-finding.md).

**No regressions.** `python -m pytest <half> -q -rfEs`, each suite in two halves that together are every test.

| | Collected | Passed | Failed | Skipped |
|---|---|---|---|---|
| `main` at `0b26b07` | 594 | 580 | 3 | 11 |
| this branch at `88813b9` | 628 | 616 | 3 | 9 |

Only documents changed after these commits, on both sides.

**Fails on both:**

- `tests/test_docintel/test_api_and_pack.py::test_fix_h_retains_low_confidence_fragment_marks_clause_review_and_blocks_grounding`
- `tests/test_docintel/test_ocr.py::test_kvb_page_25_recovers_4x60_table`
- `tests/test_e2e/test_track_b_round3_fixes.py::test_layer5_policy_topic_guard_prevents_prepayment_mismatch`
  (Ollama is not running on this machine)

**Passes on `main`, fails here:** none. **Fails on `main`, passes here:** none.

Skipped here: seven need the ocria-nano model files and two need Ollama. Web typecheck, lint, 50 unit tests and the
build pass. Not run: Playwright and the Docker image.

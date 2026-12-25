# UI build report

Branch `feat/full-ui`, 26 December 2026. It covers the whole application interface, the speed of a run,
and one specimen policy and circular taken through the whole product.

## In short

- A run on the amendment circular spent 104 to 239 seconds settling disputes. It now overlaps that
  work about three times over.
- Every role has a first screen that answers "what needs me now?", with every number from the API.
- Live runs, disputes, comparisons and a rule's life are drawn with one component.
- A new analysis starts with two documents, and names the comparisons that will not run.
- The specimen run found ten faults. All ten are fixed. What is still open is listed below.
- **The policy comparison was not tested with the real embedding service.** Ollama is not installed on
  this computer. A stand-in that counts words took its place.

## Speed

Measured with `scripts/time_run.py`: the amendment circular, the live rules, no cache, real AI service.
Every run gave 6 findings and met no rate limit.

| Version | Run | Total | Reading (A1, A2) | Disputes (A3 to A6) |
| --- | --- | --- | --- | --- |
| Before | 1 | 350.7 s | 109.5 s | 238.9 s |
| Before | 2 | 145.9 s | 36.6 s | 104.1 s |
| Disputes side by side | 1 | 92.3 s | 50.4 s | 34.8 s |
| Disputes side by side | 2 | 98.3 s | 49.6 s | 43.6 s |
| Both readers at once as well | 1 | 227.0 s | 51.0 s | 172.3 s |
| Both readers at once as well | 2 | 85.9 s | 23.9 s | 59.7 s |

The totals cannot be compared directly: the AI service was up to four times slower in some minutes than
in others. The fair measure is how much model time fits into each second of waiting.

| Change | Overlap before | Overlap after |
| --- | --- | --- |
| Up to four disputes at once (`src/orchestrator/lanes.py`) | 1.0 | 3.1 to 3.4 |
| The second reader starts with the first (`src/orchestrator/machine.py`) | 1.3 to 1.5 | 2.7 to 3.0 |

Both changes stayed. Results and audit events are still recorded in the order they had before.

Looked at and left alone:

- `docintel/api.py`, `max_workers=1`. This is a timeout guard around one document, not a page pool.
- The readers' limit of four calls at once. This circular needs only two calls per reader, so a higher
  limit could not be measured on it.
- The embedder. The embedding service already shares one model between runs.

Reading an unknown bank policy still happens before the circular is read. It took about 54 seconds for
the two-page specimen. A stored policy skips it.

## Screens

| Who | What they now see first |
| --- | --- |
| Analyst | What waits on them, their checks and what each produced, where each draft stands, the newest check measured |
| Approver | Every undecided change across all checks. Those they may not decide are apart, with the reason |
| Compliance, risk, IT | Versions waiting for their own signature, oldest first, with old rule, new rule, the circular's sentence and the backtest |
| Admin | Rulebook updates, signed rules ready for a shadow run, every rule in rollout with each monitor's reason, issues, policies |
| Viewer | Checks, rules and versions on their way. Nothing they cannot use |

Also new or rebuilt: New analysis, the live map, the dispute drawing, "One requirement compared", and the
rule path on the drafts, sign-off, admin and viewer screens. The numbers come from new read-only
endpoints in `src/api/overview.py` and `/api/analysis`.

Colours and type follow the order. Measured contrast ratios are in `web/src/theme/palette.ts`, and `/design`
works them out from the same values. `#90908A` reaches 3:1 only on `#FAFAF7` and white, so controls with
that border sit on those two. The 3D background, gradients and blur are gone.

## The specimen run

`scripts/make_specimen_pair.py` writes the two PDFs. `e2e/specimen/` takes them from upload to a
rolled-back rule in a browser. Each screen is also checked for script errors, failed requests and broken
values.

It was first run with the real AI service, and then again on the recorded answers.

### Found and fixed

1. An effective date was shown as a limit of "20,270,401 days", and became a suggested change.
2. The live header counted 0 answers set aside while the map beside it counted 1.
3. Quotes from the bank's policy were counted as the circular's.
4. Where circular and policy agreed and the rule did not, all three strands were marked as differing.
5. Suggested changes showed raw Python values such as `threshold={'value': 7, …}`.
6. The live map did not fit its panel, and its zoom buttons covered the first step.
7. No screen could start the shadow run of a signed rule. The admin page now has the button.
8. The approver's new first screen left out undecided changes that had no "human review" flag.
9. An uploaded policy was called "superseded" though it was never active.
10. The font file for italic text held a different, serif typeface.

The first specimen asked for Rs. 25 lakh. The impact gate refused it, because 29.25% of past decisions
would change and the limit is 25%. The gate was right and was not touched. The specimen now says Rs. 20 lakh.

### Still open

- **Only the first difference becomes the text of a suggested change** (`src/agents/a6_gap_analyst.py`,
  `first = diffs[0]`). A change that moves both the action and the limit shows only the action. The rule
  draft made from it does carry the new limit.
- **All agents use one model family by default** (`config/models.toml`). The command center says so.
  The second reader is therefore less independent than its name suggests.
- **Lending decisions have no screen.** The run sends them through the API, as the bank's own system would.

### Found later, by walking every role's screens, and fixed

1. The live event log and the live map could not be reached or scrolled by keyboard.
2. At 200% zoom the live screen was 157 pixels wider than the window.
3. The live screen cut the document's name short, and showed "00:00" where a time was not known.
4. In the command palette, pressing Enter just before the obligations arrived opened a run instead of the
   obligation typed (`web/src/shell/Shell.tsx`).

## Tests

| Check | Result |
| --- | --- |
| ruff (`src`, `tests`, `scripts`, `e2e`) | Clean |
| Frontend typecheck, lint, build | Clean. The build still warns that one chunk is over 900 kB |
| Frontend unit tests | 126 passed |
| Python suite | 766 tests: 752 passed, 12 skipped, 2 failed |
| Browser suites, Chromium and Firefox | 152 tests: 147 passed, 4 skipped, 1 failed |
| Specimen run and rule lifecycle run (Chromium, recorded answers) | 1 passed each |

Python and browser results were compared test by test with `feat/login-page`, the branch this one starts from.

**Python.** The two failures also fail on the starting branch and on the original main:
`test_fix_h_retains_low_confidence_fragment_marks_clause_review_and_blocks_grounding` and
`test_kvb_page_25_recovers_4x60_table`, both in `tests/test_docintel/`. One test that failed on the starting
branch now passes: `test_stage4_real_pdf_and_fixture_path_and_pack_review_markings`.

**Browser.** The starting branch had 136 tests: 132 passed, 4 skipped. None was removed. 16 are new: seven
role walks and one page-transition check, each in two browsers.

The one failure is `live-single-focus.spec.ts`, "single Workbench, click-to-focus, ...", in Firefox. It passed on
the starting branch and in Chromium, and passed five times out of five when its file was run alone. It drives a
4x replay against the clock, so a loaded computer is the likely cause. That has not been proved.

Tests changed, and why:

- `no-builtin-values.spec.ts`, `web/tests/approverHome.test.tsx`: the approver's first screen is new.
- `web/tests/studio.test.tsx`: follows the new screens.
- `e2e/lifecycle/`: the steps moved to a shared file, and the shadow run now starts from its new button.
- `studio.spec.ts`, command palette: waits until the obligation is the selected entry before pressing Enter.
- `role-walk.spec.ts`: new. It waits for a focus ring that fades in before judging it, because Firefox reports
  width 0 on the first frame.

## Not run, and why

- **The real embedding service.** Ollama is not installed here.
- **The held-out sets.** The rules of this work forbid it.
- **The real AI service after the last commits.** The later runs used the recorded answers.
- **The Windows reduced-motion setting.** Reduced motion was checked only by the browser's emulation of it.
- **A screen reader.** The automated accessibility check and keyboard walk do not replace one.
- **The whole keyboard order of long screens.** The role walk presses Tab 40 times on each screen.
- **Safari and Edge.** Only Chromium and Firefox were run.
- **A higher reader limit than four**, as explained under Speed.

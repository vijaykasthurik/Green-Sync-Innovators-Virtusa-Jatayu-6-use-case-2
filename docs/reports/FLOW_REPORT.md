# Flow report: drawn and clickable

Branch `feat/flow-clickable`, stacked on `feat/navy-palette`, 26 December 2026.

## In short

One drawing is used for the live steps, a dispute, the three comparisons and a rule's life. A step that ran
opens to what it received, what it produced, its time, the evidence, and a link to the screen that already
shows it. A step that has not run and has nothing to say cannot be opened.

## What each step shows

| Drawing | Time comes from | Links to |
| --- | --- | --- |
| Dispute | The run's recorded events | The page of the circular |
| Three comparisons | Not timed on its own, and says so | The page, the requirement, rule drafts |
| Rule's life | Time after the step before it (draft to backtest, backtest to signature) | Drafts, sign-off or rollouts, only for those who may open them |
| Live steps and graph | The step's start and end events | Pages, requirements, comparisons or changes, once the run has succeeded |

A time that was not recorded says "Not recorded". None is estimated.

## Limits

- **The readers' time is for the whole circular.** Each reader answers once for all clauses.
- **A rule step's time includes waiting.** It says "after the backtest", not how long the person worked.
  Shadow and rollout steps show "Not recorded".
- **"Received" describes what the process hands to each step.** It is written in the screen code. It is not
  read from the API, which does not record it. Live steps are the exception: they show what the step before
  produced.
- **The bank policy strand has no link.** There is no screen for one policy that an analyst may open.
- **The rule link opens the list of drafts**, not the one rule.
- **The live graph keeps its own layout.** It shares the marks and lines of the drawing, not the component.
  Its step panel still shows raw data under the three facts.
- **The live "Steps" view still shows the arguments as text on the page**, as before.

## Checks

| Check | Result |
| --- | --- |
| ruff, frontend typecheck, lint, build | Clean |
| Frontend unit tests | 126 passed |
| Python suite, both new branches together | 766 tests: 752 passed, 12 skipped, 2 failed |
| Browser suites, Chromium and Firefox | 160 tests: 155 passed, 4 skipped, 1 failed, since fixed |
| Specimen run and lifecycle run (Chromium, recorded answers) | 1 passed each |

**Python** was compared test by test with `feat/full-ui`: no test added, removed or changed outcome. No Python
file changed on either branch. The 2 failures are the old ones in `tests/test_docintel/`, which also fail on
the original main.

**Browser** was compared with the palette branch. The 8 new tests are `e2e/flow.spec.ts`, in two browsers: every
step reached by keyboard with visible focus, opened and closed with Enter, at 1920, 1440, 1024 and 720 pixels
(720 is 200% zoom). The seven role walks passed.

The one failure was `users-issues-rollout.spec.ts` in Firefox. The fault was in the test: an admin's home sends
them from `/` to `/admin`, and it passed only when it saw `/` first. **Changed** to expect `/admin` for the admin.
It then passed 4 times in each browser, each on fresh data.

## Not run

- Safari, Edge and a screen reader.
- The Windows reduced-motion setting. Only the browser's emulation of it.
- The real embedding service, the real AI service and the held-out sets.

# System understanding

Read from the code and from two seeded runs (`r-…d2`, `r-…5c`) on 24 December 2026.

## The chain
1. **Read** (`src/docintel`): each page is measured, routed (digital, scanned, mixed), OCR'd if needed, then cut into clauses.
2. **Find**: A1 extracts obligations. C1 checks every quote is in the source, character for character.
3. **Check**: A2 reads the same clauses blind.
4. **Compare readers**: C3 compares the two; a coverage check looks for clauses neither reader listed.
5. **Opinion**: C4 decides applicability (true, false, unknown). A3 argues it applies, A4 argues it does not, A5 rules.
6. **Compare sources**: C2 re-reads numbers; C5 diffs circular vs policy, circular vs rule, **policy vs rule**.
7. **Changes**: A6 explains the differences and drafts change intents. C6 hash-chains every step.
8. **Lifecycle**: draft → backtest → shadow → three signatures (compliance, risk, IT) → 5 → 25 → 50 → 100%, rollback.

Policy vs rule differs from the other two because neither side is the new circular. It is the bank disagreeing with itself.

## Things that surprised me, and what they mean for design
1. **Three lifecycle steps have no screen.** The web app never calls `/api/gate2`, `/api/shadow` or `/api/backtest`. Signing, shadow and backtest happen only over HTTP. Compliance, Risk and IT users can sign in and have nothing to do.
2. **"Disputed" is the normal state.** In the main demo run the readers disagreed, all six obligations went to debate, and none is "verified". A design that treats dispute as an exception is wrong.
3. **The debate is partly in the event stream.** `ruling` carries the judge's reasoning and confidence. `advocate_done` and `challenger_done` carry only a 200-character preview of each argument; the full text is in the obligation record.
4. **The event stream cannot say who is working.** There is `find_started` and `debate_requested`, but no start event for the other agents, only "done". In the `d2` run, reading-to-compare stages took minutes with long silences.
5. **A two-page circular produces 25 pages of read events**, because the bank policy is read in the same stream and page events do not say which document they belong to.
6. **Page events have no region.** A page can light up; a region on it cannot, live. Boxes exist in `/runs/{id}/pages/{page}`.
7. **All agents run on one model family** (the run's own `independence_note`). "Two independent readers" is prompt-level separation only, and the screen must say so.
8. **The OCR fallback is known to corrupt currency symbols** (`page_ocr_checked.quality_warnings`). Scanned amounts need a visible warning.

## Roles (from `src/api/auth.py`)
`viewer`, `compliance`, `risk`, `it` rank 0; `analyst` 1; `approver` 2; `admin` 3. Admin can do everything. Only an approver (or admin) has approver rights. Issue actions and rollback need admin.

## What the design needs that the API does not give
| Need | Gap | Ask |
|---|---|---|
| "Which agent is working now" | no start events | `agent_started` for each agent |
| Which document a page belongs to | not on events | `doc: "circular" \| "policy"` |
| The full argument, live | 200-character preview | send the whole text |
| Where the readers disagreed, live | `readers_compared` has counts only | add the differing fields |
| "Waiting for your signature" list | only `/api/admin/dashboard` summarises it | an inbox endpoint |

Until these exist the screens say what is known ("last event 40 s ago: first reader finished") and nothing more.

Not verified: whether `/runs/{id}/obligations` returns anything before a run finishes.

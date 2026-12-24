# Flow

## Arrival
`/` signed out → landing page → **Sign in**. A 4-second intro (three documents line up, one number does not) plays once per browser, is skippable, and never blocks the form.

## Where each role lands
The landing screen answers "what is waiting on me?", so it differs by role.

| Role | Lands on | First action |
|---|---|---|
| Analyst | **Desk**: drop a circular; runs needing review | start or resume |
| Approver | **Decisions**: suggested changes waiting | approve or reject with reason |
| Compliance, Risk, IT | **Sign-off** (new screen) | sign their leg or reject |
| Admin | **Rollout control** | advance, hold, roll back |
| Viewer | **Desk**, read only | open a run |

## Analyst
Desk → drop PDF → **Live** → run ends → **Finding** (drift first) → obligations with evidence → comparisons → report changes onward.

## Approver → signers
Decisions → approve → rule draft → backtest and shadow results (new screens) → **Sign-off** by three people → ready for rollout.

## Admin
Before advancing, one view must show: stage now and next, how many borrowers it adds, every gate with pass/fail/not run, open issues, monitor state, what rollback restores. Blocked reasons are printed, not in tooltips.
When something is wrong: the issue, the rule version, **Roll back to vN** (press and hold, reason required). Rolling back from here closes the loop on the issue.

## Screens
Landing*, Sign in, Desk*, New analysis, Live, Finding/Review (obligations, comparisons, changes, gaps, audit), Page inspector, Decisions*, Sign-off*, Backtest and shadow*, Rollout control, Borrowers, Report issue. (* new)

## Navigation
A slim **left rail** (64px, expands on hover or key) for places; a one-line **context bar** for the thing you are looking at (run or rule, state, audit chain). A long analytical session moves between objects more than between sections, and the current top bar spends its width on five section links. Search (Ctrl+K) stays.

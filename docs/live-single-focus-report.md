# Live Analysis Single-Workbench Focus Report

## 1. What Changed

- **One Workbench at a time (`web/src/scenes/LiveWorkbench.tsx`, `web/src/scenes/LivePipeline.tsx`)**:
  - Removed the side-by-side `grid-cols-2` split for parallel steps; `[data-workbench="true"]` always renders a single full-width Workbench (`min-w-[640px]`; at `1280` CSS px the Live Map shrinks to `30%`, `xl:` `36%`).
  - **Follow mode (default)** displays the most recently started running step (or failed/held step).
  - **Click-to-focus (`web/src/scenes/LiveMap.tsx`, `web/src/scenes/LivePipeline.tsx`)**:
    - Clicking any started, running, completed, or failed step on the Live Map updates `?step=<slot>` in the URL and switches the Workbench to that step without opening the logs drawer.
    - Pending/not-started steps are `disabled` with `cursor-default` and `title="Not started"`.
    - The focused step is highlighted on the Live Map with `ring-2 ring-brand-600`.
    - When pinned (`?step=...`), a banner pill shows `Viewing: <slot> <role> · ← Follow live`; clicking `Follow live` or pressing `F` returns to follow mode.
    - When multiple steps run in parallel, a compact switcher shows `N running: [slot role]` pills.
    - `View logs` (or pressing `L`) opens the logs drawer filtered to the shown step.
- **Design & colour fixes (`web/src/scenes/LiveWorkbench.tsx`)**:
  - 56 px strip: slot chip, role name, status chip, timer (`shrink-0`), and `min-w-0 truncate` location label.
  - Removed inner scrollbars from Workbench sub-views (`ExtractorWorkbench`, `ComparatorWorkbench`, `DebateWorkbench`, `IntentsWorkbench`, `GapWorkbench`); quotes wrap fully and the page scrolls if content exceeds viewport height.
  - `C3` count pills use neutral white pills with 8 px coloured dots only (`agreed` `#059669`, `disputed` `#D97706`, `quarantined` `#E11D48`, `gap flags` `#94A3B8`).
  - `a3`/`a4` Debate cards are neutral white side-by-side cards with 8 px heading dots (`For` green, `Against` amber) and an animated `Waiting…` indicator.

## 2. Completion Transition, `Graph | Steps` Toggle & Step Labels

- **Always returns to the final branch graph (`web/src/scenes/LivePipeline.tsx`)**:
  - When a live or replayed run completes (`analysis_done` / `s.phase.status === 'done'`), the page holds `1.2 s` so the final step displays `COMPLETED`, clears any `?step=` query parameter via `window.history.replaceState(null, '', window.location.pathname)`, and transitions to `LiveExecutionTree` regardless of whether the user was in follow mode or clicked a step mid-run.
  - Fixed a `holdingSlot` timer-cleanup race where `useEffect` re-runs on `s.phase.status === 'done'` cancelled the `700 ms` timeout before clearing `holdingSlot`.
  - Opening a finished run (`/runs/<id>/live`) loads the final graph directly; if `?step=<id>` is present, `LiveExecutionTree` opens with that node selected and its detail drawer open (`initialNodeId`, mapping `changes` → `intents`).
- **`Graph | Steps` toggle**: Top-right segmented toggle (`Graph` default) lets the user switch between the final branching graph and the frozen `LiveMap + LiveWorkbench` step views.
- **Step labels & real durations (`web/src/lib/agentRegistry.ts`)**:
  - Merged `role === 'changes'` / `stage === 'changes'` into the existing `intents` (`Change intents`) step so it no longer appears twice.
  - Mapped stage-level `opinion` events to `Opinion` (`EXTRA_ROLE_LABELS`).
  - Computed `startedAt` and `endedAt` using `min(firstEvent.ts, stage.startedAt)` and `max(lastEvent.ts, stage.endedAt)` so completed steps display their real duration instead of `00:00` (except steps that genuinely took `< 1 s`).

## 3. Verification

| Check | Result |
|---|---|
| `npm run typecheck` | Passed |
| `npm run lint` (`--max-warnings 0`) | Passed |
| `npm test -- --run` (3 files, 20 tests) | Passed |
| `npm run build` | Succeeded |
| Playwright `live-single-focus.spec.ts` (including (a)–(e): no-click completion, mid-run click completion + `?step=` strip, `/live?step=changes` drawer, `Graph \| Steps` toggle, real durations) | 6 passed |
| Playwright `live-analysis-tree.spec.ts` | 7 passed |

## 4. Evidence (`docs/live-single-focus-evidence/`)

- `01-follow-mode.png`
- `02-clicked-finished-step.png`
- `live-single-focus.webm`

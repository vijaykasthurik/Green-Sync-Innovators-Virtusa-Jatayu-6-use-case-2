# UI Inventory & Live View Decision — Vijay Kasthuri K

Inspected before editing `web/` or `src/api/`. Every existing screen, hook, theme file, and test is accounted for below.

## 1. Existing Screens & Disposition

| File | Current Purpose | Decision | Notes |
|---|---|---|---|
| `web/src/scenes/SignIn.tsx` | Staff sign-in form with role-aware session auth | **Restyle** | Keep auth flow intact; apply ivory/ink/yellow tokens and Cabinet Grotesk / Switzer fonts. |
| `web/src/scenes/CommandCenter.tsx` | 4-column KPI overview across runs, charts, sparklines | **Restyle** | Keep all tiles, `NOT_REPORTED` handling, and chart wiring; update tokens from `PALETTE` and `styles.css`. |
| `web/src/scenes/CommandCenterDetail.tsx` | Expanded tile dialog with drill-down queries | **Restyle** | Keep modal focus/escape handling and queries; pick up new tokens. |
| `web/src/scenes/NewAnalysis.tsx` | PDF upload, page classification progress, launch run | **Restyle** | Keep upload/duplicate flow and 3D stack integration; pick up new tokens. |
| `web/src/scenes/RunHeader.tsx` | Shared header across Review & Page Inspector | **Restyle** | Keep status pill + dot, trace ID copy, replay/inspector links; update accent token. |
| `web/src/scenes/RunReview.tsx` | Tabbed review shell (Obligations, Comparisons, Changes, Gaps, Audit) | **Restyle** | Keep sticky tabs, keyboard navigation, and counts. |
| `web/src/scenes/review/ObligationsTab.tsx` | Filterable obligation list, quote-on-page bbox overlay, C1/C2/C4 pills | **Restyle** | Keep toolbar alignment and neutral status pills with dots. |
| `web/src/scenes/review/ComparisonsTab.tsx` | 3-pair diff table + comparison detail drawer | **Restyle** | Keep real `ComparisonStatus` values (`not_compared_*`); integrate `ThreeWayCompare` without hiding missing reasons. |
| `web/src/scenes/review/ChangesTab.tsx` | Change intents before/after diff + approve/reject controls | **Restyle** | Keep Decision 2 endpoint and non-executable labels. |
| `web/src/scenes/review/GapsAuditTabs.tsx` | Missed requirement clauses + hash-chained audit viewer | **Restyle** | Keep trigger highlights and stage filters. |
| `web/src/scenes/PageInspector.tsx` | Per-page PDF rendering, routing signals, thresholds, OCR regions | **Restyle** | Keep routing signals, threshold ticks, and review checkbox. |
| `web/src/scenes/LivePipeline.tsx` | Live SSE run wrapper: header counters, replay 4×, toggle Graph/Steps, dock | **Restyle + Evolve (Main Live View Container)** | See §2 below. |
| `web/src/scenes/LiveMap.tsx` | Left vertical spine of agent slots with running indicator | **Restyle (Secondary Navigator)** | See §2 below. |
| `web/src/scenes/LiveWorkbench.tsx` | Per-agent detail pane + `SingleLineTicker` | **Restyle + Enhance (Quote Lift Signature Moment)** | See §2 below. |
| `web/src/scenes/LiveExecutionTree.tsx` | ELK layered DAG of finished run with edge tooltips & drawer | **Restyle (Post-Run Graph View)** | See §2 below. |
| `web/src/scenes/LiveLogsDrawer.tsx` | Accessible parallel event log drawer with search, slot filter, copy/download | **Keep + Restyle (Accessible Parallel Log)** | Becomes primary view under `prefers-reduced-motion` when expanded; retains keyboard & screen-reader roles. |
| `web/src/scenes/EdgeHoverTooltip.tsx` | Viewport-safe edge tooltip formatting `not_compared_*` | **Restyle** | Update colours to `--ink-900` / `--ivory-light` via `PALETTE`. |

## 2. Live View Decision (No Fifth View Created)

I read all four live views (`LivePipeline.tsx`, `LiveMap.tsx`, `LiveExecutionTree.tsx`, `LiveWorkbench.tsx`) plus `LiveLogsDrawer.tsx`, `EdgeHoverTooltip.tsx`, `useRunEvents.ts`, `agentRegistry.ts`, and `Space.tsx`.

- **Main live view:** `LivePipeline.tsx` remains the single live view container, evolved onto the dark ink canvas (`--ink-900` / `--ink-800` with subtle 2% grain) during active runs and live replay.
  - Why: it already consumes real SSE events via `useRunEvents` (`GET /api/runs/{id}/events` and `GET /api/studio/runs/{id}/events`), already handles `replay 4×`, cancellation, reconnect status, completion hold, and already exports `NODES`, `nodeState`, and `particlesFor` used by `web/tests/studio.test.tsx`.
- **What the other three are for:**
  - `LiveMap.tsx`: becomes the **dark-canvas node/gate/source rail** with traveling SVG packets along edges (leaves sender, crosses, absorbed at receiver), 2s breathing glow on the active running node (never >2 glowing at once), and action-colour flash on failure routing to escalation.
  - `LiveWorkbench.tsx`: hosts the **reusable lifting-quote component** (`QuoteLift`) — the signature moment when the Extractor pulls a quote, lifting it from the document panel onto an obligation card — plus real-event-driven stage panels and a quiet-backend state saying no events are arriving.
  - `LiveExecutionTree.tsx`: remains the **post-run DAG view** (rendered after completion, toggleable with Steps), restyled to the dark ink / ivory / yellow / action tokens while preserving ELK layout and edge hover tooltips.
- **Accessible parallel log:** `LiveLogsDrawer.tsx` already implements `role="dialog"`, `role="log"`, search, slot filtering, copy, download, and Escape handling. Under `prefers-reduced-motion: reduce`, we surface a prominent open/inline event log mode so the exact same SSE events are readable without motion.
- **Role names only:** `agentRegistry.ts` maps slots to role labels (`Extractor`, `Blind Verifier`, `Comparator · coverage`, `Advocate`, `Challenger`, `Adjudicator`, `Gap Analyst`). We normalize display labels in the live view so no raw slot codes or model/provider/library names appear in user-facing headers or logs.
- **WebGL deferral:** `SpaceContext.tsx` keeps WebGL off the initial load path (lazy-mounted on user interaction or when needed). Untouched.

## 3. Shared Surface & Hooks

- `web/src/styles.css`, `web/tailwind.config.ts`, `web/src/theme/palette.ts`: mirrored token trio (updated together in C1).
- `web/src/ui/kit.tsx`: extended (not replaced) with `HoldButton`, `StageTrack`, `EvidenceCard`, and `ThreeWayCompare`, keeping every existing export and `NOT_REPORTED = 'not reported by backend'`.
- `web/src/api/schema.d.ts` and `web/openapi.json`: **never edited by hand**; regenerated via `cd web && npm run gen:api` when API changes.
- `web/src/api/useRunEvents.ts`: already consumes SSE (`/api/runs/{id}/events`) for active runs and GET (`/api/studio/runs/{id}/events`) for finished runs. Note: `2_TASK.md` mentions `/runs/{id}/events` (the studio router is actually mounted at `/api/studio/runs/{id}/events` in `src/api/studio.py`).

## 4. Existing E2E Tests (`e2e/`)

9 Playwright specs exist: `colour-cleanup.spec.ts`, `command-center-layout.spec.ts`, `edge-hover-label.spec.ts`, `live-analysis-tree.spec.ts`, `live-single-focus.spec.ts`, `perf.spec.ts`, `results-redesign.spec.ts`, `studio.spec.ts`, `workbench-ticker.spec.ts`.
Note: `e2e/colour-cleanup.spec.ts` checks specifically for old brand blue `rgb(37, 99, 235)`; after re-skinning to `--yellow` (`#EBDBBC`), we will note this clearly in the C1 report (and only update colour-value expectations if needed in the re-skin, never deleting/skipping tests).

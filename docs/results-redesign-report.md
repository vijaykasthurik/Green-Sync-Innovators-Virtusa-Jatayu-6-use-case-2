# Results Pages Redesign & Navigation Bugs Report

## 1. Root Cause of Navigation Bugs (Step 1)

### Bug A — "Open results" from the pipeline shows *not found*
- **Files & lines**: `web/src/scenes/RunReview.tsx` (lines 397–405 prior to redesign) and `web/src/scenes/LivePipeline.tsx` (line 188).
- **Cause**:
  1. `LivePipeline.tsx` navigated directly to `/runs/${id}` using a hand-built template literal instead of a shared route helper.
  2. In `RunReview.tsx`, `useRun(id, true)` could briefly hold stale/in-flight `run` state or receive `404`/`409` while queries transitioned, and `if (run.isError)` rendered a generic `<Failure message={run.error.message} />` ("This check does not exist." / "Not found.") without a proper "Run not found" empty state or link back to Command Center.
  3. Additionally, `RunReview.tsx` redirected to `/runs/${id}/live` whenever `r.status` was `'queued' | 'starting' | 'running'` even when `run.isFetching` had not settled after completion.

### Bug B — "Pipeline replay" from Review opens `/runs/<run_id>/live` and crashes
- **Files & lines**: `web/src/scenes/RunReview.tsx:412`, `web/src/api/useRunEvents.ts:27-70`, `web/src/scenes/LivePipeline.tsx:164`, and `web/src/ui/ErrorBoundary.tsx:19`.
- **Cause**:
  1. Navigating to `/runs/:id/live` for a **finished** run opened a live `EventSource` SSE connection (`useRunEvents.ts:29`) instead of loading stored events.
  2. While `run.data` was loading or on partial/empty state during mount, `LivePipeline.tsx:164` evaluated `r && !r.reference.policy_included` without guarding `r?.reference`, and `ErrorBoundary.tsx:19` displayed only `"This scene could not be shown."` + `this.state.error.name` (`TypeError`) with no human message or "Copy details" action.
- **Read-only backend adapter addition**: Added `GET /api/studio/runs/{run_id}/events` in `src/api/studio.py` returning `jobs.read_events(run_id)` so finished runs replay from stored events with zero live SSE stream.

## 2. What Changed

- **Centralized routing (`web/src/lib/routes.ts`)**: Added `commandCenterUrl()`, `newAnalysisUrl()`, `liveUrl(runId)`, `reviewUrl(runId, tab?, oid?)`, and `inspectorUrl(runId, page?)`.
- **Finished-run replay & empty states (`web/src/api/useRunEvents.ts`, `web/src/scenes/LivePipeline.tsx`, `web/src/ui/ErrorBoundary.tsx`)**:
  - `useRunEvents(id, finished)` fetches `/api/studio/runs/{run_id}/events` for finished runs instead of opening `EventSource`.
  - Unknown run IDs render `<Empty title="Run not found" ... />` with a button to Command Center on `LivePipeline`, `RunReview`, and `PageInspector`.
  - `ErrorBoundary` displays a human error message plus a **Copy details** button with the full error stack and component stack.
- **Human labels & ID cleanup (`web/src/lib/labels.ts`)**:
  - Maps known enums (`not_compared_missing_policy` → `No policy uploaded`, `requires_review` → `Needs human review`, `l3_disputed_a5_applies` → `Disputed – adjudicator says it applies`, `UPLOAD-xxxx::annex-...` → `Annex – ...`, etc.).
  - Unmapped fallback: Title Case of words (`toTitleCase(key)` or `Not compared – <reason>`) with raw value in tooltip/mono.
- **Shared `RunHeader` (`web/src/scenes/RunHeader.tsx`)**: 2-row header card shared by Review and Page inspector with file name, `Pipeline replay`, `Page inspector` / `Back to review`, status chip, `run_id`, duration, pages, C6 audit badge, and `Trace ID` copy button.
- **Review tabs (`web/src/scenes/RunReview.tsx` + `web/src/scenes/review/`)**:
  - Pill-style segmented tab bar with counts + 5 clickable summary filter chips.
  - **Obligations (`ObligationsTab.tsx`)**: 240 px Pages rail (`0 / N pages reviewed`, route dots, checkboxes) | filter bar + 96 px status-bordered rows (`Clause 3(A) · p1 · F-001`) | 44% Detail panel with sub-tabs (*Summary*, *Evidence*, *Debate* with clamped cards & `replaceRawIdsInText`, *Technical* with wrapped collapsible JSON & Copy) + sticky `Mark page reviewed` footer.
  - **Comparisons (`ComparisonsTab.tsx`)**: 3 summary cards with mini stacked bars + sticky matrix + slide-over diff drawer.
  - **Change intents (`ChangesTab.tsx`)**: Structured `Before → After` diff table, evidence quote with obligation link, collapsed 3-line AI explanation, human-label review reasons, and preserved maker-checker decision controls.
  - **Gaps & Audit (`GapsAuditTabs.tsx`)**: Trigger-word highlighted gap cards with Page inspector links; Audit chain card with last-6 hash blocks, stage/outcome filters, collapsible stage groups, relative `+Ns` timestamps, copyable seals, and Decisions timeline.
- **Page inspector (`web/src/scenes/PageInspector.tsx`)**: Shared `RunHeader` (`Page N of M`), 96×128 route-bordered thumbnails, grouped metrics (*Text*, *Images*, *Layout*, *OCR regions* showing `"No OCR regions"` when empty), segmented overlay toolbar + zoom controls, and click-to-inspect fragment popover.

## 3. Data Observation (CH-001, report only)

- In the seeded/stored run (`r-00000000000000d1`), `CH-001` has structured fields `current_state_raw = "action=require"` and `required_state_raw = "action=prohibit"`, whereas its `why` narrative states *"shifts from prohibiting actions below INR 2 million to requiring them when a borrower is an MSE with a facility amount exceeding INR 500,000, effective earlier (2024-03-11 vs 2026-04-01)"*.
- Origin:
  - `action=require` / `action=prohibit` come from the C5 structured comparison diff against the system rule (`RULE-MSE-COLLATERAL-01`, `v7`).
  - `INR 2 million` (`₹20 lakh`) and `2026-04-01` come from the circular obligations (`F-001`–`F-004`).
  - `INR 500,000` and `2024-03-11` come from the existing system rule repository (`RULE-MSE-COLLATERAL-01`) cited by the LLM explanation.
- The UI treats the structured diff (`Before → After`) as the source of truth and labels the narrative `"AI explanation (check against the diff above)"`.

## 4. Test Results

| Suite / Check | Result |
|---|---|
| `npm run typecheck` | Passed |
| `npm run lint` (`--max-warnings 0`) | Passed |
| `npm test -- --run` (`runState.test.ts`, `studio.test.tsx`, `workbenchTicker.test.tsx`) | 3 files, 20 passed |
| `npm run build` | Succeeded |
| Playwright `results-redesign.spec.ts` (Bugs A/B, overflow at 1280×800, 1440×900, 1920×1080, 125% scaling, no raw `UPLOAD-` IDs) | 6 passed |
| Playwright `studio.spec.ts` (all end-to-end flows) | 8 passed |
| Playwright `live-analysis-tree.spec.ts` | 7 passed |

## 5. Screenshots (`docs/results-redesign-evidence/`)

- `after-obligations-top.png` / `after-obligations-scrolled.png`
- `after-comparisons-top.png` / `after-comparisons-scrolled.png`
- `after-changes-top.png` / `after-changes-scrolled.png`
- `after-gaps-top.png` / `after-gaps-scrolled.png`
- `after-audit-top.png` / `after-audit-scrolled.png`
- `after-page-inspector-top.png` / `after-page-inspector-scrolled.png`

## 6. Addendum — Page Scrolling & Header Clearance

### Cause of Header Hidden Under Navbar
- `web/src/styles.css:53-57`: `html, body, #root` forced `height: 100%; overflow: hidden;`.
- `web/src/App.tsx:48-58`: wrapped `<main>` in `h-full flex-col` and `<motion.div>` in `absolute inset-0`.
- `web/src/shell/Shell.tsx:333, 369`: `TopBar` used semi-transparent `.glass` (`rgba(255,255,255,0.58)`), and `Scene` used `absolute inset-0 flex flex-col overflow-hidden px-6 pb-5` with zero top padding, allowing headers to sit flush against or slide behind the semi-transparent navbar.

### Fix Applied
- **Document-level scrolling**: Removed `height: 100%; overflow: hidden;` from `html, body, #root` in `web/src/styles.css`, and replaced `h-full` / `absolute inset-0` in `web/src/App.tsx` with `min-h-screen` normal flow.
- **`AppShell` & `Scene` (`web/src/shell/Shell.tsx`)**: `TopBar` is `sticky top-0 z-40 h-[72px] bg-white/90 backdrop-blur-md border-b border-line`. `AppShell` adds `pt-6` (24 px below navbar) for all normal pages; `LivePipeline.tsx` passes `<Scene fixed>` (`h-[calc(100vh-72px)] overflow-hidden`) to preserve the fixed-viewport Live Workbench and final branching graph.
- **Sticky sub-bars & `scroll-margin-top`**:
  - Review tabs bar: `sticky top-[72px] z-30 bg-white/90 backdrop-blur-md`.
  - Obligations Pages column & Detail panel: `sticky top-[136px] self-start` (no inner vertical scrollbars); Audit Decisions timeline: `sticky top-[136px] self-start`; Page Inspector viewer: `sticky top-[88px] self-start`.
  - `scroll-margin-top: 152px` on `[id]`, `[data-scroll-target]`, and obligation rows.
  - Full `a3`/`a4`/`a5` debate text shown by default (`Collapse` toggle for very long text), full wrapped JSON in `Technical`, and all Audit stage groups expanded by default.

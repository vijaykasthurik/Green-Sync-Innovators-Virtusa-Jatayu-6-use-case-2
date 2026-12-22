# Live Analysis Report — Agent Spotlight, Console Ticker & ELK DAG (`ui/live-analysis-tree`)

Implemented the two-phase **Live Analysis** page (`/runs/:id/live`) and round-1 polish:

---

## 1. Summary of Round-1 Fixes

- **Fix 1 — Navbar (`web/src/shell/Shell.tsx`)**: Replaced breadcrumb trail with only the current page name (`Command Center`, `New analysis`, `Live analysis`, `Review`, `Page inspector`, `Audit`).
- **Fix 2 — Run header (`web/src/scenes/LivePipeline.tsx`)**: 2-row CSS grid header (`padding: 24px 28px`, `gap: 12px`) with 28 px filename + four `112×64 px` KPI chips (`VERIFIED`, `DISPUTED`, `QUAR.`, `GAPS`, `—` in `--ink-300` when null) on row 1, and `28 px` aligned metadata + `Logs` (`32 px`) on row 2.
- **Fix 3 — C6 audit (`web/src/lib/agentRegistry.ts`, `LivePipeline.tsx`, `LiveExecutionTree.tsx`)**: Removed `C6` from the left rail and stage ribbon; moved `C6 · N events · chain ok` to header row 2 and a separate bottom lane in the DAG.
- **Fix 4 — Agent Console (`LivePipeline.tsx`)**: `640×440 px` card with `64 px` glass header + per-agent timer, provider wave dots / local scan line, `20 px` cross-fading action line, fixed 5-line rate-limited (6/sec) **Live log ticker** (`1.0 → 0.3` opacity cascade, level-only colours, no scrollbar), and `48 px` footer.
- **Fix 5 — ELK DAG Flow Graph (`web/src/scenes/LiveExecutionTree.tsx`)**: Switched from tree to `elkjs` layered `RIGHT` DAG (`nodeNode: 28`, `betweenLayers: 96`), measuring real `36 px`-tall pill widths and connecting exact right-middle → left-middle node ports (`≤ 2 px`), with continuous `animateMotion` data-flow dots, edge hover labels, and `"Data on this edge"` click drawer.

---

## 2. Evidence & Verification

- **Screenshots & Clip**:
  - Agent Console + 5-line ticker: `docs/live-analysis-evidence/round1/agent-console-ticker.png`
  - ELK DAG + C6 bottom lane: `docs/live-analysis-evidence/round1/dag-flow.png`
  - Edge data drawer: `docs/live-analysis-evidence/round1/edge-drawer.png`
  - Hand-over + DAG flow clip: `docs/live-analysis-evidence/round1/live-round1-clip.webm`
- **Checks**:
  - `npm run typecheck`, `npm run lint` (0 warnings), `npm test` (19/19 passed), `npm run build` — PASS.
  - Playwright E2E (`live-analysis-tree.spec.ts` 7/7 + `studio.spec.ts` 8/8): **15/15 passed**, verifying page-name-only navbar, zero header overflow at `1280/1440/1920`, exact node-box edge connections (`≤ 2 px`), edge/node drawers, no C6 in rail, and `reducedMotion`.

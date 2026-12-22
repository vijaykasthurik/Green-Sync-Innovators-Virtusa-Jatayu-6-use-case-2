# Command Center 4-Column KPI Dashboard & Expandable Tiles Report (`ui/command-center-layout`)

Replaced the responsive 2-column breakpoint layout with a **4-column `.kpi-grid` dashboard** (`grid-template-columns: repeat(4, minmax(0, 1fr))` above `1000 px`) and added **click-to-expand** shared-element tile dialogs (`layoutId`, `400 ms` `cubic-bezier(.2,.8,.2,1)`).

---

## 1. 4-Column Grid & Expandable Tiles Summary

- **Grid**: `.kpi-grid` (`max-width: 1600px`, `gap: 16px`, `padding: 20px 28px 48px`), always 4 columns above `1000 px` (including `1280×720` scaled displays), 2 columns `≤ 1000 px`, 1 column `≤ 640 px`.
- **Tile placement**:
  - Row 1: Run header (`span-3`) · Obligations extracted + sparkline (`span-1`)
  - Row 2: Status V/D/Q (`span-1`) · A1–A2 agreement (`span-1`) · C1 grounding pass (`span-1`) · C2 double-read agree (`span-1`)
  - Row 3: Gap flags · C3 coverage (`span-1`) · C6 audit · independence (`span-1`) · OCR pages (`span-1`) · Calls · cache · retries (`span-1`)
  - Row 4: Comparisons · C5 (`span-2`) · Change intents · mid (`span-1`) · Ingest vs LLM (`span-1`)
  - Row 5: Stage timing waterfall (`span-2`) · Obligation status donut (`span-1`) · Route per page (`span-1`)
  - Row 6: OCR confidence (`span-1`) · Trend across runs (`span-3`)
- **Click-to-expand**: Every tile lifts 2 px on hover with a `↗` indicator and expands via Framer Motion `layoutId` into a centred `min(1100px, 90vw) × min(720px, 85vh)` dialog over `rgba(11,27,63,0.25)` + `8 px` blur, showing real backend detail (per-obligation tables, flagged gaps, audit chain events, per-page OCR/route tables, model alias/stage tables, comparison diffs, change intents, or enlarged charts + data tables). Closes on `Esc`, outside click, or `×`, returning focus to the tile without changing scroll position.

---

## 2. Before / After Screenshots & Video

| Artifact | Path |
|---|---|
| Before (`1440×900`, `1280×800`, `1920×1080`) | `docs/cc-layout-evidence/before/cc-*.png` |
| After 4-col (`1280×720`) | `docs/cc-layout-evidence/4col-after/cc-1280x720.png` |
| After 4-col (`1440×900`) | `docs/cc-layout-evidence/4col-after/cc-1440x900.png` |
| After 4-col (`1920×1080`) | `docs/cc-layout-evidence/4col-after/cc-1920x1080.png` |
| Expand/close clip (~15 s) | `docs/cc-layout-evidence/4col-after/tile-expand-collapse.webm` |

---

## 3. Verification Results

- **Unit tests & build**: `npm run typecheck`, `npm run lint` (0 warnings), `npm test` (19/19 passed), `npm run build` — PASS.
- **Playwright E2E (`e2e/command-center-layout.spec.ts` + `e2e/studio.spec.ts --project=chromium`)**: **13/13 passed**:
  - 4-column check at `1280×720`, `1440×900`, and `1920×1080`: rows 2 and 3 each render 4 tiles side by side; rows 1–3 fit above the fold at `1440×900`; 0 tile overflows, 0 overlaps; top-bar controls 40 px tall and aligned within 1 px.
  - Tile expand/close 10× cycle across `Esc`, `×` button, and outside click with focus restoration verified.
  - Search / ⌘K palette 10× open/close + navigation + scrollability verified.
  - All 8 existing `studio.spec.ts` tests (including `AxeBuilder` WCAG AA scans) passed.

---

## 4. Files Changed

- `web/src/styles.css` — Added `.kpi-grid`, `.span-1`..`.span-4`, `.tile`, `.tile.chart`, and `1000px` / `640px` media queries.
- `web/src/scenes/CommandCenter.tsx` — 4-column `.kpi-grid` with all 18 clickable tiles, `↗` hover indicator, `layoutId` shared-element transitions, and `LayoutGroup`.
- `web/src/scenes/CommandCenterDetail.tsx` *(new)* — Shared `ExpandedTileDialog` rendering real backend detail for each tile.
- `web/src/shell/Shell.tsx` — 72 px sticky aligned `TopBar` + unified `@radix-ui/react-dialog` for `Palette` & `RunSwitcher`.
- `e2e/command-center-layout.spec.ts` — 4-column grid, fold, no-clipping, top-bar alignment, 10× tile expand/close, and 10× palette E2E tests.

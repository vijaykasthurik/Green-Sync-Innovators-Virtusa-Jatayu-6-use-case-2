# Milestone C1 Report — Design System Re-skin & Kit Extension

**Branch:** `feat/ui-main`  
**Status:** Implemented and unit-tested. `/design` route builds and is ready for Akash S.

## What Changed

- **UI Inventory:** `docs/reports/vijay-ui-inventory.md` inventories all 17 existing scenes, hooks, theme files, and documents the live view decision (no fifth view built).
- **Mirrored Token Trio (updated together in one commit):**
  - `web/src/styles.css`
  - `web/tailwind.config.ts` (default palette/fonts/shadows removed; approved tokens only)
  - `web/src/theme/palette.ts`
- **Written Discipline:** `docs/design-rules.md` rewritten with the approved hexes, exact measured WCAG 2.1 contrast ratios, and the same 90%-neutral / single-action-colour / neutral-pill-with-dot / forbidden rules.
- **Self-Hosted Fonts (zero CDN links):**
  - Downloaded Fontshare `.woff2` files into `web/public/fonts/`: `cabinet-grotesk-{400,500,700}.woff2`, `switzer-{400,400-italic,500,600,700}.woff2`.
  - Added `web/src/styles/fonts.css` (`font-display: swap`), preloaded weights in `web/index.html`, kept `@fontsource/jetbrains-mono`.
- **Kit Extended (not replaced) in `web/src/ui/kit.tsx`:**
  - Kept all existing exports and `NOT_REPORTED = 'not reported by backend'`.
  - Updated `Chip` to neutral white pill + 8px coloured dot + icon + word.
  - Added `HoldButton` (700ms clockwise SVG arc, Space/Enter supported, springs back on early release).
  - Added `StageTrack` (one connected rollout track, 520ms transform-only sliding fill, blocked segments disabled with 409 gate tooltip, 100% requires hold).
  - Added `EvidenceCard` (mono quote on white, 2px yellow left rule, source line with page/offsets, expand/collapse toggle).
  - Added `ThreeWayCompare` (3 columns + 2 gutters; drift gutter widens with `--status-action-bg` and draws connecting SVG line when `differs`; handles all 6 real `ComparisonStatus` values and never renders `aligned` or `failed` when status != `compared`).
- **`/design` Route:** `web/src/scenes/DesignSystem.tsx` registered in `web/src/App.tsx` (accessible without login for team reference).
- **Dark Top Bar:** `web/src/shell/Shell.tsx` updated to `--ink-900` surface with high-contrast controls.

## Measured Contrast Ratios (WCAG 2.1)

Computed via relative luminance script in Python:
- `#000000` on `#FAFAF7`: **20.08:1** (brief cited 20.98:1)
- `#000000` on `#F0F0EB`: **18.37:1** (brief cited 18.38:1)
- `#000000` on `#E5E4DF`: **16.49:1** (brief cited 15.32:1)
- `#FFFFFF` on `#000000`: **21.00:1**
- `#000000` on `#EBDBBC`: **15.39:1**
- `#1E3B25` on `#D7E8DA`: **9.63:1** (compliant)
- `#4A3B16` on `#F5E9C8`: **9.01:1** (pending)
- `#3A3A36` on `#E5E4DF`: **8.97:1** (assessing)
- `#4A1C1C` on `#F8D7D7`: **10.65:1** (action)
- `#FAFAF7` on `#0A0A0A`: **18.93:1**; `#BFBFBA` on `#0A0A0A`: **10.73:1**; `#EBDBBC` on `#0A0A0A`: **14.51:1**
- Note: `#4A4A45` on `#0A0A0A` measured **2.22:1**, so it is restricted to non-text borders/dividers only.

## Verified

Ran in `web/`:
- `npm run typecheck` → passed (0 errors)
- `npm run lint` (`eslint . --max-warnings 0`) → passed (0 warnings)
- `npm run test -- --run` → **4/4 files, 29/29 tests passed** (includes new `tests/designSystem.test.tsx`)
- `npm run build` → passed in 27.80s (`dist/assets/DesignSystem-DhnezYCs.js` generated)
- Grepped `web/src` for Tailwind default palette classes (`bg-blue-*`, `text-slate-*`, etc.) → 0 matches.

## Not Verified Yet (Honest Status)

- Playwright E2E suite (`npx playwright test`) and visual inspection of all 13 existing scenes after re-skin have **not been run yet**.
- Note: `e2e/colour-cleanup.spec.ts` asserts old brand blue `rgb(37, 99, 235)` and will need updating to reflect the approved `--yellow` token once Playwright is run.
- No model, provider, or library name was added to any UI screen.

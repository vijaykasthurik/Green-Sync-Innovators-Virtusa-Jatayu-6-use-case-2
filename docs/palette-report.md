# Cobalt Glacier Palette Report (`ui/palette-cobalt`)

Migrated `web/` from the pre-Cobalt indigo/violet/pink/amber palette to **Cobalt Glacier** (colour only; no layout, spacing, typography, routes, or backend changes).

---

## 1. Before / After Screenshots (1440×900)

All 13 scenes captured at `1440×900` (and `1920×1080` in `docs/palette-evidence/after/screens/`) with `pageScroll=false` on every scene, plus a live-pipeline and zoom-transition clip at `docs/palette-evidence/after/cobalt-live-and-zoom.webm`.

| Scene | Before (`ui/studio`) | After (`ui/palette-cobalt`) |
|---|---|---|
| 01 · Sign In | `docs/ui-studio-evidence/screens/01-signin-1440x900.jpg` | `docs/palette-evidence/after/screens/01-signin-1440x900.png` |
| 02 · Command Center | `docs/ui-studio-evidence/screens/02-command-center-1440x900.jpg` | `docs/palette-evidence/after/screens/02-command-center-1440x900.png` |
| 03 · New Analysis (empty) | `docs/ui-studio-evidence/screens/03-new-analysis-1440x900.jpg` | `docs/palette-evidence/after/screens/03-new-analysis-1440x900.png` |
| 04 · New Analysis (PDF dropped) | `docs/ui-studio-evidence/screens/04-new-analysis-dropped-1440x900.jpg` | `docs/palette-evidence/after/screens/04-new-analysis-dropped-1440x900.png` |
| 05 · Live Pipeline | `docs/ui-studio-evidence/screens/05-live-pipeline-1440x900.jpg` | `docs/palette-evidence/after/screens/05-live-pipeline-1440x900.png` |
| 06 · Run Review (Obligations) | `docs/ui-studio-evidence/screens/06-run-obligation-1440x900.jpg` | `docs/palette-evidence/after/screens/06-run-obligation-1440x900.png` |
| 07 · Run Review (Comparisons) | `docs/ui-studio-evidence/screens/07-run-comparisons-1440x900.jpg` | `docs/palette-evidence/after/screens/07-run-comparisons-1440x900.png` |
| 08 · Run Review (Change intents) | `docs/ui-studio-evidence/screens/08-run-change-intents-1440x900.jpg` | `docs/palette-evidence/after/screens/08-run-change-intents-1440x900.png` |
| 09 · Run Review (Gaps) | `docs/ui-studio-evidence/screens/09-run-gaps-1440x900.jpg` | `docs/palette-evidence/after/screens/09-run-gaps-1440x900.png` |
| 10 · Run Review (Audit) | `docs/ui-studio-evidence/screens/10-run-audit-1440x900.jpg` | `docs/palette-evidence/after/screens/10-run-audit-1440x900.png` |
| 11 · Page Inspector (digital) | `docs/ui-studio-evidence/screens/11-page-inspector-digital-1440x900.jpg` | `docs/palette-evidence/after/screens/11-page-inspector-digital-1440x900.png` |
| 12 · Page Inspector (scanned) | `docs/ui-studio-evidence/screens/12-page-inspector-scanned-1440x900.jpg` | `docs/palette-evidence/after/screens/12-page-inspector-scanned-1440x900.png` |
| 13 · Command Palette | `docs/ui-studio-evidence/screens/13-palette-1440x900.jpg` | `docs/palette-evidence/after/screens/13-palette-1440x900.png` |

---

## 2. Files Changed & Hardcoded Colours Replaced

- `web/src/theme/palette.ts` *(new)* — Single source of truth for Cobalt Glacier JS/TS tokens (base, brand, gradient stops, status, inspector routes, charts, 3D scene).
- `web/tailwind.config.ts` — Updated theme colours (`ink`, `line`/`hair`, `paper`/`bg`, `surface`/`mist`, `brand-*`, `cyan-*`, `g1`–`g4`, `ok`/`bad`/`warn`/`idle`/`info` + `-ink`/`-bg`/`-border` shades) and navy-tinted shadows (`rgba(11,27,63,…)` + `focus`).
- `web/src/styles.css` — Defined Cobalt Glacier CSS custom properties (`--bg`, `--surface`, `--surface-subtle`, `--ink-*`, `--line*`, `--brand-*`, `--cyan-*`, `--brand-gradient`, status tokens); updated `:focus-visible`, `::selection`, `.glass`, `.grad-border`, `.scroll-panel`, `.mesh` (ice-blue/cyan blobs, removed violet/pink/amber), and `.breathe::after`.
- `web/public/favicon.svg` — Updated background fill `#1E40AF` → `#2563EB`.
- `web/src/ui/kit.tsx` — Replaced hardcoded chip/button/alert hexes with Tailwind token classes; added solid `primary` (`bg-brand-600 text-white`) button variant.
- `web/src/ui/charts.tsx` — Pointed `Grad`, `Sparkline`, `Donut`, `Histogram`, `Trend`, and `RouteStrip` at `PALETTE` and status tokens (`mixed` route cell → `bg-warn`).
- `web/src/three/Space.tsx` — Pointed `Lattice` hues and `Pages` active borders at `PALETTE.scene3d`; added white key `ambientLight`, `#DBEAFE` fill `directionalLight`, and white `fog`.
- `web/src/lib/pdfThumbs.ts` — Replaced `#fff` with `PALETTE.surface`.
- `web/src/shell/Shell.tsx` — Replaced `grad-fill` user avatar badge with `bg-brand-600`.
- `web/src/scenes/SignIn.tsx` — Replaced hardcoded error alert hexes with `bad-border`/`bad-bg`/`bad-ink`; switched `Sign in` button to `kind="primary"`.
- `web/src/scenes/CommandCenter.tsx` — Replaced Donut hardcoded hexes with `PALETTE.success`/`review`/`danger`; switched `Open live pipeline` button to `kind="primary"`.
- `web/src/scenes/NewAnalysis.tsx` — Replaced duplicate notice hexes with `warn-border`/`warn-bg`/`warn-ink`; switched `Start — dive in` button to `kind="primary"`.
- `web/src/scenes/LivePipeline.tsx` — Replaced SVG gradient, inactive edge, C1 badge, particle, stage card, and page strip hexes with `PALETTE` and token classes; switched `Surface to run` button to `kind="primary"`.
- `web/src/scenes/PageInspector.tsx` — Replaced SVG bbox/region/clause hexes and modal hover `#F5F3FF` with `PALETTE.inspector` and `brand-50`; switched `Mark reviewed` button to `kind="primary"`.
- `web/src/scenes/RunReview.tsx` — Replaced active row, evidence bbox, diff row, drift badge, `required_state` card, decision banner, and broken-chain row hexes with `PALETTE.inspector` and token classes; switched `Accept` button to `kind="primary"` and active tab indicator to `bg-brand-600`.

Verification grep for `#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(` across `web/src` and `web/tailwind.config.ts` now returns **only** `web/src/styles.css`, `web/src/theme/palette.ts`, and `web/tailwind.config.ts`. Verification grep for violet/purple/pink/fuchsia hexes and Tailwind classes returns **0 matches**.

---

## 3. Contrast & Verification Results

### 3.1 WCAG AA Contrast Table

| Pair | Foreground | Background | Ratio | Result |
|---|---|---|---|---|
| `ink-900` on `bg` | `#0B1B3F` | `#FFFFFF` | 16.90:1 | PASS (≥ 4.5:1) |
| `ink-700` on `bg` | `#334155` | `#FFFFFF` | 10.35:1 | PASS (≥ 4.5:1) |
| `ink-500` on `bg` | `#64748B` | `#FFFFFF` | 4.76:1 | PASS (≥ 4.5:1) |
| `ink-3` (AA shade) on `surface-subtle` | `#526075` | `#F5F8FF` | 5.83:1 | PASS (≥ 4.5:1) |
| `ink-500` on glass over mesh (~`#FAFCFF`) | `#64748B` | `#FAFCFF` | 4.63:1 | PASS (≥ 4.5:1) |
| White on `brand-600` (primary buttons) | `#FFFFFF` | `#2563EB` | 5.17:1 | PASS (≥ 4.5:1) |
| White on `brand-700` (hover/pressed) | `#FFFFFF` | `#1D4ED8` | 6.70:1 | PASS (≥ 4.5:1) |
| `success-ink` on `success-bg` | `#047857` | `#ECFDF5` | 5.21:1 | PASS (≥ 4.5:1) |
| `danger-ink` on `danger-bg` | `#BE123C` | `#FFF1F2` | 5.72:1 | PASS (≥ 4.5:1) |
| `review-ink` on `review-bg` | `#B45309` | `#FFFBEB` | 4.84:1 | PASS (≥ 4.5:1) |
| `neutral-ink` on `neutral-bg` | `#475569` | `#F1F5F9` | 6.92:1 | PASS (≥ 4.5:1) |
| `info-ink` on `info-bg` | `#0E7490` | `#ECFEFF` | 5.15:1 | PASS (≥ 4.5:1) |
| `brand-700` on `brand-50` | `#1D4ED8` | `#EFF6FF` | 6.16:1 | PASS (≥ 4.5:1) |

### 3.2 Colour-Blindness & Automated Checks

- **Protanopia / Deuteranopia simulation**: All status colours (`success`, `danger`, `review`, `neutral`) remain distinct from `brand`/`cyan` and from each other (min pairwise simulated sRGB distance between status and brand ≥ 40; only `brand` `#2563EB` and `cyan` `#06B6D4` are close at 27.1 / 15.3). Every status chip carries its word + icon, and Page Inspector overlays use distinct stroke patterns (solid native, `4 3` dashed OCR, `8 5` dashed `ocr_regions`).
- **Checks**:
  - `npm run typecheck` (`tsc -b --noEmit`): PASS
  - `npm run lint` (`eslint . --max-warnings 0`): PASS
  - `npm test` (`vitest run`): 2 files, 19/19 tests PASS
  - `npm run build`: PASS
  - Playwright E2E (`e2e/studio.spec.ts --project=chromium` including `AxeBuilder` WCAG AA scans): 8/8 PASS

---

## 4. Notes / Items Not Changed by Colour Alone

- **`--ink-500` (`#64748B`) on `--surface-subtle` (`#F5F8FF`)**: Computes to `4.48:1` (0.02 below `4.5:1`). Kept `--ink-500: #64748B` in CSS variables per spec and mapped Tailwind `ink.3` to `#526075` (`5.83:1`) for small metadata text over subtle surfaces.
- **Status text on soft status backgrounds**: Base status hues (`#059669`, `#E11D48`, `#D97706`, `#0891B2`) fall between `3.38:1` and `4.35:1` on their soft backgrounds (`#ECFDF5`, `#FFF1F2`, `#FFFBEB`, `#ECFEFF`). Kept base hues for borders, icons, charts, 3D, and inspector overlays, and used darker `-ink` shades (`#047857`, `#BE123C`, `#B45309`, `#0E7490`) for text.
- **Pre-existing working-tree diff**: `web/openapi.json` already had an unstaged diff on `ui/studio` before branching `ui/palette-cobalt`; left untouched.

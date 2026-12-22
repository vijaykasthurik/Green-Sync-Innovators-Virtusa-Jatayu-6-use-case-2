# Palette Inventory — Pre-Cobalt Baseline (`ui/studio`)

Inventory of every colour token, hardcoded colour, SVG/chart colour, and three.js colour in `web/` before migrating to **Cobalt Glacier**.

---

## 1. Where Tokens Live Today

- **Tailwind theme (`web/tailwind.config.ts`)**:
  - Base / Ink: `ink.DEFAULT` (`#0A0A0F`), `ink.2` (`#5B5F6B`), `ink.3` (`#6B7080`)
  - Surfaces / Borders: `paper` (`#FFFFFF`), `mist` (`#F7F7FA`), `hair` (`#ECEDF1`)
  - Status: `ok` (`#10B981`), `bad` (`#EF4444`), `warn` (`#F59E0B`), `ok-ink` (`#047857`), `bad-ink` (`#B91C1C`), `warn-ink` (`#B45309`), `idle` (`#94A3B8`), `info` (`#3B82F6`)
  - Signature gradient stops: `g1` (`#4F46E5`), `g2` (`#7C3AED`), `g3` (`#DB2777`), `g4` (`#F59E0B`)
  - Shadows: `glass`, `card`, `lift` (purple-tinted `rgba(30,27,75,.18/.16/.24)` and `rgba(10,10,15,.04)`)
- **CSS variables & component styles (`web/src/styles.css`)**:
  - `--grad: linear-gradient(120deg, #4f46e5 0%, #7c3aed 35%, #db2777 70%, #f59e0b 100%)`
  - `:focus-visible` outline (`#7c3aed`), `::selection` (`rgba(124, 58, 237, 0.16)`)
  - `.glass` fill (`rgba(255, 255, 255, 0.55)`), border (`rgba(255, 255, 255, 0.7)`), shadow (`rgba(30, 27, 75, 0.18)`)
  - `.grad-border` inner fill (`rgba(255, 255, 255, 0.7)`), `.scrim` (`rgba(255,255,255,0.86)` → `0.72`)
  - `.scroll-panel` `scrollbar-color: #d9dae1 transparent`
  - `.mesh` radial blobs: `rgba(79, 70, 229, 0.09)`, `rgba(219, 39, 119, 0.07)`, `rgba(245, 158, 11, 0.07)`, `rgba(124, 58, 237, 0.08)` on `#ffffff`
  - `.breathe::after` border (`rgba(124, 58, 237, 0.35)`)
- **Favicon (`web/public/favicon.svg`)**:
  - Background rect `#1E40AF`, check stroke `#fff`

---

## 2. Hardcoded Colours in `web/src`

Search: `#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(` across `web/src`:

### `web/src/styles.css`
- Line 13: `#4f46e5`, `#7c3aed`, `#db2777`, `#f59e0b` (`--grad`)
- Line 35: `#7c3aed` (`:focus-visible`)
- Line 40: `rgba(124, 58, 237, 0.16)` (`::selection`)
- Lines 47, 50, 52, 53: `rgba(255, 255, 255, 0.55)`, `rgba(255, 255, 255, 0.7)`, `rgba(255, 255, 255, 0.9)`, `rgba(30, 27, 75, 0.18)` (`.glass`)
- Line 75: `rgba(255, 255, 255, 0.7)` (`.grad-border`)
- Line 82: `rgba(255, 255, 255, 0.86)`, `rgba(255, 255, 255, 0.72)` (`.scrim`)
- Line 91: `#d9dae1` (`.scroll-panel`)
- Lines 111–114: `rgba(79, 70, 229, 0.09)`, `rgba(219, 39, 119, 0.07)`, `rgba(245, 158, 11, 0.07)`, `rgba(124, 58, 237, 0.08)`, `#ffffff` (`.mesh`)
- Line 153: `rgba(124, 58, 237, 0.35)` (`.breathe::after`)

### `web/src/ui/kit.tsx`
- Line 59: `text-[#047857] bg-[#ECFDF5] border-[#A7F3D0]` (`CHIP.ok`)
- Line 60: `text-[#B91C1C] bg-[#FEF2F2] border-[#FECACA]` (`CHIP.bad`)
- Line 61: `text-[#B45309] bg-[#FFFBEB] border-[#FDE68A]` (`CHIP.warn`)
- Line 62: `text-[#475569] bg-[#F8FAFC] border-[#E2E8F0]` (`CHIP.idle`)
- Line 63: `text-[#1D4ED8] bg-[#EFF6FF] border-[#BFDBFE]` (`CHIP.info`)
- Line 64: `text-[#6D28D9] bg-[#F5F3FF] border-[#DDD6FE]` (`CHIP.live`)
- Line 170: `border-[#FECACA] ... text-[#B91C1C] hover:bg-[#FEF2F2]` (`Btn` danger)
- Line 205: `border-[#FECACA]` (`Failure` alert card)

### `web/src/scenes/CommandCenter.tsx`
- Line 206: `color: '#10B981'`, `color: '#F59E0B'`, `color: '#EF4444'` (Donut status parts)

### `web/src/scenes/LivePipeline.tsx`
- Line 110: `border-[#A7F3D0]` (stage node done)
- Line 111: `text-[#B91C1C]` (stage node failed)
- Line 181: `#4F46E5`, `#7C3AED`, `#DB2777`, `#F59E0B` (SVG `<linearGradient id="edge">`)
- Line 193: `#DCDDE3` (inactive pipeline edge)
- Line 196: `#fff`, `#10B981`, `#DCDDE3` (edge C1 badge)
- Line 207: `#F59E0B`, `#EF4444`, `#7C3AED` (moving clause particles)
- Line 252: `border-[#A7F3D0]`, `bg-[#FEF2F2]` (stage strip cards)
- Line 400: `bg-[#FEF2F2]`, `bg-[#ECFDF5]` (live page read strip)

### `web/src/scenes/NewAnalysis.tsx`
- Line 183: `border-[#FDE68A] bg-[#FFFBEB] text-[#92400E]` (duplicate sha256 notice)

### `web/src/scenes/PageInspector.tsx`
- Line 174: `stroke="#EF4444"` (OCR region overlay)
- Line 177: `fill="rgba(124,58,237,.04)" stroke="#7C3AED"` (clause boundary overlay)
- Line 185: `rgba(239,68,68,.16)`, `rgba(16,185,129,.16)` (fragment bbox hover fill)
- Line 186: `stroke={ocr ? '#EF4444' : '#10B981'}` (fragment bbox stroke)
- Line 275: `hover:bg-[#F5F3FF]` (page picker modal row hover)

### `web/src/scenes/RunReview.tsx`
- Line 27: `bg-[#F5F3FF]` (active obligation list item)
- Line 62: `fill="rgba(124,58,237,.10)" stroke="#7C3AED"` (evidence bbox highlight)
- Line 85: `bg-[#FFFBEB]` (comparison diff row)
- Line 172: `bg-[#F5F3FF]` (active page filter row)
- Line 210: `border-[#FECACA] bg-[#FEF2F2] ... text-[#B91C1C]` (drift badge)
- Line 288: `border-[#DDD6FE] bg-[#F5F3FF]` (change intent `required_state` card)
- Line 295: `bg-[#ECFDF5]` (approved decision banner)
- Line 357: `bg-[#FEF2F2]` (broken audit chain header)
- Line 363: `bg-[#FEF2F2]` (broken audit chain event row)

### `web/src/scenes/SignIn.tsx`
- Line 55: `border-[#FECACA] bg-[#FEF2F2] ... text-[#B91C1C]` (sign-in error alert)

### `web/src/lib/pdfThumbs.ts`
- Line 35: `ctx.fillStyle = '#fff'` (white PDF canvas background)

---

## 3. Named Tailwind Colour Classes

Search for `(indigo|violet|purple|pink|fuchsia|amber|emerald|rose|sky|cyan|blue|slate|zinc|gray|neutral|stone|red|green|yellow|orange|teal|lime)-[0-9]{2,3}` in `web/src`:
- **0 matches.** All Tailwind colour utilities use custom semantic tokens (`g1`–`g4`, `ok`, `bad`, `warn`, `idle`, `info`, `ink`, `hair`, `paper`, `mist`) or arbitrary hexes listed in §2.

---

## 4. three.js Colours (`web/src/three/Space.tsx`)

- Line 17 (`Lattice` particle colours): `HUES = [new THREE.Color('#4F46E5'), new THREE.Color('#7C3AED'), new THREE.Color('#DB2777'), new THREE.Color('#F59E0B')]`
- Line 115 (`Pages` active border): `color={state === 'ocr' ? '#EF4444' : state === 'native' ? '#10B981' : '#7C3AED'}`
- Background/lights: `Canvas` uses `gl={{ alpha: true }}` over the `.mesh` white background; no directional/ambient lights or fog are currently used (`MeshBasicMaterial` + `PointsMaterial` + `LineBasicMaterial`).

---

## 5. Chart Library Theme Colours (`web/src/ui/charts.tsx`)

- Lines 12–15 (`Grad` SVG `<linearGradient>`): `#4F46E5` (0%), `#7C3AED` (35%), `#DB2777` (70%), `#F59E0B` (100%)
- Line 40 (`Sparkline` point circles): `fill="#fff" stroke="#7C3AED"`
- Line 97 (`Donut` slice border): `stroke="#fff"` (slice fills come from caller `parts[].color`)
- Line 131 (`Histogram` gridlines): `stroke="#ECEDF1"`
- Line 191 (`Trend` gridlines): `stroke="#ECEDF1"`
- Line 193 (`Trend` verified series): `stroke="#10B981"`
- Line 195 (`Trend` hover rule): `stroke="#0A0A0F"` (`strokeOpacity={0.2}`)
- Lines 148–152, 167–169 (`RouteStrip`): `bg-ok`, `border-bad`, `from-ok to-bad`, `bg-mist`, `border-hair`, `bg-idle/30`

---

## 6. Before Screenshots (1440×900)

Captured on `ui/studio` in `docs/ui-studio-evidence/screens/`:
- `01-signin-1440x900.jpg` — Sign In
- `02-command-center-1440x900.jpg` — Command Center
- `03-new-analysis-1440x900.jpg` — New Analysis (empty)
- `04-new-analysis-dropped-1440x900.jpg` — New Analysis (PDF dropped)
- `05-live-pipeline-1440x900.jpg` — Live Pipeline
- `06-run-obligation-1440x900.jpg` — Run Review (Obligations)
- `07-run-comparisons-1440x900.jpg` — Run Review (Comparisons)
- `08-run-change-intents-1440x900.jpg` — Run Review (Change intents)
- `09-run-gaps-1440x900.jpg` — Run Review (Gaps)
- `10-run-audit-1440x900.jpg` — Run Review (Audit)
- `11-page-inspector-digital-1440x900.jpg` — Page Inspector (digital)
- `12-page-inspector-scanned-1440x900.jpg` — Page Inspector (scanned)
- `13-palette-1440x900.jpg` — Command Palette

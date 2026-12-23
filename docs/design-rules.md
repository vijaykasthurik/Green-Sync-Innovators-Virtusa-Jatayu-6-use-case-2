# Design Rules — Instrument Discipline & Layout (VINCARA OS)

Every screen follows this discipline. Tokens are mirrored in three files that
must always change together:

- `web/src/styles.css` (CSS custom properties, importing self-hosted `web/src/styles/fonts.css`)
- `web/tailwind.config.ts` (Tailwind theme — default colours/fonts/shadows removed)
- `web/src/theme/palette.ts` (TS tokens for charts, 3D scene, and SVG overlays)

## Core Palette (90% Neutral)

| Token | Hex | Role | Measured Contrast |
|---|---|---|---|
| `--ivory-light` | `#FAFAF7` | App background | `#000000` on `#FAFAF7` = **20.08 : 1** |
| `--ivory-medium` | `#F0F0EB` | Cards, panels | `#000000` on `#F0F0EB` = **18.37 : 1** |
| `--ivory-dark` | `#E5E4DF` | Raised panels, headers | `#000000` on `#E5E4DF` = **16.49 : 1** |
| `--yellow` | `#EBDBBC` | The single action colour | `#000000` on `#EBDBBC` = **15.39 : 1** |
| `--foam` | `#BFBFBA` | Hairlines (1px), dividers, muted on dark | `#BFBFBA` on `#0A0A0A` = **10.73 : 1** |
| `--white` | `#FFFFFF` | Evidence quote paper, high-contrast surface | `#000000` on `#FFFFFF` = **21.00 : 1** |
| `--black` | `#000000` | Primary text, navigation | `#FFFFFF` on `#000000` = **21.00 : 1** |

Secondary/muted text on light surfaces uses `#3A3A36` (**10.92:1** on `#FAFAF7`) and `#575752` (**6.95:1** on `#FAFAF7`, **6.36:1** on `#F0F0EB`).

### Dark Ink Scale (Live View, Intro, Top Bar)

| Token | Hex | Usage |
|---|---|---|
| `--ink-900` | `#0A0A0A` | Primary dark canvas (`#FAFAF7` = **18.93:1**, `#EBDBBC` = **14.51:1**) |
| `--ink-800` | `#141413` | Secondary dark panel (`#FAFAF7` = **17.63:1**, `#BFBFBA` = **9.99:1**) |
| `--ink-700` | `#1F1F1D` | Elevated dark card (`#FAFAF7` = **15.79:1**) |
| `--ink-600` | `#2E2E2B` | Subtle dark border / hover |
| `--ink-500` | `#4A4A45` | Non-text dark dividers / chrome only (2.22:1 on `#0A0A0A`) |

## Status Colours

| State | Background | Foreground | Dot (8px marker) | Ratio (bg/fg) | Meaning |
|---|---|---|---|---|---|
| `compliant` | `#D7E8DA` | `#1E3B25` | `#1E7A47` (`5.11:1`, hue 147) | **9.63 : 1** | Verified, passed, live, healthy |
| `pending` | `#F5E9C8` | `#4A3B16` | `#9A6B00` (`4.49:1`, hue 42) | **9.01 : 1** | Draft, awaiting Gate 2 or human decision |
| `assessing` | `#E5E4DF` | `#3A3A36` | `#5F5F57` (`6.16:1`, grey) | **8.97 : 1** | Running, `not_compared`, shadow gathering |
| `action` | `#F8D7D7` | `#4A1C1C` | `#B3261E` (`6.25:1`, hue 3) | **10.65 : 1** | Drift, failure, critical issue, rollback armed |

Dedicated dot tokens (`--status-*-dot`) are separate from the chip text colours (`--status-*-fg`) so 8px status dots remain clearly distinguishable by hue at a glance while clearing 3:1 against `#FAFAF7` and `#F0F0EB`.

`not_compared` is **always** `assessing`, never `compliant` and never `action`.

## Colour & Layout Discipline (Unchanged)

- **90% neutral.** Ivory backgrounds (`#FAFAF7` / `#F0F0EB` / `#FFFFFF`) and 1px `#BFBFBA` hairlines.
- **Action colour (`#EBDBBC`) appears ONCE per screen**, on the single primary button (plus subtle active focus/selection indicators and the 2px evidence quote rule).
- **Status is a neutral pill with an 8px coloured dot**, never a coloured card background or coloured whole-label text. Every status chip carries a word — colour is never the sole carrier of state.
- **Forbidden:**
  - coloured left stripes on cards (`border-left-width > 1px`, except the 2px `--yellow` rule on `EvidenceCard` quotes)
  - coloured card or table-cell backgrounds
  - coloured text for whole labels
  - more than one filled solid action colour element per section
  - gradients on data elements
- **Glow:** only on `--ink-*` surfaces, only to mean **live**, never more than two glowing elements at once, never faster than 2s pulse.
- **Motion:** opacity and transform only; never animate width, height, top, or left; honour `prefers-reduced-motion: reduce` globally.

## Typography (Self-Hosted — Zero Font CDNs)

- **Display / headings:** `Cabinet Grotesk` (`/fonts/cabinet-grotesk-*.woff2`)
- **UI / body:** `Switzer` (`/fonts/switzer-*.woff2`)
- **Numbers, code, quoted sentences:** `JetBrains Mono` (`@fontsource/jetbrains-mono`), tabular numerals default
- **Wide-tracked eyebrow labels:** `11px`, weight `600`, uppercase, `letter-spacing: 0.14em`

## Irreversible Controls & Truthfulness

- Press-and-hold (`HoldButton`, 700ms, Space supported) is mandatory for **Reject**, **Roll back**, and **Promote to 100%**.
- Use `NOT_REPORTED` (`'not reported by backend'`) from `web/src/ui/kit.tsx` everywhere the backend reports nothing.
- Never show a model name, provider name, or library name on screen or in logs. Agents appear by role only: Extractor, Verifier, Advocate, Challenger, Adjudicator, Gap Analyst.

# Graph Edge Hover Label Fix Report

## 1. Cause (Step 1)

- **File & line**: `web/src/scenes/LiveExecutionTree.tsx`, lines `613-620` (prior to this fix).
- **Why it was hidden**: The hover label (`<g transform="translate(${mx}, ${(sy + ty) / 2 - 14})"><rect .../><text .../></g>`) was rendered **inside the `<svg>` edge layer** (ending at line `623`). The HTML node buttons (`laidNodes.map(...)`, lines `625-652`) were rendered **after** the `<svg>` inside the same pan/zoom container, so every node pill and its `.glass` backdrop blur painted directly on top of the edge label.

## 2. What Changed

- **New tooltip component (`web/src/scenes/EdgeHoverTooltip.tsx`)**:
  - Rendered in a separate HTML overlay (`position: absolute; z-index: 50; pointer-events: none;`) at the end of `containerRef` in `LiveExecutionTree.tsx` — above all nodes, glass blur, and moving dots.
  - Solid `#0B1B3F` background (no transparency, no blur), white 13 px text, `8px 12px` padding, `8px` radius, `0 8px 24px rgba(11,27,63,.25)` shadow, `max-width: 320px`, wrapping enabled.
  - Two-line text via `formatEdgeTooltipText`:
    - Line 1 (Jost 500, plain English, zero `snake_case`): e.g. `Not compared – no policy uploaded`, `Compared – no difference`, or plain-word active edge summary.
    - Line 2 (mono 12 px, `--ink-300`): raw value (`not_compared_missing_policy`, etc.).
  - Placement: anchors at the hovered point on the edge (recomputed on `pan`/`zoom`), trying 12 px offset above → below → left → right (and progressive clear offsets if dense nodes sit 12 px away), picking the first candidate inside the viewport that intersects zero node rects.
  - Reduced motion: instant show/hide (`transition: none`).
- **Mount point (`web/src/scenes/LiveExecutionTree.tsx`)**:
  - Removed the inline SVG `<g>` midpoint label.
  - Added 120 ms show / 150 ms hide hover timers and pointer anchor tracking on `[data-edge-hit="true"]` (14 px hit width, no flicker while moving along the edge).
  - Mounted `<EdgeHoverTooltip />` at the end of `containerRef`.

## 3. Playwright Results (`e2e/edge-hover-label.spec.ts`)

| Viewport / Zoom | Edge hover label clear of all nodes | `elementFromPoint(center)` returns tooltip | Line 1 non-empty & no `snake_case` | Result |
|---|---|---|---|---|
| `1280×720` | ✓ | ✓ | ✓ | Passed |
| `1440×900` | ✓ | ✓ | ✓ | Passed |
| `1920×1080` | ✓ | ✓ | ✓ | Passed |
| `70%` & `100%` zoom (`1440×900`) | ✓ | ✓ | ✓ | Passed |

## 4. Before / After Evidence

- Before: `docs/graph-edge-label-evidence/before-edge-hover.png` (`not_compared_missing_policy` covered by `circular_vs_policy` node).
- After: `docs/graph-edge-label-evidence/after-edge-hover.png` (`Not compared – no policy uploaded` / `not_compared_missing_policy` on top layer, clear of all nodes).

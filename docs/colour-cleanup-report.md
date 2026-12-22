# Colour Discipline & Filter Toolbar Cleanup Report

## 1. Design Rules (`docs/design-rules.md`)

- **90% neutral**: White `#FFFFFF` and `#F8FAFC` surfaces, `#E2E8F0` 1 px borders, `#0B1B3F` primary text, `#475569` secondary text, `#94A3B8` muted text.
- **Brand blue `#2563EB` restraint**: Used only for the single primary button on screen, the 2 px active tab underline, the selected item's 1 px border (`#2563EB` + `#F8FAFF`), links, and focus rings.
- **Status markers only**: Status badges are neutral pills (`bg-white`, `border-line`, `#0B1B3F` text) with an 8 px coloured dot (`#059669` Verified/Succeeded/Same, `#D97706` Disputed/Review, `#E11D48` Quarantined/Failed/Difference, `#94A3B8` Not run).
- **Forbidden removed**: Removed all thick coloured left borders on obligation cards, coloured card/cell backgrounds, coloured text for whole labels, and duplicate blue fills.

## 2. What Changed

- **`web/src/scenes/RunHeader.tsx`**: Compact 2-row card (`px-6 py-5`), right-side text links (`Pipeline replay`, `Page inspector` / `Back to review`), neutral status pill with 8 px green/red dot, and neutral C6 pill with green shield icon.
- **`web/src/scenes/RunReview.tsx`**: Removed duplicate summary chips from the tabs row; replaced filled blue tab pills with clean underline tabs (`2px solid #2563EB` active, mono counts in `#94A3B8`).
- **`web/src/scenes/review/ObligationsTab.tsx`**:
  - Added a single aligned 56 px toolbar row directly under the tabs: 36 px segmented status control (`All`, `Verified`, `Disputed`, `Quarantined`, `Needs review` — zero-count segments muted & disabled) on the left; 280 px search input + 160 px sort select on the right.
  - Replaced thick orange-striped cards with clean white cards (`1px solid #E2E8F0`, `12px` radius, `16px 20px` padding, `12px` gap), neutral action verb pills, right-aligned comma-formatted thresholds (`≤ 2,000,000 INR`), sentence-case subjects, and neutral check pills (`✓ C1 grounded`, `○ C2 not run`, `✓ C4 applies`).
  - Updated Detail panel with smaller underline sub-tabs, 1 px divided white field grid, neutral risk bar (`#0B1B3F`, amber at `>= 80`, red at `>= 95`), and outline `Page reviewed` footer button.
  - Updated Pages column checkboxes to 18 px `#94A3B8` border (`#0B1B3F` fill when checked).
- **`web/src/scenes/review/ComparisonsTab.tsx`**: Neutral summary cards and matrix cells using 8 px dots (`Same`, `Differs`, `Not compared`) instead of tinted cell backgrounds.
- **`web/src/scenes/review/ChangesTab.tsx`**: Neutral header/guard/reason pills; kept red strike / green only on the changed value text in the structured diff.
- **`web/src/scenes/review/GapsAuditTabs.tsx`**: Neutral gap & audit cards; red dot only on `failed` outcomes.
- **`web/src/scenes/PageInspector.tsx`**: Neutral route pill with 8 px dot and outline `Mark reviewed` button; bbox overlay colours preserved as data.

## 3. Verification (`e2e/colour-cleanup.spec.ts`, `results-redesign.spec.ts`, `studio.spec.ts`)

| Check | Result |
|---|---|
| `npm run typecheck` | Passed |
| `npm run lint` (`--max-warnings 0`) | Passed |
| `npm test -- --run` (3 files, 20 tests) | Passed |
| `npm run build` | Succeeded |
| Playwright `colour-cleanup.spec.ts` (toolbar alignment, single filter group, zero `borderLeftWidth > 1.6px` on cards, `<= 1` brand fill per viewport across all 6 views) | Passed |
| Playwright `results-redesign.spec.ts` (6 tests across `1280×800`, `1440×900`, `1920×1080`, `125%` scaling) | 6 passed |

## 4. Evidence (`docs/colour-cleanup-evidence/`)

- `after-obligations.png`
- `after-comparisons.png`
- `after-changes.png`
- `after-gaps.png`
- `after-audit.png`
- `after-page-inspector.png`

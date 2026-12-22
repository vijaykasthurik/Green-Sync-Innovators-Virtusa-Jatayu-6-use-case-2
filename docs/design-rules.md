# Design Rules — Colour Discipline & Layout

## Colour Discipline
- **90% neutral**: Backgrounds `#FFFFFF` / `#F8FAFC`, borders `#E2E8F0` (1px), primary text `#0B1B3F`, secondary text `#475569`, muted text `#94A3B8`.
- **Brand blue (`#2563EB`)**: Used only for the single primary button on screen, the active tab underline (2px), the selected item's 1px border (`#2563EB` + `#F8FAFF` background), links, and focus rings.
- **Status markers only**: Status badges are neutral pills (`bg-white`, `1px solid #E2E8F0`, `#0B1B3F` text) with an **8px coloured dot** before the label:
  - Verified / Succeeded / Same: `#059669`
  - Disputed / Needs human review: `#D97706`
  - Quarantined / Failed / Difference: `#E11D48`
  - Not run / Skipped / Neutral: `#94A3B8`
- **Forbidden**: Coloured left borders/stripes on cards (`border-left-width > 1px`), coloured card/cell backgrounds, coloured text for whole labels, more than one filled solid colour element per section, gradients on data elements.
- **Check pills (`C1`, `C2`, `C4`)**: Neutral pill with `#475569` text and a small icon only (`✓` `#059669` for passed/applies, `✕` `#E11D48` for failed/disagree, `○` `#94A3B8` for not run).
- **Action verb chips**: Neutral pill, mono 12px, `#475569`.
- **Risk score bar**: `#CBD5E1` track, `#0B1B3F` fill (turns `#D97706` at `>= 80` and `#E11D48` at `>= 95`).
- **Page review checkbox**: 18px, `1.5px solid #94A3B8`; checked = `#0B1B3F` fill with white tick.
- **Route dot (Pages column)**: 6px dot (`#059669` native, `#E11D48` OCR).

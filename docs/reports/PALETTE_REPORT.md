# Palette report: navy

Branch `feat/navy-palette`, stacked on `feat/full-ui`, 26 December 2026.

## In short

- The application now uses `#1F2E4A`, `#343A40`, `#CED4DA` and `#F8F9FA`. Ratios are in
  `web/src/theme/palette.ts`.
- **The sign-in page is still ivory and pine.** It was not to be touched. Whether it follows is your decision.
  The preloader already used the four colours.
- **The change touched 9 source files** and 2 browser tests. It is small because the colour names
  (`pine`, `ivory`, `foam`) were kept and only their values changed. The names now describe the old colours.
  Renaming them is a separate, mechanical change across many more files.

## Choices to check

The order gave four colours, two greys and four status colours. These needed a decision:

- **White `#FFFFFF`** stays as the card surface, so cards still stand out from the `#F8F9FA` page.
- **Status backgrounds** are an 8% wash of each status colour over white. Without them a marked
  difference looked the same as an unmarked one.
- **On navy**, bare status marks switch to the lighter shades in your table.
- **Unknown** has a question-mark icon and a solid dark edge. On the navy rollout strip it is a ring, where
  green and red are discs. A monitor that is not running is still dashed.
- **Text** is charcoal. Headings and the main action are navy.
- **Charts** have only four navy and grey shades to tell categories apart, so their labels matter.
- Shadows are unchanged. Text selection is now pale blue-grey everywhere, the sign-in page included.

## Checks

| Check | Result |
| --- | --- |
| Frontend typecheck, lint, build | Clean |
| Frontend unit tests | 126 passed |
| Browser suites, Chromium and Firefox, 152 tests | 145 passed, 4 skipped, 3 failed, then fixed or explained below |
| Seven roles walked at 1920, 1440, 1024 and 720 pixels (720 is 200% zoom), with contrast check | Passed |
| Specimen run and lifecycle run | 1 passed each |
| Sign-in page, screenshot before and after | At rest identical. With focus, 5 pixels differ by one level of brightness |

The same 152 tests ran on `feat/full-ui`.

- `live-single-focus.spec.ts`, C3 dot colours, both browsers: it named the old status colours. **Changed** to
  the new ones.
- `colour-cleanup.spec.ts`: **changed** from the old accent colour to `#CED4DA`.
- `role-screens.spec.ts`, viewer, Chromium: failed once in the full run.

After the two changes, `live-single-focus` and `role-screens` passed twice each in both browsers, 60 of 60.

## Not run

- The Python suite for this branch is reported with the flow work. No Python file changed here.
- Safari, Edge and a screen reader.

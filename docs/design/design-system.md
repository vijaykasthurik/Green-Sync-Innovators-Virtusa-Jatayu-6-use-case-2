# Design system (proposal; see direction.html for how it looks)

**Idea: the gap.** The product finds where three texts that should agree do not. Circular, Policy and Running rule always sit in that order. Only a difference between them gets a solid block of colour.

## Colour
| Token | Light | Dark | Means |
|---|---|---|---|
| `bg` | #FFFFFF | #05080C | page |
| `surface` | #F7F8FA | #0C1219 | grouped content |
| `raised` | #FFFFFF | #131C26 | above the page |
| `line` | #E4E7EC | #1F2C3A | dividers |
| `ink` | #0D1117 | #E8F0F7 | text |
| `ink-2` | #4B5563 | #9DB0C2 | secondary text |
| `action` | #2740D6 | #5CCBFF | the one thing to press |
| `drift` | #C22E1B | #FF6B55 | sources disagree |
| `attention` | #8A5A00 | #FFC14D | a person is needed |
| `agree` | #12734A | #45D39B | checked and matching |

Dark is an operations room: near-black blue, hairlines, glow only on the live element. Not an inverted light theme.

## Type
- **Newsreader**: headings and quoted source text. A circular is a document.
- **IBM Plex Sans**: interface.
- **IBM Plex Mono**: numbers, ids, rules, time.
All open licence, to be self-hosted like today's fonts.
Scale (px): 12, 13, 15, 18, 24, 34, 56. Weights: 400, 500, 600.

## Space, shape, depth
4px base: 4 8 12 16 24 32 48 64. Radius 4 (chips), 8 (controls), 14 (panels). Three levels: flat with a line; raised with a soft shadow; overlay.

## Motion
120ms press, 200ms reveal, 320ms move. In the product, something moves only because an event arrived. Reduced motion removes all of it. The landing page may illustrate, and says it is an illustration.

## Empty is four different things
**Not run** (dashed outline) · **Not reported** (dash, with who did not report) · **None found** (check mark, "checked, nothing found") · **Failed** (drift colour, the error, retry).

## Language
No field names on screen: `policy_vs_rule` is "Policy vs running rule"; `a1_a2_same_family` is "Both readers use the same model family". Ids live behind "Technical". Amounts read ₹20,00,000.

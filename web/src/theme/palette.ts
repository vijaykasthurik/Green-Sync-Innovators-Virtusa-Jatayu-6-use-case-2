// VINCARA OS instrument design tokens — single source of truth for TS/JS consumers (charts, 3D scene, SVG overlays).
// Mirrors the CSS custom properties in src/styles.css and Tailwind theme in tailwind.config.ts.

export const PALETTE = {
  // The four supplied colours, with the two greys and white they need to be readable.
  // The token names date from the ivory and pine theme and were kept, so no screen had to change.
  ivoryLight: '#F8F9FA', // near white: the page | text #343A40 on it 10.91:1
  ivoryMedium: '#F8F9FA', // quiet panels, told apart by their lines
  ivoryDark: '#CED4DA', // pale blue-grey: raised parts | #343A40 on it 7.70:1. No quiet text here: #6C747C is 3.17:1
  yellow: '#CED4DA', // accent, never a button | #1F2E4A on it 9.08:1 | on navy 9.08:1
  foam: '#889098', // lines and control edges, 3.07:1 on #F8F9FA, 3.24:1 on #FFFFFF, 4.19:1 on navy
  white: '#FFFFFF', // cards
  black: '#343A40', // charcoal: text | 10.91:1 on #F8F9FA, 11.51:1 on #FFFFFF
  pine: '#1F2E4A', // deep navy: headings, the action and the focus ring | 12.87:1 on #F8F9FA, #F8F9FA on it 12.87:1

  // Dark surfaces (live pipeline, top bar, navy side rail)
  inkScale: {
    900: '#1F2E4A', // #F8F9FA on it 12.87:1, #CED4DA 9.08:1, #9AA7BC 5.57:1
    800: '#1F2E4A',
    700: '#343A40', // hover | #F8F9FA on it 10.91:1
    600: '#889098', // edges on navy 4.19:1
    500: '#889098',
    railMuted: '#9AA7BC', // dimmed item on #1F2E4A: 5.57:1
  },

  // Preloader only. It already used the four colours; kept apart so its owner can change it alone.
  preloader: {
    background: '#F8F9FA',
    wordmark: '#1F2E4A', // #1F2E4A on #F8F9FA = 12.87:1
    shard: '#343A40', // a minority of shards | #343A40 on #F8F9FA = 10.91:1
    hairline: '#CED4DA', // decoration only, never text or the wordmark | #CED4DA on #F8F9FA = 1.42:1
  },

  // Sign-in page. Still ivory and pine: it is owned elsewhere. Ratios are on the card, #FAFAF7.
  signIn: {
    page: '#F0F0EB',
    card: '#FAFAF7',
    cardEdge: '#E5E4DF', // decoration only, 1.22:1
    heading: '#14140F', // 17.67:1, also the button's hover fill under #FAFAF7 text
    label: '#3A3A36', // 10.92:1, also typed text and the button's busy fill
    muted: '#5F5F57', // tagline and help line, 6.16:1
    pine: '#1E3B25', // wordmark, button and focus ring, 11.76:1
    fieldEdge: '#90908A', // a control's boundary needs 3:1, this is 3.07:1
    placeholder: '#72726C', // 4.63:1
    error: '#4A1C1C', // 13.62:1
  },

  // Base aliases
  bg: '#F8F9FA',
  surface: '#FFFFFF',
  surfaceSubtle: '#F8F9FA',
  ink900: '#1F2E4A', // 12.87:1 on #F8F9FA
  ink700: '#343A40', // 10.91:1 on #F8F9FA
  ink500: '#6C747C', // quiet text, 4.50:1 on #F8F9FA, 4.74:1 on #FFFFFF
  ink300: '#889098',
  line: '#889098',
  lineStrong: '#889098',

  cyan500: '#343A40',
  cyan100: '#CED4DA',

  // Status. The backgrounds are an 8% wash of the state's own colour over white.
  // Measured contrast ratios on light (#F8F9FA): success 6.16:1, warning 5.62:1, danger 6.71:1, unknown 10.91:1.
  compliant: { bg: '#EDF3F0', fg: '#1B6B45', dot: '#1B6B45', ratioOnLight: 6.16 }, // success: 5.77:1 on bg, 6.49:1 on #FFFFFF, 6.16:1 on #F8F9FA
  pending: { bg: '#F6F2EB', fg: '#8A5A05', dot: '#8A5A05', ratioOnLight: 5.62 }, // warning: 5.31:1 on bg, 5.92:1 on #FFFFFF, 5.62:1 on #F8F9FA
  assessing: { bg: '#EFEFF0', fg: '#343A40', dot: '#343A40', ratioOnLight: 10.91 }, // unknown: 10.01:1 on bg, 11.51:1 on #FFFFFF, 10.91:1 on #F8F9FA
  action: { bg: '#F8EEEE', fg: '#A32D2D', dot: '#A32D2D', ratioOnLight: 6.71 }, // danger: 6.21:1 on bg, 7.07:1 on #FFFFFF, 6.71:1 on #F8F9FA

  // The same four as marks and text on navy (#1F2E4A).
  onNavy: {
    success: '#5FCB97', // 6.77:1 on #1F2E4A
    warning: '#E0B457', // 7.00:1 on #1F2E4A
    danger: '#F08A8A', // 5.63:1 on #1F2E4A
    neutral: '#CED4DA', // unknown: 9.08:1 on #1F2E4A (1.42:1 on #F8F9FA — never text/border on light)
  },

  // Six agents — one hue each. Used in the run view, the flow, the legend, and nowhere else.
  // Ratios measured on light (#F8F9FA) and on navy (#1F2E4A).
  agents: {
    a1: { label: 'A1 Extractor', light: '#1F6F8B', lightRatio: 5.38, navy: '#7FD4E8', navyRatio: 8.07 },
    a2: { label: 'A2 Blind Verifier', light: '#4A5FA8', lightRatio: 5.70, navy: '#9FB0F0', navyRatio: 6.42 },
    a3: { label: 'A3 Advocate', light: '#1B6B45', lightRatio: 6.16, navy: '#5FCB97', navyRatio: 6.77 },
    a4: { label: 'A4 Challenger', light: '#A6512B', lightRatio: 5.20, navy: '#F0A878', navyRatio: 6.83 },
    a5: { label: 'A5 Adjudicator', light: '#6B3FA0', lightRatio: 7.01, navy: '#C4A2EE', navyRatio: 6.30 },
    a6: { label: 'A6 Gap Analyst', light: '#8A5A05', lightRatio: 5.62, navy: '#E0B457', navyRatio: 7.00 },
  },

  // Structural status aliases (base = dot colour for markers/charts)
  success: '#1B6B45',
  successInk: '#1B6B45',
  successBg: '#EDF3F0',

  danger: '#A32D2D',
  dangerInk: '#A32D2D',
  dangerBg: '#F8EEEE',

  review: '#8A5A05',
  reviewInk: '#8A5A05',
  reviewBg: '#F6F2EB',

  neutral: '#343A40',
  neutralInk: '#343A40',
  neutralBg: '#EFEFF0',

  info: '#343A40',
  infoInk: '#343A40',
  infoBg: '#EFEFF0',

  // Page inspector routes, told apart by more than colour where they share one
  inspector: {
    nativeStroke: '#1F2E4A',
    nativeFillHover: 'rgba(31, 46, 74, 0.14)',
    ocrStroke: '#6C747C',
    ocrFillHover: 'rgba(108, 116, 124, 0.16)',
    tableStroke: '#343A40',
    clauseStroke: '#343A40',
    clauseFill: 'rgba(206, 212, 218, 0.20)',
    evidenceStroke: '#1F2E4A',
    evidenceFill: 'rgba(206, 212, 218, 0.45)',
  },

  // Charts
  charts: {
    categorical: ['#1F2E4A', '#889098', '#343A40', '#6C747C'],
    gridline: '#CED4DA',
    pointStroke: '#1F2E4A',
    hoverLine: '#1F2E4A',
    verifiedLine: '#1B6B45',
  },
} as const;

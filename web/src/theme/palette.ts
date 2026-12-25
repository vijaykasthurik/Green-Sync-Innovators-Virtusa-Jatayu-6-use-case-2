// VINCARA OS instrument design tokens — single source of truth for TS/JS consumers (charts, 3D scene, SVG overlays).
// Mirrors the CSS custom properties in src/styles.css and Tailwind theme in tailwind.config.ts.

export const PALETTE = {
  // Core approved palette
  ivoryLight: '#FAFAF7', // #14140F on #FAFAF7 = 17.67:1
  ivoryMedium: '#F0F0EB', // #14140F on #F0F0EB = 16.16:1
  ivoryDark: '#E5E4DF', // #14140F on #E5E4DF = 14.51:1
  yellow: '#EBDBBC', // accent, never a button | #14140F on #EBDBBC = 13.54:1
  foam: '#90908A', // hairlines and control borders, 3.07:1 on #FAFAF7 and 3.21:1 on #FFFFFF; only 2.81:1 on #F0F0EB, so no control sits there | muted text on #0A0A0A 6.17:1
  white: '#FFFFFF',
  black: '#14140F', // text | 17.67:1 on #FAFAF7, 13.81:1 on #F8D7D7, 14.47:1 on #D7E8DA
  pine: '#1E3B25', // the action colour and the focus ring | #FAFAF7 on it 11.76:1, it on #F0F0EB 10.76:1, on #E5E4DF 9.66:1

  // Dark ink scale (live pipeline, top bar)
  inkScale: {
    900: '#0A0A0A', // #FAFAF7 on #0A0A0A = 18.93:1
    800: '#141413', // #FAFAF7 on #141413 = 17.63:1
    700: '#1F1F1D', // #FAFAF7 on #1F1F1D = 15.79:1
    600: '#2E2E2B',
    500: '#4A4A45',
  },

  // Preloader only. Not the app palette: navy here, pine in the app.
  preloader: {
    background: '#F8F9FA',
    wordmark: '#1F2E4A', // #1F2E4A on #F8F9FA = 12.87:1
    shard: '#343A40', // a minority of shards | #343A40 on #F8F9FA = 10.91:1
    hairline: '#CED4DA', // decoration only, never text or the wordmark | #CED4DA on #F8F9FA = 1.42:1
  },

  // Sign-in page. Ratios are on the card, #FAFAF7.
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
  bg: '#FAFAF7',
  surface: '#FFFFFF',
  surfaceSubtle: '#F0F0EB',
  ink900: '#0A0A0A',
  ink700: '#3A3A36', // 10.92:1 on #FAFAF7, 9.99:1 on #F0F0EB, 8.97:1 on #E5E4DF
  ink500: '#5F5F57', // 6.16:1 on #FAFAF7, 5.63:1 on #F0F0EB, 5.06:1 on #E5E4DF, 4.72:1 on #EBDBBC
  ink300: '#90908A',
  line: '#90908A',
  lineStrong: '#90908A',

  cyan500: '#3A3A36',
  cyan100: '#E5E4DF',

  // Status (chip bg/fg pairs unchanged; dedicated dot tokens for 8px markers)
  compliant: { bg: '#D7E8DA', fg: '#1E3B25', dot: '#1E7A47' }, // fg 9.63:1, dot 5.11:1 hue 147
  pending: { bg: '#F5E9C8', fg: '#4A3B16', dot: '#9A6B00' }, // fg 9.01:1, dot 4.49:1 hue 42
  assessing: { bg: '#E5E4DF', fg: '#3A3A36', dot: '#5F5F57' }, // fg 8.97:1, dot 6.16:1 grey
  action: { bg: '#F8D7D7', fg: '#4A1C1C', dot: '#B3261E' }, // fg 10.65:1, dot 6.25:1 hue 3

  // Structural status aliases (base = dot colour for markers/charts)
  success: '#1E7A47',
  successInk: '#1E3B25',
  successBg: '#D7E8DA',

  danger: '#B3261E',
  dangerInk: '#4A1C1C',
  dangerBg: '#F8D7D7',

  review: '#9A6B00',
  reviewInk: '#4A3B16',
  reviewBg: '#F5E9C8',

  neutral: '#5F5F57',
  neutralInk: '#3A3A36',
  neutralBg: '#E5E4DF',

  info: '#3A3A36',
  infoInk: '#3A3A36',
  infoBg: '#E5E4DF',

  // Page inspector routes
  inspector: {
    nativeStroke: '#1E3B25',
    nativeFillHover: 'rgba(30, 59, 37, 0.14)',
    ocrStroke: '#4A1C1C',
    ocrFillHover: 'rgba(74, 28, 28, 0.14)',
    tableStroke: '#0A0A0A',
    clauseStroke: '#4A3B16',
    clauseFill: 'rgba(235, 219, 188, 0.16)',
    evidenceStroke: '#EBDBBC',
    evidenceFill: 'rgba(235, 219, 188, 0.22)',
  },

  // Charts
  charts: {
    categorical: ['#0A0A0A', '#4A3B16', '#1E3B25', '#4A1C1C', '#5F5F57', '#90908A'],
    gridline: '#E5E4DF',
    pointStroke: '#0A0A0A',
    hoverLine: '#0A0A0A',
    verifiedLine: '#1E3B25',
  },
} as const;

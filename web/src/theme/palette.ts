// VINCARA OS instrument design tokens — single source of truth for TS/JS consumers (charts, 3D scene, SVG overlays).
// Mirrors the CSS custom properties in src/styles.css and Tailwind theme in tailwind.config.ts.

export const PALETTE = {
  // Core approved palette
  ivoryLight: '#FAFAF7', // #000000 on #FAFAF7 = 20.08:1 (brief: 20.98:1)
  ivoryMedium: '#F0F0EB', // #000000 on #F0F0EB = 18.37:1 (brief: 18.38:1)
  ivoryDark: '#E5E4DF', // #000000 on #E5E4DF = 16.49:1 (brief: 15.32:1)
  yellow: '#EBDBBC', // single action colour | #000000 on #EBDBBC = 15.39:1
  foam: '#BFBFBA', // hairlines, muted on dark (#BFBFBA on #0A0A0A = 10.73:1)
  white: '#FFFFFF',
  black: '#000000', // #FFFFFF on #000000 = 21.00:1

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
  ink700: '#3A3A36',
  ink500: '#575752',
  ink300: '#BFBFBA',
  line: '#BFBFBA',
  lineStrong: '#9F9F99',

  // Action aliases (mapped to approved yellow / ink)
  brand700: '#4A3B16',
  brand600: '#EBDBBC',
  brand500: '#EBDBBC',
  brand100: '#F5E9C8',
  brand50: '#F8F3E7',
  cyan500: '#3A3A36',
  cyan100: '#E5E4DF',
  brandPine: '#1E3B25',

  gradientStops: [
    { offset: '0%', color: '#0A0A0A' },
    { offset: '100%', color: '#4A4A45' },
  ],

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
    categorical: ['#0A0A0A', '#4A3B16', '#1E3B25', '#4A1C1C', '#575752', '#BFBFBA'],
    gridline: '#E5E4DF',
    pointStroke: '#0A0A0A',
    hoverLine: '#0A0A0A',
    verifiedLine: '#1E3B25',
  },

  // 3D scene
  scene3d: {
    lattice: ['#BFBFBA', '#EBDBBC'] as const,
    pipelineStart: '#0A0A0A',
    pipelineEnd: '#EBDBBC',
    disputed: '#4A3B16',
    failed: '#4A1C1C',
    reading: '#EBDBBC',
    native: '#1E3B25',
    ocr: '#4A1C1C',
    keyLight: '#FFFFFF',
    fillLight: '#E5E4DF',
    fog: '#FAFAF7',
  },
} as const;

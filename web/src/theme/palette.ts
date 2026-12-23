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

  // Dark ink scale (live pipeline, intro, top bar)
  inkScale: {
    900: '#0A0A0A', // #FAFAF7 on #0A0A0A = 18.93:1
    800: '#141413', // #FAFAF7 on #141413 = 17.63:1
    700: '#1F1F1D', // #FAFAF7 on #1F1F1D = 15.79:1
    600: '#2E2E2B',
    500: '#4A4A45',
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
  brandGsi: '#1E3B25',

  gradientStops: [
    { offset: '0%', color: '#0A0A0A' },
    { offset: '100%', color: '#4A4A45' },
  ],

  // Status (compliant / pending / assessing / action)
  compliant: { bg: '#D7E8DA', fg: '#1E3B25' }, // 9.63:1
  pending: { bg: '#F5E9C8', fg: '#4A3B16' }, // 9.01:1
  assessing: { bg: '#E5E4DF', fg: '#3A3A36' }, // 8.97:1
  action: { bg: '#F8D7D7', fg: '#4A1C1C' }, // 10.65:1

  // Structural status aliases
  success: '#1E3B25',
  successInk: '#1E3B25',
  successBg: '#D7E8DA',

  danger: '#4A1C1C',
  dangerInk: '#4A1C1C',
  dangerBg: '#F8D7D7',

  review: '#4A3B16',
  reviewInk: '#4A3B16',
  reviewBg: '#F5E9C8',

  neutral: '#575752',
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

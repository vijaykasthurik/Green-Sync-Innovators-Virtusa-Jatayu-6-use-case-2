// Cobalt Glacier design tokens — single source of truth for TS/JS consumers (charts, 3D scene, SVG overlays).
// Mirrors the CSS custom properties in src/styles.css and Tailwind theme in tailwind.config.ts.

export const PALETTE = {
  // 2.1 Base
  bg: '#FFFFFF',
  surface: '#FFFFFF',
  surfaceSubtle: '#F5F8FF',
  ink900: '#0B1B3F',
  ink700: '#334155',
  ink500: '#64748B',
  ink300: '#CBD5E1',
  line: '#E2E8F0',
  lineStrong: '#CBD5E1',

  // 2.2 Brand
  brand700: '#1D4ED8',
  brand600: '#2563EB',
  brand500: '#3B82F6',
  brand100: '#DBEAFE',
  brand50: '#EFF6FF',
  cyan500: '#06B6D4',
  cyan100: '#CFFAFE',
  brandGsi: '#166534',

  gradientStops: [
    { offset: '0%', color: '#1D4ED8' },
    { offset: '50%', color: '#3B82F6' },
    { offset: '100%', color: '#06B6D4' },
  ],

  // 2.4 Status (WCAG AA ink shades + base colours + soft backgrounds)
  success: '#059669',
  successInk: '#047857',
  successBg: '#ECFDF5',

  danger: '#E11D48',
  dangerInk: '#BE123C',
  dangerBg: '#FFF1F2',

  review: '#D97706',
  reviewInk: '#B45309',
  reviewBg: '#FFFBEB',

  neutral: '#64748B',
  neutralInk: '#475569',
  neutralBg: '#F1F5F9',

  info: '#0891B2',
  infoInk: '#0E7490',
  infoBg: '#ECFEFF',

  // 2.5 Page inspector routes
  inspector: {
    nativeStroke: '#059669',
    nativeFillHover: 'rgba(5, 150, 105, 0.14)',
    ocrStroke: '#E11D48',
    ocrFillHover: 'rgba(225, 29, 72, 0.14)',
    tableStroke: '#2563EB',
    clauseStroke: '#06B6D4',
    clauseFill: 'rgba(6, 182, 212, 0.06)',
    evidenceStroke: '#2563EB',
    evidenceFill: 'rgba(37, 99, 235, 0.10)',
  },

  // 2.6 Charts
  charts: {
    categorical: ['#2563EB', '#06B6D4', '#0B1B3F', '#60A5FA', '#0891B2', '#94A3B8'],
    gridline: '#EEF2F7',
    pointStroke: '#2563EB',
    hoverLine: '#0B1B3F',
    verifiedLine: '#059669',
  },

  // 2.7 3D scene
  scene3d: {
    lattice: ['#3B82F6', '#06B6D4'] as const,
    pipelineStart: '#1D4ED8',
    pipelineEnd: '#06B6D4',
    disputed: '#D97706',
    failed: '#E11D48',
    reading: '#3B82F6',
    native: '#059669',
    ocr: '#E11D48',
    keyLight: '#FFFFFF',
    fillLight: '#DBEAFE',
    fog: '#FFFFFF',
  },
} as const;

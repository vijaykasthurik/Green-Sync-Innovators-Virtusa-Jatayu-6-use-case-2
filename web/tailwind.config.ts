import type { Config } from 'tailwindcss';

// VINCARA OS instrument design tokens — mirrored from src/styles.css and src/theme/palette.ts.
// Default palette/fonts/shadows are NOT extended for colours; only approved tokens are exposed.
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    colors: {
      // Values and their measured ratios are in src/theme/palette.ts. Names date from the ivory and pine theme.
      transparent: 'transparent',
      current: 'currentColor',
      white: '#FFFFFF',
      black: '#343A40', // charcoal: text
      pine: '#1F2E4A', // deep navy: headings, action, focus

      ivory: { light: '#F8F9FA', medium: '#F8F9FA', dark: '#CED4DA' },
      yellow: '#CED4DA', // accent, never a button
      foam: '#889098', // lines and control edges; as text it is pale, see textColor below

      // Ink scale (text, and dark surfaces)
      ink: {
        DEFAULT: '#1F2E4A',
        2: '#343A40',
        3: '#6C747C', // quiet text on #F8F9FA and white only
        900: '#1F2E4A',
        800: '#1F2E4A',
        700: '#343A40',
        600: '#889098',
        500: '#889098',
        300: '#889098',
      },

      // Structural aliases used across scenes
      hair: '#889098',
      line: { DEFAULT: '#889098', strong: '#889098' },
      paper: '#FFFFFF',
      bg: '#F8F9FA',
      surface: { DEFAULT: '#FFFFFF', subtle: '#F8F9FA' },
      mist: '#F8F9FA',

      cyan: { 100: '#CED4DA', 500: '#343A40' },

      // Status chips and banners: always on their own light background.
      compliant: { bg: '#EDF3F0', fg: '#1B6B45', dot: '#1B6B45' },
      pending: { bg: '#F6F2EB', fg: '#8A5A05', dot: '#8A5A05' },
      assessing: { bg: '#EFEFF0', fg: '#343A40', dot: '#343A40' },
      action: { bg: '#F8EEEE', fg: '#A32D2D', dot: '#A32D2D' },

      // Bare marks: these switch to the lighter shades under .on-dark (src/styles.css).
      ok: 'rgb(var(--mark-ok) / <alpha-value>)',
      bad: 'rgb(var(--mark-bad) / <alpha-value>)',
      warn: 'rgb(var(--mark-warn) / <alpha-value>)',
      idle: 'rgb(var(--mark-idle) / <alpha-value>)',
      info: 'rgb(var(--mark-idle) / <alpha-value>)',

      'ok-ink': '#1B6B45',
      'bad-ink': '#A32D2D',
      'warn-ink': '#8A5A05',
      'idle-ink': '#343A40',
      'info-ink': '#343A40',

      'ok-bg': '#EDF3F0',
      'bad-bg': '#F8EEEE',
      'warn-bg': '#F6F2EB',
      'idle-bg': '#EFEFF0',
      'info-bg': '#EFEFF0',

      'ok-border': '#1B6B45',
      'bad-border': '#A32D2D',
      'warn-border': '#8A5A05',
      'idle-border': '#889098',
      'info-border': '#889098',
    },
    fontFamily: {
      display: ['"Cabinet Grotesk"', 'Switzer', 'ui-sans-serif', 'system-ui', 'sans-serif'],
      sans: ['Switzer', 'ui-sans-serif', 'system-ui', '-apple-system', 'sans-serif'],
      mono: ['"JetBrains Mono"', 'ui-monospace', '"SF Mono"', 'Menlo', 'monospace'],
    },
    fontSize: {
      '2xs': ['11px', { lineHeight: '1.2', letterSpacing: '0.14em' }],
      xs: ['12px', { lineHeight: '1.45', letterSpacing: '0.01em' }],
      sm: ['13.5px', { lineHeight: '1.5' }],
      base: ['15px', { lineHeight: '1.6' }],
      lg: ['18px', { lineHeight: '1.35', letterSpacing: '-0.006em' }],
      xl: ['23px', { lineHeight: '1.25', letterSpacing: '-0.012em' }],
      '2xl': ['30px', { lineHeight: '1.15', letterSpacing: '-0.018em' }],
      '3xl': ['40px', { lineHeight: '1.08', letterSpacing: '-0.022em' }],
      display: ['56px', { lineHeight: '1.02', letterSpacing: '-0.03em' }],
    },
    borderRadius: {
      none: '0px',
      sm: '6px',
      md: '10px',
      lg: '16px',
      panel: '16px',
      card: '10px',
      chip: '6px',
      full: '9999px',
      pill: '999px',
    },
    boxShadow: {
      none: 'none',
      1: '0 1px 2px rgba(10,10,10,.04), 0 1px 1px rgba(10,10,10,.03)',
      2: '0 2px 8px rgba(10,10,10,.05), 0 1px 2px rgba(10,10,10,.04)',
      3: '0 8px 28px rgba(10,10,10,.07), 0 2px 6px rgba(10,10,10,.04)',
      glass: '0 2px 8px rgba(10,10,10,.05), 0 1px 2px rgba(10,10,10,.04)',
      card: '0 1px 2px rgba(10,10,10,.04), 0 1px 1px rgba(10,10,10,.03)',
      lift: '0 8px 28px rgba(10,10,10,.07), 0 2px 6px rgba(10,10,10,.04)',
      focus: '0 0 0 2px #1F2E4A',
    },
    extend: {
      // #889098 reaches only 4.19:1 on navy, so text named foam (dark surfaces only) is the pale grey, 9.08:1.
      textColor: { foam: '#CED4DA' },
      transitionTimingFunction: {
        studio: 'cubic-bezier(.16,1,.3,1)',
        'e-out': 'cubic-bezier(.16,1,.3,1)',
        'e-inout': 'cubic-bezier(.65,0,.35,1)',
        'e-in': 'cubic-bezier(.4,0,1,1)',
      },
    },
  },
  plugins: [],
} satisfies Config;

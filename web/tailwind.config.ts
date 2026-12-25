import type { Config } from 'tailwindcss';

// VINCARA OS instrument design tokens — mirrored from src/styles.css and src/theme/palette.ts.
// Default palette/fonts/shadows are NOT extended for colours; only approved tokens are exposed.
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    colors: {
      transparent: 'transparent',
      current: 'currentColor',
      white: '#FFFFFF',
      black: '#14140F', // 17.67:1 on #FAFAF7
      pine: '#1E3B25', // action and focus | #FAFAF7 on it 11.76:1

      // Approved core palette
      ivory: {
        light: '#FAFAF7', // #14140F on #FAFAF7 = 17.67:1
        medium: '#F0F0EB', // #14140F on #F0F0EB = 16.16:1
        dark: '#E5E4DF', // #14140F on #E5E4DF = 14.51:1
      },
      yellow: '#EBDBBC', // accent, never a button | #14140F on #EBDBBC = 13.54:1
      foam: '#90908A', // hairlines and control borders 3.07:1 on #FAFAF7 | muted text on dark 6.17:1

      // Ink scale (dark surfaces + light text aliases)
      ink: {
        DEFAULT: '#14140F',
        2: '#3A3A36', // 10.92:1 on #FAFAF7
        3: '#5F5F57', // 6.16:1 on #FAFAF7, 5.63:1 on #F0F0EB, 5.06:1 on #E5E4DF
        900: '#0A0A0A',
        800: '#141413',
        700: '#1F1F1D',
        600: '#2E2E2B',
        500: '#4A4A45',
        300: '#90908A',
      },

      // Structural aliases used across existing 13 scenes
      hair: '#90908A',
      line: { DEFAULT: '#90908A', strong: '#90908A' },
      paper: '#FFFFFF',
      bg: '#FAFAF7',
      surface: { DEFAULT: '#FFFFFF', subtle: '#F0F0EB' },
      mist: '#F0F0EB',

      cyan: {
        100: '#E5E4DF',
        500: '#3A3A36',
      },

      // Status tokens (chip bg/fg pairs unchanged; dedicated saturated dot tokens for 8px markers)
      compliant: { bg: '#D7E8DA', fg: '#1E3B25', dot: '#1E7A47' }, // fg 9.63:1, dot 5.11:1 hue 147
      pending: { bg: '#F5E9C8', fg: '#4A3B16', dot: '#9A6B00' }, // fg 9.01:1, dot 4.49:1 hue 42
      assessing: { bg: '#E5E4DF', fg: '#3A3A36', dot: '#5F5F57' }, // fg 8.97:1, dot 6.16:1 grey
      action: { bg: '#F8D7D7', fg: '#4A1C1C', dot: '#B3261E' }, // fg 10.65:1, dot 6.25:1 hue 3

      // Existing scene status dot aliases mapped to the 4 dedicated dot tokens
      ok: '#1E7A47',
      bad: '#B3261E',
      warn: '#9A6B00',
      idle: '#5F5F57',
      info: '#3A3A36',

      'ok-ink': '#1E3B25',
      'bad-ink': '#4A1C1C',
      'warn-ink': '#4A3B16',
      'idle-ink': '#3A3A36',
      'info-ink': '#3A3A36',

      'ok-bg': '#D7E8DA',
      'bad-bg': '#F8D7D7',
      'warn-bg': '#F5E9C8',
      'idle-bg': '#E5E4DF',
      'info-bg': '#E5E4DF',

      'ok-border': '#9CC2A3',
      'bad-border': '#DFAAAA',
      'warn-border': '#D9C48E',
      'idle-border': '#90908A',
      'info-border': '#90908A',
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
      focus: '0 0 0 2px #1E3B25',
    },
    extend: {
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

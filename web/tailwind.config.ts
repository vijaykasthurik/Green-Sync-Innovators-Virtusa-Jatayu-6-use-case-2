import type { Config } from 'tailwindcss';

// Cobalt Glacier design tokens — white base, cobalt-to-cyan brand gradient, navy-tinted glass.
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        // 2.1 Base (ink-3 uses #526075 so small metadata text stays ≥ 4.5:1 WCAG AA on #F5F8FF)
        ink: {
          DEFAULT: '#0B1B3F',
          2: '#334155',
          3: '#526075',
          900: '#0B1B3F',
          700: '#334155',
          500: '#64748B',
          300: '#CBD5E1',
        },
        hair: '#E2E8F0',
        line: { DEFAULT: '#E2E8F0', strong: '#CBD5E1' },
        paper: '#FFFFFF',
        bg: '#FFFFFF',
        surface: { DEFAULT: '#FFFFFF', subtle: '#F5F8FF' },
        mist: '#F5F8FF',

        // 2.2 Brand
        brand: {
          50: '#EFF6FF',
          100: '#DBEAFE',
          500: '#3B82F6',
          600: '#2563EB',
          700: '#1D4ED8',
          gsi: '#166534',
        },
        cyan: {
          100: '#CFFAFE',
          500: '#06B6D4',
        },
        // Legacy gradient stop aliases mapped to Cobalt Glacier
        g1: '#1D4ED8',
        g2: '#2563EB',
        g3: '#3B82F6',
        g4: '#06B6D4',

        // 2.4 Status
        ok: '#059669',
        bad: '#E11D48',
        warn: '#D97706',
        idle: '#64748B',
        info: '#0891B2',

        'ok-ink': '#047857',
        'bad-ink': '#BE123C',
        'warn-ink': '#B45309',
        'idle-ink': '#475569',
        'info-ink': '#0E7490',

        'ok-bg': '#ECFDF5',
        'bad-bg': '#FFF1F2',
        'warn-bg': '#FFFBEB',
        'idle-bg': '#F1F5F9',
        'info-bg': '#ECFEFF',

        'ok-border': '#A7F3D0',
        'bad-border': '#FECDD3',
        'warn-border': '#FDE68A',
        'idle-border': '#E2E8F0',
        'info-border': '#A5F3FC',
      },
      fontFamily: {
        sans: ['Jost', 'ui-sans-serif', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'monospace'],
      },
      fontSize: {
        '2xs': ['12px', { lineHeight: '1.5' }],
        xs: ['12px', { lineHeight: '1.5' }],
        sm: ['14px', { lineHeight: '1.5' }],
        base: ['16px', { lineHeight: '1.5' }],
        lg: ['20px', { lineHeight: '1.35' }],
        xl: ['28px', { lineHeight: '1.2', letterSpacing: '-0.02em' }],
        '2xl': ['40px', { lineHeight: '1.15', letterSpacing: '-0.02em' }],
        '3xl': ['56px', { lineHeight: '1.05', letterSpacing: '-0.02em' }],
      },
      borderRadius: { panel: '20px', card: '14px', chip: '10px' },
      boxShadow: {
        glass: 'inset 0 1px 0 rgba(255,255,255,.9), 0 10px 40px -12px rgba(11,27,63,.14)',
        card: '0 1px 2px rgba(11,27,63,.04), 0 8px 24px -16px rgba(11,27,63,.14)',
        lift: 'inset 0 1px 0 rgba(255,255,255,1), 0 16px 48px -14px rgba(11,27,63,.20)',
        focus: '0 0 0 4px rgba(59,130,246,.25)',
      },
      transitionTimingFunction: { studio: 'cubic-bezier(.2,.8,.2,1)' },
    },
  },
  plugins: [],
} satisfies Config;

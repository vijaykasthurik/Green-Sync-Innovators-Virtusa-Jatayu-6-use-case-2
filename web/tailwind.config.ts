import type { Config } from 'tailwindcss';

// Studio design tokens — WORKORDER_ui_studio §2. White base, one signature gradient for accents.
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        ink: { DEFAULT: '#0A0A0F', 2: '#5B5F6B', 3: '#6B7080' }, // ink-3 ≥ 4.5:1 on white and mist
        hair: '#ECEDF1',
        paper: '#FFFFFF',
        mist: '#F7F7FA',
        ok: '#10B981',
        bad: '#EF4444',
        warn: '#F59E0B',
        // AA text shades of the status colours (status colours stay for fills, borders, icons)
        'ok-ink': '#047857',
        'bad-ink': '#B91C1C',
        'warn-ink': '#B45309',
        idle: '#94A3B8',
        info: '#3B82F6',
        g1: '#4F46E5',
        g2: '#7C3AED',
        g3: '#DB2777',
        g4: '#F59E0B',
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
        glass: 'inset 0 1px 0 rgba(255,255,255,.9), 0 10px 40px -12px rgba(30,27,75,.18)',
        card: '0 1px 2px rgba(10,10,15,.04), 0 8px 24px -16px rgba(30,27,75,.16)',
        lift: 'inset 0 1px 0 rgba(255,255,255,1), 0 16px 48px -14px rgba(30,27,75,.24)',
      },
      transitionTimingFunction: { studio: 'cubic-bezier(.2,.8,.2,1)' },
    },
  },
  plugins: [],
} satisfies Config;

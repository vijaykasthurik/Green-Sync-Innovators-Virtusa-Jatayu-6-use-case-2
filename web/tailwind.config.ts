import type { Config } from 'tailwindcss';

// Design tokens — work order §4.1. White everywhere, no dark mode.
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  darkMode: ['class', '[data-never-dark]'],
  theme: {
    extend: {
      colors: {
        bg: '#FFFFFF',
        subtle: '#F7F8FA',
        line: '#E5E7EB',
        ink: { 900: '#0F172A', 700: '#1F2937', 500: '#64748B' },
        accent: { DEFAULT: '#1E40AF', soft: '#EFF4FF', hover: '#1D3A9E' },
        success: { DEFAULT: '#15803D', bg: '#F0FDF4' },
        danger: { DEFAULT: '#B91C1C', bg: '#FEF2F2' },
        review: { DEFAULT: '#B45309', bg: '#FFFBEB' },
        neutral: { DEFAULT: '#64748B', bg: '#F1F5F9' },
      },
      fontFamily: {
        sans: ['"Inter Variable"', 'Inter', 'system-ui', 'sans-serif'],
        mono: ['ui-monospace', 'SFMono-Regular', 'Consolas', 'monospace'],
      },
      fontSize: {
        xs: ['13px', { lineHeight: '1.5' }],
        sm: ['13px', { lineHeight: '1.5' }],
        base: ['15px', { lineHeight: '1.5' }],
        lg: ['18px', { lineHeight: '1.45' }],
        xl: ['24px', { lineHeight: '1.3' }],
        '2xl': ['32px', { lineHeight: '1.2' }],
      },
      borderRadius: { card: '14px' },
      boxShadow: {
        card: '0 1px 3px rgba(15,23,42,.06)',
        pop: '0 8px 30px rgba(15,23,42,.12)',
      },
      maxWidth: { content: '1200px' },
      width: { sidebar: '248px' },
      keyframes: {
        scan: { '0%': { transform: 'translateY(-100%)' }, '100%': { transform: 'translateY(100%)' } },
        shimmer: {
          '0%': { backgroundPosition: '-200% 0' },
          '100%': { backgroundPosition: '200% 0' },
        },
        glow: {
          '0%,100%': { boxShadow: '0 0 0 0 rgba(30,64,175,0.25)' },
          '50%': { boxShadow: '0 0 0 6px rgba(30,64,175,0)' },
        },
      },
      animation: {
        scan: 'scan 1.4s ease-in-out infinite',
        shimmer: 'shimmer 2.2s linear infinite',
        glow: 'glow 2s ease-out infinite',
      },
    },
  },
  plugins: [],
} satisfies Config;

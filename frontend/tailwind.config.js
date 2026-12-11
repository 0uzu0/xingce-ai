/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{vue,js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        brand: {
          DEFAULT: '#2563EB',
          light: '#EFF6FF',
          dark: '#1D4ED8',
        },
        ink: '#1E293B',
        muted: '#64748B',
        canvas: '#F5F7FB',
        success: '#16A34A',
        warning: '#F59E0B',
        error: '#EF4444',
        border: '#E2E8F0',
      },
      borderRadius: {
        lg: '14px', // large cards (--radius-lg)
        DEFAULT: '10px', // normal cards (--radius)
        sm: '8px', // inputs & buttons (--radius-sm)
      },
      boxShadow: {
        card: '0 1px 3px rgba(0,0,0,.08), 0 1px 2px rgba(0,0,0,.04)',
      },
    },
  },
  plugins: [],
}

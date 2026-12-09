/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      fontFamily: {
        sans: ["Pretendard", "Malgun Gothic", "Apple SD Gothic Neo", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "Consolas", "monospace"],
      },
      keyframes: {
        pulsering: {
          "0%": { boxShadow: "0 0 0 0 rgba(56,189,248,0.55)" },
          "70%": { boxShadow: "0 0 0 12px rgba(56,189,248,0)" },
          "100%": { boxShadow: "0 0 0 0 rgba(56,189,248,0)" },
        },
      },
      animation: { pulsering: "pulsering 1.6s ease-out infinite" },
    },
  },
  plugins: [],
};

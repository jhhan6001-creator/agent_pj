/** @type {import('tailwindcss').Config} */
// v0.7 (v0.63 계승): Monochrome Dark 디자인 토큰
//   ink-950 #09090B 앱 배경 · ink-900 #0E0E11 사이드바 · ink-850 #141417 카드 · line #242429 1px 보더
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        ink: { 950: "#09090B", 900: "#0E0E11", 850: "#141417", 800: "#1A1A1E", 700: "#202025" },
        line: { DEFAULT: "#242429", strong: "#2E2E34" },
      },
      fontFamily: {
        sans: ["Pretendard", "Malgun Gothic", "Apple SD Gothic Neo", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "Consolas", "monospace"],
      },
      keyframes: {
        pulsering: {
          "0%": { boxShadow: "0 0 0 0 rgba(228,228,231,0.25)" },
          "70%": { boxShadow: "0 0 0 8px rgba(228,228,231,0)" },
          "100%": { boxShadow: "0 0 0 0 rgba(228,228,231,0)" },
        },
      },
      animation: { pulsering: "pulsering 1.8s ease-out infinite" },
    },
  },
  plugins: [],
};

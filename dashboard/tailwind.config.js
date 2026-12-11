/** @type {import('tailwindcss').Config} */
// v0.85: 한글 가독성 — 13px 미만 금지. html font-size 15px(기본) / 17px(크게) 기준 rem 스케일
//   xs 13px · sm 14px · base 15px · lg 16px · xl 18px · 2xl 22px · 3xl 30px (기본 기준)
// v0.8 (B안 Monochrome Dark · Anti-Slop v2): 둥근 카드 금지 → 1px 헤어라인 직각 분할
//   ink-950 #09090B 앱 배경 · ink-900 #0E0E11 사이드바/인스펙터 · ink-850 #141417 패널 · line #1F1F23 헤어라인
//   line-inspect #242429 인스펙터 경계 · 상태색: 완료 #E4E4E7 · 진행 #3B82F6 · 반려 #EF4444 · 대기 #27272A
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        ink: { 950: "#09090B", 900: "#0E0E11", 850: "#141417", 800: "#1A1A1E", 700: "#202025" },
        line: { DEFAULT: "#1F1F23", strong: "#2E2E34", inspect: "#242429" },
        seg: { done: "#E4E4E7", run: "#3B82F6", bad: "#EF4444", todo: "#27272A" },
      },
      fontSize: {
        xs: ["0.8667rem", { lineHeight: "1.3rem" }],
        sm: ["0.9333rem", { lineHeight: "1.45rem" }],
        base: ["1rem", { lineHeight: "1.6rem" }],
        lg: ["1.0667rem", { lineHeight: "1.6rem" }],
        xl: ["1.2rem", { lineHeight: "1.7rem" }],
        "2xl": ["1.4667rem", { lineHeight: "1.9rem" }],
        "3xl": ["2rem", { lineHeight: "2.3rem" }],
      },
      fontFamily: {
        sans: ["Pretendard", "Malgun Gothic", "Apple SD Gothic Neo", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "Consolas", "monospace"],
      },
      keyframes: {
        subtle: { "0%,100%": { opacity: "1" }, "50%": { opacity: "0.55" } },
        slidein: { "0%": { transform: "translateX(24px)", opacity: "0" }, "100%": { transform: "translateX(0)", opacity: "1" } },
        pulsering: {
          "0%": { boxShadow: "0 0 0 0 rgba(228,228,231,0.25)" },
          "70%": { boxShadow: "0 0 0 8px rgba(228,228,231,0)" },
          "100%": { boxShadow: "0 0 0 0 rgba(228,228,231,0)" },
        },
      },
      animation: { pulsering: "pulsering 1.8s ease-out infinite", subtle: "subtle 1.6s ease-in-out infinite",
                   slidein: "slidein 160ms ease-out" },
    },
  },
  plugins: [],
};

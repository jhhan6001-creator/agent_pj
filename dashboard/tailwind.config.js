import tokens from "./rdax-theme.json";

/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      ...tokens.theme.extend,
      colors: {
        ...tokens.theme.extend.colors,
        seg: { done: "#E4E4E7", run: "#73B956", bad: "#E94F45", todo: "#27272A" },
        brand: { DEFAULT: "#01B2BA", dark: "#007C83", navy: "#211554", red: "#E94F45", green: "#73B956" },
        st: { connected: "#01B2BA", working: "#73B956", attention: "#E94F45", disconnected: "#71717A" },
        // 정상·연결 = 브랜드 Teal (기존 emerald 클래스가 그대로 Teal 계열로 그려진다)
        emerald: { 50: "#E6F9FA", 100: "#C2F0F2", 200: "#8EE2E6", 300: "#5CD3D8", 400: "#2CC3CA", 500: "#01B2BA",
                   600: "#019AA1", 700: "#007C83", 800: "#065F64", 900: "#08494D", 950: "#042B2E" },
      },
      fontSize: {
        ...tokens.theme.extend.fontSize,
        // 1.5.1 가독성(R1): 보조 13→14px, 본문 14→15px. 기본 15px 기준이며 글자 크기 "크게"(17px)도 같은 비율로 커진다
        xs: ["0.9333rem", { lineHeight: "1.4rem" }],
        sm: ["1rem", { lineHeight: "1.6rem" }],
        base: ["1.0667rem", { lineHeight: "1.65rem" }],
        lg: ["1.1333rem", { lineHeight: "1.7rem" }],
        xl: ["1.2667rem", { lineHeight: "1.8rem" }],
        "2xl": ["1.4667rem", { lineHeight: "1.95rem" }],
        "3xl": ["2rem", { lineHeight: "2.3rem" }],
      },
      fontFamily: {
        sans: ["Pretendard Variable", "Pretendard", "Malgun Gothic", "Apple SD Gothic Neo", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono Variable", "JetBrains Mono", "Consolas", "monospace"],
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

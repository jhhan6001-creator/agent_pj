import tokens from "./rdax-theme.json";

/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  // 1.14.0: 터치 기기에서 hover: 가 눌린 뒤 남아 "선택된 것처럼" 보이지 않게 (hover 가능한 포인터에서만)
  future: { hoverOnlyWhenSupported: true },
  theme: {
    extend: {
      ...tokens.theme.extend,
      colors: {
        ...tokens.theme.extend.colors,
        seg: { done: "#E4E4E7", run: "#73B956", bad: "#E94F45", todo: "#27272A" },
        brand: { DEFAULT: "#01B2BA", dark: "#007C83", navy: "#211554", red: "#E94F45", green: "#73B956", ink: "#7CEAEF" },
        st: { connected: "#01B2BA", working: "#73B956", attention: "#E94F45", disconnected: "#71717A" },
        // 1.14.0 의미 토큰 — 컴포넌트는 hex 대신 이 이름을 쓴다. design-tokens.css 의 --color-* 도 여기서 읽는다(원본 한 곳).
        //  대비(실측, ink-950 #08090a / ink-850 #15161c 배경): fg 15.4/14.0 · fg-muted 7.8/7.0 · fg-subtle 6.7/6.1 · ok 7.7/6.9
        //  run 8.4/7.6 · warn 9.3/8.4 · danger 5.4/4.9 · personal 7.3/6.6 · line-control 4.0/3.7 (입력 경계 3:1 이상)
        // 1.16.0 텍스트 4단(차가운 슬레이트) — 대비(실측, 캔버스 #07090F / 표면1 #101420 / 표면3 #1D2438):
        //  strong 19.0/17.6/14.7 · DEFAULT 16.2/14.9/12.5 · muted 9.2/8.5/7.1 · subtle 6.8/6.2/5.2 (본문 4.5:1 이상)
        fg: { DEFAULT: "#E2E8F0", strong: "#F8FAFC", muted: "#A7B1C2", subtle: "#8C97AA" },
        ok: "#01B2BA", run: "#73B956", warn: "#F59E0B", danger: "#E94F45", personal: "#A78BFA",
        press: "#1A2032",
        "line-control": "#6B7080",
        // 1.16.0 그라데이션 하이엔드 포인트(장식 전용, 글자색으로 쓰지 않는다)
        "brand-bright": "#22D3EE",
        // 정상·연결 = 브랜드 Teal (기존 emerald 클래스가 그대로 Teal 계열로 그려진다)
        emerald: { 50: "#E6F9FA", 100: "#C2F0F2", 200: "#8EE2E6", 300: "#5CD3D8", 400: "#2CC3CA", 500: "#01B2BA",
                   600: "#019AA1", 700: "#007C83", 800: "#065F64", 900: "#08494D", 950: "#042B2E" },
      },
      fontSize: {
        ...tokens.theme.extend.fontSize,
        // 1.16.0 한글 6단 타이포 (기본 15px 기준 rem — 글자 「크게」 17px 에서도 비율 유지)
        //  L1 페이지 28 Bold · L2 구역 19 Bold · L3 카드 · 대메뉴 15.5 SemiBold · L4 본문 15 · 하위 목록 14 · L5 묶음 13 SemiBold 자간 · L6 숫자 Mono
        t1: ["1.8667rem", { lineHeight: "1.25", letterSpacing: "-0.03em", fontWeight: "700" }],
        t2: ["1.2667rem", { lineHeight: "1.35", letterSpacing: "-0.02em", fontWeight: "700" }],
        t3: ["1.0333rem", { lineHeight: "1.45", letterSpacing: "-0.01em", fontWeight: "600" }],
        t4: ["1rem", { lineHeight: "1.65" }],
        "t4-sub": ["0.9333rem", { lineHeight: "1.5" }],
        t5: ["0.8667rem", { lineHeight: "1.3", letterSpacing: "0.06em", fontWeight: "600" }],
        "t6-kpi": ["2.2667rem", { lineHeight: "1.1", letterSpacing: "-0.02em", fontWeight: "700" }],
        // 1.5.1 가독성(R1): 보조 13→14px, 본문 14→15px. 기본 15px 기준이며 글자 크기 "크게"(17px)도 같은 비율로 커진다
        xs: ["0.9333rem", { lineHeight: "1.4rem" }],
        // Platform 1.23.0: 한글 최소 크기 토큰 — 보조 13px, 메타·배지 12px (고정 9~11px 대체, rem이라 큰 글씨 모드에 비례)
        aux: ["0.8667rem", { lineHeight: "1.5" }],
        meta: ["0.8rem", { lineHeight: "1.45" }],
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
      // 1.14.0 모션 토큰 (index.css --dur-* 와 같은 값) — 사용 빈도와 이동 거리로 정한다
      // 1.16.0: tap 140 · state 220 · enter 280 · fill 650 (UI_UX_DESIGN_OVERHAUL_PROMPT 2.4)
      // 1.23.0: 지시서 모션 기준 — press 90 · hover 140 · tab 180 · expand 220 · modal 240 · drawer 270 · done 500
      transitionDuration: { fast: "150ms", menu: "180ms", panel: "270ms", tap: "90ms", state: "220ms", enter: "280ms", fill: "650ms",
        press: "90ms", hover: "140ms", tab: "180ms", expand: "220ms", modal: "240ms", drawer: "270ms", done: "500ms" },
      transitionTimingFunction: { out: "cubic-bezier(0.16, 1, 0.3, 1)", "out-soft": "cubic-bezier(0.2, 0, 0, 1)", tap: "cubic-bezier(0.22, 1, 0.36, 1)" },
      animation: { pulsering: "pulsering 1.8s ease-out infinite", subtle: "subtle 1.6s ease-in-out infinite",
                   slidein: "slidein 160ms ease-out" },
    },
  },
  plugins: [],
};

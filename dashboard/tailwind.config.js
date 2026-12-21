import tokens from "./rdax-theme.json";

// 4.12.1 (ADR 041): 색은 design-tokens.css 의 테마 변수(--c-*)에서 읽는다. bg-surface/80 같은 투명도 클래스가 그대로 동작한다
const v = (name) => `rgb(var(--c-${name}) / <alpha-value>)`;

/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  // 테마는 <html data-theme>. dark: 변형은 지금 0곳이라 남겨 두기만 한다(새로 쓰지 않는다, design-lint L16)
  darkMode: ["selector", '[data-theme="dark"]'],
  // 1.14.0: 터치 기기에서 hover: 가 눌린 뒤 남아 "선택된 것처럼" 보이지 않게 (hover 가능한 포인터에서만)
  future: { hoverOnlyWhenSupported: true },
  theme: {
    extend: {
      ...tokens.theme.extend,
      colors: {
        ...tokens.theme.extend.colors,
        // ---- 4.12.1 의미 토큰 (계획안 5.4). 값은 테마마다 design-tokens.css 에 있다
        canvas: v("canvas"), sidebar: v("sidebar"),
        surface: { DEFAULT: v("surface"), subtle: v("surface-subtle"), sunken: v("surface-sunken"),
                   raised: v("surface-raised"), hover: v("surface-hover"), press: v("surface-press") },
        "line-control": v("line-control"),
        //  대비: 어두운 판은 1.16.0 실측 그대로, 밝은 판은 계획안 17.4(fg-strong 17.7 · fg 13.7 · fg-muted 6.0 · fg-subtle 5.25 on #FFFFFF)
        fg: { DEFAULT: v("fg"), strong: v("fg-strong"), secondary: v("fg-secondary"), muted: v("fg-muted"),
              subtle: v("fg-subtle"), disabled: v("fg-disabled"), "on-accent": v("fg-on-accent") },
        accent: { DEFAULT: v("accent"), strong: v("accent-strong"), icon: v("accent-icon"), line: v("accent-line"),
                  solid: v("accent-solid"), "solid-hover": v("accent-solid-hover"), soft: v("accent-soft"),
                  softer: v("accent-softer"), led: v("accent-led") },
        // 상태: 글자(DEFAULT) · 아이콘 · 빛(led) · 옅은 바탕(tint). bg-ok · text-warn 은 DEFAULT 를 읽는다
        ok: { DEFAULT: v("ok"), icon: v("ok-icon"), led: v("ok-led"), tint: v("ok-tint") },
        run: { DEFAULT: v("run"), icon: v("run-icon"), led: v("run-led"), tint: v("run-tint") },
        warn: { DEFAULT: v("warn"), icon: v("warn-icon"), led: v("warn-led"), tint: v("warn-tint") },
        danger: { DEFAULT: v("danger"), icon: v("danger-icon"), led: v("danger-led"), tint: v("danger-tint") },
        personal: { DEFAULT: v("personal"), icon: v("personal-icon"), led: v("personal-led"), tint: v("personal-tint") },
        lead: { DEFAULT: v("lead"), line: v("lead-line"), tint: v("lead-tint") }, // 팀장 의견 표시(계획안 5.3 끝)
        overlay: v("overlay"), scrim: v("scrim"), focus: v("focus"),
        brand: { DEFAULT: v("brand"), dark: "#007C83", navy: "#211554", red: "#E94F45", green: "#73B956", ink: v("accent") },
        // ---- 이행 기간에만 남김(PR-7에서 삭제): ink · zinc(slate 재정의) · emerald(청록 재정의) · brand.ink · brand-bright · st · seg · press
        seg: { done: "#E4E4E7", run: "#73B956", bad: "#E94F45", todo: "#27272A" },
        st: { connected: "#01B2BA", working: "#73B956", attention: "#E94F45", disconnected: "#71717A" },
        press: "#1A2032",
        // 1.16.0 그라데이션 하이엔드 포인트(장식 전용, 글자색으로 쓰지 않는다)
        "brand-bright": "#22D3EE",
        // 정상·연결 = 브랜드 Teal (기존 emerald 클래스가 그대로 Teal 계열로 그려진다)
        emerald: { 50: "#E6F9FA", 100: "#C2F0F2", 200: "#8EE2E6", 300: "#5CD3D8", 400: "#2CC3CA", 500: "#01B2BA",
                   600: "#019AA1", 700: "#007C83", 800: "#065F64", 900: "#08494D", 950: "#042B2E" },
      },
      // 높이(계획안 5.6): 새 이름 e1 ~ e4. 옛 surface · control · float 는 rdax-theme.json 에서 var(--shadow-*) 로 읽는다
      boxShadow: {
        ...tokens.theme.extend.boxShadow,
        e1: "var(--shadow-e1)", e2: "var(--shadow-e2)", e3: "var(--shadow-e3)", e4: "var(--shadow-e4)",
        "raised-pill": "var(--shadow-raised-pill)", inset: "var(--shadow-inset)", "glass-edge": "var(--glass-edge)",
      },
      // 층(계획안 5.6). 임의 z-[60] 등의 치환은 PR-4
      zIndex: { sticky: "10", sidebar: "20", dock: "40", fab: "50", scrim: "60", modal: "70", popover: "80", toast: "90" },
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

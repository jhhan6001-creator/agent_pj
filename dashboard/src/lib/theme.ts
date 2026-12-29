/**
 * 4.12.1 (ADR 041): 화면 테마(밝은 · 어두운) 고르기.
 * 첫 값은 index.html <head> 의 인라인 스크립트가 그리기 전에 정한다(깜빡임 방지). 여기서는 바꾸기만 한다.
 * 테마 차이는 CSS 변수와 [data-theme] 규칙으로만 낸다. 화면 코드는 테마에 따라 마크업을 나누지 않는다(design-lint L16).
 */
import { useEffect, useState } from "react";

export type Theme = "light" | "dark";
export const THEME_KEY = "rdax.theme";
/** 브라우저 상단 막대 색은 CSS 변수를 읽지 못해 값을 직접 둔다(design-lint L03 허용 목록). */
const THEME_COLOR: Record<Theme, string> = { light: "#F5F8FA", dark: "#09090B" };

export function currentTheme(): Theme {
  return document.documentElement.dataset.theme === "dark" ? "dark" : "light"; // 4.16.0 기본은 밝은 판
}

if (typeof window !== "undefined") window.addEventListener("storage", e => {
  if (e.key === THEME_KEY) applyTheme(e.newValue === "dark" ? "dark" : "light", false);
});

export function applyTheme(t: Theme, persist = true): void {
  const d = document.documentElement;
  d.dataset.theme = t;
  d.style.colorScheme = t;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", THEME_COLOR[t]);
  try { if (persist) localStorage.setItem(THEME_KEY, t); } catch { /* 저장 못 해도 이번 화면은 바뀐다 */ }
  window.dispatchEvent(new CustomEvent<Theme>("rdax:theme", { detail: t }));
}

/** AppShell 의 useFontSize 와 같은 모양: [지금 테마, 바꾸기]. 다른 곳에서 바꿔도 따라간다. */
export function useTheme(): [Theme, (t: Theme) => void] {
  const [theme, setTheme] = useState<Theme>(currentTheme);
  useEffect(() => {
    const on = (e: Event) => setTheme(((e as CustomEvent<Theme>).detail === "dark") ? "dark" : "light");
    window.addEventListener("rdax:theme", on);
    return () => window.removeEventListener("rdax:theme", on);
  }, []);
  return [theme, (t: Theme) => applyTheme(t)];
}

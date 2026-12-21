/**
 * 4.13.0 (계획안 7.1 (4) · MOTION_PLANS M-09 · M-10): 화면 밖 · 숨긴 탭에서 반복 빛(쓸기 선 · 테두리 광선)을 멈춘다.
 * IntersectionObserver 하나를 모듈 전역으로 두고, 관찰 요소에 data-offscreen 을 붙였다 뗀다(rootMargin 64px).
 * 탭이 숨으면 <html data-hidden> 으로 모든 반복 빛을 함께 멈춘다(CSS 가 animation-play-state 로 받는다).
 */
import { useCallback, useRef } from "react";

let io: IntersectionObserver | null = null;
const observer = (): IntersectionObserver | null => {
  if (typeof IntersectionObserver === "undefined") return null;
  if (!io) {
    io = new IntersectionObserver((entries) => {
      for (const e of entries) {
        const el = e.target as HTMLElement;
        if (e.isIntersecting) delete el.dataset.offscreen;
        else el.dataset.offscreen = "";
      }
    }, { rootMargin: "64px" });
  }
  return io;
};

if (typeof document !== "undefined") {
  const sync = () => {
    if (document.hidden) document.documentElement.dataset.hidden = "";
    else delete document.documentElement.dataset.hidden;
  };
  document.addEventListener("visibilitychange", sync);
}

/** 요소에 붙이는 ref 콜백. 붙으면 관찰을 시작하고 떨어지면 멈춘다. */
export function useOffscreenPause<T extends HTMLElement = HTMLElement>(): (el: T | null) => void {
  const prev = useRef<T | null>(null);
  return useCallback((el: T | null) => {
    const o = observer();
    if (prev.current && o) o.unobserve(prev.current);
    prev.current = el;
    if (el && o) o.observe(el);
  }, []);
}

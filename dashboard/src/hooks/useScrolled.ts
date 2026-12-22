/**
 * 4.13.0 (계획안 7.3 · 9.8): 상단 바는 스크롤이 0이면 바탕색, 내용이 밑으로 지나가면 유리(glass-thin) + 아래 선.
 * 스크롤 위치가 문턱(1px)을 넘나들 때만 다시 그린다.
 */
import { useEffect, useState } from "react";
import { pageScroll } from "../lib/viewState";

export function useScrolled(threshold = 1): boolean {
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    const on = () => setScrolled(pageScroll() > threshold);
    on();
    window.addEventListener("scroll", on, { passive: true, capture: true });
    return () => window.removeEventListener("scroll", on, { capture: true });
  }, [threshold]);
  return scrolled;
}

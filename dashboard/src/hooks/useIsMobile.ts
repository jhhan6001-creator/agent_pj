// v0.91: 768px 미만이면 모바일 전용 UI(하단 탭 바 · 바텀 시트 · 2줄 리스트)로 전환
import { useEffect, useState } from "react";

export const MOBILE_QUERY = "(max-width: 767px)";

const query = (q: string) => (typeof window !== "undefined" && window.matchMedia ? window.matchMedia(q) : null);

export function isMobileNow(): boolean {
  return query(MOBILE_QUERY)?.matches ?? false;
}

/** 4.30.0: 폭 조건 하나를 지켜본다(화면을 돌리거나 창을 줄이면 바로 바뀐다) */
export function useMedia(q: string): boolean {
  const [hit, setHit] = useState(() => query(q)?.matches ?? false);
  useEffect(() => {
    const mq = query(q);
    if (!mq) return;
    const on = () => setHit(mq.matches);
    on();
    mq.addEventListener?.("change", on);
    return () => mq.removeEventListener?.("change", on);
  }, [q]);
  return hit;
}

export function useIsMobile(): boolean {
  return useMedia(MOBILE_QUERY);
}

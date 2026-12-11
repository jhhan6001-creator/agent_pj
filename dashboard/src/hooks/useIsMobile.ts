// v0.91: 768px 미만이면 모바일 전용 UI(하단 탭 바 · 바텀 시트 · 2줄 리스트)로 전환
import { useEffect, useState } from "react";

export const MOBILE_QUERY = "(max-width: 767px)";

const query = () => (typeof window !== "undefined" && window.matchMedia ? window.matchMedia(MOBILE_QUERY) : null);

export function isMobileNow(): boolean {
  return query()?.matches ?? false;
}

export function useIsMobile(): boolean {
  const [mobile, setMobile] = useState(isMobileNow);
  useEffect(() => {
    const mq = query();
    if (!mq) return;
    const on = () => setMobile(mq.matches);
    on();
    mq.addEventListener?.("change", on);
    return () => mq.removeEventListener?.("change", on);
  }, []);
  return mobile;
}

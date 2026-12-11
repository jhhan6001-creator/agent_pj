// v0.91: 폰 화면을 다시 켜거나 다른 앱에서 돌아왔을 때(visibilitychange) · 네트워크가 돌아왔을 때(online)
//  - 끊긴 WebSocket 은 useEventStream 이 같은 이벤트로 즉시 다시 연결한다
//  - 여기서는 현재 화면 데이터(과제 · AI 작업 · 병목)를 소리 없이 다시 불러오고(Silent Refetch),
//    인증 세션이 살아 있는지 /api/health 로 확인한다 (만료면 상단 [재인증하기] 배너)
import { useEffect, useRef } from "react";

const MIN_GAP_MS = 4000; // 짧은 시간에 여러 번 돌아와도 한 번만

export function useMobileReconnect(onResume: (reason: "visible" | "online") => void): void {
  const cb = useRef(onResume);
  cb.current = onResume;
  useEffect(() => {
    let last = 0;
    let hiddenAt = 0;
    const fire = (reason: "visible" | "online") => {
      const now = Date.now();
      if (now - last < MIN_GAP_MS) return;
      last = now;
      cb.current(reason);
    };
    const onVis = () => {
      if (document.visibilityState === "hidden") { hiddenAt = Date.now(); return; }
      // 1초 미만 전환(알림 센터 살짝 내림 등)은 무시
      if (hiddenAt && Date.now() - hiddenAt < 1000) return;
      fire("visible");
    };
    const onOnline = () => fire("online");
    const onShow = (e: PageTransitionEvent) => { if (e.persisted) fire("visible"); }; // iOS bfcache 복귀
    document.addEventListener("visibilitychange", onVis);
    window.addEventListener("online", onOnline);
    window.addEventListener("pageshow", onShow);
    return () => {
      document.removeEventListener("visibilitychange", onVis);
      window.removeEventListener("online", onOnline);
      window.removeEventListener("pageshow", onShow);
    };
  }, []);
}

// Platform 4.82.0 · 정해진 간격으로 다시 읽기 (ADR 083). 숨긴 탭에서는 읽지 않고, 다시 볼 때 밀린 것이 있으면 한 번만 읽는다
import { useEffect, useRef } from "react";

export default function usePoll(read: () => unknown, everyMs: number, on = true): void {
  const cb = useRef(read);
  cb.current = read;
  useEffect(() => {
    if (!on) return;
    let missed = false;
    const run = () => { if (document.hidden) { missed = true; return; } missed = false; void cb.current(); };
    const back = () => { if (!document.hidden && missed) run(); };
    const t = window.setInterval(run, everyMs);
    document.addEventListener("visibilitychange", back);
    return () => { window.clearInterval(t); document.removeEventListener("visibilitychange", back); };
  }, [everyMs, on]);
}

// v0.91 당겨서 새로고침: 화면 맨 위(scrollY 0)에서 아래로 당기면 상단 슬림 인디케이터 → onRefresh
// 1.7.0: 임계치 80px, 바텀 시트가 열려 있으면(html.sheet-open) 동작하지 않는다 (시트 스크롤과 동시 발동 방지)
import { useRef, useState, type ReactNode } from "react";
import { RefreshCw } from "lucide-react";

export const PULL_TRIGGER = 80;
const MAX_PULL = 130;

/** 당긴 거리 → 표시 거리 (저항감) — 순수 함수 */
export const pullDistance = (dy: number) => (dy <= 0 ? 0 : Math.min(MAX_PULL, dy * 0.55));

export default function PullToRefresh({ onRefresh, children }: { onRefresh: () => Promise<unknown> | void; children: ReactNode }) {
  const [pull, setPull] = useState(0);
  const [busy, setBusy] = useState(false);
  const startY = useRef<number | null>(null);
  const atTop = () => (document.scrollingElement?.scrollTop ?? window.scrollY) <= 0;

  const onStart = (e: React.TouchEvent) => {
    // React portals can bubble touches from a bottom sheet into the page behind it.
    if (!e.currentTarget.contains(e.target as Node)) return;
    const sheet = document.documentElement.classList.contains("sheet-open");
    startY.current = !busy && !sheet && atTop() ? e.touches[0].clientY : null;
  };
  const onMove = (e: React.TouchEvent) => {
    if (startY.current === null) return;
    const dy = e.touches[0].clientY - startY.current;
    if (dy <= 0 || !atTop()) { setPull(0); return; }
    setPull(pullDistance(dy));
  };
  const onEnd = async () => {
    if (startY.current === null) return;
    const d = pull;
    startY.current = null;
    if (d >= PULL_TRIGGER) {
      try { navigator.vibrate?.(10); } catch { /* ignore */ }
      setBusy(true);
      setPull(44);
      try { await onRefresh(); } finally {
        window.setTimeout(() => { setBusy(false); setPull(0); }, 350);
      }
    } else setPull(0);
  };
  const onCancel = () => {
    if (startY.current === null) return;
    startY.current = null;
    setPull(0);
  };
  const ready = pull >= PULL_TRIGGER;
  return (
    <div onTouchStart={onStart} onTouchMove={onMove} onTouchEnd={onEnd} onTouchCancel={onCancel}>
      <div className="flex items-end justify-center overflow-hidden text-xs text-zinc-400 transition-[height] duration-150"
        style={{ height: pull }} aria-live="polite">
        {pull > 8 && (
          <span className="mb-2 inline-flex items-center gap-2">
            <RefreshCw className={`h-4 w-4 ${busy ? "animate-spin" : ""}`} style={busy ? undefined : { transform: `rotate(${pull * 3}deg)` }} />
            {busy ? "새로고침 중…" : ready ? "놓으면 새로고침" : "아래로 당겨 새로고침"}
          </span>
        )}
      </div>
      {children}
    </div>
  );
}

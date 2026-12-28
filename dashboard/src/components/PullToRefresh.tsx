// v0.91 → Platform 1.16.0 탄성 당겨서 새로고침 (Teal SVG 프로그레스 링 + 임계점 햅틱 틱)
//  - 화면 맨 위(scrollY 0)에서 아래로 당기면 당긴 비율에 따라 Teal 원형 아크가 차오름
//  - 임계치(80px) 도달 순간 미세 팝(scale) + 햅틱 틱, 바텀 시트가 열려 있으면(html.sheet-open) 동작 중지
//  - 4.47.0: 내 업무 데스크 · 달력 · 긴급업무 · 과제 화면으로 넓혔다. 도면 · 판 · 캔버스처럼 손가락으로 끄는 곳에서 시작한 몸짓은 받지 않는다
import { pageScroll } from "../lib/viewState";
import { useRef, useState, type ReactNode } from "react";
import { haptic } from "../lib/haptics";

export const PULL_TRIGGER = 80;
/** 여기서 시작한 몸짓은 당겨서 새로고침이 아니다(끌어 옮기는 도면 · 3D 판 · 회로 작업대) */
export const NO_PULL = "[data-no-pull], .react-transform-wrapper, canvas, .rig";
/** 새로고침을 알리는 짧은 대기 — 다시 불러오기가 debounce 로 늦게 시작하는 화면에서 링이 바로 사라지지 않게 */
export const pullPause = (ms = 900) => new Promise<void>((r) => window.setTimeout(r, ms));
const MAX_PULL = 130;
const RING_C = 2 * Math.PI * 10; // r=10 → 62.83

/** 당긴 거리 → 표시 거리 (저항감) — 순수 함수 */
export const pullDistance = (dy: number) => (dy <= 0 ? 0 : Math.min(MAX_PULL, dy * 0.55));

export default function PullToRefresh({ onRefresh, children }: { onRefresh: () => Promise<unknown> | void; children: ReactNode }) {
  const [pull, setPull] = useState(0);
  const [busy, setBusy] = useState(false);
  const startY = useRef<number | null>(null);
  const ticked = useRef(false);
  const atTop = () => pageScroll() <= 0;

  const onStart = (e: React.TouchEvent) => {
    // React portals can bubble touches from a bottom sheet into the page behind it.
    if (!e.currentTarget.contains(e.target as Node)) return;
    if ((e.target as Element).closest?.(NO_PULL)) { startY.current = null; return; }
    const sheet = document.documentElement.classList.contains("sheet-open");
    ticked.current = false;
    startY.current = !busy && !sheet && atTop() ? e.touches[0].clientY : null;
  };
  const onMove = (e: React.TouchEvent) => {
    if (startY.current === null) return;
    const dy = e.touches[0].clientY - startY.current;
    if (dy <= 0 || !atTop()) { setPull(0); return; }
    const dist = pullDistance(dy);
    if (dist >= PULL_TRIGGER && !ticked.current) {
      ticked.current = true;
      haptic("tick");
    } else if (dist < PULL_TRIGGER - 8) {
      ticked.current = false;
    }
    setPull(dist);
  };
  const onEnd = async () => {
    if (startY.current === null) return;
    const d = pull;
    startY.current = null;
    if (d >= PULL_TRIGGER) {
      haptic("confirm");
      setBusy(true);
      setPull(48);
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
  const pct = Math.min(1, pull / PULL_TRIGGER);
  return (
    <div onTouchStart={onStart} onTouchMove={onMove} onTouchEnd={onEnd} onTouchCancel={onCancel}>
      <div className="flex items-end justify-center overflow-hidden text-xs text-fg-muted transition-[height] duration-hover ease-drawer"
        style={{ height: pull }} aria-live="polite">
        {pull > 10 && (
          <span className={`mb-2.5 inline-flex items-center gap-2 rounded-full border border-line bg-surface/90 px-3 py-1 transition-transform duration-hover ${ready ? "scale-105 border-accent-line/50 text-accent" : ""}`}>
            <svg width="22" height="22" viewBox="0 0 24 24" className={busy ? "animate-spin motion-reduce:animate-none" : ""} aria-hidden>
              <circle cx="12" cy="12" r="10" fill="none" stroke="rgb(var(--c-line))" strokeWidth="2" />
              <circle
                cx="12"
                cy="12"
                r="10"
                fill="none"
                stroke="rgb(var(--c-accent-icon))"
                strokeWidth="2"
                strokeLinecap="round"
                strokeDasharray={RING_C}
                strokeDashoffset={busy ? RING_C * 0.28 : RING_C * (1 - pct)}
                transform="rotate(-90 12 12)"
              />
            </svg>
            <span className="font-medium">{busy ? "업데이트 중…" : ready ? "놓으면 새로고침" : "당겨서 새로고침"}</span>
          </span>
        )}
      </div>
      {children}
    </div>
  );
}

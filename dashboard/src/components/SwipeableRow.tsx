// v0.91 → Platform 1.16.0 리스트 좌·우 스와이프 퀵 액션 (네온 그라데이션 엣지 · 아이콘 탄성 팝 · 햅틱)
//  - 72px 넘게 밀면 액션 실행 · 세로 스크롤로 시작하면 가로 스와이프 잠금 (touch-action: pan-y)
//  - 우측 스와이프 = onRight (Teal 그라데이션: 즉시 승인 · 해소/완료) · 좌측 스와이프 = onLeft (Amber 그라데이션: 보완 요청 · 연기)
//  - 되돌리기 어려운 액션은 useUndo().schedule() 로 5초 [실행 취소] 플로팅 토스트 뒤에 서버에 확정
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Check, Clock } from "lucide-react";

export const SWIPE_THRESHOLD = 72;
const LOCK_PX = 8;
/** 1.7.0: 화면 좌우 끝 24px 에서 시작한 터치는 iOS Safari 뒤로가기 · 앞으로가기 몸짓이므로 스와이프로 받지 않는다 */
export const EDGE_PX = 24;
export const startsAtEdge = (x: number, width: number = typeof window === "undefined" ? 1024 : window.innerWidth) =>
  x < EDGE_PX || x > width - EDGE_PX;

export interface SwipeAction { label: string; tone?: "ok" | "warn" | "info"; run: () => void }
const TONE: Record<string, string> = {
  ok: "bg-gradient-to-r from-[#01B2BA] to-[#2DD4BF] text-[#021314]",
  warn: "bg-gradient-to-l from-amber-500 to-amber-400 text-[#1A1003]",
  info: "bg-gradient-to-r from-emerald-500 to-teal-400 text-[#041416]",
};

/** 가로 이동량 → 표시 위치 (임계값 이후는 저항감) — 순수 함수 */
export function dampen(dx: number, threshold = SWIPE_THRESHOLD): number {
  const a = Math.abs(dx);
  const v = a <= threshold ? a : threshold + (a - threshold) * 0.35;
  return Math.sign(dx) * Math.min(v, threshold * 2);
}
/** 처음 몇 px 로 방향 잠금 결정 — 순수 함수. 1.7.0: 가로는 세로 이동의 2배 이상일 때만 (대각선은 세로 스크롤) */
export function lockAxis(dx: number, dy: number): "x" | "y" | null {
  if (Math.abs(dx) < LOCK_PX && Math.abs(dy) < LOCK_PX) return null;
  return Math.abs(dx) >= 2 * Math.abs(dy) ? "x" : "y";
}

export default function SwipeableRow({ children, onRight, onLeft, className = "" }: {
  children: ReactNode; onRight?: SwipeAction; onLeft?: SwipeAction; className?: string;
}) {
  const [x, setX] = useState(0);
  const [anim, setAnim] = useState(false);
  const start = useRef<{ x: number; y: number } | null>(null);
  const axis = useRef<"x" | "y" | null>(null);
  const moved = useRef(false);
  const crossed = useRef(false);

  const onStart = (e: React.TouchEvent) => {
    const t = e.touches[0];
    if (startsAtEdge(t.clientX)) { start.current = null; return; }
    start.current = { x: t.clientX, y: t.clientY };
    axis.current = null;
    moved.current = false;
    crossed.current = false;
    setAnim(false);
  };
  const onMove = (e: React.TouchEvent) => {
    if (!start.current) return;
    const t = e.touches[0];
    const dx = t.clientX - start.current.x;
    const dy = t.clientY - start.current.y;
    if (!axis.current) axis.current = lockAxis(dx, dy);
    if (axis.current !== "x") return;
    if ((dx > 0 && !onRight) || (dx < 0 && !onLeft)) { setX(dampen(dx) * 0.15); return; }
    moved.current = true;
    const nextX = dampen(dx);
    if (Math.abs(nextX) >= SWIPE_THRESHOLD && !crossed.current) {
      crossed.current = true;
      try { navigator.vibrate?.(10); } catch { /* ignore */ }
    } else if (Math.abs(nextX) < SWIPE_THRESHOLD - 6) {
      crossed.current = false;
    }
    setX(nextX);
  };
  const onEnd = () => {
    const dx = x;
    start.current = null;
    setAnim(true);
    setX(0);
    if (axis.current === "x" && Math.abs(dx) >= SWIPE_THRESHOLD) {
      try { navigator.vibrate?.(12); } catch { /* ignore */ }
      if (dx > 0) onRight?.run(); else onLeft?.run();
    }
    axis.current = null;
  };
  const onCancel = () => {
    start.current = null;
    axis.current = null;
    moved.current = false;
    crossed.current = false;
    setAnim(true);
    setX(0);
  };
  const pastR = x >= SWIPE_THRESHOLD;
  const pastL = -x >= SWIPE_THRESHOLD;
  return (
    <div className={`relative overflow-hidden ${className}`}>
      {onRight && x > 0 && (
        <div className={`absolute inset-y-0 left-0 flex items-center gap-1.5 overflow-hidden px-3.5 text-xs font-bold ${TONE[onRight.tone ?? "ok"]}`}
          style={{ width: Math.max(x, 0), opacity: pastR ? 1 : 0.78 }} aria-hidden>
          <Check className={`h-4 w-4 shrink-0 transition-transform duration-150 ${pastR ? "scale-125" : "scale-95"}`} />
          <span className="whitespace-nowrap">{onRight.label}</span>
        </div>
      )}
      {onLeft && x < 0 && (
        <div className={`absolute inset-y-0 right-0 flex items-center justify-end gap-1.5 overflow-hidden px-3.5 text-xs font-bold ${TONE[onLeft.tone ?? "warn"]}`}
          style={{ width: Math.max(-x, 0), opacity: pastL ? 1 : 0.78 }} aria-hidden>
          <span className="whitespace-nowrap">{onLeft.label}</span>
          <Clock className={`h-4 w-4 shrink-0 transition-transform duration-150 ${pastL ? "scale-125" : "scale-95"}`} />
        </div>
      )}
      <div className={`relative ${anim ? "transition-transform duration-200 ease-[cubic-bezier(0.32,0.72,0,1)]" : ""}`}
        style={{ transform: `translate3d(${x}px,0,0)`, touchAction: "pan-y" }}
        onTouchStart={onStart} onTouchMove={onMove} onTouchEnd={onEnd} onTouchCancel={onCancel}
        onClickCapture={(e) => { if (moved.current) { e.stopPropagation(); e.preventDefault(); moved.current = false; } }}>
        {children}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ 5초 실행 취소(Undo) 토스트
export const UNDO_MS = 5000;
interface UndoItem { key: string; label: string; commit: () => Promise<unknown> | void; timer: number; until: number }
interface UndoApi {
  schedule: (key: string, label: string, commit: () => Promise<unknown> | void) => void;
  pending: (key: string) => boolean;
}
const UndoCtx = createContext<UndoApi>({ schedule: (_k, _l, c) => { void c(); }, pending: () => false });
export const useUndo = () => useContext(UndoCtx);

export function UndoProvider({ children, onError, onDone }: {
  children: ReactNode; onError: (msg: string) => void; onDone: () => void;
}) {
  const [items, setItems] = useState<UndoItem[]>([]);
  const ref = useRef<UndoItem[]>([]);
  const [, setNow] = useState(0);
  const cbs = useRef({ onError, onDone });
  cbs.current = { onError, onDone };

  const fire = useCallback(async (it: UndoItem) => {
    if (!ref.current.includes(it)) return;
    ref.current = ref.current.filter((x) => x !== it);
    setItems(ref.current);
    try { await it.commit(); } catch (e: any) { cbs.current.onError(e?.message ?? String(e)); }
    cbs.current.onDone();
  }, []);
  const schedule = useCallback((key: string, label: string, commit: () => Promise<unknown> | void) => {
    const prev = ref.current.find((x) => x.key === key);
    if (prev) window.clearTimeout(prev.timer);
    const it: UndoItem = { key, label, commit, until: Date.now() + UNDO_MS, timer: 0 };
    it.timer = window.setTimeout(() => fire(it), UNDO_MS);
    ref.current = [...ref.current.filter((x) => x.key !== key), it];
    setItems(ref.current);
  }, [fire]);
  const undo = (key: string) => {
    const it = ref.current.find((x) => x.key === key);
    if (it) window.clearTimeout(it.timer);
    ref.current = ref.current.filter((x) => x.key !== key);
    setItems(ref.current);
  };
  // 남은 초 표시
  useEffect(() => {
    if (!items.length) return;
    const t = window.setInterval(() => setNow(Date.now()), 250);
    return () => window.clearInterval(t);
  }, [items.length]);
  // 앱을 닫거나 다른 페이지로 가면 기다리던 액션을 바로 확정 (사용자가 의도한 동작)
  useEffect(() => {
    const flush = () => ref.current.forEach((it) => { window.clearTimeout(it.timer); void fire(it); });
    window.addEventListener("pagehide", flush);
    return () => window.removeEventListener("pagehide", flush);
  }, [fire]);
  const value = useMemo<UndoApi>(() => ({ schedule, pending: (k) => items.some((x) => x.key === k) }), [schedule, items]);

  return (
    <UndoCtx.Provider value={value}>
      {children}
      {items.length > 0 && (
        <div className="fixed inset-x-3 z-[65] flex flex-col gap-2 md:inset-x-auto md:right-4 md:w-96"
          style={{ bottom: "calc(var(--tabbar-h) + 0.75rem)" }} role="status">
          {items.map((it) => {
            const leftMs = Math.max(0, it.until - Date.now());
            const pct = Math.max(0, Math.min(100, (leftMs / UNDO_MS) * 100));
            return (
              <div key={it.key} className="relative flex min-h-[50px] items-center gap-3 overflow-hidden rounded-2xl border border-[#01B2BA]/40 bg-[#11151E]/95 pl-4 pr-2 text-sm text-zinc-100 shadow-2xl backdrop-blur-xl">
                <span className="min-w-0 flex-1 truncate font-medium">{it.label}</span>
                <span className="mono shrink-0 text-xs text-zinc-400">{Math.ceil(leftMs / 1000)}s</span>
                <button className="touch shrink-0 rounded-xl bg-white/[0.1] px-3 py-1.5 text-xs font-bold text-[#7CEAEF] active:scale-95" onClick={() => undo(it.key)}>
                  실행 취소
                </button>
                <span aria-hidden className="absolute inset-x-0 bottom-0 h-[2px] bg-[#01B2BA]/75 transition-[width] duration-200" style={{ width: `${pct}%` }} />
              </div>
            );
          })}
        </div>
      )}
    </UndoCtx.Provider>
  );
}

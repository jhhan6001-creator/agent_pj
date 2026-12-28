// v0.91 → Platform 1.16.0 → 4.30.0 목록 줄을 좌우로 밀어 처리하기
//  - 72px 넘게 밀면 실행 · 세로 스크롤로 시작하면 가로 밀기 잠금 (touch-action: pan-y)
//  - 오른쪽으로 밀기 = onRight (청록: 승인 · 해소 · 완료) · 왼쪽으로 밀기 = onLeft (잉크: 보완 요청 · 연기)
//  - 되돌리기 어려운 처리는 useUndo().schedule() 로 5초 [실행 취소] 뒤에 서버에 확정
//  - 4.30.0 (ADR 050): 놓으면 밀던 속도를 이어받아 제자리로 돌아온다(lib/spring.ts). 처리하면 밀던 쪽으로 빠져나가고 아래 줄이 올라온다.
//    밀기가 없는 화면(키보드 · 마우스)에서는 오른쪽 ⋯ 를 누르면 같은 동작이 줄 아래에 펼쳐진다
//  - 4.47.0: 진동은 lib/haptics.ts. 임계 도달은 tick, 오른쪽으로 빠져나가는 처리(승인 · 해소 · 완료)는 success, 나머지(미루기 · 숨김 포함)는 confirm.
//    같은 동작을 줄 안의 단추로 이미 주는 화면은 menu={false} 로 ⋯ 를 두지 않는다(내 업무 데스크 · 긴급업무)
import { createContext, useCallback, useContext, useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import { Check } from "lucide-react";
import { leave, settle, Velocity } from "../lib/spring";
import { IconDue, IconMore, type AxIconType } from "./icons/AxIcons";
import { Fold } from "./motion";
import { haptic } from "../lib/haptics";

export const SWIPE_THRESHOLD = 72;
/** 4.50.0: 빠르게 튕기면 문턱(72px)에 못 미쳐도 처리한다. 놓는 순간 같은 쪽으로 초당 650px 이상, 적어도 32px 은 밀었을 때만(가볍게 닿은 손끝은 넘기지 않는다) */
export const FLICK_PX_S = 650;
export const FLICK_MIN_PX = 32;
export const isFlick = (x: number, v: number) => Math.abs(x) >= FLICK_MIN_PX && Math.sign(v) === Math.sign(x) && Math.abs(v) >= FLICK_PX_S;
const LOCK_PX = 8;
/** 1.7.0: 화면 좌우 끝 24px 에서 시작한 터치는 iOS Safari 뒤로가기 · 앞으로가기 몸짓이므로 스와이프로 받지 않는다 */
export const EDGE_PX = 24;
export const startsAtEdge = (x: number, width: number = typeof window === "undefined" ? 1024 : window.innerWidth) =>
  x < EDGE_PX || x > width - EDGE_PX;

export interface SwipeAction {
  label: string; tone?: "ok" | "warn"; run: () => void; /** 미는 동안 보이는 표시(기본: 오른쪽 체크, 왼쪽 달력) */ icon?: AxIconType;
  /** 실행하면 줄이 목록에서 빠지는 동작(승인 · 해소 · 완료) */ exits?: boolean;
}
const TONE = { ok: "bg-accent-solid text-fg-on-accent", warn: "bg-fg-secondary text-fg-on-accent" };
const at = (x: number) => `translate3d(${x}px,0,0)`;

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

export default function SwipeableRow({ children, onRight, onLeft, className = "", flipId, menu: withMenu = true }: {
  children: ReactNode; onRight?: SwipeAction; onLeft?: SwipeAction; className?: string; /** lib/flip.ts 의 고유 값 */ flipId?: string;
  /** false: 같은 동작을 줄 안의 다른 단추로 이미 준다. ⋯ 를 두지 않는다 */ menu?: boolean;
}) {
  const [x, setX] = useState(0);
  /** 밀리는 동안 · 돌아오는 동안 뒤에 깔리는 동작(1 = 오른쪽으로 민다) */
  const [side, setSide] = useState<0 | 1 | -1>(0);
  const [menu, setMenu] = useState(false); // 4.14.0 10.13 「Allow taps」: 밀기 동작을 ⋯ 로도
  const menuId = useId();
  const acts = [onRight, onLeft].filter(Boolean) as SwipeAction[];
  const row = useRef<HTMLDivElement>(null);
  const vel = useRef(new Velocity());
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
    vel.current.reset();
  };
  const onMove = (e: React.TouchEvent) => {
    if (!start.current) return;
    const t = e.touches[0];
    const dx = t.clientX - start.current.x;
    const dy = t.clientY - start.current.y;
    if (!axis.current) axis.current = lockAxis(dx, dy);
    if (axis.current !== "x") return;
    const open = dx > 0 ? !!onRight : !!onLeft;
    const nextX = open ? dampen(dx) : dampen(dx) * 0.15; // 동작이 없는 쪽은 살짝만 당겨진다
    vel.current.add(nextX, e.timeStamp);
    setX(nextX);
    setSide(open ? (dx > 0 ? 1 : -1) : 0);
    if (!open) return;
    moved.current = true;
    if (Math.abs(nextX) >= SWIPE_THRESHOLD && !crossed.current) {
      crossed.current = true;
      haptic("tick");
    } else if (Math.abs(nextX) < SWIPE_THRESHOLD - 6) {
      crossed.current = false;
    }
  };
  const back = (from: number, v: number) => { setX(0); settle(row.current, from, v, at, () => setSide(0)); };
  const onEnd = (e: React.TouchEvent) => {
    const v = vel.current.at(e.timeStamp);
    const act = axis.current === "x" && (Math.abs(x) >= SWIPE_THRESHOLD || isFlick(x, v)) ? (x > 0 ? onRight : onLeft) : undefined;
    start.current = null;
    axis.current = null;
    if (!act) { back(x, v); return; }
    haptic(act.exits && (act.tone ?? (x > 0 ? "ok" : "warn")) === "ok" ? "success" : "confirm"); // 끝내는 처리(승인 · 해소 · 완료)만 success
    if (act.exits) leave(row.current, x, Math.sign(x) * (row.current?.offsetWidth ?? 0), at, () => { act.run(); setX(0); setSide(0); });
    else { back(x, 0); act.run(); }
  };
  const onCancel = () => {
    start.current = null;
    axis.current = null;
    moved.current = false;
    crossed.current = false;
    back(x, 0);
  };
  const past = Math.abs(x) >= SWIPE_THRESHOLD;
  const behind = side > 0 ? onRight : side < 0 ? onLeft : undefined;
  const Mark = behind?.icon ?? (side > 0 ? Check : IconDue);
  return (
    <div className={`relative overflow-hidden ${acts.length && withMenu ? "swipe-acts" : ""} ${className}`} data-flip={flipId} data-swipe-row="">
      {behind && (
        <div className={`absolute inset-0 flex items-center gap-1.5 px-4 text-sm font-semibold ${side < 0 ? "flex-row-reverse" : ""} ${TONE[behind.tone ?? (side > 0 ? "ok" : "warn")]}`} aria-hidden>
          <Mark className={`h-4 w-4 shrink-0 transition-transform duration-hover ${past ? "scale-125" : "scale-95"}`} />
          <span className="whitespace-nowrap">{behind.label}</span>
        </div>
      )}
      <div ref={row} className="relative bg-surface" style={{ transform: at(x), touchAction: "pan-y" }}
        onTouchStart={onStart} onTouchMove={onMove} onTouchEnd={onEnd} onTouchCancel={onCancel}
        onClickCapture={(e) => { if (moved.current) { e.stopPropagation(); e.preventDefault(); moved.current = false; } }}>
        {acts.length > 0 && withMenu ? (
          <div className="flex items-stretch">
            <div className="min-w-0 flex-1">{children}</div>
            <button type="button" className="press w-[44px] shrink-0 text-fg-subtle active:bg-surface-press" data-lit={menu || undefined}
              aria-label="동작 더 보기" aria-expanded={menu} aria-controls={menuId} onClick={() => setMenu((v) => !v)}>
              <IconMore className="mx-auto h-5 w-5" aria-hidden />
            </button>
          </div>
        ) : children}
        {acts.length > 0 && withMenu && (
          <Fold id={menuId} open={menu}>
            <div className="flex gap-2 px-4 pb-3">
              {acts.map((a) => (
                <button key={a.label} type="button" className="btn-ghost min-h-[44px] flex-1 justify-center" onClick={() => { setMenu(false); a.run(); }}>{a.label}</button>
              ))}
            </div>
          </Fold>
        )}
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
        <div className="notes fixed inset-x-3 z-toast flex flex-col gap-2 md:inset-x-auto md:right-4 md:w-96"
          style={{ bottom: "calc(var(--tabbar-h) + 0.75rem)" }} role="status">
          {items.map((it) => {
            const leftMs = Math.max(0, it.until - Date.now());
            const pct = Math.max(0, Math.min(100, (leftMs / UNDO_MS) * 100));
            return (
              <div key={it.key} className="undo glass-thick">
                <span className="min-w-0 flex-1 truncate">{it.label}</span>
                <span className="num shrink-0 text-t5 text-fg-muted">{Math.ceil(leftMs / 1000)}초</span>
                <button type="button" className="btn-quiet min-h-[44px] shrink-0 text-accent" onClick={() => undo(it.key)}>실행 취소</button>
                <span aria-hidden className="undo-left" style={{ scale: `${pct / 100} 1` }} />
              </div>
            );
          })}
        </div>
      )}
    </UndoCtx.Provider>
  );
}

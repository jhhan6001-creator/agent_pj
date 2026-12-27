// Platform 1.0.2 · 모션 계층 공통 훅
//  - 모든 애니메이션은 prefers-reduced-motion: reduce 이면 즉시 최종값으로 그린다 (CSS 쪽은 index.css 의 전역 스위치)
//  - 숫자는 "변한 만큼만" 부드럽게 이동한다. 처음 그릴 때는 0에서 올라오고, 이후 실시간 갱신은 이전 값에서 출발한다
import { useCallback, useEffect, useRef, useState } from "react";

const RM_QUERY = "(prefers-reduced-motion: reduce)";

export function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && !!window.matchMedia && window.matchMedia(RM_QUERY).matches;
}

export function useReducedMotion(): boolean {
  const [rm, setRm] = useState(prefersReducedMotion);
  useEffect(() => {
    if (!window.matchMedia) return;
    const mq = window.matchMedia(RM_QUERY);
    const on = () => setRm(mq.matches);
    mq.addEventListener?.("change", on);
    return () => mq.removeEventListener?.("change", on);
  }, []);
  return rm;
}

/** 감속 곡선 (cubic-bezier(0.16, 1, 0.3, 1) 근사 · index.css --ease-out 과 같은 느낌) */
export const easeOutExpo = (t: number) => (t >= 1 ? 1 : 1 - Math.pow(2, -10 * t));

/** 정수 카운트업. 값이 바뀌면 이전 표시값에서 새 값까지 duration(ms) 동안 이동한다. */
export function useCountUp(target: number, duration = 700): number {
  const rm = useReducedMotion();
  const [shown, setShown] = useState(() => (rm ? target : 0));
  const from = useRef(rm ? target : 0);
  const raf = useRef(0);
  useEffect(() => {
    cancelAnimationFrame(raf.current);
    if (rm || !Number.isFinite(target)) { from.current = target; setShown(target); return; }
    const start = from.current;
    if (start === target) { setShown(target); return; }
    const t0 = performance.now();
    const span = Math.min(duration, 260 + Math.abs(target - start) * 90);
    const step = (now: number) => {
      const p = Math.min(1, (now - t0) / span);
      const v = start + (target - start) * easeOutExpo(p);
      from.current = v;
      setShown(p >= 1 ? target : v);
      if (p < 1) raf.current = requestAnimationFrame(step);
    };
    raf.current = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf.current);
  }, [target, duration, rm]);
  return shown;
}

/** 값이 (첫 렌더 이후) 바뀌었을 때 잠깐 true — 실시간 갱신 표시용. 반환값을 key 로 쓰면 CSS 애니메이션이 다시 시작된다 */
export function useChangePulse(value: unknown): number {
  const [n, setN] = useState(0);
  const prev = useRef(value);
  useEffect(() => {
    if (Object.is(prev.current, value)) return;
    prev.current = value;
    setN((x) => x + 1);
  }, [value]);
  return n;
}

/** 목록 항목 순차 등장용 지연값 (최대 8개까지만 늦추고 나머지는 같은 시점) */
export const stagger = (i: number, step = 28, max = 8) => ({ animationDelay: `${Math.min(i, max) * step}ms` });

/** 1.14.0: 화면 안 위치로 이동 — 모션 감소 설정이면 미끄러지지 않고 바로 옮긴다. focus 를 함께 옮겨 키보드 · 화면 낭독기도 따라간다 */
export function revealElement(el: HTMLElement | null, block: ScrollLogicalPosition = "center") {
  if (!el) return;
  el.scrollIntoView({ block, behavior: prefersReducedMotion() ? "auto" : "smooth" });
  takeFocus(el);
}

/** 글이나 줄에도 초점을 둔다. 단추 · 글자 칸은 Tab 순서에 그대로 남는다 */
export function takeFocus(el: HTMLElement) {
  if (el.tabIndex < 0 && !el.hasAttribute("tabindex")) el.setAttribute("tabindex", "-1");
  el.focus({ preventScroll: true });
}

/** 4.19.0: 두 프레임 뒤 실행. 취소하면 안쪽 프레임 예약까지 함께 지운다(닫힌 뒤 늦게 도착한 open 이 상태를 되돌리지 않게) */
function afterTwoFrames(fn: () => void): () => void {
  let r = requestAnimationFrame(() => { r = requestAnimationFrame(fn); });
  return () => cancelAnimationFrame(r);
}

/** 1.15.0: 열고 닫는 패널용 — 닫힐 때 바로 지우지 않고 exitMs 동안 남겨 닫힘 전환을 보여 준다.
 *  state 는 "open" | "closed" 이며 CSS transition 이 data-state 를 따라간다. 닫히는 도중 다시 열면
 *  transition 이 지금 위치에서 반대로 이어진다(키프레임처럼 처음부터 다시 시작하지 않는다). */
export function usePresence(open: boolean, exitMs: number): { mounted: boolean; state: "open" | "closed" } {
  const [mounted, setMounted] = useState(open);
  const [state, setState] = useState<"open" | "closed">(open ? "open" : "closed");
  useEffect(() => {
    if (open) {
      setMounted(true);
      // 붙인 다음 프레임에 open 으로 바꿔야 진입 전환이 보인다
      return afterTwoFrames(() => setState("open"));
    }
    setState("closed");
    const t = window.setTimeout(() => setMounted(false), prefersReducedMotion() ? 0 : exitMs);
    return () => window.clearTimeout(t);
  }, [open, exitMs]);
  // 4.19.0: 여는 순간의 렌더에서 바로 붙인다 → 초점 훅이 같은 시점에 패널을 찾는다(여는 지연 타이머가 필요 없다)
  return { mounted: open || mounted, state };
}


/** 4.13.0 (MOTION_PLANS M-06): 부모가 조건부로 그리는 모달용. 붙은 다음 프레임에 open, close() 는 closed 로 바꾸고
 *  --dur-modal-out(180ms) 뒤 실제 닫기를 부른다(모션 감소면 바로). 같은 닫기를 여러 번 불러도 한 번만 닫는다. */
export function useModalPresence(onClose: () => void, exitMs = 180): { state: "open" | "closed"; close: () => void } {
  const [state, setState] = useState<"open" | "closed">("closed");
  const latest = useRef(onClose);
  latest.current = onClose;
  const timer = useRef<number | null>(null);
  useEffect(() => {
    const cancel = afterTwoFrames(() => setState("open"));
    return () => { cancel(); if (timer.current) window.clearTimeout(timer.current); };
  }, []);
  const close = useCallback(() => {
    if (timer.current) return;
    setState("closed");
    timer.current = window.setTimeout(() => latest.current(), prefersReducedMotion() ? 0 : exitMs);
  }, [exitMs]);
  return { state, close };
}

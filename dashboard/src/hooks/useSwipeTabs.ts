// Platform 4.55.0 · 휴대폰에서 본문을 좌우로 밀어 이웃 탭으로 옮긴다(과제 화면 · 달력).
//   줄 밀기(SwipeableRow)와 같은 규칙: 가로로 72px 이상, 세로보다 1.5배 이상 가로, 화면 끝 24px 에서 시작한 몸짓(iOS 뒤로가기)은 받지 않는다.
//   도면 · 표 · 가로 스크롤 · 입력 칸 · 밀 수 있는 줄 위에서 시작한 몸짓도 받지 않는다(한 화면에 가로 몸짓은 하나).
import { useRef, type TouchEvent } from "react";
import { haptic } from "../lib/haptics";

export const SWIPE_TAB_PX = 72;
const EDGE_PX = 24;
export const SWIPE_SKIP = "input, textarea, select, canvas, svg, table, [data-swipe-row], [data-no-swipe], .row-scroll, .page-tabs-row, .seg-bar, [contenteditable]";
/** 달력처럼 표 모양 자체가 밀 자리인 곳 */
export const SWIPE_SKIP_LOOSE = "input, textarea, select, [data-swipe-row], [data-no-swipe], .row-scroll, .seg-bar, [contenteditable]";

/** 가로로 스크롤할 수 있는 조상이 있으면 그쪽이 몸짓을 쓴다 */
function scrollsSideways(el: Element | null, stop: Element): boolean {
  for (let n = el; n && n !== stop; n = n.parentElement) {
    const s = getComputedStyle(n);
    if ((s.overflowX === "auto" || s.overflowX === "scroll") && n.scrollWidth > n.clientWidth + 1) return true;
  }
  return false;
}

/** 순수 판정(시험용): 이동량으로 이웃 방향(-1 이전 · 1 다음 · 0 없음) */
export function swipeStep(dx: number, dy: number): -1 | 0 | 1 {
  if (Math.abs(dx) < SWIPE_TAB_PX || Math.abs(dx) < Math.abs(dy) * 1.5) return 0;
  return dx < 0 ? 1 : -1;
}

export function useSwipeTabs(enabled: boolean, onStep: (dir: -1 | 1) => void, skip: string = SWIPE_SKIP) {
  const start = useRef<{ x: number; y: number; ok: boolean } | null>(null);
  return {
    onTouchStart: (e: TouchEvent<HTMLElement>) => {
      if (!enabled || e.touches.length !== 1) { start.current = null; return; }
      const t = e.touches[0], target = e.target as Element;
      const ok = t.clientX > EDGE_PX && t.clientX < window.innerWidth - EDGE_PX && !target.closest(skip) && !scrollsSideways(target, e.currentTarget);
      start.current = { x: t.clientX, y: t.clientY, ok };
    },
    onTouchEnd: (e: TouchEvent<HTMLElement>) => {
      const s = start.current; start.current = null;
      if (!s?.ok) return;
      const t = e.changedTouches[0];
      const dir = swipeStep(t.clientX - s.x, t.clientY - s.y);
      if (dir) { haptic("tick"); onStep(dir); }
    },
  };
}

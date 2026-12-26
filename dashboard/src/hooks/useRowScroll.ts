// Platform 4.30.0 · 옆으로 넘치는 한 줄(탭 · 값 고르기 · 사람 거르기) (ADR 050)
//   · 고른 것이 가려져 있으면 보이는 자리까지만 옆으로 민다(세로 스크롤은 건드리지 않는다)
//   · 더 있는 쪽 끝을 흐리게 한다(data-more). 잘린 글자가 「여기가 끝」처럼 보이지 않게
import { useLayoutEffect, type RefObject } from "react";

/** 흐려지는 폭과 같은 값(--fade-edge-*). 고른 탭이 흐린 자리에 걸치지 않게 이만큼 더 민다 */
const EDGE = 28;

export function useRowScroll(ref: RefObject<HTMLElement | null>, value: string, count: number) {
  useLayoutEffect(() => {
    const row = ref.current;
    if (!row) return;
    const look = () => {
      const start = row.scrollLeft > 1, end = row.scrollLeft + row.clientWidth < row.scrollWidth - 1;
      if (start || end) row.dataset.more = start && end ? "both" : start ? "start" : "end";
      else delete row.dataset.more;
    };
    const on = row.querySelector<HTMLElement>('[aria-selected="true"], [aria-checked="true"], [aria-pressed="true"]');
    if (on && row.scrollWidth > row.clientWidth) {
      const a = on.getBoundingClientRect(), b = row.getBoundingClientRect();
      const l = a.left - b.left + row.scrollLeft, r = l + a.width;
      if (l - EDGE < row.scrollLeft) row.scrollLeft = l - EDGE;
      else if (r + EDGE > row.scrollLeft + row.clientWidth) row.scrollLeft = r + EDGE - row.clientWidth;
    }
    look();
    row.addEventListener("scroll", look, { passive: true });
    const ro = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(look);
    ro?.observe(row);
    Array.from(row.children).forEach((c) => ro?.observe(c));
    return () => { row.removeEventListener("scroll", look); ro?.disconnect(); };
  }, [ref, value, count]);
}

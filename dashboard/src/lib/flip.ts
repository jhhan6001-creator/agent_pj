// Platform 4.30.0 · 자리 바꿈 (ADR 050). 거르기 · 정렬 · 「변경 n건 반영」처럼 사용자가 눌러서 줄의 자리가 바뀔 때,
//  남은 줄은 있던 자리에서 새 자리로 미끄러지고 새 줄은 옅게 나타난다(FLIP: 앞자리를 재고 → 바꾸고 → 거꾸로 놓았다가 풀기).
//  - 뒤에서 도착한 자료로 다시 그릴 때는 부르지 않는다(읽던 줄이 저절로 움직이지 않게)
//  - 줄에는 data-flip="고유 값" 을 단다. transform 만 바꾸고, 도중에 다시 바뀌면 지금 보이는 자리에서 이어 간다
import { useCallback, useLayoutEffect, useRef } from "react";
import { prefersReducedMotion } from "./motion";
import { toMs } from "./motionMath";

/** 화면 토큰(--dur-move · --ease-out …)을 읽는다. 값의 원본은 styles/design-tokens.css 하나다 */
export function motionToken(name: string, fallback: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
}

const LIMIT = 60; // 한 번에 움직이는 줄 수. 넘으면 앞에서부터만

export function useFlip<T extends HTMLElement>() {
  const ref = useRef<T | null>(null);
  const before = useRef<Map<string, DOMRect> | null>(null);

  /** 상태를 바꾸기 직전에 부른다: 지금 자리를 적어 둔다 */
  const capture = useCallback(() => {
    const root = ref.current;
    if (!root || prefersReducedMotion()) { before.current = null; return; }
    before.current = new Map([...root.querySelectorAll<HTMLElement>("[data-flip]")].slice(0, LIMIT).map((el) => [el.dataset.flip!, el.getBoundingClientRect()]));
  }, []);

  useLayoutEffect(() => {
    const prev = before.current, root = ref.current;
    if (!prev || !root) return;
    before.current = null;
    const move = toMs(motionToken("--dur-move", "280ms")), appear = toMs(motionToken("--dur-fast", "150ms")), easing = motionToken("--ease-out", "ease-out");
    const h = window.innerHeight;
    const els = [...root.querySelectorAll<HTMLElement>("[data-flip]")].slice(0, LIMIT);
    const now = new Map(els.map((el) => [el, el.getBoundingClientRect()])); // 먼저 모두 재고, 그다음에 움직인다
    const shift = new Map<Element, [number, number]>();
    for (const el of els) {
      const at = now.get(el)!, was = prev.get(el.dataset.flip!);
      if (at.bottom < 0 && (!was || was.bottom < 0)) continue;
      if (at.top > h && (!was || was.top > h)) continue;
      if (!was) { el.animate([{ opacity: 0 }, { opacity: 1 }], { duration: appear, easing }); continue; }
      // 구역이 통째로 밀리면 그 안의 줄은 구역을 따라간다: 줄은 구역보다 더 움직인 만큼만 옮긴다
      const [px, py] = shift.get(el.parentElement?.closest("[data-flip]") as Element) ?? [0, 0];
      const x = was.left - at.left, y = was.top - at.top;
      shift.set(el, [x, y]);
      if (Math.abs(x - px) < 1 && Math.abs(y - py) < 1) continue;
      el.animate([{ transform: `translate(${x - px}px, ${y - py}px)` }, { transform: "none" }], { duration: move, easing });
    }
  });
  return { ref, capture };
}

// Platform 4.50.0 · 그래프가 처음 화면에 들어올 때 왼쪽에서 오른쪽으로 한 번 그려진다(시간 축을 따라 읽는 방향).
//  자주 보는 숫자 칸이 아니라 관제 · 비용처럼 가끔 여는 그래프에만 쓴다. 한 번 그린 뒤에는 새 자료가 와도 다시 그리지 않는다.
import { useEffect, useRef } from "react";
import { motionToken } from "./flip";
import { prefersReducedMotion } from "./motion";

export const REVEAL_MS = 640;

/** 바깥 칸(box)이 화면에 들어오는지 보고 안쪽 칸(ref)을 잘라 그린다. 잘린 칸 자신을 지켜보면 브라우저가 보이지 않는 것으로 친다 */
export function useRevealOnce<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const box = useRef<T>(null);
  useEffect(() => {
    const el = ref.current, outer = box.current;
    if (!el || !outer || prefersReducedMotion() || typeof IntersectionObserver === "undefined") return;
    // CSS 전환으로 그린다: 화면을 바꾸는 중에도 그리기 단계에서만 돌고, 전환을 끈 환경에서는 바로 다 보인다
    el.style.clipPath = "inset(0 100% 0 0)";
    let t = 0;
    const done = () => { el.style.transition = ""; el.style.clipPath = ""; };
    const io = new IntersectionObserver((seen) => {
      if (!seen.some((x) => x.isIntersecting)) return;
      io.disconnect();
      el.style.transition = `clip-path ${REVEAL_MS}ms ${motionToken("--ease-in-out", "ease-in-out")}`;
      requestAnimationFrame(() => { el.style.clipPath = "inset(0 0 0 0)"; });
      el.addEventListener("transitionend", done, { once: true });
      t = window.setTimeout(done, REVEAL_MS + 200);
    }, { threshold: 0.25 });
    io.observe(outer);
    return () => { io.disconnect(); window.clearTimeout(t); done(); };
  }, []);
  return { box, ref };
}

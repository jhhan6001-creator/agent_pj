// Platform 4.69.0 · 떠 있는 단추 아래에 본문 단추가 깔리면 단추를 위로 비킨다 (lib/fabLift.ts)
//  스크롤 · 크기 바꿈이 멈춘 뒤에 한 번 잰다. 비킨 높이는 CSS 변수 --fab-lift 로만 넘긴다(움직임 줄이기면 바로 옮긴다)
import { useEffect, type RefObject } from "react";
import { countsAsControl, fabLift, type Box } from "../lib/fabLift";

const CONTROL = "button, a[href], input, select, textarea, [role=button]";

export function useFabLift(box: RefObject<HTMLElement | null>, target: RefObject<HTMLElement | null>, enabled: boolean): void {
  useEffect(() => {
    const host = box.current;
    if (!enabled || !host || typeof document.elementsFromPoint !== "function") { host?.style.removeProperty("--fab-lift"); return; }
    let timer = 0;
    const measure = () => {
      const el = target.current;
      if (!el || !el.isConnected) return;
      const now = parseFloat(host.style.getPropertyValue("--fab-lift")) || 0;
      const r = el.getBoundingClientRect();
      const base: Box = { top: r.top + now, bottom: r.bottom + now, left: r.left, right: r.right }; // 비키기 전 자리에서 잰다
      const hits: Box[] = [];
      for (const fx of [0.2, 0.5, 0.8]) for (const fy of [0.2, 0.5, 0.8]) {
        const x = base.left + (base.right - base.left) * fx, y = base.top + (base.bottom - base.top) * fy;
        for (const n of document.elementsFromPoint(x, y)) {
          if (host.contains(n) || n.closest("[role=dialog]")) continue;
          const c = n.closest<HTMLElement>(CONTROL);
          if (!c) continue;
          const b = c.getBoundingClientRect();
          if (countsAsControl(b, window.innerWidth)) hits.push(b);
          break;
        }
      }
      const lift = fabLift(base, hits, window.innerHeight);
      if (lift) host.style.setProperty("--fab-lift", `${lift}px`); else host.style.removeProperty("--fab-lift");
    };
    const later = () => { window.clearTimeout(timer); timer = window.setTimeout(measure, 160); };
    later();
    window.addEventListener("scroll", later, { passive: true, capture: true });
    window.addEventListener("resize", later);
    const mo = new MutationObserver(later);
    const main = document.querySelector("main");
    if (main) mo.observe(main, { childList: true, subtree: true });
    return () => {
      window.clearTimeout(timer); mo.disconnect();
      window.removeEventListener("scroll", later, { capture: true });
      window.removeEventListener("resize", later);
      host.style.removeProperty("--fab-lift");
    };
  }, [box, target, enabled]);
}

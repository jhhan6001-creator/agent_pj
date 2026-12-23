// Platform 4.19.0 · 사이드바 묶음(계획 5장): 선택 배경은 묶음마다 장식 요소 하나.
//   같은 묶음의 바로 옆 행으로 누를 때만 두 행의 실제 상단 차이만큼 200ms 이동한다. 멀거나 다른 묶음이면 새 자리에서 150ms 로 나타나고,
//   첫 진입 · 뒤로 · 직접 링크 · 크기 변경 · 동작 줄이기에서는 바로 놓인다. 글자와 아이콘은 움직이지 않는다.
import { useLayoutEffect, useRef, type MouseEvent, type ReactNode } from "react";
import { navKind } from "../lib/viewState";
import { prefersReducedMotion } from "../lib/motion";

const ROW = "[data-nav-row]";

export function NavGroup({ label, active, children, className = "" }: {
  label: string; /** 이 묶음에서 고른 행의 키. 없으면 빈 문자열 */ active: string; children: ReactNode; className?: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const mark = useRef<HTMLSpanElement>(null);
  const prev = useRef<string | null>(null);

  useLayoutEffect(() => {
    const b = box.current!, m = mark.current!;
    const place = (move: "slide" | "appear" | "still") => {
      const rows = Array.from(b.querySelectorAll<HTMLElement>(ROW));
      const to = rows.find((r) => r.dataset.navRow === active);
      if (!to) { m.dataset.move = "still"; m.style.opacity = "0"; return; }
      m.dataset.move = move;
      m.style.opacity = "1";
      // 4.30.0: offsetTop 은 정수로 깎여 반 픽셀(여백 0.5rem = 7.5px)이 어긋난다. 실제 자리를 그대로 옮긴다
      const from = b.getBoundingClientRect(), at = to.getBoundingClientRect();
      m.style.left = `${at.left - from.left}px`;
      m.style.width = `${at.width}px`;
      m.style.height = `${at.height}px`;
      m.style.transform = `translateY(${at.top - from.top}px)`;
    };
    const was = prev.current;
    prev.current = active;
    if (was === null || was === active || navKind() !== "push" || prefersReducedMotion()) place("still");
    else {
      const rows = Array.from(b.querySelectorAll<HTMLElement>(ROW));
      const i = rows.findIndex((r) => r.dataset.navRow === was), j = rows.findIndex((r) => r.dataset.navRow === active);
      // 빠르게 연달아 누르면 지금 보이는 위치에서 다시 잰다. 한 행 반보다 멀면 미끄러지지 않는다
      const gap = j < 0 ? Infinity : Math.abs(m.getBoundingClientRect().top - rows[j].getBoundingClientRect().top);
      place(i >= 0 && j >= 0 && Math.abs(i - j) === 1 && gap <= rows[j].offsetHeight * 1.75 ? "slide" : "appear");
    }
    let w = b.offsetWidth, h = b.offsetHeight;
    const ro = new ResizeObserver(() => {
      if (b.offsetWidth === w && b.offsetHeight === h) return; // 관찰을 시작할 때 한 번 오는 알림
      w = b.offsetWidth; h = b.offsetHeight;
      place("still");
    });
    ro.observe(b);
    return () => ro.disconnect();
  }, [active]);

  return (
    <div ref={box} role="group" aria-label={label} className={`relative ${className}`}>
      <span ref={mark} aria-hidden data-nav-mark className="nav-mark bg-surface shadow-raised-pill" />
      {children}
    </div>
  );
}

/** 앱 안 이동 링크: 새 탭으로 열기(Ctrl · 가운데 단추)는 브라우저에 맡긴다 */
export function linkTo(hash: string, open: () => void) {
  return {
    href: `#${hash}`,
    draggable: false,
    onClick: (e: MouseEvent<HTMLAnchorElement>) => {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
      e.preventDefault();
      open();
    },
  };
}

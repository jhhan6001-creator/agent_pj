// Platform 1.16.0 · 공유 슬라이딩 필 세그먼트 탭 (motion/react layoutId)
//   활성 배경 필이 탭 사이를 220ms 스프링 없이(감속 곡선) 미끄러진다. 운영체제 「동작 줄이기」면 MotionConfig 가 이동을 끈다.
//   키보드: ←/→ 로 다음 탭, Home/End 로 처음/끝 (WAI-ARIA tabs 패턴, 선택은 자동)
import { useId, useRef, type ReactNode } from "react";
import * as m from "motion/react-m";

export interface SegItem<T extends string> { id: T; label: ReactNode; badge?: ReactNode; title?: string; disabled?: boolean }

export function SegTabs<T extends string>({ items, value, onChange, label, className = "", size = "md", grow = false }: {
  items: SegItem<T>[]; value: T; onChange: (v: T) => void; label: string; className?: string; size?: "sm" | "md"; grow?: boolean;
}) {
  const uid = useId();
  const ref = useRef<HTMLDivElement>(null);
  const move = (dir: number | "home" | "end") => {
    const live = items.filter((i) => !i.disabled);
    const idx = live.findIndex((i) => i.id === value);
    const next = dir === "home" ? live[0] : dir === "end" ? live[live.length - 1] : live[(idx + dir + live.length) % live.length];
    if (!next) return;
    onChange(next.id);
    requestAnimationFrame(() => ref.current?.querySelector<HTMLButtonElement>(`[data-id="${CSS.escape(next.id)}"]`)?.focus());
  };
  return (
    <div ref={ref} role="tablist" aria-label={label} className={`seg-bar ${grow ? "w-full" : "w-fit max-w-full"} ${className}`}
      onKeyDown={(e) => {
        if (e.key === "ArrowRight") { e.preventDefault(); move(1); }
        else if (e.key === "ArrowLeft") { e.preventDefault(); move(-1); }
        else if (e.key === "Home") { e.preventDefault(); move("home"); }
        else if (e.key === "End") { e.preventDefault(); move("end"); }
      }}>
      {items.map((it) => {
        const on = it.id === value;
        return (
          <button key={it.id} type="button" role="tab" aria-selected={on} tabIndex={on ? 0 : -1} data-id={it.id} title={it.title}
            disabled={it.disabled} onClick={() => onChange(it.id)}
            className={`seg ${grow ? "flex-1" : ""} ${size === "sm" ? "px-2.5 py-1 text-xs" : ""} ${on ? "font-semibold text-fg-strong" : ""}`}>
            {on && <m.span layoutId={`seg-${uid}`} className="seg-pill" aria-hidden
              transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }} />}
            <span className="relative z-[1] inline-flex items-center justify-center gap-1.5">{it.label}{it.badge}</span>
          </button>
        );
      })}
    </div>
  );
}

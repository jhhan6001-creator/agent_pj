// Platform 4.13.0 · 분할 선택(9.4, MOTION_PLANS M-02)
//   표시기(알약) 하나를 줄 전체 폭으로 깔고 활성 탭 자리만 clip-path: inset() 으로 잘라 보인다. 전환은 clip-path 와 글자색만
//   (레이아웃 애니메이션 없음). 글자 굵기는 모든 탭 같게 고정해 선택할 때 뒤 탭이 밀리지 않는다. 모션 감소면 즉시 옮겨 간다.
//   키보드: ←/→ 로 다음 탭, Home/End 로 처음/끝 (WAI-ARIA tabs 패턴, 선택은 자동)
import { useLayoutEffect, useRef, useState, type ReactNode } from "react";

export interface SegItem<T extends string> { id: T; label: ReactNode; badge?: ReactNode; title?: string; disabled?: boolean }

export function SegTabs<T extends string>({ items, value, onChange, label, className = "", size = "md", grow = false }: {
  items: SegItem<T>[]; value: T; onChange: (v: T) => void; label: string; className?: string; size?: "sm" | "md"; grow?: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const rowRef = useRef<HTMLDivElement>(null);
  const [clip, setClip] = useState<string | null>(null);
  useLayoutEffect(() => {
    const row = rowRef.current;
    const btn = row?.querySelector<HTMLElement>(`[data-id="${CSS.escape(value)}"]`);
    if (!row || !btn) { setClip(null); return; }
    const update = () => {
      const l = btn.offsetLeft, r = row.offsetWidth - (btn.offsetLeft + btn.offsetWidth);
      setClip(`inset(0 ${r}px 0 ${l}px round 7px)`);
    };
    update();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(update); ro.observe(row); ro.observe(btn);
    return () => ro.disconnect();
  }, [value, items.length]);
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
      <div ref={rowRef} className={`seg-row ${grow ? "w-full" : ""}`}>
      {clip && <span aria-hidden className="seg-indicator-wrap"><span className="seg-indicator" style={{ clipPath: clip }} /></span>}
      {items.map((it) => {
        const on = it.id === value;
        return (
          <button key={it.id} type="button" role="tab" aria-selected={on} tabIndex={on ? 0 : -1} data-id={it.id} title={it.title}
            disabled={it.disabled} onClick={() => onChange(it.id)}
            className={`seg ${grow ? "flex-1" : ""} ${size === "sm" ? "px-2.5 py-1 text-xs" : ""} ${on ? "is-on" : ""}`}>
            <span className="relative z-[1] inline-flex items-center justify-center gap-1.5">{it.label}{it.badge}</span>
          </button>
        );
      })}
      </div>
    </div>
  );
}

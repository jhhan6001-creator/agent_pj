// Platform 4.14.0 · 세 번째 단계 구역 목록(계획안 10.0 · 9.4 「탭 안에 또 탭을 두지 않는다」).
//   데스크톱 ≥1024px: 왼쪽 220px 세로 목록(aria-current), 그보다 좁으면 <select> 하나.
//   세로 목록도 탭과 같은 키보드 규칙(↑/↓ · ←/→ · Home · End)을 쓴다.
import { useEffect, useRef, useState, type ReactNode } from "react";
import { IconLock } from "./icons/AxIcons";

const WIDE = "(min-width: 1024px)";
function useWide() {
  const get = () => typeof window !== "undefined" && !!window.matchMedia?.(WIDE).matches;
  const [wide, setWide] = useState(get);
  useEffect(() => {
    const mq = window.matchMedia?.(WIDE);
    if (!mq) return;
    const on = () => setWide(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return wide;
}

// locked: 팀장 전용 구역. 이름 뒤 Lock 14px + sr-only 「팀장 전용」(10.10)
export interface SubNavItem<T extends string> { id: T; label: string; icon?: ReactNode; count?: number; locked?: boolean }

export function SubNav<T extends string>({ items, value, onChange, label, className = "" }: {
  items: SubNavItem<T>[]; value: T; onChange: (v: T) => void; label: string; className?: string;
}) {
  const narrow = !useWide();
  const ref = useRef<HTMLDivElement>(null);
  if (narrow) {
    return (
      <label className={`block ${className}`}>
        <span className="sr-only">{label}</span>
        <select className="input w-full" value={value} onChange={(e) => onChange(e.target.value as T)} aria-label={label}>
          {items.map((it) => <option key={it.id} value={it.id}>{it.label}{it.locked ? " (팀장 전용)" : ""}{it.count ? ` (${it.count})` : ""}</option>)}
        </select>
      </label>
    );
  }
  const move = (dir: number | "home" | "end") => {
    const idx = items.findIndex((i) => i.id === value);
    const next = dir === "home" ? items[0] : dir === "end" ? items[items.length - 1] : items[(idx + dir + items.length) % items.length];
    if (!next) return;
    onChange(next.id);
    requestAnimationFrame(() => ref.current?.querySelector<HTMLButtonElement>(`[data-id="${CSS.escape(next.id)}"]`)?.focus());
  };
  return (
    <nav aria-label={label} className={`w-[220px] shrink-0 ${className}`}>
      <div ref={ref} role="tablist" aria-orientation="vertical" aria-label={label} className="flex flex-col gap-0.5"
        onKeyDown={(e) => {
          if (e.key === "ArrowDown" || e.key === "ArrowRight") { e.preventDefault(); move(1); }
          else if (e.key === "ArrowUp" || e.key === "ArrowLeft") { e.preventDefault(); move(-1); }
          else if (e.key === "Home") { e.preventDefault(); move("home"); }
          else if (e.key === "End") { e.preventDefault(); move("end"); }
        }}>
        {items.map((it) => {
          const on = it.id === value;
          return (
            <button key={it.id} type="button" role="tab" aria-selected={on} aria-current={on ? "page" : undefined} tabIndex={on ? 0 : -1}
              data-id={it.id} onClick={() => onChange(it.id)}
              className={`flex min-h-[2.25rem] items-center gap-2 rounded-lg px-3 text-left text-sm transition-colors duration-hover ${
                on ? "bg-surface font-semibold text-fg-strong shadow-raised-pill" : "text-fg-muted hover:bg-surface-hover hover:text-fg"}`}>
              {it.icon && <span className={on ? "text-accent-icon" : "text-fg-subtle"}>{it.icon}</span>}
              <span className="min-w-0 flex-1 truncate">{it.label}{it.locked && <><IconLock className="ml-1.5 inline h-3.5 w-3.5 align-[-2px] text-fg-subtle" aria-hidden="true" /><span className="sr-only"> 팀장 전용</span></>}</span>
              {!!it.count && <span className="num text-xs text-fg-muted">{it.count}</span>}
            </button>
          );
        })}
      </div>
    </nav>
  );
}

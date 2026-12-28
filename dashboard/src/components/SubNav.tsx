// Platform 4.14.0 · 세 번째 단계 구역 목록(계획안 10.0 · 9.4 「탭 안에 또 탭을 두지 않는다」).
//   PC ≥1200px: 왼쪽 220px 세로 목록(aria-current), 그보다 좁으면 <select> 하나.
//   4.30.0: 1024px 에서는 목록 옆 자리가 480px 뿐이라 관리 표의 이름이 한 글자씩 꺾였다. 목록과 본문은 .with-subnav 가 함께 접는다
//   세로 목록도 탭과 같은 키보드 규칙(↑/↓ · ←/→ · Home · End)을 쓴다.
import { useRef } from "react";
import { useMedia } from "../hooks/useIsMobile";
import { IconLock } from "./icons/AxIcons";

/** styles/instruments.css 의 .with-subnav 와 같은 값 */
const WIDE = "(min-width: 1200px)";

// locked: 팀장 전용 구역. 이름 뒤 Lock 14px + sr-only 「팀장 전용」(10.10)
// 4.30.0: 구역 이름은 글자만 쓴다. 그림은 왼쪽 큰 메뉴와 단추의 일이다
export interface SubNavItem<T extends string> { id: T; label: string; count?: number; locked?: boolean }

export function SubNav<T extends string>({ items, value, onChange, label, className = "" }: {
  items: SubNavItem<T>[]; value: T; onChange: (v: T) => void; label: string; className?: string;
}) {
  const narrow = !useMedia(WIDE);
  const ref = useRef<HTMLDivElement>(null);
  if (narrow) {
    return (
      <label className={`block ${className}`}>
        <span className="sr-only">{label}</span>
        <select className="input w-full md:max-w-[22rem]" value={value} onChange={(e) => onChange(e.target.value as T)} aria-label={label}>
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
              <span className="min-w-0 flex-1 truncate">{it.label}{it.locked && <><IconLock className="ml-1.5 inline h-3.5 w-3.5 align-[-2px] text-fg-subtle" aria-hidden="true" /><span className="sr-only"> 팀장 전용</span></>}</span>
              {!!it.count && <span className="num text-xs text-fg-muted">{it.count}</span>}
            </button>
          );
        })}
      </div>
    </nav>
  );
}

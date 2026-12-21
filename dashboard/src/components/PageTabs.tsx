// Platform 4.14.0 · 페이지 탭(계획안 9.4 · 10.0): 「장소를 바꾸는」 탭. 밑줄형, 밑줄은 움직이지 않는다(전환 즉시).
//   키보드는 SegTabs 와 같다: ←/→ 다음 탭, Home/End 처음/끝(WAI-ARIA tabs, 선택은 자동).
//   탭 패널은 id `${idBase}-panel` 로 aria-labelledby 를 잇는다(panelProps).
import { useRef, type ReactNode } from "react";

export interface PageTabItem<T extends string> { id: T; label: ReactNode; count?: number; title?: string; disabled?: boolean }

export function pageTabIds(idBase: string, id: string) {
  return { tab: `${idBase}-tab-${id}`, panel: `${idBase}-panel` };
}

export function PageTabs<T extends string>({ items, value, onChange, label, idBase = "ptab", right, className = "" }: {
  items: PageTabItem<T>[]; value: T; onChange: (v: T) => void; label: string; idBase?: string; right?: ReactNode; className?: string;
}) {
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
    <div className={`page-tabs ${className}`}>
      <div ref={ref} role="tablist" aria-label={label} className="page-tabs-row"
        onKeyDown={(e) => {
          if (e.key === "ArrowRight") { e.preventDefault(); move(1); }
          else if (e.key === "ArrowLeft") { e.preventDefault(); move(-1); }
          else if (e.key === "Home") { e.preventDefault(); move("home"); }
          else if (e.key === "End") { e.preventDefault(); move("end"); }
        }}>
        {items.map((it) => {
          const on = it.id === value;
          const ids = pageTabIds(idBase, it.id);
          return (
            <button key={it.id} id={ids.tab} type="button" role="tab" aria-selected={on} aria-controls={ids.panel} tabIndex={on ? 0 : -1}
              data-id={it.id} title={it.title} disabled={it.disabled} onClick={() => onChange(it.id)} className="page-tab">
              {it.label}
              {!!it.count && <span className="page-tab-count num">{it.count}</span>}
            </button>
          );
        })}
      </div>
      {right && <div className="ml-auto flex shrink-0 items-center gap-2 pb-1.5">{right}</div>}
    </div>
  );
}

/** 탭 패널 속성: <div {...pageTabPanelProps("ptab", value)}> */
export function pageTabPanelProps(idBase: string, value: string) {
  const ids = pageTabIds(idBase, value);
  return { id: ids.panel, role: "tabpanel" as const, "aria-labelledby": ids.tab, tabIndex: 0 };
}

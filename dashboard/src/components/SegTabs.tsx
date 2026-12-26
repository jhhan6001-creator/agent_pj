// Platform 4.13.0 · 분할 선택(9.4, MOTION_PLANS M-02)
//   표시기(알약) 하나를 줄 전체 폭으로 깔고 활성 탭 자리만 clip-path: inset() 으로 잘라 보인다. 전환은 clip-path 와 글자색만
//   (레이아웃 애니메이션 없음). 글자 굵기는 모든 탭 같게 고정해 선택할 때 뒤 탭이 밀리지 않는다. 모션 감소면 즉시 옮겨 간다.
//   키보드: ←/→ 로 다음 탭, Home/End 로 처음/끝 (WAI-ARIA tabs 패턴, 선택은 자동)
//   4.30.0 SegChoice: 화면을 바꾸는 것이 아니라 값 하나를 고르는 자리(글자 크기 · 앱 고르기 · 일정 종류). 생김새와 키보드는 같고 뜻만 radio 다
import { useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { useRowScroll } from "../hooks/useRowScroll";

export interface SegItem<T extends string> { id: T; label: ReactNode; badge?: ReactNode; title?: string; disabled?: boolean }
interface SegProps<T extends string> {
  items: SegItem<T>[]; value: T; onChange: (v: T) => void; label: string; className?: string; size?: "sm" | "md"; grow?: boolean;
}

/** 고른 자리만 보이게 표시기를 자른다. 좁은 화면에서 두 줄로 접혀도 맞도록 위 · 아래까지 잰다 */
function useIndicator(value: string, count: number) {
  const rowRef = useRef<HTMLDivElement>(null);
  const [clip, setClip] = useState<string | null>(null);
  useLayoutEffect(() => {
    const row = rowRef.current;
    const btn = row?.querySelector<HTMLElement>(`[data-id="${CSS.escape(value)}"]`);
    if (!row || !btn) { setClip(null); return; }
    const update = () => {
      const l = btn.offsetLeft, t = btn.offsetTop;
      const r = row.offsetWidth - (l + btn.offsetWidth), b = row.offsetHeight - (t + btn.offsetHeight);
      setClip(`inset(${t}px ${r}px ${b}px ${l}px round 7px)`);
    };
    update();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(update); ro.observe(row); ro.observe(btn);
    return () => ro.disconnect();
  }, [value, count]);
  return { rowRef, indicator: clip && <span aria-hidden className="seg-indicator-wrap"><span className="seg-indicator" style={{ clipPath: clip }} /></span> };
}

/** ←/→(값 고르기는 ↑/↓ 도) · Home · End. 옮긴 자리가 곧 고른 자리이고 초점도 따라간다. 넘치면 고른 것이 보이게 민다 */
function useSegKeys<T extends string>({ items, value, onChange }: SegProps<T>, vertical = false) {
  const ref = useRef<HTMLDivElement>(null);
  useRowScroll(ref, value, items.length);
  const move = (dir: number | "home" | "end") => {
    const live = items.filter((i) => !i.disabled);
    const idx = live.findIndex((i) => i.id === value);
    const next = dir === "home" ? live[0] : dir === "end" ? live[live.length - 1] : live[(idx + dir + live.length) % live.length];
    if (!next) return;
    onChange(next.id);
    requestAnimationFrame(() => ref.current?.querySelector<HTMLButtonElement>(`[data-id="${CSS.escape(next.id)}"]`)?.focus());
  };
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key === "ArrowRight" || (vertical && e.key === "ArrowDown")) { e.preventDefault(); move(1); }
    else if (e.key === "ArrowLeft" || (vertical && e.key === "ArrowUp")) { e.preventDefault(); move(-1); }
    else if (e.key === "Home") { e.preventDefault(); move("home"); }
    else if (e.key === "End") { e.preventDefault(); move("end"); }
  };
  return { ref, onKeyDown };
}

const segClass = (on: boolean, grow: boolean, size: "sm" | "md") =>
  `seg ${grow ? "flex-1" : ""} ${size === "sm" ? "px-2.5 py-1 text-xs" : ""} ${on ? "is-on" : ""}`;
const Face = ({ it }: { it: SegItem<string> }) => (
  <span className="relative z-10 inline-flex items-center justify-center gap-1.5">{it.label}{it.badge}</span>
);

export function SegTabs<T extends string>(props: SegProps<T>) {
  const { items, value, onChange, label, className = "", size = "md", grow = false } = props;
  const { rowRef, indicator } = useIndicator(value, items.length);
  const keys = useSegKeys(props);
  return (
    <div {...keys} role="tablist" aria-label={label} className={`seg-bar ${grow ? "w-full" : "w-fit max-w-full"} ${className}`}>
      <div ref={rowRef} className={`seg-row ${grow ? "w-full" : ""}`}>
        {indicator}
        {items.map((it) => {
          const on = it.id === value;
          return (
            <button key={it.id} type="button" role="tab" aria-selected={on} tabIndex={on ? 0 : -1} data-id={it.id} title={it.title}
              disabled={it.disabled} onClick={() => onChange(it.id)} className={segClass(on, grow, size)}><Face it={it} /></button>
          );
        })}
      </div>
    </div>
  );
}

/** 값 하나 고르기. wrap 이면 자리가 모자랄 때 옆으로 밀지 않고 두 칸씩 접는다(휴대폰) */
export function SegChoice<T extends string>({ wrap = false, ...props }: SegProps<T> & { wrap?: boolean }) {
  const { items, value, onChange, label, className = "", size = "md", grow = false } = props;
  const { rowRef, indicator } = useIndicator(value, items.length);
  const keys = useSegKeys(props, true);
  const none = !items.some((i) => i.id === value);
  return (
    <div {...keys} role="radiogroup" aria-label={label} className={`seg-bar ${grow ? "w-full" : "w-fit max-w-full"} ${className}`}>
      <div ref={rowRef} className={`seg-row ${grow ? "w-full" : ""}`} data-wrap={wrap || undefined}>
        {indicator}
        {items.map((it, i) => {
          const on = it.id === value;
          return (
            <button key={it.id} type="button" role="radio" aria-checked={on} tabIndex={on || (none && i === 0) ? 0 : -1} data-id={it.id} title={it.title}
              disabled={it.disabled} onClick={() => onChange(it.id)} className={segClass(on, grow, size)}><Face it={it} /></button>
          );
        })}
      </div>
    </div>
  );
}

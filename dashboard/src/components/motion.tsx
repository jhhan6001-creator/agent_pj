// Platform 1.0.2 · 모션 공통 컴포넌트 (헤어라인 톤 유지: 글로우·그라데이션 대신 1px 선과 명도 변화로만 반응)
import { useId, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { ChevronRight } from "lucide-react";
import { useChangePulse, usePresence } from "../lib/motion";

/** 숫자 표시. 1.14.0: 숫자를 굴리지 않고 바로 최종값을 그리며, 값이 바뀐 순간에만 한 번 밝아진다.
 *  문자열("-" 등)은 그대로 보여 준다 */
export function AnimatedNumber({ value, className = "" }: { value: number | string; className?: string }) {
  const pulse = useChangePulse(value);
  const n = typeof value === "number" ? value : Number(String(value).replace(/,/g, ""));
  const numeric = Number.isFinite(n) && value !== "" && value !== "-";
  // 4.50.0: 값이 바뀐 순간 새 숫자가 늘면 아래에서, 줄면 위에서 들어온다(굴리지는 않는다). 처음 그릴 때는 그대로
  const last = useRef<{ n: number; dir: "up" | "down" | undefined; pulse: number }>({ n, dir: undefined, pulse });
  if (numeric && last.current.pulse !== pulse) last.current = { n, dir: n === last.current.n ? undefined : n > last.current.n ? "up" : "down", pulse };
  if (!numeric) return <span className={className}>{value}</span>;
  return <span key={pulse} className={`${className} ${pulse ? "num-tick" : ""}`} data-roll={pulse ? last.current.dir : undefined}>{value}</span>;
}

/** 회색 막대가 천천히 밝아지는 로딩 자리표시 (텍스트 "불러오는 중…" 대체) */
export function SkeletonRows({ rows = 4, cols = [8, 18, 4], className = "drow" }: { rows?: number; cols?: number[]; className?: string }) {
  return (
    <div role="status" aria-label="불러오는 중" className="divide-y divide-line">
      {Array.from({ length: rows }).map((_, r) => (
        <div key={r} className={className}>
          {cols.map((w, c) => (
            <span key={c} className="skel h-3" style={{ width: `${w}rem`, flex: c === 1 ? "1 1 auto" : undefined, animationDelay: `${r * 90}ms` } as CSSProperties} />
          ))}
        </div>
      ))}
    </div>
  );
}

/** 4.13.0 (M-03): 화면 이동은 즉시. key 로 화면마다 새로 마운트하는 동작(상태 초기화)만 남긴다 */
export function PageEnter({ children, k }: { children: ReactNode; k: string }) {
  return <div key={k}>{children}</div>;
}

/** 1.15.0 펼침 목록(드롭다운 계열) — 단추 아래로 4px 내려오며 나타난다. 열기 250ms · 닫기 150ms, 곡선 cubic-bezier(0.2, 0, 0, 1).
 *  닫힌 동안은 inert 라 클릭 · 초점을 받지 않는다. 연속으로 누르면 CSS transition 이 현재 위치에서 반대로 이어진다. */
export function Disclosure({ summary, children, className = "", defaultOpen = false, lazy = false }: {
  summary: ReactNode; children: ReactNode; className?: string; defaultOpen?: boolean; /** 펼칠 때 내용을 만든다(펼친 뒤 불러오는 기록) */ lazy?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const id = useId();
  return (
    <div className={className}>
      <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen((o) => !o)}
        className="disclose-btn inline-flex min-h-[2rem] items-center gap-1.5 rounded-md py-1 text-left hover:text-fg-strong">
        <ChevronRight aria-hidden className={`disclose-chevron h-3.5 w-3.5 shrink-0 ${open ? "rotate-90" : ""}`} />
        {summary}
      </button>
      <Fold id={id} open={open} lazy={lazy}>{children}</Fold>
    </div>
  );
}

/** 4.30.0 펼침만. 여는 단추가 다른 곳에 있을 때(목록의 「다른 작업」) Disclosure 와 같은 움직임을 쓴다.
 *  lazy 는 펼칠 때 내용을 만들고 접히는 움직임이 끝난 뒤 치운다(줄마다 입력란이 딸린 긴 목록) */
export function Fold({ open, id, lazy = false, children }: { open: boolean; id?: string; lazy?: boolean; children: ReactNode }) {
  const { mounted } = usePresence(open, 220);
  return (
    <div id={id} className="disclose" data-state={open ? "open" : "closed"} inert={!open || undefined}>
      <div className="disclose-inner"><div className="disclose-body">{lazy && !mounted ? null : children}</div></div>
    </div>
  );
}

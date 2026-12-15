// Platform 1.0.2 · 모션 공통 컴포넌트 (헤어라인 톤 유지: 글로우·그라데이션 대신 1px 선과 명도 변화로만 반응)
import { useId, useState, type CSSProperties, type ReactNode } from "react";
import { ChevronRight } from "lucide-react";
import { useChangePulse } from "../lib/motion";

/** 숫자 표시. 1.14.0: 숫자를 굴리지 않고 바로 최종값을 그리며, 값이 바뀐 순간에만 한 번 밝아진다.
 *  문자열("-" 등)은 그대로 보여 준다 */
export function AnimatedNumber({ value, className = "" }: { value: number | string; className?: string }) {
  const numeric = typeof value === "number" && Number.isFinite(value);
  const pulse = useChangePulse(value);
  if (!numeric) return <span className={className}>{value}</span>;
  return <span key={pulse} className={`${className} ${pulse ? "num-tick" : ""}`}>{value}</span>;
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

/** 페이지 전환 시 내용만 살짝 올라오며 나타난다 (key 가 바뀌면 다시 재생) */
export function PageEnter({ children, k }: { children: ReactNode; k: string }) {
  return <div key={k} className="page-enter">{children}</div>;
}

/** 1.15.0 펼침 목록(드롭다운 계열) — 단추 아래로 4px 내려오며 나타난다. 열기 250ms · 닫기 150ms, 곡선 cubic-bezier(0.2, 0, 0, 1).
 *  닫힌 동안은 inert 라 클릭 · 초점을 받지 않는다. 연속으로 누르면 CSS transition 이 현재 위치에서 반대로 이어진다. */
export function Disclosure({ summary, children, className = "", defaultOpen = false }: {
  summary: ReactNode; children: ReactNode; className?: string; defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const id = useId();
  return (
    <div className={className}>
      <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen((o) => !o)}
        className="inline-flex min-h-[2rem] items-center gap-1.5 rounded-sm py-1 text-left hover:text-fg-strong">
        <ChevronRight aria-hidden className={`disclose-chevron h-3.5 w-3.5 shrink-0 ${open ? "rotate-90" : ""}`} />
        {summary}
      </button>
      <div id={id} className="disclose" data-state={open ? "open" : "closed"} inert={!open || undefined}>
        <div className="disclose-inner"><div className="disclose-body">{children}</div></div>
      </div>
    </div>
  );
}

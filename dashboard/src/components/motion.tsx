// Platform 1.0.2 · 모션 공통 컴포넌트 (헤어라인 톤 유지: 글로우·그라데이션 대신 1px 선과 명도 변화로만 반응)
import type { CSSProperties, ReactNode } from "react";
import { useChangePulse, useCountUp } from "../lib/motion";

/** 숫자 카운트업. 문자열("-" 등)은 그대로 보여 준다 */
export function AnimatedNumber({ value, className = "" }: { value: number | string; className?: string }) {
  const numeric = typeof value === "number" && Number.isFinite(value);
  const shown = useCountUp(numeric ? (value as number) : 0);
  const pulse = useChangePulse(value);
  if (!numeric) return <span className={className}>{value}</span>;
  return (
    <span key={pulse} className={`${className} ${pulse ? "num-tick" : ""}`} aria-label={String(value)}>
      <span aria-hidden>{Math.round(shown)}</span>
    </span>
  );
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

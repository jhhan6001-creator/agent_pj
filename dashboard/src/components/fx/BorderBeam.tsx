// RD-AX Design Asset Pack v2.0 — Active Energy Border Beam (magicuidesign/magicui pattern, pure CSS)
// 사용 가드레일: 현재 실행 중인 AI 과제 카드, 연결 완료 상태 카드에만 제한적으로 사용 (정적 카드 남용 금지)
import type { CSSProperties } from "react";

export interface BorderBeamProps {
  colorFrom?: string;
  colorTo?: string;
  durationSec?: number;
  className?: string;
}

export function BorderBeam({
  colorFrom = "#01B2BA",
  colorTo = "#22D3EE",
  durationSec = 4.5,
  className = "",
}: BorderBeamProps) {
  const style: CSSProperties = {
    background: `conic-gradient(from 0deg, transparent 0deg, transparent 275deg, ${colorFrom} 325deg, ${colorTo} 355deg, transparent 360deg)`,
    animation: `spin ${durationSec}s linear infinite`,
  };
  return (
    <div
      aria-hidden
      className={`pointer-events-none absolute inset-0 overflow-hidden rounded-[inherit] p-[1px] motion-reduce:hidden ${className}`}
      style={{
        WebkitMask: "linear-gradient(#fff 0 0) content-box, linear-gradient(#fff 0 0)",
        WebkitMaskComposite: "xor",
        maskComposite: "exclude",
      }}
    >
      <div className="absolute left-1/2 top-1/2 aspect-square w-[220%] -translate-x-1/2 -translate-y-1/2" style={style} />
    </div>
  );
}

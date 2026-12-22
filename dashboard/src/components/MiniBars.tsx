// Platform 4.29.0 · 활동 막대 (ADR 049): 시간 칸마다 얇은 막대 하나. 높이는 건수이고, 빈 칸은 기준선만 남는다.
//  - 여러 줄을 나란히 둘 때는 max 를 같은 값으로 넘긴다(줄마다 다른 기준이면 높이를 비교할 수 없다)
//  - 오류가 있던 칸은 빨강, 지금 실행 중인 칸은 밝은 청록. 숫자는 막대의 title 과 aria-label 로도 읽힌다
import type { CSSProperties } from "react";

export default function MiniBars({ values, errors, max, live = false, label, titleOf, className = "" }: {
  values: number[]; errors?: number[]; max?: number; live?: boolean; label?: string; titleOf?: (index: number) => string; className?: string;
}) {
  const top = Math.max(1, max ?? 0, ...values);
  return (
    <span className={`mini-bars ${className}`} role={label ? "img" : undefined} aria-label={label} aria-hidden={label ? undefined : true}>
      {values.map((v, i) => (
        <i key={i} title={titleOf?.(i)} data-tone={(errors?.[i] ?? 0) > 0 ? "danger" : live && i === values.length - 1 ? "live" : undefined}
          style={v > 0 || (live && i === values.length - 1) ? { "--h": Math.max(0.18, v / top) } as CSSProperties : undefined} />
      ))}
    </span>
  );
}

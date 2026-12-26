// Platform 4.30.0 · 작업마다 언제 시작해 언제 끝나는지 한 줄에 하나씩 (ADR 050). 개요서와 표준 레퍼런스 과제가 같은 그림을 쓴다
//  막대는 눈으로 견주는 몫이고, 몇 주부터 몇 주까지인지는 이름 아래에 글로 적는다
import type { CSSProperties } from "react";
import { DISCIPLINE_LABEL, type WorkPackage } from "../api/client";

/** 개요서의 직군은 "HW" "기획" "공통" 처럼 섞여 온다 */
const FIELD: Record<string, string> = { ...DISCIPLINE_LABEL, common: "공통" };
const fieldName = (d?: string) => (d ? FIELD[d.trim().toLowerCase()] ?? d : "");

/** 시작 주와 끝 주로 바꾸고, 모두 몇 주짜리 판인지 정한다 */
export function weeksOf(packages?: WorkPackage[], total?: number) {
  const works = (packages ?? []).map((w) => { const from = Math.max(1, w.start_week ?? 1); return { ...w, from, to: from + Math.max(1, w.duration_weeks ?? 1) - 1 }; });
  return { works, weeks: Math.max(total ?? 0, ...works.map((w) => w.to), 1) };
}

export default function WorkWeeks({ works, weeks }: ReturnType<typeof weeksOf>) {
  return (
    <ul className="brief-works">
      {works.map((w, i) => (
        <li key={i} className="grid grid-cols-1 items-center gap-1.5 sm:grid-cols-[minmax(160px,1fr)_2fr] sm:gap-6">
          <div><p>{w.name}</p><small><span className="num">{w.from === w.to ? `${w.from}주` : `${w.from} ~ ${w.to}주`}</span>{w.discipline && <span>{fieldName(w.discipline)}</span>}{w.deliverable && <span>{w.deliverable}</span>}</small></div>
          <span className="weeks-bar" style={{ "--from": `${((w.from - 1) / weeks) * 100}%`, "--wide": `${((w.to - w.from + 1) / weeks) * 100}%` } as CSSProperties} aria-hidden><i /></span>
        </li>
      ))}
    </ul>
  );
}

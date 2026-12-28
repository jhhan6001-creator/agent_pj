// Platform 4.30.0 · 차트 말풍선 (ADR 050): 모든 차트가 같은 유리판 하나를 쓴다. 날짜 → 계열 표시 · 이름 · 값, 더해도 뜻이 있을 때만 합계.
//  같은 값이 화면의 「표로 보기」에도 있으므로 말풍선이 유일한 읽는 길이 되지 않는다. 글자는 글자색, 계열 색은 앞의 표시에만 쓴다
import type { ReactNode } from "react";

/** recharts 의 <Tooltip content={<ChartTip … />} /> 가 active · payload · label 을 채운다 */
export default function ChartTip({ active, payload, label, fmt = String, total = false, line = false }: {
  active?: boolean; payload?: any[]; label?: ReactNode; fmt?: (v: any) => string; /** 쌓은 막대처럼 합이 뜻을 가질 때 */ total?: boolean; /** 선 차트는 짧은 선으로 표시한다 */ line?: boolean;
}) {
  const rows = (payload ?? []).filter((p) => p.value !== null && p.value !== undefined);
  if (!active || !rows.length) return null;
  return (
    <div className="chart-tip glass-thick">
      <p>{label}</p>
      <dl>
        {rows.map((p) => (
          <div key={String(p.dataKey)}><dt><i className="key" data-line={line || undefined} style={{ backgroundColor: p.stroke && line ? p.stroke : p.color || p.fill }} aria-hidden />{p.name}</dt><dd className="num">{fmt(p.value)}</dd></div>
        ))}
        {total && rows.length > 1 && <div data-total><dt>합계</dt><dd className="num">{fmt(rows.reduce((s, p) => s + (Number(p.value) || 0), 0))}</dd></div>}
      </dl>
    </div>
  );
}

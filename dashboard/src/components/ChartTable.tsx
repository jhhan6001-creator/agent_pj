// Platform 4.15.0 · 9.12 · 10.10 차트 옆 「표로 보기」. 같은 값을 표로 보여 준다(값 없음은 「기록 없음」).
// 4.15.0 9.12 · 10.10: 모든 차트에 같은 값의 「표로 보기」
export function ChartTable<R extends Record<string, unknown>>({ caption, rows, cols }: {
  caption: string; rows: R[]; cols: { key: keyof R; label: string; fmt?: (v: any) => string; num?: boolean }[];
}) {
  return (
    <details className="border-t border-line px-5 py-2 text-sm">
      <summary className="cursor-pointer select-none py-1 text-fg-muted hover:text-fg">표로 보기</summary>
      <div className="max-h-72 overflow-auto">
        <table className="w-full text-left text-sm">
          <caption className="sr-only">{caption}</caption>
          <thead><tr className="border-b border-line">{cols.map((c) => <th key={String(c.key)} scope="col" className={`eyebrow py-2 pr-3 ${c.num ? "text-right" : ""}`}>{c.label}</th>)}</tr></thead>
          <tbody className="divide-y divide-line">
            {rows.map((r, i) => <tr key={i}>{cols.map((c) => {
              const v = r[c.key];
              return <td key={String(c.key)} className={`py-1.5 pr-3 ${c.num ? "num text-right" : ""}`}>{v === null || v === undefined ? "기록 없음" : c.fmt ? c.fmt(v) : String(v)}</td>;
            })}</tr>)}
          </tbody>
        </table>
      </div>
    </details>
  );
}

export type BomRow = {
  refdes: string; value: string; unit: string; symbol: string; footprint: string;
  mpn: string; manufacturer: string; lifecycle: string; stock?: number | string; exists: boolean;
};

export function BomTable({ rows, url }: { rows: BomRow[]; url: string }) {
  if (!rows.length) return null;
  return <section className="rounded-xl border border-line p-4">
    <div className="mb-3 flex items-center justify-between">
      <h3 className="font-semibold">부품표 · {rows.length}개</h3>
      <a className="text-accent underline-offset-2 hover:underline" href={url}>엑셀 받기</a>
    </div>
    <div className="overflow-x-auto">
      <table className="w-full whitespace-nowrap text-left text-sm">
        <thead className="text-fg-muted"><tr>
          {["부품", "값", "품번 · 제조사", "기호", "풋프린트", "공급 상태", "재고"].map(h =>
            <th className="pb-2 pr-5 font-normal" key={h}>{h}</th>)}
        </tr></thead>
        <tbody>{rows.map(r => <tr key={r.refdes} className="border-t border-line">
          {[r.refdes, [r.value, r.unit].filter(Boolean).join(" "), [r.mpn, r.manufacturer].filter(Boolean).join(" · "),
            r.symbol, r.footprint, r.exists && r.lifecycle !== "unknown" ? r.lifecycle : "미확인", r.stock ?? "미확인"]
            .map((v, i) => <td className="py-2 pr-5 tabular-nums" key={i}>{v === "" ? "—" : v}</td>)}
        </tr>)}</tbody>
      </table>
    </div>
  </section>;
}

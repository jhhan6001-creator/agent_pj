// 부품표. 4.30.0 (ADR 050): 공급이 괜찮은 줄에는 색이 없고, 단종 · 미확인만 눈에 띈다. 재고는 자릿수를 맞춰 오른쪽에 세운다
import { countText, partValue, supplyState } from "../../lib/bench";
import { IconSheet } from "../icons/AxIcons";
import { Word } from "../ui";

export type BomRow = {
  refdes: string; value: string; unit: string; symbol: string; footprint: string;
  mpn: string; manufacturer: string; lifecycle: string; stock?: number | string | null; exists: boolean;
};

export function BomTable({ rows, url }: { rows: BomRow[]; url: string }) {
  if (!rows.length) return null;
  return (
    <section className="card" aria-label="부품표">
      <div className="sec-h"><h2>부품표</h2><span className="sec-n">{rows.length}개</span>
        <div className="sec-acts"><a className="btn-quiet" href={url}><IconSheet className="h-4 w-4" />엑셀 받기</a></div>
      </div>
      <div className="m-table-wrap">
        <table className="m-cards m-pack bench-table">
          <thead className="thead-band"><tr>
            <th className="th">부품</th><th className="th">값</th><th className="th">품번</th><th className="th">풋프린트</th><th className="th">공급</th><th className="th th-num">재고</th>
          </tr></thead>
          <tbody>
            {rows.map((r) => {
              const s = supplyState(r), stock = countText(r.stock);
              return (
                <tr key={r.refdes} data-hl={`bom-${r.refdes}`}>
                  <td className="td"><b className="num">{r.refdes}</b></td>
                  <td className="td" data-label="값" data-head>{partValue(r.value, r.unit) || <i>값 없음</i>}</td>
                  <td className="td" data-label="품번" data-same={(!!r.mpn && r.mpn === r.value) || undefined}>{r.mpn ? <>{r.mpn}{r.manufacturer && <small>{r.manufacturer}</small>}</> : <i>정하지 않음</i>}</td>
                  <td className="td" data-label="풋프린트">{r.footprint || <i>정하지 않음</i>}{r.symbol && <small data-tucked>{r.symbol}</small>}</td>
                  <td className="td" data-label="공급" data-end><Word tone={s.tone} shape={s.shape}>{s.text}</Word></td>
                  <td className="td td-num" data-label="재고" data-say>{stock || <i>미확인</i>}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

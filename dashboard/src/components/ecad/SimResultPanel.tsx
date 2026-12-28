// 시뮬레이션 결과. 4.30.0 (ADR 050): 항목마다 계산한 값과 기준을 나란히 놓고, 넘긴 값에만 색을 쓴다
import { checkState, simName } from "../../lib/bench";
import { metricText } from "../../lib/library";
import { knit } from "../../lib/text";
import FileImage from "../FileImage";
import { IconDownload } from "../icons/AxIcons";
import { Word } from "../ui";

export type Simulation = {
  id: string; status: string; reason?: string; image?: string;
  measures: { metric: string; value: number | null; unit: string; verdict: string; requirement?: string }[];
};

export function SimResultPanel({ cases, url }: { cases: Simulation[]; url: (name: string) => string }) {
  if (!cases.length) return null;
  return (
    <section className="card" aria-label="시뮬레이션">
      <div className="sec-h"><h2>시뮬레이션</h2><span className="sec-note">계산한 값입니다. 실제로 잰 값이 아닙니다.</span></div>
      {cases.map((c) => {
        const s = checkState(c.status);
        return (
          <div key={c.id} className="sim-case" data-plain={!c.image || undefined}>
            <div className="min-w-0">
              <p className="sim-h"><b title={c.id}>{simName(c.id)}</b><Word tone={s.tone} shape={s.shape}>{s.text}</Word></p>
              {c.reason && <p className="sim-why">{knit(c.reason)}</p>}
              {c.measures.length > 0 && (
                <table className="sim-table">
                  <thead><tr><th>항목</th><th>계산값</th><th>기준</th><th>판정</th></tr></thead>
                  <tbody>{c.measures.map((m) => {
                    const v = checkState(m.verdict);
                    return (
                      <tr key={m.metric}>
                        <th scope="row" title={m.metric}>{simName(m.metric)}</th>
                        <td className="num"><b>{m.value === null ? "값 없음" : metricText(m.value, m.unit)}</b></td>
                        <td className="num">{m.requirement ? knit(m.requirement) : "기준 없음"}</td>
                        <td><Word tone={v.tone} shape={v.shape}>{v.text}</Word></td>
                      </tr>
                    );
                  })}</tbody>
                </table>
              )}
            </div>
            {c.image && (
              <figure>
                <FileImage loading="lazy" alt={`${simName(c.id)} 시뮬레이션 파형`} src={url(c.image)} lost="파형 그림을 불러오지 못했습니다" />
                <figcaption><a className="btn-quiet" href={url(`sim_${c.id}.csv`)}><IconDownload className="h-4 w-4" />파형 CSV 받기</a></figcaption>
              </figure>
            )}
          </div>
        );
      })}
    </section>
  );
}

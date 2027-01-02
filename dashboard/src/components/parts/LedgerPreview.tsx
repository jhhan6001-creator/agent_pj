// Platform 4.76.0 · 부품 대장 미리 보기 (계획안 4장 2절, ADR 077)
//  올리기 전에 한 번 본다: 몇 판으로 무엇이 바뀌는지 → 걸린 건수 → 열 이름과 단위 대응 → 고칠 줄.
//  · 규격 충돌 품번은 이번 판에 들어가지 않는다. 필수 정격이 빈 행은 「자료 필요」로 남고 비슷한 품번 값으로 채우지 않는다.
import type { LedgerCount, LedgerReport } from "../../api/client";
import { countText } from "../../lib/bench";
import { Word } from "../ui";

const COUNTS: { key: LedgerCount; name: string; warn: boolean }[] = [
  { key: "conflicts", name: "규격 충돌", warn: true }, { key: "gaps", name: "자료 필요", warn: true }, { key: "no_source", name: "출처 없음", warn: true },
  { key: "eol", name: "단종", warn: false }, { key: "no_checked_at", name: "가격 확인일 없음", warn: false }, { key: "duplicates", name: "중복 품번", warn: false },
  { key: "bad_numbers", name: "숫자가 아닌 칸", warn: true }, { key: "skipped", name: "건너뛴 행", warn: true }, { key: "unmapped", name: "쓰지 않는 열", warn: false },
];
const STATE: Record<string, string> = { unmapped: "쓰지 않음", duplicate: "같은 칸이 앞에 있음", unit_unknown: "단위를 모름" };
const FIRST = 5;

function Few({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null;
  return (
    <div className="ledger-few">
      <h4>{title}</h4>
      <ul>{items.slice(0, FIRST).map((x) => <li key={x}>{x}</li>)}</ul>
      {items.length > FIRST && <small>외 {items.length - FIRST}건</small>}
    </div>
  );
}

export default function LedgerPreview({ r }: { r: LedgerReport }) {
  const d = r.diff?.counts, conv = r.columns.filter((c) => c.state !== "ok" || c.unit_from || c.field !== c.column);
  return (
    <div className="ledger-preview" aria-label="부품 대장 미리 보기">
      <p className="ledger-lead">
        <b className="num">{countText(r.kept)}행</b>을 <b className="num">{r.version_next ?? 1}판</b>으로 올립니다.
        {d && <span> 추가 {countText(d.added)} · 빠짐 {countText(d.removed)} · 값 바뀜 {countText(d.changed)}</span>}
      </p>
      <dl className="ledger-counts">
        {COUNTS.map((c) => {
          const n = r.counts[c.key] ?? 0;
          return <div key={c.key} data-zero={n === 0 || undefined}><dt>{c.name}</dt><dd>{n > 0 && c.warn ? <Word tone="warn" shape="warn">{countText(n)}</Word> : <span className="num">{countText(n)}</span>}</dd></div>;
        })}
      </dl>
      {conv.length > 0 && <div className="m-table-wrap">
        <table className="rig-table ledger-cols">
          <caption className="sr-only">열 이름과 단위 대응</caption>
          <thead className="thead-band"><tr><th className="th" scope="col">파일의 열</th><th className="th" scope="col">대장 칸</th><th className="th" scope="col">단위</th></tr></thead>
          <tbody>{conv.map((c) => (
            <tr key={c.column}>
              <th scope="row" className="td">{c.column}</th>
              <td className="td">{c.state === "ok" ? c.label : <Word tone={c.state === "unmapped" ? "muted" : "warn"} shape={c.state === "unmapped" ? undefined : "warn"}>{STATE[c.state]}</Word>}</td>
              <td className="td num">{c.state === "ok" && c.unit_from ? `${c.unit_from} → ${c.unit_to}${c.factor !== 1 ? ` (×${c.factor})` : ""}` : c.state === "ok" ? c.unit_to || "—" : "—"}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>}
      <div className="ledger-fix">
        <Few title="규격 충돌 · 이번 판에서 뺌" items={r.conflicts.map((c) => `${c.mpn} (${c.lines.join(", ")}행): ${c.fields.join(", ")}`)} />
        <Few title="자료 필요" items={r.gaps.map((g) => `${g.mpn}: ${g.missing.join(", ")}`)} />
        <Few title="숫자가 아닌 칸" items={r.bad_numbers} />
        <Few title="건너뛴 행" items={r.skipped} />
        <Few title="출처 없음" items={r.no_source} />
      </div>
    </div>
  );
}

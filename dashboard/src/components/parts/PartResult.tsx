// Platform 4.30.0 · 부품 추천의 결과 (ADR 047 · 050): 고른 품번 세 개 → 품목마다 후보 비교표
//  한 표에 권장 · 대안 · 자료 필요 · 제외가 함께 선다. 요구는 머리에, 값은 칸에 있고, 걸린 칸만 색이 있어서 싼 부품이 왜 빠졌는지 그 자리에서 읽힌다.
import { useState, type CSSProperties } from "react";
import { fmtDay, type PartPick, type PartRecommendation, type PartRole } from "../../api/client";
import { ROLE_NAME, assumedText, countText, pickCols, pickRows, voltRows, type PickRow, type RoleKey } from "../../lib/bench";
import { knit } from "../../lib/text";
import { Word } from "../ui";

const ROLES: RoleKey[] = ["driver_ic", "inductor", "sense_resistor"];
const mW = (w: number) => `${(w * 1000).toFixed(0)}\u00a0mW`;

/** 입력 전압과 LED 직렬 전압: 이름 | 한 축의 막대 | 값 */
export function VoltPlot({ form }: { form: Record<string, string> }) {
  const { rows, max } = voltRows(form);
  if (!rows.length) return <p className="volts-none">입력 전압과 LED를 적으면 두 범위를 한 축에 그립니다.</p>;
  return (
    <dl className="volts">
      {rows.map((r) => (
        <div key={r.key} data-k={r.key}>
          <dt>{r.name}</dt>
          <dd><span className="volts-bar" aria-hidden><i style={{ "--from": `${(r.from / max) * 100}%`, "--to": `${(r.to / max) * 100}%` } as CSSProperties} /></span><b className="num">{r.text}</b></dd>
        </div>
      ))}
    </dl>
  );
}

/** 고른 품번 세 개. 표보다 먼저 읽는 답이다 */
export function PickCells({ roles }: { roles: PartRecommendation["roles"] }) {
  return (
    <dl className="cells picks">
      {ROLES.map((k) => {
        const p = roles[k].recommended;
        return (
          <div key={k}>
            <dt className="cell-h">{ROLE_NAME[k]}</dt>
            <dd>{p ? <><b>{p.mpn}</b><span>{[p.manufacturer, p.approval_label].filter(Boolean).join(", ")}</span></>
              : <Word tone="warn" shape="warn">{roles[k].need || k === "driver_ic" ? "맞는 품번 없음" : "계산하지 않음"}</Word>}</dd>
          </div>
        );
      })}
    </dl>
  );
}

function Supply({ s }: { s: PartPick["supply"] }) {
  return (
    <>
      <td className="td td-num" data-label="단가">{s.price_krw !== null ? <>{countText(s.price_krw)}원{(s.price_qty || s.checked_at) && <small>{[s.price_qty && `${countText(s.price_qty)}개 기준`, s.checked_at && `${fmtDay(s.checked_at)} 확인`].filter(Boolean).join(", ")}</small>}</> : <i>미확인</i>}
        <small data-folded>재고 {s.stock !== null ? `${countText(s.stock)}개` : "미확인"}</small><small data-folded>납기 {s.lead_weeks !== null ? `${s.lead_weeks}주` : "미확인"}</small></td>
      <td className="td td-num" data-label="재고" data-spread>{s.stock !== null ? `${countText(s.stock)}개` : <i>미확인</i>}</td>
      <td className="td td-num" data-label="납기" data-spread>{s.lead_weeks !== null ? `${s.lead_weeks}주` : <i>미확인</i>}</td>
    </>
  );
}

const PLACE: Record<PickRow["place"], "accent" | "neutral" | "warn" | "muted"> = { pick: "accent", alt: "neutral", need: "warn", out: "muted" };

function Row({ row, cols, loss }: { row: PickRow; cols: ReturnType<typeof pickCols>; loss: boolean }) {
  const { part: p } = row, gone = p.checks.find((c) => c.name === "사용 상태");
  const paper = p.evidence.datasheet && `${p.evidence.datasheet}${p.evidence.page ? ` ${p.evidence.page}쪽` : ""}`;
  return (
    <tr data-place={row.place}>
      <td className="td"><Word tone={PLACE[row.place]} shape={row.place === "need" ? "warn" : undefined}>{row.tag}</Word></td>
      <th scope="row" className="td"><b>{p.mpn}</b><small>{p.manufacturer && `${p.manufacturer}, `}{gone ? <Word tone="danger" shape="stop">{p.approval_label}</Word> : p.approval_label}</small>{row.now && <small>지금 쓰는 부품</small>}{paper && <small data-folded>{paper}</small>}</th>
      {cols.map((c) => {
        const v = p.checks.find((x) => x.name === c.name);
        const at = v?.status === "fail" ? "out" : v?.status === "need_data" ? "need" : undefined;
        return (
          <td key={c.name} className="td" data-label={c.name} data-ask={c.need} data-bad={at}>
            {!v ? <i>해당 없음</i> : at === "need" ? <Word tone="warn" shape="warn">값 없음</Word> : at === "out" ? <Word tone="danger" shape="stop">{knit(v.text || "없음")}</Word> : <span className="num">{knit(v.text ?? "")}</span>}
            {v?.note && <small>{knit(v.note)}</small>}
          </td>
        );
      })}
      {loss && <td className="td td-num" data-label="직류 저항 손실">{p.loss_W !== null ? mW(p.loss_W) : <i>미확인</i>}</td>}
      <Supply s={p.supply} />
      <td className="td" data-label="근거" data-spread>{paper || <i>문서 없음</i>}</td>
    </tr>
  );
}

const FIRST = { need: 2, out: 3 }, MORE = 20;

/** 품목 하나: 바꿀 때 드는 일 → 후보 비교표 → 요구를 셈한 식 */
export function RoleTable({ role, r, formula, asked }: { role: RoleKey; r: PartRole; formula?: string; /** 「지금 쓰는 부품」에 적은 품번 */ asked: string }) {
  const [extra, setExtra] = useState(0);
  const all = pickRows(r), cols = pickCols(all), loss = all.some((x) => x.part.loss_W !== null);
  let need = FIRST.need + extra, out = FIRST.out + extra;
  const rows = all.filter((x) => (x.place === "need" ? need-- > 0 : x.place === "out" ? out-- > 0 : true));
  const rest = all.length - rows.length;
  const swap = r.current && r.recommended && r.impact, same = swap && r.current!.mpn === r.recommended!.mpn, d = r.loss_delta_W;
  return (
    <section className="role" aria-label={ROLE_NAME[role]}>
      <div className="role-h">
        <h3>{ROLE_NAME[role]}</h3>
        {r.empty && r.detail && <Word tone="warn" shape="warn" wrap>{knit(r.detail.replace(/\.$/, ""))}</Word>}
        {swap && (same ? <p>지금 쓰는 부품이 그대로 권장입니다.</p> : <p><span>지금 {r.current!.mpn}에서 바꾸면 {r.impact!.replaceable ? <b>그대로 대체할 수 있습니다.</b> : <Word tone="warn" shape="warn" wrap>{r.impact!.work.join(", ")}</Word>}</span>
          {d !== undefined && <span>직류 저항 손실 {d === 0 ? "같음" : `${mW(Math.abs(d))} ${d > 0 ? "늘어남" : "줄어듦"}`}</span>}</p>)}
        {asked && !r.current && all.length > 0 && <Word tone="warn" shape="warn" wrap>부품표에 「{asked}」 품번이 없어 비교하지 못했습니다</Word>}
      </div>
      {rows.length > 0 && <div className="m-table-wrap">
        <table className="m-cards rig-table pick-table">
          <caption className="sr-only">{ROLE_NAME[role]} 후보 {all.length}개</caption>
          <thead className="thead-band"><tr>
            <th className="th" scope="col">판정</th><th className="th" scope="col">품번</th>
            {cols.map((c) => <th key={c.name} className="th" scope="col">{c.name}{c.need && <small>{c.need}</small>}</th>)}
            {loss && <th className="th th-num" scope="col">손실<small>직류 저항</small></th>}
            <th className="th th-num" scope="col">단가</th><th className="th th-num" scope="col" data-spread>재고</th><th className="th th-num" scope="col" data-spread>납기</th><th className="th" scope="col" data-spread>근거</th>
          </tr></thead>
          <tbody>{rows.map((x) => <Row key={`${x.place}-${x.part.mpn}`} row={x} cols={cols} loss={loss} />)}</tbody>
        </table>
      </div>}
      {(rest > 0 || formula) && <div className="role-end">
        {rest > 0 && <button type="button" className="btn-quiet" onClick={() => setExtra(extra + MORE)}>빠진 후보 {Math.min(rest, MORE)}개 더 보기</button>}
        {formula && <p><b>계산</b> {formula}</p>}
      </div>}
    </section>
  );
}

/** 결과 끝의 한 묶음: 어떤 값을 가정했고, 무엇을 넣지 않은 계산인가 */
export function Assumptions({ res }: { res: PartRecommendation }) {
  const assumed = assumedText(res.requirement), said = Object.values(res.roles).map((r) => r.detail);
  return (
    <ul className="role-notes">
      <li>후보는 사내 승인, 재고, 납기, 단가, 손실, 높이 순으로 세웁니다.</li>
      {assumed && <li>적지 않은 값은 기본값으로 계산했습니다: {assumed}.</li>}
      {[...res.ratings.notes.filter((n) => !said.includes(n)), ...res.caveats].map((c) => <li key={c}>{c}</li>)}
    </ul>
  );
}

export const ROLE_ORDER = ROLES;

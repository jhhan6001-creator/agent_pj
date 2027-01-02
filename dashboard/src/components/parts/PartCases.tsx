// Platform 4.76.0 · 회로 사례 (계획안 4장 6절 H1, ADR 077)
//  회로 담당이 지금 조건과 탈락 사례를 사례(예: H02)로 등록한다. 등록 때의 조건표 · 후보는 지문과 함께 남는다.
//  [다시 돌리기]는 최신 대장으로 같은 조건을 돌려 조건표 · 후보가 같은지, 달라진 줄과 대장에 없는 품번을 보인다.
//  검토자는 후보마다 사유가 맞는지 표시하고 맞음 · 다름을 남긴다. 등록한 사람은 자기 사례를 검토하지 않는다(팀장 제외).
import { useCallback, useEffect, useMemo, useState } from "react";
import { api, fmtNear, type CaseCand, type CaseExpect, type CasePlace, type PartCase, type PartCases as Cases, type PartRecommendation } from "../../api/client";
import { ROLE_NAME, type RoleKey } from "../../lib/bench";
import { knit } from "../../lib/text";
import { PersonTag } from "../People";
import { Word } from "../ui";

const PLACE_KO: Record<CasePlace, string> = { recommended: "권장", alternative: "대안", need_data: "자료 필요", excluded: "제외" };
const STATE: Record<CaseExpect["state"], { word: string; tone: "accent" | "warn" | "danger" }> = {
  match: { word: "같음", tone: "accent" }, differ: { word: "다름", tone: "danger" }, reason_differs: { word: "사유 다름", tone: "warn" },
  not_in_ledger: { word: "대장에 없음", tone: "warn" },
};
const role = (r: string) => ROLE_NAME[r as RoleKey] ?? r;

/** 지금 추천 결과의 후보 줄. 사례에 넣을 탈락 사례를 여기서 고른다 */
function candsOf(res: PartRecommendation): CaseCand[] {
  const out: CaseCand[] = [];
  for (const [k, r] of Object.entries(res.roles)) {
    if (r.recommended) out.push({ role: k, mpn: r.recommended.mpn, place: "recommended", reasons: r.recommended.reasons });
    r.alternatives.forEach((p) => out.push({ role: k, mpn: p.mpn, place: "alternative", reasons: p.reasons }));
    r.need_data.forEach((p) => out.push({ role: k, mpn: p.mpn, place: "need_data", reasons: p.reasons }));
    r.excluded.forEach((p) => out.push({ role: k, mpn: p.mpn, place: "excluded", reasons: p.reasons }));
  }
  return out;
}

function Register({ projectId, res, body, onDone }: { projectId: string; res: PartRecommendation; body: Record<string, any>; onDone: (c: PartCase) => void }) {
  const cands = useMemo(() => candsOf(res).filter((c) => c.place === "excluded" || c.place === "need_data"), [res]);
  const [code, setCode] = useState("");
  const [title, setTitle] = useState("");
  const [pick, setPick] = useState<Record<string, boolean>>({});
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const key = (c: CaseCand) => `${c.role}:${c.mpn}`;
  const send = async () => {
    if (!code.trim() || busy) { setErr(code.trim() ? "" : "사례 번호를 적어 주세요"); return; }
    setBusy(true); setErr("");
    try {
      const expect = cands.filter((c) => pick[key(c)]).map((c) => ({ mpn: c.mpn, role: c.role, outcome: c.place, reason: c.reasons[0] ?? "" }));
      onDone(await api.addPartCase(projectId, { code, title, conditions: body, expect }));
      setCode(""); setTitle(""); setPick({});
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="case-new">
      <div className="case-new-h">
        <label className="label" htmlFor="case-code">사례 번호</label>
        <input id="case-code" className="input" value={code} placeholder="H02" maxLength={20} autoComplete="off" onChange={(e) => setCode(e.target.value)} />
        <label className="label" htmlFor="case-title">이름</label>
        <input id="case-title" className="input" value={title} placeholder="정전류 LED 2개 직렬 100 mA" maxLength={120} onChange={(e) => setTitle(e.target.value)} />
      </div>
      {cands.length > 0 && <fieldset className="case-pick">
        <legend>탈락 사례로 남길 후보</legend>
        {cands.map((c) => (
          <label key={key(c)}>
            <input type="checkbox" checked={!!pick[key(c)]} onChange={(e) => setPick({ ...pick, [key(c)]: e.target.checked })} />
            <span><b>{c.mpn}</b> {role(c.role)} · {PLACE_KO[c.place]}{c.reasons[0] && <small>{knit(c.reasons[0])}</small>}</span>
          </label>
        ))}
      </fieldset>}
      {err && <p role="alert" className="rig-err">{err}</p>}
      <div className="goal-end"><small>위 추천의 조건과 후보를 그대로 남깁니다</small><button type="button" className="btn-ghost" disabled={busy} onClick={() => void send()}>{busy ? "등록하는 중" : "이 조건을 사례로 등록"}</button></div>
    </div>
  );
}

function Expect({ rows }: { rows: CaseExpect[] }) {
  if (!rows.length) return <p className="case-note">탈락 사례를 넣지 않았습니다.</p>;
  return (
    <div className="m-table-wrap">
      <table className="rig-table case-table">
        <caption className="sr-only">탈락 사례 대조</caption>
        <thead className="thead-band"><tr><th className="th" scope="col">품번</th><th className="th" scope="col">기대</th><th className="th" scope="col">지금 결과</th><th className="th" scope="col">대조</th></tr></thead>
        <tbody>{rows.map((x) => (
          <tr key={`${x.role}-${x.mpn}`}>
            <th scope="row" className="td"><b>{x.mpn}</b><small>{role(x.role)}</small></th>
            <td className="td">{x.outcome_label}{x.reason && <small>{knit(x.reason)}</small>}</td>
            <td className="td">{x.got_label}{x.got_reasons[0] && <small>{knit(x.got_reasons[0])}</small>}</td>
            <td className="td"><Word tone={STATE[x.state].tone} shape={x.state === "match" ? "ok" : "warn"}>{STATE[x.state].word}</Word></td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

function Review({ projectId, c, onDone }: { projectId: string; c: PartCase; onDone: (c: PartCase) => void }) {
  const [wrong, setWrong] = useState<Record<string, boolean>>({});
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const key = (x: CaseCand) => `${x.role}:${x.mpn}`;
  const send = async (verdict: "agree" | "disagree") => {
    setBusy(true); setErr("");
    try {
      const marks = c.snapshot.candidates.map((x) => ({ role: x.role, mpn: x.mpn, mark: wrong[key(x)] ? "wrong" as const : "ok" as const, note: "" }));
      onDone(await api.reviewPartCase(projectId, c.id, { verdict, fingerprint: c.fingerprint, note, marks }));
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const anyWrong = Object.values(wrong).some(Boolean);
  return (
    <div className="case-review">
      <fieldset className="case-pick">
        <legend>사유가 틀린 후보를 표시합니다</legend>
        {c.snapshot.candidates.map((x) => (
          <label key={key(x)}>
            <input type="checkbox" checked={!!wrong[key(x)]} onChange={(e) => setWrong({ ...wrong, [key(x)]: e.target.checked })} />
            <span><b>{x.mpn}</b> {role(x.role)} · {PLACE_KO[x.place]}{x.reasons[0] && <small>{knit(x.reasons.join(", "))}</small>}</span>
          </label>
        ))}
      </fieldset>
      <label className="label" htmlFor={`note-${c.id}`}>검토 의견</label>
      <textarea id={`note-${c.id}`} className="input" rows={2} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
      {err && <p role="alert" className="rig-err">{err}</p>}
      <div className="goal-end">
        <button type="button" className="btn-quiet" disabled={busy || (!anyWrong && !note.trim())} onClick={() => void send("disagree")}>다른 곳이 있음</button>
        <button type="button" className="btn-primary" disabled={busy || anyWrong} onClick={() => void send("agree")}>사유가 모두 맞음</button>
      </div>
    </div>
  );
}

function CaseCard({ projectId, c, canReview, onDone }: { projectId: string; c: PartCase; canReview: boolean; onDone: (c: PartCase) => void }) {
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  const [err, setErr] = useState("");
  const replay = async () => {
    setBusy(true); setErr("");
    try { onDone(await api.replayPartCase(projectId, c.id)); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const l = c.last, same = l && l.same_conditions && l.same_candidates && !l.unregistered.length;
  return (
    <li className="case">
      <div className="case-h">
        <h3><b>{c.code}</b>{c.title && <span>{c.title}</span>}</h3>
        <div className="shelf-meta"><span className="num">대장 {c.ledger_version ? `${c.ledger_version}판` : "판 없음"}</span><PersonTag email={c.created_by} /><span className="num">{fmtNear(c.created_at)}</span>
          {c.reviewed ? <Word tone={c.reviewed.verdict === "agree" ? "accent" : "warn"} shape={c.reviewed.verdict === "agree" ? "ok" : "warn"}>{c.reviewed.verdict === "agree" ? "검토 맞음" : "검토 다름"}</Word> : <Word tone="muted">검토 전</Word>}</div>
        <div className="sec-acts">
          {canReview && <button type="button" className="btn-quiet" aria-expanded={open} onClick={() => setOpen(!open)}>검토</button>}
          <button type="button" className="btn-ghost" disabled={busy} onClick={() => void replay()}>{busy ? "돌리는 중" : "다시 돌리기"}</button>
        </div>
      </div>
      {err && <p role="alert" className="rig-err">{err}</p>}
      <Expect rows={l ? l.expect_check : c.expect_check} />
      {l && <div className="case-last">
        <p>{same ? <Word tone="accent" shape="ok">조건표 · 후보 같음</Word> : <Word tone="warn" shape="warn" wrap>{[!l.same_conditions && "조건표 달라짐", !l.same_candidates && "후보 달라짐", l.unregistered.length > 0 && `대장에 없는 품번 ${l.unregistered.join(", ")}`].filter(Boolean).join(" · ")}</Word>}
          <span className="num">대장 {l.ledger_version ? `${l.ledger_version}판` : "판 없음"} · {fmtNear(l.at)}</span></p>
        {(l.conditions.length > 0 || l.candidates.length > 0) && <ul className="case-diff">
          {l.conditions.map((d) => <li key={d.item}><b>{d.item}</b> {String(d.before ?? "없음")} → {String(d.after ?? "없음")}</li>)}
          {l.candidates.map((d) => <li key={`${d.role}-${d.mpn}`}><b>{d.mpn}</b> {role(d.role)} · {d.before ? PLACE_KO[d.before.place] : "없음"} → {d.after ? PLACE_KO[d.after.place] : "없음"}
            {d.after?.reasons[0] && <small>{knit(d.after.reasons[0])}</small>}</li>)}
        </ul>}
      </div>}
      {open && canReview && <Review projectId={projectId} c={c} onDone={(x) => { onDone(x); setOpen(false); }} />}
      {c.reviews.length > 0 && <ul className="case-reviews">{c.reviews.slice(0, 3).map((r) => (
        <li key={`${r.reviewer}-${r.at}`}><PersonTag email={r.reviewer} /><span>{r.verdict === "agree" ? "맞음" : "다름"}{r.marks.some((m) => m.mark === "wrong") && ` · 틀린 줄 ${r.marks.filter((m) => m.mark === "wrong").map((m) => m.mpn).join(", ")}`}</span>
          {r.note && <small>{r.note}</small>}<span className="num">대장 {r.ledger_version ? `${r.ledger_version}판` : "판 없음"} · {fmtNear(r.at)}</span></li>
      ))}</ul>}
    </li>
  );
}

export default function PartCases({ projectId, res, body }: { projectId: string; res: PartRecommendation | null; body: Record<string, any> | null }) {
  const [data, setData] = useState<Cases | null>();
  const load = useCallback(() => { api.partCases(projectId).then(setData).catch(() => setData(null)); }, [projectId]);
  useEffect(load, [load]);
  const put = (c: PartCase) => setData((d) => d && { ...d, cases: d.cases.some((x) => x.id === c.id) ? d.cases.map((x) => (x.id === c.id ? c : x)) : [...d.cases, c] });
  if (data === undefined) return null;
  return (
    <section className="card" aria-label="회로 사례">
      <div className="sec-h"><h2>회로 사례</h2><span className="sec-note">같은 조건으로 다시 돌려 조건표와 후보가 같은지 봅니다</span></div>
      {data === null && <p className="case-note"><Word tone="warn" shape="warn">사례를 불러오지 못했습니다</Word> <button type="button" className="btn-quiet" onClick={load}>다시 불러오기</button></p>}
      {data && (data.cases.length ? <ul className="cases">{data.cases.map((c) => <CaseCard key={c.id} projectId={projectId} c={c} canReview={data.can.review} onDone={put} />)}</ul>
        : <p className="case-note">아직 등록한 사례가 없습니다.</p>)}
      {data?.can.register && (res && body ? <Register projectId={projectId} res={res} body={body} onDone={put} />
        : <p className="case-note">부품 추천을 받은 뒤 그 조건을 사례로 등록합니다.</p>)}
    </section>
  );
}

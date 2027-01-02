// Platform 4.99.0 · 시뮬레이션 범위 실행(5.0 단위 20, ADR 101): 등록 모델을 한 입력의 범위로 돌려 표 · 경계값 · 실패 사례 · 독립 수치 대조를 보인다
//  · 빠진 입력은 기본값으로 메우지 않는다. 허용 기준은 출처가 있어야 판정에 쓴다
//  · 외부 해석기(ngspice)가 없으면 실행 불가로 두고 결과를 지어내지 않는다. 기록(SIM-n)은 같은 조건으로 다시 돌려 결과 지문을 견준다
import { useCallback, useEffect, useMemo, useState } from "react";
import { fmtNear } from "../../api/client";
import { engApi, type SimBody, type SimModel, type SimRec, type SimResult } from "../../api/engExt";
import LoadState from "../LoadState";
import { PersonTag } from "../People";
import { Word } from "../ui";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
const ROW_KO = { pass: "기준 충족", fail: "기준 미충족", computed: "계산함", failed: "계산 실패" } as const;
const g6 = (v?: number | null) => (v === undefined || v === null ? "" : Number(v.toPrecision(6)).toString());

function SimView({ r }: { r: SimResult }) {
  if (r.status !== "computed") return <p className="sc-why sc-pad"><Word tone="warn" shape="warn" wrap>{r.detail}</Word></p>;
  const key = r.sweep?.key;
  return (
    <div className="sc-result">
      <p className="pl-sum">{r.summary}</p>
      {r.bounds && r.bounds.length > 0 && <ul className="pl-ev">{r.bounds.map((b, i) => <li key={i}>경계값 {key} = <span className="num">{g6(b.x)}</span>({g6(b.between[0])}과 {g6(b.between[1])} 사이, 이후 {b.to === "fail" ? "기준 미충족" : "기준 충족"})</li>)}</ul>}
      <div className="m-table-wrap"><table className="rig-table sc-table"><caption className="sr-only">범위 실행 결과 표</caption>
        <thead><tr>{key && <th className="th num">{key}</th>}<th className="th num">{r.output_label} ({r.unit})</th><th className="th num">독립 수치 대조</th><th className="th">판정</th></tr></thead>
        <tbody>{r.rows.map((row, i) => (
          <tr key={i}>{key && <td className="td num">{g6(row.x)}</td>}<td className="td num">{g6(row.y)}</td><td className="td num">{g6(row.ref)}</td>
            <td className="td"><Word tone={row.status === "pass" ? "accent" : row.status === "computed" ? "neutral" : "danger"}>{ROW_KO[row.status]}</Word>
              {row.why && <span className="block sc-why">{row.why}</span>}</td></tr>))}</tbody></table></div>
      <p className="sc-why">계산: {r.engine} · 대조: {r.reference?.method}{r.reference?.ok === false ? " · 불일치, 결과를 쓰기 전에 확인이 필요합니다" : ""} · 결과 지문 <span className="num">{r.result_print}</span></p>
    </div>
  );
}

export default function SimRunsSection({ projectId, tick, toast }: { projectId: string; tick: number; toast: Toast }) {
  const [models, setModels] = useState<SimModel[] | null>(null);
  const [runs, setRuns] = useState<SimRec[]>([]);
  const [edit, setEdit] = useState(false);
  const [lost, setLost] = useState("");
  const [b, setB] = useState<SimBody>({ model_id: "", inputs: {}, sweep: { key: "", start: "", stop: "", steps: "11" }, criterion: { op: "<=", limit: "", source: "" } });
  const [res, setRes] = useState<SimResult | null>(null);
  const [open, setOpen] = useState<SimRec | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const load = useCallback(async () => {
    try { const r = await engApi.sims(projectId); setModels(r.models); setRuns(r.runs); setEdit(r.access.edit); setLost(""); }
    catch (e) { setLost((e as Error).message); }
  }, [projectId]);
  useEffect(() => { void load(); }, [load, tick]);
  const model = useMemo(() => models?.find((m) => m.model_id === b.model_id), [models, b.model_id]);
  const act = async <T,>(fn: () => Promise<T>, then: (r: T) => void) => {
    setBusy(true); setErr("");
    try { then(await fn()); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  if (!models) return <LoadState what="시뮬레이션을" lost={lost} retry={load} />;
  const runnable = models.filter((m) => m.sweep);

  return (
    <>
      <section className="card" aria-label="시뮬레이션">
        <div className="sec-h"><h2>시뮬레이션 범위 실행</h2><span className="sec-n num">{runs.length}</span></div>
        <p className="sec-note sc-pad">등록 모델만 돌립니다. 빠진 입력은 기본값으로 메우지 않고, 닫힌 식 결과는 식과 독립인 수치 적분으로 한 번 더 풀어 차이를 남깁니다.
          모델 식 밖의 현상과 실측은 확인하지 않습니다.</p>
        {err && <p role="alert" className="rig-err">{err}</p>}
        <div className="rig-form">
          <label className="wide"><span className="label">모델</span><select className="input" value={b.model_id} onChange={(e) => { setB({ ...b, model_id: e.target.value, inputs: {}, sweep: { ...b.sweep, key: "" } }); setRes(null); }}>
            <option value="">고르기</option>{runnable.map((m) => <option key={m.model_id} value={m.model_id}>{m.title}</option>)}</select></label>
          {model && model.required.map((k) => (
            <label key={k}><span className="label">{k}{model.units?.[k] ? ` (${model.units[k]})` : ""}{b.sweep.key === k ? " · 범위로 바꿈" : ""}</span>
              <input className="input num" inputMode="decimal" disabled={b.sweep.key === k} value={b.inputs[k] ?? ""} onChange={(e) => setB({ ...b, inputs: { ...b.inputs, [k]: e.target.value } })} /></label>))}
          {model && <>
            <label><span className="label">바꿀 입력</span><select className="input" value={b.sweep.key} onChange={(e) => setB({ ...b, sweep: { ...b.sweep, key: e.target.value } })}>
              <option value="">한 점만 계산</option>{model.required.map((k) => <option key={k} value={k}>{k}</option>)}</select></label>
            {b.sweep.key && <>
              <label><span className="label">시작값</span><input className="input num" inputMode="decimal" value={b.sweep.start} onChange={(e) => setB({ ...b, sweep: { ...b.sweep, start: e.target.value } })} /></label>
              <label><span className="label">끝값</span><input className="input num" inputMode="decimal" value={b.sweep.stop} onChange={(e) => setB({ ...b, sweep: { ...b.sweep, stop: e.target.value } })} /></label>
              <label><span className="label">점 수(2–101)</span><input className="input num" inputMode="numeric" value={b.sweep.steps} onChange={(e) => setB({ ...b, sweep: { ...b.sweep, steps: e.target.value } })} /></label></>}
            <label><span className="label">허용 기준 ({model.output}, {model.output_unit})</span>
              <span className="ff-layer"><select className="input" value={b.criterion.op} onChange={(e) => setB({ ...b, criterion: { ...b.criterion, op: e.target.value as "<=" | ">=" } })}>
                <option value="<=">이하</option><option value=">=">이상</option></select>
                <input className="input num" inputMode="decimal" value={b.criterion.limit} onChange={(e) => setB({ ...b, criterion: { ...b.criterion, limit: e.target.value } })} /></span></label>
            <label><span className="label">기준 출처</span><input className="input" maxLength={200} value={b.criterion.source} onChange={(e) => setB({ ...b, criterion: { ...b.criterion, source: e.target.value } })} /></label>
          </>}
        </div>
        <div className="sc-go">
          <button type="button" className="btn-ghost" disabled={busy || !model} onClick={() => void act(() => engApi.simPreview(projectId, b), (r) => { setRes(r.result); setOpen(null); })}>미리보기</button>
          {edit && <button type="button" className="btn-primary" disabled={busy || !model} onClick={() => void act(() => engApi.simRecord(projectId, b),
            (r) => { setOpen(r.run); setRes(null); toast(`${r.run.label}로 기록했습니다.`, "ok"); void load(); })}>{busy ? "계산하는 중" : "실행 기록 남기기"}</button>}</div>
        <details className="sc-report sc-pad"><summary>모델별 범위 실행 한계</summary>
          <ul className="pl-ev">{models.map((m) => <li key={m.model_id}><b>{m.title}</b> <span className="sc-why">{m.sweep ? `대조: ${m.reference}. ` : ""}{m.limit}</span></li>)}</ul></details>
      </section>
      {(res || open) && <section className="card" aria-label="시뮬레이션 결과">
        <div className="sec-h"><h2>{open ? open.label : "미리보기"}</h2>{!open && <small>저장하지 않았습니다</small>}
          {open && edit && <div className="sec-acts"><button type="button" className="btn-ghost" disabled={busy} onClick={() => void act(() => engApi.simRerun(projectId, open.id),
            (r) => { setOpen(r.run); setNote(r.detail); toast(r.detail, r.same ? "ok" : "err"); void load(); })}>같은 조건으로 다시 실행</button></div>}</div>
        {open && <p className="shelf-meta sc-pad"><PersonTag email={open.created_by} /><span className="num">{fmtNear(open.created_at)}</span>{open.rerun_of && <span>재실행 기록</span>}</p>}
        {note && open && <p role="status" className="sc-pad"><Word tone="accent" shape="ok" wrap>{note}</Word></p>}
        {(open?.result ?? res) && <SimView r={(open?.result ?? res)!} />}
      </section>}
      {runs.length > 0 && <section className="card" aria-label="시뮬레이션 기록">
        <div className="sec-h"><h2>실행 기록</h2><span className="sec-n num">{runs.length}</span></div>
        <ul className="base-list">{runs.map((r) => (
          <li key={r.id}><div><b>{r.label}</b> <span className="sc-why">{r.summary}</span>
            <p className="shelf-meta"><PersonTag email={r.created_by} /><span className="num">{fmtNear(r.created_at)}</span>{r.rerun_of && <span>재실행</span>}</p></div>
            <button type="button" className="btn-ghost" onClick={() => void act(() => engApi.sim(projectId, r.id), (x) => { setOpen(x.run); setNote(""); setRes(null); })}>열기</button></li>))}</ul>
      </section>}
    </>
  );
}

// Platform 4.99.0 · 조립 경로(5.0 단위 20, ADR 101): 등록 솔리드를 정한 순서 · 방향으로 곧게 밀어 넣을 때의 경로 겹침 · 여유
//  · 단계마다 움직일 솔리드 · 삽입 방향 · 이동 거리 · (선택) 공구 외곽 · 변형 필요 여부를 적는다. 빠진 단계는 미검토로 둔다(v1.2 14.3)
//  · 장애물은 고정 솔리드와 앞 단계에서 놓인 솔리드다. 결과는 늘 「회전하며 넣기 · 변형 · 공구 접근 경로 · 힘 · 실물 조립 미확인」과 함께 읽는다
import { useCallback, useEffect, useState } from "react";
import { Plus } from "lucide-react";
import { fmtNear } from "../../api/client";
import { engApi, type PathFull, type PathResult, type PathRow, type PathStatus, type StepBody } from "../../api/engExt";
import { solidApi, type RulesBody, type Solid } from "../../api/solids";
import LoadState from "../LoadState";
import { PersonTag } from "../People";
import { SegChoice } from "../SegTabs";
import { Rules, emptyRules } from "./SolidRules";
import { Empty, Word, type WordTone } from "../ui";
import type { MarkShape } from "../Glyphs";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
export const PATH_TONE: Record<PathStatus, { tone: WordTone; shape: MarkShape }> = {
  interfere: { tone: "danger", shape: "stop" }, short: { tone: "danger", shape: "stop" }, invalid: { tone: "danger", shape: "stop" },
  contact: { tone: "warn", shape: "warn" }, undetermined: { tone: "warn", shape: "warn" }, not_reviewed: { tone: "warn", shape: "warn" },
  unsupported: { tone: "muted", shape: "idle" }, clear: { tone: "neutral", shape: "ok" }, ok: { tone: "accent", shape: "ok" }, seated: { tone: "neutral", shape: "ok" },
};
const DIRS = [["-z", "위에서 아래로(−Z)"], ["+z", "아래에서 위로(+Z)"], ["+x", "+X 쪽으로"], ["-x", "−X 쪽으로"], ["+y", "+Y 쪽으로"], ["-y", "−Y 쪽으로"]];
const mm = (v?: number | null) => (v === undefined || v === null ? "" : `${v.toFixed(2)} mm`);

function PathView({ res }: { res: PathResult }) {
  const r = res.report;
  return (
    <div className="sc-result">
      <p className="pl-sum">{res.summary}</p>
      <ol className="ap-steps">{res.steps.map((s) => (
        <li key={s.no}>
          <p><b>{s.no}단계 · {s.label} {s.name}</b> <Word {...PATH_TONE[s.status]}>{s.status_label}</Word>
            <span className="sc-why">{typeof s.direction === "string" ? s.direction : `[${s.direction.join(", ")}]`} · {mm(s.travel_mm)}{s.deform ? " · 변형 필요" : ""}</span></p>
          <p className="sc-why">{s.detail}</p>
          {s.obstacles.length > 0 && <div className="m-table-wrap"><table className="rig-table sc-table"><caption className="sr-only">{s.no}단계 장애물별 경로 판정</caption>
            <thead><tr><th className="th">장애물</th><th className="th">판정</th><th className="th num">경로 최소 여유</th><th className="th num">처음 닿는 곳</th><th className="th">까닭</th></tr></thead>
            <tbody>{s.obstacles.map((o) => (
              <tr key={o.obstacle}><td className="td">{o.label}</td><td className="td"><Word {...PATH_TONE[o.status]}>{o.status_label}</Word></td>
                <td className="td num">{o.min_mm !== undefined ? mm(o.min_mm) : ""}</td>
                <td className="td num">{o.first_contact_mm !== undefined && o.first_contact_mm !== null ? `${mm(o.first_contact_mm)} 민 곳` : ""}</td>
                <td className="td sc-why">{o.detail}</td></tr>))}</tbody></table></div>}
          {s.tool && <p className="sc-why">공구 {s.tool.label}: <Word {...PATH_TONE[s.tool.status]}>{s.tool.status_label}</Word> {s.tool.detail}</p>}
        </li>))}</ol>
      <details className="sc-report"><summary>보고서</summary>
        <ul className="pl-ev">
          <li>계산 도구: {r.tool} · 규칙 {r.rule_version}</li>
          <li>경로 표본 <span className="num">{r.samples}</span>칸 + 황금분할 <span className="num">{r.refine}</span>회 · 허용오차 <span className="num">{r.eps_mm} mm</span></li>
          <li>고정 솔리드: {r.fixed.length ? r.fixed.join(", ") : "없음"}</li>
          <li>기준: 좌표계 확인 {r.rules.frame_ok ? "함" : "안 함"} · 공차 합 {r.rules.tolerance_mm === null ? "없음" : mm(r.rules.tolerance_mm)}{r.rules.tolerance_source && ` (${r.rules.tolerance_source})`}
            {" "}· 경로 최소 여유 {r.rules.min_clear_mm === null ? "없음" : mm(r.rules.min_clear_mm)}{r.rules.min_source && ` (${r.rules.min_source})`}</li>
          <li>미확인: {r.unchecked.join(" · ")}</li>
        </ul>
      </details>
    </div>
  );
}

export default function AssemblyPathSection({ projectId, tick, toast }: { projectId: string; tick: number; toast: Toast }) {
  const [solids, setSolids] = useState<Solid[] | null>(null);
  const [rows, setRows] = useState<PathRow[]>([]);
  const [edit, setEdit] = useState(false);
  const [lost, setLost] = useState("");
  const [fixed, setFixed] = useState<string[]>([]);
  const [steps, setSteps] = useState<StepBody[]>([]);
  const [rules, setRules] = useState<RulesBody>(emptyRules);
  const [preview, setPreview] = useState<PathResult | null>(null);
  const [full, setFull] = useState<PathFull | null>(null);
  const [side, setSide] = useState<"then" | "now">("now");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const load = useCallback(async () => {
    try {
      const [s, p] = await Promise.all([solidApi.list(projectId), engApi.paths(projectId)]);
      setSolids(s.solids); setRows(p.paths); setEdit(p.access.edit); setLost("");
    } catch (e) { setLost((e as Error).message); }
  }, [projectId]);
  useEffect(() => { void load(); }, [load, tick]);
  const act = async <T,>(fn: () => Promise<T>, then: (r: T) => void) => {
    setBusy(true); setErr("");
    try { then(await fn()); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  if (!solids) return <LoadState what="조립 경로를" lost={lost} retry={load} />;
  const moving = new Set(steps.map((s) => s.solid));
  const setStep = (i: number, p: Partial<StepBody>) => setSteps(steps.map((s, k) => (k === i ? { ...s, ...p } : s)));
  const free = solids.filter((s) => !moving.has(s.id) && !fixed.includes(s.id));
  const look = () => act(() => engApi.pathPreview(projectId, steps, fixed, rules), (r) => { setPreview(r.result); setFull(null); });
  const record = () => act(() => engApi.pathRecord(projectId, steps, fixed, rules), (r) => { setFull(r); setSide("now"); setPreview(null); toast(`${r.path.label}로 기록했습니다.`, "ok"); void load(); });
  const open = (id: string) => act(() => engApi.path(projectId, id), (r) => { setFull(r); setSide("now"); setPreview(null); });
  const shown = full ? (side === "then" || !full.now.result ? full.path.snapshot.result : full.now.result) : preview;

  return (
    <>
      <section className="card" aria-label="조립 경로">
        <div className="sec-h"><h2>조립 경로</h2><span className="sec-n num">{steps.length}</span></div>
        <p className="sec-note sc-pad">등록한 솔리드를 정한 순서대로, 적은 방향으로 곧게 밀어 넣을 때 지나가는 길에서 닿는 곳과 가장 좁은 여유를 계산합니다.
          회전하며 넣기 · 변형(스냅핏 · 압입) · 공구가 들어오는 길 · 힘은 계산하지 않습니다.</p>
        {err && <p role="alert" className="rig-err">{err}</p>}
        {solids.length === 0 ? <Empty compact>「솔리드 검사」에서 솔리드를 먼저 등록해 주세요.</Empty> : <>
          <fieldset className="rig-form"><legend className="label">고정 솔리드(처음부터 놓여 있는 것)</legend>
            <div className="wide ap-picks">{solids.filter((s) => !moving.has(s.id)).map((s) => (
              <label key={s.id} className="pl-check"><input type="checkbox" checked={fixed.includes(s.id)}
                onChange={() => setFixed(fixed.includes(s.id) ? fixed.filter((x) => x !== s.id) : [...fixed, s.id])} /><span>{s.label} {s.spec.name}</span></label>))}</div>
          </fieldset>
          <ol className="ap-steps">{steps.map((st, i) => (
            <li key={i} className="rig-form ap-step">
              <label><span className="label">{i + 1}단계 움직일 솔리드</span>
                <select className="input" value={st.solid} onChange={(e) => setStep(i, { solid: e.target.value })}>
                  {solids.filter((s) => s.id === st.solid || (!moving.has(s.id) && !fixed.includes(s.id))).map((s) => <option key={s.id} value={s.id}>{s.label} {s.spec.name}</option>)}</select></label>
              <label><span className="label">삽입 방향</span><select className="input" value={st.direction} onChange={(e) => setStep(i, { direction: e.target.value })}>
                <option value="">고르기</option>{DIRS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
              <label><span className="label">이동 거리 (mm)</span><input className="input num" inputMode="decimal" value={st.travel_mm} onChange={(e) => setStep(i, { travel_mm: e.target.value })} /></label>
              <label><span className="label">공구 외곽(선택)</span><select className="input" value={st.tool ?? ""} onChange={(e) => setStep(i, { tool: e.target.value })}>
                <option value="">없음</option>{solids.filter((s) => !moving.has(s.id) && !fixed.includes(s.id)).map((s) => <option key={s.id} value={s.id}>{s.label} {s.spec.name}</option>)}</select></label>
              <label className="pl-check"><input type="checkbox" checked={!!st.deform} onChange={(e) => setStep(i, { deform: e.target.checked })} /><span>변형이 필요한 단계(판정하지 않음)</span></label>
              <div className="goal-end"><button type="button" className="btn-quiet" onClick={() => setSteps(steps.filter((_, k) => k !== i))}>단계 빼기</button></div>
            </li>))}</ol>
          <div className="sc-go">
            <button type="button" className="btn-ghost" disabled={!free.length} onClick={() => setSteps([...steps, { solid: free[0].id, direction: "-z", travel_mm: "" }])}>
              <Plus className="h-4 w-4" strokeWidth={1.75} />단계 더하기</button></div>
          {steps.length > 0 && <>
            <Rules rules={rules} set={setRules} locked={busy} minLabel="경로 최소 여유 (mm)" frameText="고정 솔리드와 움직일 솔리드를 모두 같은 조립 좌표계에서 적었습니다" />
            <div className="sc-go"><small>단계 {steps.length}개 · 고정 {fixed.length}개</small>
              <button type="button" className="btn-ghost" disabled={busy} onClick={() => void look()}>미리보기</button>
              {edit && <button type="button" className="btn-primary" disabled={busy} onClick={() => void record()}>{busy ? "계산하는 중" : "경로 기록 남기기"}</button>}</div></>}
        </>}
      </section>
      {full && <section className="card" aria-label={full.path.label}>
        <div className="sec-h"><h2>{full.path.label}</h2><Word tone={full.now.state.state === "valid" ? "accent" : full.now.state.state === "recheck" ? "warn" : "muted"}>{full.now.state.label}</Word>
          <div className="sec-acts"><button type="button" className="btn-quiet" onClick={() => setFull(null)}>닫기</button></div></div>
        <p className="shelf-meta sc-pad"><PersonTag email={full.path.created_by} /><span className="num">{fmtNear(full.path.created_at)}</span></p>
        {full.now.state.changed.length > 0 && <ul className="pl-ev">{full.now.state.changed.map((c) => <li key={c.label}>{c.label} 형상이 {c.was}판 → {c.now}판으로 바뀜</li>)}</ul>}
        {full.now.result && <SegChoice className="mt-2" size="sm" label="보기" value={side} onChange={(v) => setSide(v as "then" | "now")} items={[{ id: "then", label: "당시 보기" }, { id: "now", label: "최신과 비교" }]} />}
        {shown && <PathView res={shown} />}
      </section>}
      {!full && preview && <section className="card" aria-label="조립 경로 미리보기"><div className="sec-h"><h2>미리보기</h2><small>저장하지 않았습니다</small></div><PathView res={preview} /></section>}
      {rows.length > 0 && <section className="card" aria-label="조립 경로 기록">
        <div className="sec-h"><h2>경로 기록</h2><span className="sec-n num">{rows.length}</span></div>
        <ul className="base-list">{rows.map((c) => (
          <li key={c.id}><div><b>{c.label}</b> <span className="sc-why">{c.summary}</span>
            <p className="shelf-meta"><Word tone={c.state.state === "valid" ? "accent" : "warn"}>{c.state.label}</Word><PersonTag email={c.created_by} /><span className="num">{fmtNear(c.created_at)}</span></p></div>
            <button type="button" className="btn-ghost" onClick={() => void open(c.id)}>열기</button></li>))}</ul>
      </section>}
    </>
  );
}

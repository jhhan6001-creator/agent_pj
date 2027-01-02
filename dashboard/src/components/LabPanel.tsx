// Engine 4.16.0 · 시험 대조(통합 실행계획안 08장 · LAB-01, ADR 068): 측정 설계 → 계측 파일 → 시료별 합격 · 실패 · 미판정
//  · 설계마다 맨 위 한 줄은 서버가 쓴 「점등 시간 3건 중 통과 1·실패 1·미판정 1」이다. 평균을 내지 않는다.
//  · 시료마다 측정값 · 목표 대비 차이 · 판정 · 다음 행동을 한 줄에, 줄을 고르면 파형 · 반복 · 원본 파일을 보인다.
//  · 비교용(다른 판본 · HEX) 결과는 따로 표시하고 합격 건수에 넣지 않는다.
import { useCallback, useEffect, useRef, useState } from "react";
import { Plus } from "lucide-react";
import { api, fmtNear, type LabHome, type LabPlan, type LabResult } from "../api/client";
import { ask } from "../lib/ask";
import { axisText, computedText, criteriaText, diffText, num, planState, sampleText, valueText, verdictState, waveDraw } from "../lib/lab";
import { tie } from "../lib/text";
import { IconApprove } from "./icons/AxIcons";
import PlanDialog from "./lab/PlanDialog";
import RunDialog from "./lab/RunDialog";
import LoadState from "./LoadState";
import { PersonTag } from "./People";
import { Empty, Word } from "./ui";
import StudioSpotCard from "./StudioSpotCard";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
type Editing = { plan?: LabPlan; from?: LabPlan } | null;
const W = 640, HGT = 140;

function Wave({ r }: { r: LabResult }) {
  const d = r.wave ? waveDraw(r.wave, r.inspect.gaps ?? [], W, HGT) : null;
  if (!d) return <p className="sec-note lab-pad">그릴 파형이 없습니다. {r.reason_texts.join(" · ")}</p>;
  return (
    <figure className="lab-wave">
      <svg viewBox={`0 0 ${W} ${HGT}`} role="img" aria-label={`${r.sample_id} 파형. 시간 ${num(d.t0)}~${num(d.t1)} s, 값 ${num(d.y0)}~${num(d.y1)} ${r.wave?.y_unit ?? ""}`}>
        {d.vih !== null && <line x1={0} x2={W} y1={d.vih} y2={d.vih} className="lab-th" />}
        {d.vil !== null && <line x1={0} x2={W} y1={d.vil} y2={d.vil} className="lab-th" />}
        {d.edges.map((e, i) => <line key={i} x1={e.x} x2={e.x} y1={0} y2={HGT} className="lab-edge" data-edge={e.edge} />)}
        <path d={d.line} className="lab-line" />
      </svg>
      <figcaption>시간 <span className="num">{num(d.t0)}~{num(d.t1)} s</span> · 원본 {r.inspect.rows.toLocaleString("ko-KR")}행을 화면용으로 줄여 그림 · 점선은 켜짐 · 꺼짐 문턱값</figcaption>
    </figure>
  );
}

function Detail({ projectId, r, reasons }: { projectId: string; r: LabResult; reasons: Record<string, string> }) {
  const v = verdictState(r.verdict), calc = computedText(r);
  const link = (which: "raw" | "derived" | "table" | "result", label: string) => <a className="btn-quiet" href={api.labFileUrl(projectId, r.id, which)}>{label}</a>;
  return (
    <div className="lab-detail">
      <div className="base-top"><h3>{tie(`${r.sample_id} · ${r.verdict_label}`)}{r.purpose === "comparison" && " (비교용)"}</h3>
        <p>{sampleText(r.sample)}</p></div>
      {r.wave ? <Wave r={r} /> : <p className="sec-note lab-pad">파형을 불러오는 중입니다.</p>}
      <dl className="facts lab-facts">
        <div><dt>판정</dt><dd><Word {...v}>{v.text}</Word>{calc && <span> {calc}</span>}</dd></div>
        <div><dt>기준</dt><dd>{criteriaText(r.criteria)} · 설계 판 {String(r.plan_seq).padStart(2, "0")}{r.plan_status === "draft" && " (승인 전)"}</dd></div>
        <div><dt>시간축</dt><dd>{axisText(r.inspect)}</dd></div>
        {r.reason_texts.length > 0 && <div><dt>사유</dt><dd>{r.reason_texts.join(" · ")}</dd></div>}
        {r.next_action && <div><dt>다음 행동</dt><dd>{r.next_action}</dd></div>}
        <div><dt>기록</dt><dd><PersonTag email={r.owner} /> <span className="num">{fmtNear(r.created_at)}</span> · {r.share === "lead_only" ? "팀장 전용" : "팀 공유"}</dd></div>
      </dl>
      {r.repeats.length > 0 && <div className="m-table-wrap"><table className="m-cards m-pack rig-table"><caption className="sr-only">반복별 측정</caption>
        <thead><tr>{["반복", "측정값", "판정", "사유"].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
        <tbody>{r.repeats.map((x) => { const s = verdictState(x.verdict); return <tr key={x.n}>
          <td className="td num">{x.n}</td><td className="td num" data-label="측정값">{valueText(x.value, r.unit) || "계산 불가"}</td>
          <td className="td" data-label="판정"><Word {...s}>{s.text}</Word></td><td className="td" data-label="사유">{x.reason ? reasons[x.reason] ?? x.reason : ""}</td></tr>; })}</tbody></table></div>}
      <div className="lab-files"><span>원본 {r.files.raw.name} · <span className="mono">{r.files.raw.sha256.slice(0, 12)}</span></span>
        {link("raw", "원본 파형")}{link("derived", "시간 환산본")}{link("table", "결과 표")}{link("result", "결과 묶음")}</div>
    </div>
  );
}

function PlanCard({ projectId, home, p, busy, onRun, onEdit, onNext, onApprove, onDrop }: {
  projectId: string; home: LabHome; p: LabPlan; busy: boolean; onRun: () => void; onEdit: () => void; onNext: () => void; onApprove: () => void; onDrop: () => void;
}) {
  const [pick, setPick] = useState<LabResult | null>(null);
  const st = planState(p);
  const open = async (r: LabResult) => {
    if (pick?.id === r.id) { setPick(null); return; }
    setPick(r);
    try { setPick(await api.labResult(projectId, r.id)); } catch { /* 줄의 값만으로 보인다 */ }
  };
  return (
    <section className="card" aria-label={`${p.test_no} ${p.body.title}`}>
      <div className="sec-h"><h2>{p.test_no} {p.body.title}</h2><span className="sec-n num">판 {String(p.seq).padStart(2, "0")}</span>
        <Word {...st}>{st.text}</Word>
        <div className="sec-acts">
          {home.access.edit && p.status === "draft" && <button type="button" className="btn-ghost" disabled={busy} onClick={onEdit}>설계 고치기</button>}
          {home.access.edit && p.status === "approved" && <button type="button" className="btn-ghost" disabled={busy} onClick={onNext}>새 판 열기</button>}
          {home.access.edit && <button type="button" className={p.latest.length ? "btn-ghost" : "btn-primary"} disabled={busy} onClick={onRun}><Plus className="h-4 w-4" strokeWidth={1.75} />측정 넣기</button>}
        </div></div>
      <div className="base-top"><h3>{p.summary || "아직 측정 결과가 없습니다"}</h3>
        <p>{criteriaText(p.body)} · {p.body.board} {p.body.board_rev} · 채널 {p.body.channel}
          {p.body.req_key ? ` · 요구 ${p.body.req_key}${p.body.req_text ? ` (${p.body.req_text})` : " (과제 기준에 없음)"}` : " · 과제 기준에 연결하지 않음"}</p>
        {p.stale && <p><Word tone="warn" shape="warn" wrap>과제 기준의 요구가 이 설계 뒤에 바뀌었습니다. 새 판을 열기 전까지 결과는 미판정입니다.</Word></p>}</div>
      {p.status === "draft" && <div className="base-act lab-act">
        <p>{home.access.approve ? "기준을 승인하면 이 설계는 고칠 수 없고, 이후 측정을 이 기준으로 판정합니다." : "승인 권한이 있는 사람이 기준을 승인하기 전까지 결과는 미판정입니다."}</p>
        {home.access.approve && <button type="button" className="btn-primary" disabled={busy} onClick={onApprove}><IconApprove className="h-4 w-4" />기준 승인</button>}
        {home.access.edit && !p.history && <button type="button" className="btn-quiet" disabled={busy} onClick={onDrop}>작업안 취소</button>}
      </div>}
      {p.latest.length > 0 && <div className="m-table-wrap"><table className="m-cards m-pack rig-table lab-table"><caption className="sr-only">{p.test_no} 시료별 마지막 결과</caption>
        <thead><tr>{["시료", "측정값", "목표 대비", "판정", "다음 행동"].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
        <tbody>{p.latest.map((r) => { const v = verdictState(r.verdict), calc = computedText(r); return (
          <tr key={r.id} aria-selected={pick?.id === r.id}>
            <td className="td"><button type="button" className="base-open" aria-expanded={pick?.id === r.id} onClick={() => void open(r)}>{r.sample_id}</button>
              <small>{r.purpose === "comparison" ? "비교용 · " : ""}{sampleText(r.sample)}</small></td>
            <td className="td num" data-label="측정값">{valueText(r.value, r.unit) || "계산 불가"}</td>
            <td className="td num" data-label="목표 대비">{diffText(r)}</td>
            <td className="td" data-label="판정"><Word {...v}>{v.text}</Word>{calc && <small>{calc}</small>}</td>
            <td className="td" data-label="다음 행동" data-say="">{r.next_action || "없음"}</td>
          </tr>); })}</tbody></table></div>}
      {pick && <Detail projectId={projectId} r={pick} reasons={home.reasons} />}
      {p.history > p.latest.length && <p className="sec-note lab-pad">이전 측정 {p.history - p.latest.length}건은 결과 묶음에 이력으로 남아 있습니다.</p>}
    </section>
  );
}

export default function LabPanel({ projectId, tick, toast }: { projectId: string; tick: number; toast: Toast }) {
  const [home, setHome] = useState<LabHome | null>(null);
  const [editing, setEditing] = useState<Editing>(null);
  const [running, setRunning] = useState<LabPlan | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const asked = useRef(0);
  const load = useCallback(async () => {
    const n = ++asked.current;
    try { const h = await api.labHome(projectId); if (n === asked.current) { setHome(h); setErr(""); } } catch (e) { if (n === asked.current) setErr((e as Error).message); }
  }, [projectId]);
  useEffect(() => { void load(); }, [load, tick]);

  if (!home) return <LoadState whole what="시험 결과를" lost={err} retry={load} rows={4} cols={[6, 10, 8, 6, 12]} />;

  const act = async (work: () => Promise<unknown>, say: string) => {
    setBusy(true);
    try { await work(); toast(say, "ok"); await load(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const approve = async (p: LabPlan) => {
    const ok = await ask({ title: `${p.test_no} 기준을 승인할까요?`, ok: "기준 승인",
      body: "승인하면 이 설계는 고칠 수 없습니다. 결과를 본 뒤 기준을 바꾸려면 새 판을 엽니다. 승인은 측정 결과의 검토를 대신하지 않습니다.",
      facts: [["기준", criteriaText(p.body)], ["채널", p.body.channel], ["보드", `${p.body.board} ${p.body.board_rev}`]] });
    if (ok) void act(() => api.approveLabPlan(projectId, p.id, p.print), "기준을 승인했습니다.");
  };
  const drop = async (p: LabPlan) => {
    if (await ask({ title: `${p.test_no} 작업안을 취소할까요?`, body: "아직 이 작업안으로 낸 결과는 없습니다. 승인한 판은 그대로 남습니다.", ok: "작업안 취소", no: "계속 고치기", danger: true }))
      void act(() => api.dropLabPlan(projectId, p.id), "작업안을 취소했습니다.");
  };
  const ran = (r: LabResult) => {
    toast(r.reused ? "같은 파일 · 같은 시료의 결과가 이미 있어 그 결과를 보입니다." : `${r.sample_id} ${r.verdict_label}${r.purpose === "comparison" ? " (비교용)" : ""}`, "ok");
    void load();
  };

  return (
    <div className="rig">
      <section className="card" aria-label="시험 대조">
        <div className="sec-h"><h2>시험 대조</h2><span className="sec-n num">{home.plans.length}</span>
          {home.access.edit && <div className="sec-acts"><button type="button" className={home.plans.length ? "btn-ghost" : "btn-primary"} onClick={() => setEditing({})}><Plus className="h-4 w-4" strokeWidth={1.75} />측정 설계 열기</button></div>}</div>
        {err && <p role="alert" className="rig-err">{err}</p>}
        {!home.plans.length ? <>
          <StudioSpotCard spot="labScopeFixture" />
          <Empty art="lab" compact title="아직 측정 설계가 없습니다">시험 번호, 측정 채널, 허용 범위를 정하고 승인한 뒤 계측 파일을 넣으면 시료마다 통과 · 실패 · 미판정으로 나눕니다.</Empty>
        </>
          : <p className="sec-note lab-pad">시료마다 마지막 결과를 보입니다. 기준 단위와 시간 단위를 대조하고, 원본 파일은 올린 그대로 보관합니다.</p>}
      </section>
      {home.plans.map((p) => <PlanCard key={p.id} projectId={projectId} home={home} p={p} busy={busy} onRun={() => setRunning(p)} onEdit={() => setEditing({ plan: p })}
        onNext={() => setEditing({ from: p })} onApprove={() => void approve(p)} onDrop={() => void drop(p)} />)}
      {editing && <PlanDialog projectId={projectId} home={home} plan={editing.plan} from={editing.from} onClose={() => setEditing(null)} onDone={(_p, say) => { toast(say, "ok"); void load(); }} />}
      {running && <RunDialog projectId={projectId} home={home} plan={running} onClose={() => setRunning(null)} onDone={ran} />}
    </div>
  );
}

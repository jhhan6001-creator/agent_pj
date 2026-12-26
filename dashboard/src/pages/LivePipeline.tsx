// AI 분석 흐름도 탭: 한 번의 지시가 단계마다 어디까지 왔고, 어디서 시간이 걸렸고, 왜 멈췄는가.
// Platform 4.30.0 (ADR 050): 실행 띠 → 눈금판 → 빛길 | 걸린 시간 → 전체 기록.
//  · 끌고 확대하는 캔버스, 같은 단계를 한 번 더 적은 목록, 위 작업 표시와 겹치던 「진행 메시지」 칸을 하나로 합쳤다
//  · 가장 최근 실행이 멈춘 까닭은 탭 위 「최근 AI 작업」이 이미 말한다. 여기서는 지난 실행을 볼 때만 까닭을 적는다
// Platform 1.15.0: 실시간 갱신으로 단계 상태가 바뀌면 그 단계의 상태 글자만 한 번 밝아진다(같은 상태가 다시 와도 재생하지 않는다).
//  단계를 고르면 이웃한 길만 진해지고 상세는 오른쪽 패널에 열린다. Esc 로 닫으면 누른 단계로 초점이 돌아간다. 휴대폰은 목록 안에서 펼친다.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Square } from "lucide-react";
import { api, fmtNear, type Pipeline, type Project } from "../api/client";
import AdaptiveInspector from "../components/AdaptiveInspector";
import AgentMark from "../components/AgentMark";
import { TactileIcon } from "../components/fx/TactileIcon";
import { Fact } from "../components/CourseView";
import { IconRefresh } from "../components/icons/AxIcons";
import { Disclosure, Fold, SkeletonRows } from "../components/motion";
import { PersonTag } from "../components/People";
import RunHealthPanel from "../components/RunHealthPanel";
import RunLanes, { LaneTrack } from "../components/run/RunLanes";
import RunStage from "../components/run/RunStage";
import StepDetail, { RunLog, stepTime } from "../components/run/StepDetail";
import { Empty, Word } from "../components/ui";
import VersionStrip from "../components/VersionStrip";
import { useAuth } from "../context/AuthContext";
import { useIsMobile } from "../hooks/useIsMobile";
import { askStop } from "../lib/ask";
import { spanText, tookText } from "../lib/dates";
import { runEnd, runLinks, runPlain, runRows, runState, runSteps, runTiming, runTitle, runTokens, stepNow, type RunStep } from "../lib/runView";
import { gateText } from "../lib/studio";
import { agentAssetKey } from "../lib/tactileAssets";

export default function LivePipeline({ projectId, project, tick, toast }: {
  projectId: string; project?: Project; tick: number; toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const canRun = useAuth().can("run_commands");
  const mobile = useIsMobile();
  const [data, setData] = useState<Pipeline | null>(null);
  /** 빈 값 = 새 실행을 따라간다 */
  const [runId, setRunId] = useState("");
  const [sel, setSel] = useState("");
  const [probe, setProbe] = useState("");
  const [lost, setLost] = useState(false);
  const [busyBtn, setBusyBtn] = useState(false);
  const openedFrom = useRef<HTMLElement | null>(null);

  const load = useCallback(async () => {
    if (!projectId) return;
    try { setData(await api.pipeline(projectId, runId || undefined)); setLost(false); } catch { setLost(true); }
  }, [projectId, runId]);
  useEffect(() => { setRunId(""); setSel(""); setData(null); }, [projectId]);
  useEffect(() => { load(); }, [load, tick]);

  const run = data?.run ?? null, runs = data?.runs ?? [];
  const latest = !run || !runs.length || runs[0].run_id === run.run_id;
  const alive = run?.status === "running";
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    setNow(Date.now());
    if (!alive) return;
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, [alive, data]);

  // 1.15.0: 단계 상태가 바뀐 순간만 기록한다. 실행 · 과제가 바뀌면 처음 그리는 것이라 표시하지 않는다
  const prevStatus = useRef<{ key: string; map: Map<string, string> }>({ key: "", map: new Map() });
  const [changed, setChanged] = useState<Record<string, string>>({});
  useEffect(() => {
    if (!data) return;
    const key = `${projectId}:${data.run?.run_id ?? ""}`, prev = prevStatus.current;
    const next = new Map((data.nodes ?? []).map((n) => [n.id, n.data.status] as const));
    if (prev.key !== key) { prevStatus.current = { key, map: next }; setChanged({}); return; }
    const diff: Record<string, string> = {};
    next.forEach((st, id) => { const was = prev.map.get(id); if (was !== undefined && was !== st) diff[id] = `${st}:${Date.now()}`; });
    prev.map = next;
    if (Object.keys(diff).length) setChanged((c) => ({ ...c, ...diff }));
  }, [data, projectId]);

  const steps = useMemo(() => (data?.run && data.nodes ? runSteps(data, latest) : []), [data, latest]);
  const links = useMemo(() => runLinks(steps), [steps]);
  const rows = useMemo(() => (data?.run ? runRows(data, steps, latest) : []), [data, steps, latest]);
  const timing = useMemo(() => (data?.run ? runTiming(data, now) : { total: 0, lanes: new Map() }), [data, now]);
  const times = Object.fromEntries(steps.map((s) => [s.id, stepTime(timing.lanes.get(s.id))]));
  const picked = steps.find((s) => s.id === sel);

  const act = async (job: () => Promise<string>, failed: string) => {
    setBusyBtn(true);
    try { toast(await job(), "ok"); } catch (e: any) { toast(`${failed}: ${e.message}`, "err"); } finally { setBusyBtn(false); }
  };
  const stopRun = async () => { if (await askStop()) await act(async () => (await api.cancelRun(projectId)).message || "작업 중단을 요청했습니다.", "중단하지 못했습니다"); };
  const retry = () => run && act(async () => { await api.retryRun(projectId, run.run_id); setRunId(""); return "멈춘 단계부터 다시 실행합니다."; }, "다시 실행하지 못했습니다");
  const rerun = (s: RunStep) => run && act(async () => { await api.rerun(projectId, run.run_id, s.id); setRunId(""); return `${s.name} 단계를 다시 실행합니다.`; }, "다시 실행하지 못했습니다");
  const pick = (id: string, from?: HTMLElement) => { if (from) openedFrom.current = from; setSel((was) => (was === id && from ? "" : id)); };

  if (!data) return (
    <section className="card">
      {lost ? <Empty art="offline" title="실행 기록을 불러오지 못했습니다" action={<button type="button" className="btn-ghost" onClick={load}>다시 불러오기</button>}>잠시 뒤 다시 시도해 주세요.</Empty>
        : <div role="status" aria-label="실행 기록을 불러오는 중입니다"><SkeletonRows rows={5} cols={[4, 16, 6]} /></div>}
    </section>
  );
  if (!run) return <section className="card"><Empty art="flow" title="아직 실행한 작업이 없습니다">과제에 지시하면 AX가 일을 단계로 나누고, 단계마다 걸린 시간과 결과가 여기에 이어집니다.</Empty></section>;

  const state = runState(run.status, latest, !!project?.busy), health = data.health;
  const canRetry = canRun && !!health?.can_retry && !project?.busy;
  const tasks = steps.filter((s) => s.kind === "agent"), passed = tasks.filter((s) => s.done).length;
  const tokens = runTokens(data.events ?? []);
  const bad = steps.find((s) => s.state.tone === "danger" && s.kind !== "gate") ?? stepNow(steps);
  const ended = runEnd(run.status);
  const rerunBtn = (s: RunStep) => canRun && s.kind === "agent" && !health?.damaged && (
    <button type="button" className="btn-ghost" onClick={() => rerun(s)} disabled={busyBtn || project?.busy}><IconRefresh className="h-4 w-4" />이 단계만 다시 실행</button>
  );

  const who = (run.requested_name || run.requested_by) && <PersonTag email={run.requested_by} name={run.requested_name} />;
  const strip = (
    <div className="versions-row flow-top">
      <VersionStrip label="실행" noun="실행" max={4} compact={mobile} value={runId} onChange={(id) => { setRunId(id); setSel(""); }}
        items={runs.map((r, i) => ({ id: i === 0 ? "" : r.run_id, name: fmtNear(r.started_at), state: runs.length > 1 ? runState(r.status, i === 0, !!project?.busy) : null }))}
        note={!mobile && who && <span className="flow-who">요청 {who}</span>} />
      {project?.busy && canRun && latest && <button type="button" className="btn-ghost" onClick={stopRun} disabled={busyBtn}><Square aria-hidden className="h-3.5 w-3.5 fill-current" />작업 중단</button>}
    </div>
  );
  const facts = (
    <>
      {mobile && who && <Fact name="요청">{who}</Fact>}
      {tasks.length > 0 && <Fact name="통과"><span className="num">{passed} / {tasks.length}단계</span></Fact>}
      {timing.total >= 1 && <Fact name={alive ? "지난 시간" : "걸린 시간"}><span className="num">{(alive ? spanText : tookText)(timing.total)}</span></Fact>}
      {tokens > 0 && <Fact name="토큰"><span className="num">{tokens.toLocaleString("ko-KR")}</span></Fact>}
    </>
  );
  /** 눈금판: 평소에는 실행 전체, 단계를 훑으면 그 단계. 같은 칸에 겹쳐 두어 높이가 바뀌지 않는다 */
  const read = (
    <div className="flow-read"><div className="course-stack">
      <div className="course-panel" data-on={!probe} aria-hidden={!!probe || undefined}>
        <div className="course-name"><h2 className="course-title">{runTitle(run)}</h2><p className="course-state"><Word tone={state.tone} shape={state.shape}>{state.text}</Word></p></div>
        <dl className="course-facts">{facts}</dl>
      </div>
      {!mobile && steps.map((s) => (
        <div key={s.id} className="course-panel" data-on={probe === s.id} aria-hidden={probe !== s.id || undefined}>
          <div className="course-name"><p className="course-title">{s.name}</p><p className="course-state"><Word tone={s.state.tone} shape={s.state.shape}>{s.state.text}</Word></p></div>
          <dl className="course-facts">
            {times[s.id] && <Fact name={s.state.tone === "run" ? "지난 시간" : "걸린 시간"}><span className="num">{times[s.id]}</span></Fact>}
            {stepLine(s) && <Fact name={stepLine(s)![0]} wide>{stepLine(s)![1]}</Fact>}
          </dl>
        </div>
      ))}
    </div></div>
  );
  /** 멈춘 실행에서 할 수 있는 일. 상태는 바로 위 눈금판에 있고, 가장 최근 실행의 까닭은 탭 위에 이미 있다 */
  const why = [!latest && state.tone === "danger" && bad?.note && `${bad.name}: ${bad.note}`, ended && `${ended}.`, canRetry && "통과한 단계는 그대로 두고 멈춘 단계부터 다시 합니다."].filter(Boolean).join(" ");
  const notice = (why || lost) && !health?.damaged && (
    <div className="dlg-wait">
      {lost ? <><Word tone="warn" shape="warn">불러오지 못했습니다</Word><span>조금 전에 읽은 기록입니다.</span><button type="button" className="btn-ghost" onClick={load}>다시 불러오기</button></> : (
        <>
          <span>{why}</span>
          {canRetry && <button type="button" className="btn-primary" onClick={retry} disabled={busyBtn}><IconRefresh className="h-4 w-4" />이 단계부터 재시도</button>}
        </>
      )}
    </div>
  );
  const damaged = health?.damaged && !latest && <div className="flow-damaged"><RunHealthPanel projectId={projectId} health={health} canRun={canRun} toast={toast} onStarted={() => setRunId("")} /></div>;
  const plain = tasks.length === 0 && state.tone !== "danger" && <p className="flow-plain">{runPlain(run.status)}</p>;
  const log = rows.length > 0 && <Disclosure lazy className="flow-log-all" summary={<span>전체 기록 {rows.length}건</span>}><RunLog rows={rows} /></Disclosure>;
  const detail = (s: RunStep) => <StepDetail p={data} steps={steps} step={s} lane={timing.lanes.get(s.id)} latest={latest} onPick={(id) => setSel(id)} />;

  if (mobile) return (
    <div className="space-y-3">
      <section className="card flow" aria-label="AI 분석 흐름도">
        {strip}{read}{notice}{damaged}{plain}
        {tasks.length > 0 && (
          <div className="trail run-trail flow-list"><section aria-label="AI 작업 단계 (순서대로)"><ol>
            {steps.map((s, i) => {
              const open = sel === s.id, next = steps[i + 1];
              return (
                <li key={s.id} className="stop">
                  <i className="trail-dot" data-tone={s.state.tone === "muted" ? (s.done ? "on" : undefined) : s.state.tone} aria-hidden />
                  <div className="trail-row">
                    <button type="button" className="flow-row" data-step={s.id} aria-expanded={open} onClick={(e) => pick(s.id, e.currentTarget)}>
                      <b>{s.name}</b>
                      <span key={changed[s.id] ?? "still"} className={changed[s.id] ? "node-changed" : undefined}>
                        {s.done && times[s.id] ? <small className="num"><span className="sr-only">통과, </span>{times[s.id]}</small> : <Word tone={s.state.tone} shape={s.state.shape}>{s.state.text}</Word>}
                      </span>
                      {s.kind === "agent" && s.begun && !s.reused && <LaneTrack lane={timing.lanes.get(s.id)} total={timing.total} start={run.started_at} />}
                    </button>
                    <Fold open={open} lazy>
                      {detail(s)}
                      <div className="flow-acts">
                        {project?.busy ? rerunBtn(s) && <p>다시 실행은 지금 도는 작업이 끝난 뒤에 할 수 있습니다</p> : rerunBtn(s)}
                        {next && <button type="button" className="btn-ghost" onClick={() => setSel(next.id)}>다음 단계</button>}
                      </div>
                    </Fold>
                  </div>
                </li>
              );
            })}
          </ol></section></div>
        )}
      </section>
      {log && <section className="card">{log}</section>}
    </div>
  );
  return (
    <div className="space-y-5">
      <section className="card flow" aria-label="AI 분석 흐름도">
        {strip}{read}{notice}{damaged}{plain}
        {tasks.length > 0 && <RunStage steps={steps} links={links} times={times} sel={sel} probe={probe} changed={changed} onProbe={setProbe} onPick={pick} />}
      </section>
      {tasks.length > 0 ? <RunLanes steps={steps} timing={timing} start={run.started_at} sel={sel} onPick={pick}>{log}</RunLanes> : log && <section className="card">{log}</section>}
      <AdaptiveInspector open={!!picked} onClose={() => setSel("")} label="단계 상세" bodyClass="" returnFocus={() => openedFrom.current}
        art={picked && stepArt(picked)}
        title={picked?.name ?? ""} kicker={picked && <span className="shelf-meta"><Word tone={picked.state.tone} shape={picked.state.shape}>{picked.state.text}</Word>{times[picked.id] && <span className="num">{times[picked.id]}</span>}</span>}
        footer={picked && rerunBtn(picked) && <>{project?.busy && <p className="mr-auto self-center text-sm text-fg-muted">지금 도는 작업이 끝난 뒤에 할 수 있습니다</p>}{rerunBtn(picked)}</>}>
        {picked && detail(picked)}
      </AdaptiveInspector>
    </div>
  );
}

/** 상세 패널 머리에 홀로 서는 그림: 전문 에이전트는 3D 그림, 작업 배분 · 기술 검토 · 팀장 승인은 흐름도와 같은 표 */
function stepArt(s: RunStep) {
  const key = agentAssetKey(s.agent);
  return key ? <TactileIcon agent={key} size={56} /> : <AgentMark agent={s.agent} size={40} />;
}

/** 단계를 훑을 때 눈금판에 적는 한 줄: 끝난 단계는 결과, 멈춘 단계는 까닭, 남은 단계는 할 일 */
function stepLine(s: RunStep): [name: string, text: string] | null {
  if (s.kind === "router") return s.note ? ["나눈 까닭", s.note] : null;
  if (s.kind === "gate") return ["승인할 내용", s.note || gateText("ppt_approval")];
  if (s.kind === "reviewer") return ["하는 일", "단계마다 결과를 다른 모델이나 규칙으로 다시 봅니다"];
  if (s.done && s.note) return ["결과", s.note];
  if (s.state.tone === "danger" && s.note) return ["까닭", s.note];
  return s.instruction ? ["지시", s.instruction] : null;
}

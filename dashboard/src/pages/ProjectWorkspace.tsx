// v0.91 모바일: 팀장 승인 대기 상태면 하단 엄지 영역(Thumb Zone)에 [보완 요청] / [승인 확정] 50:50 고정 바
// v0.8 과제 워크스페이스 — 트랙 스테퍼 + 단계별 상세 (개요·근거 / 스펙·산출물 / 산출물 목록 / 에이전트 흐름도)
// v0.8: 상단 [내 AI용 컨텍스트 복사] · [외부 작업 결과 붙여넣기 & 커밋], 아이디어방은 [정식 프로젝트 발의] 모달
// 아이디어방(IDEA)이면 개요서 + [정식 과제 발의] 패널, 정식 과제면 트랙 변경 · 모범 과제 등록 (팀장)
// 3.1.0: 모든 탭 맨 위에 과제 GPS 바 + 「과제 계획」 탭 (합의형 맞춤 계획). 계획이 없는 과제는 트랙 스테퍼 · 개요서 그대로
import { useCallback, useEffect, useState } from "react";
import { Check, CheckCircle2, ChevronDown, MoreHorizontal, Pencil, RefreshCw, Send, Sparkles, UserCheck, X } from "lucide-react";
import { useIsMobile } from "../hooks/useIsMobile";
import MobileBottomSheet, { MemoSheet } from "../components/MobileBottomSheet";
import { api, dday, fmtAgo, type BriefInfo, type BusEvent, type Evidence, type Flow, type MMItem, type PlanResponse, type Project, type ProjectPm, type TrackInfo } from "../api/client";
import { BriefView, EvidenceTable, TrackStepper } from "../components/Workspace";
import { SegTabs } from "../components/SegTabs";
import { Card, Empty, SignalBadge } from "../components/ui";
import { useAuth } from "../context/AuthContext";
import ExternalWorkBar from "../components/ExternalWorkBar";
import PromoteModal from "../components/PromoteModal";
import ArtifactStudio from "./ArtifactStudio";
import ArtifactLibrary from "./ArtifactLibrary";
import LivePipeline from "./LivePipeline";
import { TrackLabel } from "../components/Glyphs";
import AiWorking from "../components/AiWorking";
import IdeaRoomPanel from "../components/IdeaRoomPanel";
import SegmentedTrackBar from "../components/SegmentedTrackBar";
import { PROJECT_TAB_EVENT, reportProjectView, takePendingTab, type ProjectTabDetail } from "../lib/copilotBus";
import ProjectGpsBanner from "../components/ProjectGpsBanner";
import PlanReviewBoard from "../components/PlanReviewBoard";
import AiPulseBanner from "../components/AiPulseBanner";
import { OwnerSelect, useTeamPeople } from "../components/People";

type Sub = "brief" | "plan" | "spec" | "files" | "flow";
const SUBS: Sub[] = ["brief", "plan", "spec", "files", "flow"];
const asSub = (t: string): Sub | "" => (SUBS.includes(t as Sub) ? (t as Sub) : "");

export default function ProjectWorkspace({ projectId, project, tick, progress, toast, reload }: {
  projectId: string; project?: Project; tick: number; progress: BusEvent[];
  toast: (t: string, tone?: "info" | "ok" | "err") => void; reload: () => void;
}) {
  const { can } = useAuth();
  const [flow, setFlow] = useState<Flow | null>(null);
  const [info, setInfo] = useState<BriefInfo | null>(null);
  const [tracks, setTracks] = useState<TrackInfo[]>([]);
  const [evs, setEvs] = useState<Evidence[]>([]);
  // 3.0.0: 코파일럿이 「이 과제 ○○ 탭 열어줘」로 연 경우 그 탭으로 시작한다
  const [sub, setSub] = useState<Sub>(() => asSub(takePendingTab(projectId)) || "brief");
  useEffect(() => {
    const onTab = (e: Event) => {
      const d = (e as CustomEvent<ProjectTabDetail>).detail;
      if (d?.projectId !== projectId) return;
      const t = asSub(takePendingTab(projectId) || d.tab);
      if (t) setSub(t);
    };
    window.addEventListener(PROJECT_TAB_EVENT, onTab);
    return () => window.removeEventListener(PROJECT_TAB_EVENT, onTab);
  }, [projectId]);
  useEffect(() => { reportProjectView(projectId, sub); }, [projectId, sub]);
  const [track, setTrack] = useState("");
  const [msg, setMsg] = useState("");
  const [lessons, setLessons] = useState("");
  const [err, setErr] = useState("");
  const [promoting, setPromoting] = useState(false);
  const mobile = useIsMobile();
  const [reviseOpen, setReviseOpen] = useState(false);
  const [mobileToolsOpen, setMobileToolsOpen] = useState(false);
  const [mobileStepsOpen, setMobileStepsOpen] = useState(false);
  const [gateBusy, setGateBusy] = useState(false);
  // 1.11.0: AI 작업 진행 표시 — 누른 순간부터 끝날 때까지
  const [job, setJob] = useState<{ title: string; since: number } | null>(null);
  const [editName, setEditName] = useState<string | null>(null);
  // 1.24.0: 모바일 상단에 「다음 일정」 한 줄
  const [nextMs, setNextMs] = useState<MMItem | null>(null);
  // 3.1.0: 합의형 과제 계획 · GPS (계획이 없으면 plan=null)
  const [planRes, setPlanRes] = useState<PlanResponse | null>(null);
  const [converting, setConverting] = useState(false);
  // 3.4.0: PM 지정 · 개요서 실시간 수정 & 인라인 응답 · 단계 재정리 연계
  const people = useTeamPeople(can("view_milestones_meetings"));
  const [pm, setPm] = useState<ProjectPm | null>(null);
  const [cmdMode, setCmdMode] = useState<"brief" | "command">("brief");
  const [revisingBrief, setRevisingBrief] = useState(false);
  const [replanning, setReplanning] = useState(false);
  const [lastBriefReply, setLastBriefReply] = useState<{ text: string; suggestReplan: boolean } | null>(null);
  const [dialogEvents, setDialogEvents] = useState<{ event_id: string; actor_name: string; is_ai: boolean; message: string; created_at: string }[]>([]);
  useEffect(() => {
    if (!job) return;
    const ended = progress.some((e) => e.project_id === projectId && (e.type === "result" || (e.type === "project" && e.message === "개요서 갱신"))
      && Date.parse(e.created_at || "") >= job.since - 1000);
    if (ended) setJob(null);
  }, [progress, job, projectId]);
  useEffect(() => { if (!job) return; const t = window.setTimeout(() => setJob(null), 10 * 60 * 1000); return () => window.clearTimeout(t); }, [job]);

  const load = useCallback(() => {
    api.flow(projectId).then((f) => { setFlow(f); setErr(""); }).catch((e) => setErr(e.message));
    api.brief(projectId).then((b) => { setInfo(b); setTrack((t) => t || b.brief?.recommended_track || b.track_type); }).catch(() => undefined);
    api.plan(projectId).then(setPlanRes).catch(() => setPlanRes(null));
    api.projectPm(projectId).then(setPm).catch(() => undefined);
    api.recentDialog(projectId, 8).then((r) => setDialogEvents(r.events || [])).catch(() => undefined);
    if (can("view_artifacts")) api.evidences({ project_id: projectId }).then((r) => setEvs(r.items)).catch(() => setEvs([]));
    if (mobile && can("view_milestones_meetings")) {
      api.milestones(projectId, false).then((r) => setNextMs(
        r.milestones.filter((m) => m.status !== "done" && m.due_date).sort((a, b) => a.due_date.localeCompare(b.due_date))[0] ?? null,
      )).catch(() => undefined);
    }
  }, [projectId, can, mobile]);
  useEffect(() => { load(); }, [load, tick]);
  useEffect(() => { api.tracks().then(setTracks).catch(() => undefined); }, []);

  if (err && !flow) return <Card><Empty>{err}</Empty></Card>;
  const incubating = (info?.lifecycle_stage ?? project?.lifecycle_stage) === "IDEA";
  const name = info?.project_name || project?.project_name || "과제";
  const step = flow ? Math.min(flow.current_index + 1, flow.stages.length) : 0;
  const busy = project?.busy || info?.busy;
  const working = job ?? (busy ? { title: "AI가 이 과제를 처리하는 중", since: Date.parse(project?.updated_at || "") || Date.now() } : null);
  const saveName = async () => {
    const v = (editName ?? "").trim();
    if (!v) return;
    try { await api.renameProject(projectId, v); toast("과제 이름을 바꿨습니다.", "ok"); setEditName(null); reload(); load(); }
    catch (e: any) { toast(e.message, "err"); }
  };

  const convertPlan = async () => {
    setConverting(true);
    try { setPlanRes(await api.planConvert(projectId)); setSub("plan"); toast("맞춤 계획으로 옮겼습니다. 최종 산출물과 단계를 고친 뒤 확정하세요.", "ok"); }
    catch (e: any) { toast(e.message, "err"); } finally { setConverting(false); }
  };
  const gpsBar = <ProjectGpsBanner data={planRes} mobile={mobile} converting={converting} onOpenPlan={() => setSub("plan")} onConvert={convertPlan} />;

  const act = async (fn: () => Promise<unknown>, ok: string) => {
    try { await fn(); toast(ok, "ok"); reload(); load(); } catch (e: any) { toast(e.message, "err"); }
  };
  const subs: { id: Sub; label: string; show: boolean }[] = [
    { id: "brief", label: "개요 · 근거", show: true },
    { id: "plan", label: "과제 계획", show: true },
    { id: "spec", label: "목표 · 입력자료 · 산출물", show: can("view_artifacts") && !incubating },
    { id: "files", label: "세부 산출물", show: can("view_artifacts") && (!incubating || !!project?.thread_ts) },
    { id: "flow", label: "AI 분석 흐름도", show: !incubating },
  ];
  const curSub = subs.find((s) => s.id === sub && s.show) ? sub : "brief";
  const verified = evs.filter((e) => e.verified_by_sub_verifier);
  const gateKind = project?.gate_kind ?? "";
  const thumbBar = mobile && can("approve_gates") && !incubating && !busy && (project?.signal === "gate_waiting" || ["ppt_approval", "escalation"].includes(gateKind))
    && gateKind !== "stage_input";
  const approveNow = async () => {
    setGateBusy(true);
    try {
      const r = await api.approve(projectId);
      toast(`승인했습니다${r.slack_delivery?.status === "queued" ? " · Slack 스레드 알림을 보내는 중입니다" : ""}. 다음 단계를 실행합니다.`, "ok");
      reload(); load();
    } catch (e: any) { toast(e.message, "err"); } finally { setGateBusy(false); }
  };

  const curStage = flow?.stages[flow.current_index];
  const pct = flow?.stages.length ? Math.round((flow.stages.filter((s) => s.status === "done").length / flow.stages.length) * 100) : 0;

  return (
    <div className={`space-y-5 ${thumbBar ? "pb-20" : ""}`}>
      {mobile ? (
        <header className="space-y-3">
          <div className="rounded-2xl border border-white/[0.09] bg-ink-850 p-4 space-y-3">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0 flex-1 space-y-1">
                {editName === null ? (
                  <h1 className="break-keep text-[1.15rem] font-bold leading-snug text-zinc-50">
                    {name}
                    {can("run_commands") && (
                      <button className="ml-1.5 inline-flex align-middle text-zinc-400 active:text-zinc-100"
                        aria-label="과제 이름 고치기" onClick={() => setEditName(name)}>
                        <Pencil className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </h1>
                ) : (
                  <span className="flex items-center gap-1.5">
                    <input autoFocus className="input h-10 flex-1 rounded-xl text-base" maxLength={80} value={editName} aria-label="과제 이름"
                      onChange={(e) => setEditName(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") saveName(); if (e.key === "Escape") setEditName(null); }} />
                    <button className="btn-primary px-2.5 rounded-xl" onClick={saveName} aria-label="이름 저장"><Check className="h-4 w-4" /></button>
                    <button className="btn-ghost px-2.5 rounded-xl" onClick={() => setEditName(null)} aria-label="취소"><X className="h-4 w-4" /></button>
                  </span>
                )}
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-zinc-400">
                  {incubating ? <span>아이디어방</span> : <TrackLabel className="text-zinc-200" type={project?.track_type} name={flow?.track_name ?? project?.track_name} />}
                  {project?.updated_at && <span>· {fmtAgo(project.updated_at)}</span>}
                </div>
              </div>
              <button
                type="button"
                onClick={() => setMobileToolsOpen(true)}
                aria-label="과제 정보 및 추가 도구"
                className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-white/[0.09] bg-white/[0.04] text-zinc-300 active:scale-95"
              >
                <MoreHorizontal className="h-4 w-4" />
              </button>
            </div>

            {(project?.bottleneck_tag || nextMs) && (
              <div className="flex flex-wrap items-center gap-2 text-xs text-zinc-300">
                {nextMs && (
                  <span className="break-keep">다음 일정 · {nextMs.title} <span className="mono text-zinc-400">{dday(nextMs.due_date)?.label ?? nextMs.due_date}</span></span>
                )}
                {project?.bottleneck_tag && <span className={`bn-tag ${project.bottleneck_alert === "red" ? "bn-tag-red" : ""}`}>{project.bottleneck_tag}</span>}
              </div>
            )}

            {/* 모바일 1줄 컴팩트 진행 바 (탭 시 전체 단계 시트 펼침) */}
            {!incubating && flow && (
              <button
                type="button"
                onClick={() => setMobileStepsOpen(true)}
                className="w-full rounded-xl border border-white/[0.08] bg-white/[0.03] px-3 py-2.5 text-left transition-transform active:scale-[0.98]"
              >
                <div className="mb-1.5 flex items-center justify-between gap-2 text-xs">
                  <span className="flex items-center gap-1.5 font-semibold text-zinc-100">
                    {project && <SignalBadge signal={project.signal} />}
                    <span>{step}/{flow.stages.length}단계 · {curStage?.label || "진행 중"}</span>
                  </span>
                  <span className="inline-flex items-center gap-0.5 text-meta text-zinc-400">
                    단계 보기<ChevronDown className="h-3.5 w-3.5" />
                  </span>
                </div>
                {/* 1.23.0: 데스크톱 표·상세와 같은 단계 막대 · 같은 계산(완료 단계 / 전체 단계, 서버 progress_pct와 동일) */}
                <SegmentedTrackBar fluid pct={pct} segments={flow.stages.map((st) => ({ key: st.key, label: st.label, status: st.status, artifact_count: st.artifact_count, rejections: 0, reject_reason: "" }))} />
              </button>
            )}

            {/* 1.24.0: 화면별 AI 버튼은 화면 오른쪽 아래 「AI 지시」 버튼 하나로 모았다 (이 과제가 대상으로 잡힌다) */}
          </div>
          {gpsBar}
          {working && <AiWorking projectId={projectId} title={working.title} events={progress} since={working.since} />}
        </header>
      ) : (
        <header className="space-y-3">
          <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
            {editName === null ? (
              <h1 className="page-t inline-flex items-baseline gap-2">{name}
                {can("run_commands") && <button className="self-center text-zinc-500 hover:text-zinc-200" aria-label="과제 이름 고치기" title="과제 이름 고치기"
                  onClick={() => setEditName(name)}><Pencil className="h-4 w-4" /></button>}</h1>
            ) : (
              <span className="flex items-center gap-1.5">
                <input autoFocus className="input h-10 w-[22rem] max-w-full text-lg" maxLength={80} value={editName} aria-label="과제 이름"
                  onChange={(e) => setEditName(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") saveName(); if (e.key === "Escape") setEditName(null); }} />
                <button className="btn-primary px-2" onClick={saveName} aria-label="이름 저장"><Check className="h-4 w-4" /></button>
                <button className="btn-ghost px-2" onClick={() => setEditName(null)} aria-label="취소"><X className="h-4 w-4" /></button>
              </span>
            )}
            {project?.channel_name && <span className="text-sm text-zinc-400">{project.channel_name}</span>}
            {info?.project_code && <span className="chip num font-mono">{info.project_code}</span>}
          </div>
          <p className="page-d">{incubating ? "의견과 자료를 모아 제안서로 키우는 아이디어방" : "개요서 · 근거 · 산출물 · AI 분석 흐름"}
            {project?.bottleneck_tag && <span className={`bn-tag ml-2 ${project.bottleneck_alert === "red" ? "bn-tag-red" : ""}`}>{project.bottleneck_tag}</span>}</p>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-zinc-400">
            <span className="inline-flex items-center gap-1.5">
              <UserCheck className="h-4 w-4 text-brand" aria-hidden />
              <span>PM(책임자):</span>
              {can("approve_gates") || can("edit_project_plans") ? (
                <span className="inline-block w-36">
                  <OwnerSelect value={pm?.pm_email || ""} people={people} label="과제 PM 지정" onChange={async (em) => {
                    try { const res = await api.setProjectPm(projectId, em); setPm(res); toast(res.pm_name ? `과제 PM을 ${res.pm_name}님으로 지정했습니다.` : "PM 지정을 해제했습니다.", "ok"); }
                    catch (e: any) { toast(e.message, "err"); }
                  }} />
                </span>
              ) : (
                <span className="font-medium text-zinc-200">{pm?.pm_name || "미지정"}</span>
              )}
            </span>
            <span className="inline-flex items-center gap-1.5">트랙: {incubating ? <span className="text-zinc-200">미확정 (아이디어방)</span> : <TrackLabel className="text-zinc-200" type={project?.track_type} name={flow?.track_name ?? project?.track_name} />}</span>
            {project?.release && <span title={project.release.build || undefined}>생성 당시 Platform v{project.release.platform_version} · AX Engine v{project.release.engine_version}</span>}
            {incubating ? <span className="text-zinc-400">아이디어방 단계</span>
              : <span className="flex items-center gap-2">{project && <SignalBadge signal={project.signal} />}<span className="num text-zinc-400">({step}/{flow?.stages.length ?? 0}단계)</span></span>}
            {project?.updated_at && <span className="text-zinc-400">갱신 {fmtAgo(project.updated_at)}</span>}
            {project?.main_channel_id && project.thread_ts && (
              <a className="btn-ghost" target="_blank" rel="noreferrer"
                href={`https://app.slack.com/archives/${encodeURIComponent(project.main_channel_id)}/p${project.thread_ts.replace(".", "")}`}>Slack 스레드</a>
            )}
            {(info?.canvas_url || project?.canvas_url) && (
              <a className="btn-ghost" target="_blank" rel="noreferrer" href={info?.canvas_url || project?.canvas_url}>Slack Canvas</a>
            )}
            {!incubating && <div className="ml-auto"><ExternalWorkBar projectId={projectId} toast={toast} onCommitted={() => { reload(); load(); }} /></div>}
          </div>
          {gpsBar}
          {!incubating && <TrackStepper flow={flow} />}
          {working && <AiWorking projectId={projectId} title={working.title} events={progress} since={working.since} />}
        </header>
      )}

      {working && mobile ? null : null}

      {incubating && (
        <Card>
          <div className="flex flex-wrap items-end gap-3 px-5 py-4">
            <div className="min-w-[240px] flex-1">
              <div className="text-sm font-medium text-zinc-100">아이디어방</div>
              <div className="mt-0.5 text-xs text-zinc-400">발의하면 리서치 · 전문 에이전트가 제안서를 이어 받습니다.</div>
            </div>
            <select className="input w-56" aria-label="정식 과제 트랙" value={track} onChange={(e) => setTrack(e.target.value)} disabled={!can("approve_gates")}>
              {tracks.map((t) => <option key={t.track_type} value={t.track_type}>{t.name}{t.track_type === info?.brief?.recommended_track ? " (추천)" : ""}</option>)}
            </select>
            {can("run_commands") && (
              <button className="btn-ghost" disabled={!!busy}
                onClick={() => { setJob({ title: "AI가 개요서를 다시 만드는 중", since: Date.now() }); act(() => api.regenerateBrief(projectId), "개요서를 다시 만들기 시작했습니다."); }}>
                <RefreshCw className="h-4 w-4" />개요서 다시 만들기
              </button>
            )}
            {can("approve_gates") && (
              <button className="btn-primary" disabled={!!busy} onClick={() => setPromoting(true)}>
                정식 프로젝트 등록
              </button>
            )}
          </div>
          {track && (
            <div className="border-t border-line px-5 py-2.5 text-xs text-zinc-400">
              {(() => { const t = tracks.find((x) => x.track_type === track); return t ? `단계: ${t.stages.map((s) => s.label).join(" → ")} · 제외: ${t.excluded_label}` : ""; })()}
            </div>
          )}
        </Card>
      )}

      <div className={mobile
        ? "no-scrollbar -mx-4 flex gap-1.5 overflow-x-auto px-4 pb-1"
        : "flex flex-wrap items-center gap-2"}>
        {mobile ? subs.filter((s) => s.show).map((s) => (
          <button key={s.id} onClick={() => setSub(s.id)}
            className={`min-h-[38px] shrink-0 rounded-full border px-3.5 text-xs font-semibold transition-all active:scale-95 ${curSub === s.id ? "border-brand bg-brand/20 text-[#7CEAEF]" : "border-white/[0.09] bg-[#101218] text-zinc-300"}`}>{s.label}</button>
        )) : <SegTabs label="과제 화면" value={curSub} onChange={setSub} items={subs.filter((s) => s.show).map((s) => ({ id: s.id, label: s.label }))} />}
        {!mobile && !incubating && can("approve_gates") && (
          <select className="input ml-auto w-48 py-1 text-xs" value={info?.track_type ?? ""} title="트랙 변경 (이후 실행부터 적용)"
            onChange={(e) => act(() => api.setTrack(projectId, e.target.value), "트랙을 바꿨습니다. 다음 실행부터 적용됩니다.")}>
            {tracks.map((t) => <option key={t.track_type} value={t.track_type}>{t.name}</option>)}
          </select>
        )}
      </div>

      {curSub === "brief" && (
        <div className="space-y-5">
          <IdeaRoomPanel key={projectId} projectId={projectId} tick={tick} progress={progress} toast={toast} archived={!incubating} />
          <div className={`grid gap-5 ${incubating ? "" : "xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]"}`}>
            <Card title="프로젝트 개요서" right={info?.brief?.updated_at ? <span className="text-xs font-normal text-zinc-400">{fmtAgo(info.brief.updated_at)} 갱신</span> : null}>
              <div className="px-5 py-4">
                {info?.brief && Object.keys(info.brief).length
                  ? <BriefView brief={info.brief} tracks={tracks} />
                  : <Empty>아직 개요서가 없습니다. 「개요서 다시 만들기」로 만드세요.</Empty>}
              </div>
            </Card>
            <div className={incubating || mobile ? "hidden" : "space-y-5"}>
              {can("run_commands") && !incubating && (
                <Card title="개요서 실시간 수정 · AI 과제 대화" icon={<Sparkles className="h-4 w-4 text-brand" />}>
                  <div className="space-y-3 px-4 py-3 text-sm">
                    <div className="flex gap-1.5 text-xs">
                      <button type="button" onClick={() => setCmdMode("brief")}
                        className={`rounded-lg border px-2.5 py-1 font-medium ${cmdMode === "brief" ? "border-brand bg-brand/20 text-[#7CEAEF]" : "border-line text-zinc-400 hover:text-zinc-200"}`}>
                        개요서 실시간 수정
                      </button>
                      <button type="button" onClick={() => setCmdMode("command")}
                        className={`rounded-lg border px-2.5 py-1 font-medium ${cmdMode === "command" ? "border-brand bg-brand/20 text-[#7CEAEF]" : "border-line text-zinc-400 hover:text-zinc-200"}`}>
                        개발 단계 · 산출물 AI 지시
                      </button>
                    </div>
                    <p className="text-xs text-zinc-400">
                      {cmdMode === "brief"
                        ? "개요서 수정 지시를 남기면 즉시 개요서에 반영되고 답변이 바로 아래에 표시됩니다."
                        : "리서치 · HW/FW/ME 설계 · 보고서 등 실행 작업을 지시합니다."}
                    </p>
                    {revisingBrief && <AiPulseBanner compact title="AI가 지시대로 프로젝트 개요서를 수정하고 있습니다" detail="수정 완료 즉시 왼쪽 개요서에 자동 반영됩니다." />}
                    {replanning && <AiPulseBanner compact title="바뀐 개요에 맞춰 과제 단계(계획)를 재정리하는 중" detail="단계 · 산출물 · 일정을 새 개요에 맞춰 업데이트합니다." />}
                    <div className="flex gap-2">
                      <input className="input"
                        placeholder={cmdMode === "brief" ? "예: 배터리 구동 30일 목표 추가하고 은사 항균 99.9%로 수정해줘" : "예: 회로 BOM과 전력 토폴로지 검토해줘"}
                        value={msg} onChange={(e) => setMsg(e.target.value)}
                        onKeyDown={async (e) => {
                          if (e.key !== "Enter" || !msg.trim() || revisingBrief || !!busy) return;
                          const q = msg.trim(); setMsg("");
                          if (cmdMode === "brief") {
                            setRevisingBrief(true);
                            try {
                              const r = await api.reviseBriefLive(projectId, q);
                              setLastBriefReply({ text: r.reply, suggestReplan: r.suggest_replan });
                              toast("개요서를 실시간으로 수정·반영했습니다.", "ok");
                              load();
                            } catch (err: any) { toast(err.message, "err"); } finally { setRevisingBrief(false); }
                          } else {
                            setJob({ title: `AI 지시 처리 중: ${q.slice(0, 30)}`, since: Date.now() });
                            act(() => api.command(projectId, q), "지시를 보냈습니다.");
                          }
                        }} />
                      <button aria-label="보내기" className="btn-primary shrink-0" disabled={!msg.trim() || revisingBrief || !!busy}
                        onClick={async () => {
                          const q = msg.trim(); setMsg("");
                          if (cmdMode === "brief") {
                            setRevisingBrief(true);
                            try {
                              const r = await api.reviseBriefLive(projectId, q);
                              setLastBriefReply({ text: r.reply, suggestReplan: r.suggest_replan });
                              toast("개요서를 실시간으로 수정·반영했습니다.", "ok");
                              load();
                            } catch (err: any) { toast(err.message, "err"); } finally { setRevisingBrief(false); }
                          } else {
                            setJob({ title: `AI 지시 처리 중: ${q.slice(0, 30)}`, since: Date.now() });
                            act(() => api.command(projectId, q), "지시를 보냈습니다.");
                          }
                        }}>
                        <Send className="h-4 w-4" />
                      </button>
                    </div>
                    {lastBriefReply && (
                      <div className="space-y-2 rounded-xl border border-brand/35 bg-brand/[0.06] p-3 text-xs text-zinc-200">
                        <div className="font-semibold text-[#7CEAEF]">AI 개요서 반영 완료</div>
                        <div className="max-h-36 overflow-y-auto whitespace-pre-wrap text-zinc-300">{lastBriefReply.text.slice(0, 600)}</div>
                        {lastBriefReply.suggestReplan && (
                          <button type="button" className="btn-primary py-1 text-xs" disabled={replanning} onClick={async () => {
                            setReplanning(true);
                            try {
                              const r = await api.planAiRevise(projectId, "방금 수정된 프로젝트 개요서 내용을 반영해 전체 과제 단계와 일정을 다시 정리해줘.");
                              setPlanRes(r);
                              toast("바뀐 개요에 맞춰 과제 단계(계획)도 재정리했습니다.", "ok");
                              setSub("plan");
                            } catch (err: any) { toast(err.message, "err"); } finally { setReplanning(false); }
                          }}>
                            <Sparkles className="h-3.5 w-3.5" />바뀐 개요에 맞춰 과제 단계도 자동 재정리
                          </button>
                        )}
                      </div>
                    )}
                    {/* 실시간 진행 · 최근 대화 인라인 표시 (다른 탭 찾아갈 필요 없음) */}
                    {(progress.filter((e) => e.project_id === projectId).length > 0 || dialogEvents.length > 0) && (
                      <div className="space-y-1.5 border-t border-line pt-2.5 text-xs">
                        <div className="font-medium text-zinc-400">최근 지시 · AI 응답 (실시간)</div>
                        <div className="max-h-40 space-y-1.5 overflow-y-auto">
                          {progress.filter((e) => e.project_id === projectId).slice(-4).map((e, i) => (
                            <div key={`p${i}`} className="rounded-lg bg-brand/10 px-2.5 py-1.5 text-[#7CEAEF]">
                              {e.message}
                            </div>
                          ))}
                          {dialogEvents.slice(-4).map((ev) => (
                            <div key={ev.event_id} className="rounded-lg bg-white/[0.03] px-2.5 py-1.5 text-zinc-300">
                              <span className="font-medium text-zinc-400">{ev.actor_name}: </span>
                              <span>{ev.message.slice(0, 180)}</span>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                </Card>
              )}
              {/* Engine 3.4.0: 개발 단계별 AX 적극 서포팅 바 */}
              {can("run_commands") && !incubating && (
                <Card title="개발 단계별 AX 서포팅 (원클릭 실행)" icon={<Sparkles className="h-4 w-4 text-brand" />}>
                  <div className="space-y-2 px-4 py-3 text-xs">
                    <p className="text-zinc-400">현재 과제에서 AX 에이전트가 바로 도와드릴 수 있는 단계별 개발 작업입니다.</p>
                    <div className="grid gap-1.5">
                      {[
                        ["심층 리서치 · 특허 회피", "이 과제의 문헌 근거, 경쟁사 스펙, 특허 회피 포인트를 심층 조사해 근거 매트릭스로 정리해줘."],
                        ["HW · FW · ME 통합 설계 청사진", "배터리·전력 토폴로지, 회로 BOM, 기구·방열 구조, 펌웨어 제어 인터락 통합 구현안을 작성해줘."],
                        ["시험 · 검증 프로토콜 & 실험 시트", "성능·신뢰성·안전성 검증 항목과 측정값만 채워 넣을 수 있는 실험 셋팅 시트를 만들어줘."],
                        ["최종 결과 보고 PPT 초안", "지금까지 정리된 개요, 근거, 설계안을 바탕으로 경영진 보고용 PPT 초안을 만들어줘."],
                      ].map(([lbl, prompt]) => (
                        <button key={lbl} type="button" disabled={!!busy}
                          onClick={() => { setJob({ title: `${lbl} 실행 중`, since: Date.now() }); act(() => api.command(projectId, prompt), `${lbl} 작업을 시작했습니다.`); }}
                          className="flex items-center justify-between rounded-lg border border-line bg-ink-850 px-3 py-2 text-left text-zinc-200 hover:border-brand/50 hover:text-zinc-50 disabled:opacity-50">
                          <span>{lbl}</span>
                          <span className="text-[#7CEAEF]">실행 →</span>
                        </button>
                      ))}
                    </div>
                  </div>
                </Card>
              )}
              {!incubating && can("manage_rules") && (
                <Card title="표준 레퍼런스 과제로 지정">
                  <div className="space-y-2 px-4 py-3">
                    <div className="text-xs text-zinc-400">다음 아이디어방 개요서의 기준선으로 씁니다.</div>
                    <textarea className="input h-16" placeholder="핵심 시사점 (예: GaN 보드 외주 리드타임 3주, 프로브 접지 길이 주의)"
                      value={lessons} onChange={(e) => setLessons(e.target.value)} />
                    <button className="btn-ghost" onClick={() => act(() => api.addGolden(projectId, lessons), "표준 레퍼런스 과제로 지정했습니다.")}>표준 레퍼런스 과제로 지정</button>
                  </div>
                </Card>
              )}
            </div>
          </div>
          {can("view_artifacts") && !incubating && (
            <Card title="근거 매트릭스" right={<span className="num text-xs font-normal text-zinc-400">
              검증 {verified.length} · A등급 {verified.filter((e) => e.evidence_grade === "A").length} · B등급 {verified.filter((e) => e.evidence_grade === "B").length} · C등급 {verified.filter((e) => e.evidence_grade === "C").length}
            </span>}>
              <EvidenceTable items={evs} onDecide={(id, d) => act(() => api.decideEvidenceRevision(id, d),
                d === "correction" ? "이전 결과의 정정으로 표시했습니다. 인용한 보고서에 값 변경을 알립니다." : "별도 측정으로 표시했습니다. 두 자료를 모두 유지합니다.")} />
            </Card>
          )}
        </div>
      )}
      {promoting && <PromoteModal projectId={projectId} onClose={() => setPromoting(false)} toast={toast}
        onDone={() => { reload(); load(); }} />}
      {curSub === "plan" && <PlanReviewBoard projectId={projectId} data={planRes} onData={setPlanRes} toast={toast}
        onConvert={convertPlan} converting={converting} />}
      {curSub === "spec" && <ArtifactStudio projectId={projectId} project={project} tick={tick} toast={toast} />}
      {curSub === "files" && <ArtifactLibrary projects={project ? [project] : []} lockProject={projectId} tick={tick} toast={toast} />}
      {curSub === "flow" && <LivePipeline projectId={projectId} project={project} tick={tick} progress={progress} toast={toast} />}

      {thumbBar && (
        <div className="fixed inset-x-0 z-20 border-t border-line bg-ink-950/95 px-3 py-2 backdrop-blur" style={{ bottom: "var(--tabbar-h)" }}
          ref={(el) => { if (el) document.documentElement.dataset.thumbbar = "1"; else delete document.documentElement.dataset.thumbbar; }}>
          <div className="mb-1.5 truncate text-xs text-rose-300">
            {gateKind === "escalation" ? "기술 검토 2회 보완 필요 · 팀장 승인 필요" : "기술 검토 완료 · 결과 PPT 생성 팀장 승인 대기"}
          </div>
          <div className="grid grid-cols-2 gap-2">
            <button className="btn-ghost justify-center" disabled={gateBusy} onClick={() => setReviseOpen(true)}><Pencil className="h-4 w-4" />보완 요청</button>
            <button className="btn-primary justify-center" disabled={gateBusy} onClick={approveNow}><CheckCircle2 className="h-4 w-4" />승인 확정</button>
          </div>
        </div>
      )}
      <MemoSheet open={reviseOpen} onClose={() => setReviseOpen(false)} title="보완 요청" kicker={name}
        placeholder="무엇을 보완할지 적어 주세요 (예: 예산 1,500만원으로 줄여서 다시)" submitLabel="보완 요청 보내기"
        onSubmit={async (t) => {
          try { await api.revise(projectId, t); toast("보완 요청을 보냈습니다. 에이전트가 다시 작업합니다.", "ok"); setReviseOpen(false); reload(); load(); }
          catch (e: any) { toast(e.message, "err"); }
        }} />

      {/* 모바일 전용: 전체 단계 확인 시트 */}
      {mobile && flow && (
        <MobileBottomSheet open={mobileStepsOpen} onClose={() => setMobileStepsOpen(false)} title="단계별 진행 현황" kicker={name}>
          <div className="px-4 py-4">
            <TrackStepper flow={flow} onSelect={() => { setMobileStepsOpen(false); setSub("flow"); }} />
          </div>
        </MobileBottomSheet>
      )}

      {/* 모바일 전용: PC 메타 · 링크 · 트랙 변경 정리 시트 (첫 화면 과밀 제거) */}
      {mobile && (
        <MobileBottomSheet open={mobileToolsOpen} onClose={() => setMobileToolsOpen(false)} title="과제 정보 · 추가 도구" kicker={info?.project_code || undefined}>
          <div className="space-y-4 px-4 py-4 text-sm">
            {project?.release && (
              <div className="rounded-xl border border-white/[0.07] bg-white/[0.03] px-3 py-2.5 text-xs text-zinc-400">
                생성 버전 · Platform v{project.release.platform_version} · AX Engine v{project.release.engine_version}
              </div>
            )}
            <div className="flex flex-wrap gap-2">
              {project?.main_channel_id && project.thread_ts && (
                <a className="btn-ghost flex-1 justify-center rounded-xl" target="_blank" rel="noreferrer"
                  href={`https://app.slack.com/archives/${encodeURIComponent(project.main_channel_id)}/p${project.thread_ts.replace(".", "")}`}>Slack 스레드 열기</a>
              )}
              {(info?.canvas_url || project?.canvas_url) && (
                <a className="btn-ghost flex-1 justify-center rounded-xl" target="_blank" rel="noreferrer" href={info?.canvas_url || project?.canvas_url}>Slack Canvas</a>
              )}
            </div>
            {!incubating && can("approve_gates") && tracks.length > 0 && (
              <label className="block">
                <span className="label">트랙 변경 (다음 실행부터 적용)</span>
                <select className="input rounded-xl" value={info?.track_type ?? ""}
                  onChange={(e) => { act(() => api.setTrack(projectId, e.target.value), "트랙을 바꿨습니다."); setMobileToolsOpen(false); }}>
                  {tracks.map((t) => <option key={t.track_type} value={t.track_type}>{t.name}</option>)}
                </select>
              </label>
            )}
            {!incubating && (
              <div className="border-t border-white/[0.08] pt-3">
                <div className="mb-2 text-xs text-zinc-400">외부 작업 도구 (PC 권장)</div>
                <ExternalWorkBar projectId={projectId} toast={toast} onCommitted={() => { setMobileToolsOpen(false); reload(); load(); }} />
              </div>
            )}
          </div>
        </MobileBottomSheet>
      )}
    </div>
  );
}

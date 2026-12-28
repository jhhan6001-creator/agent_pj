// v0.91 모바일: 팀장 승인 대기 상태면 하단 엄지 영역(Thumb Zone)에 [보완 요청] / [승인 확정] 50:50 고정 바
// v0.8 과제 워크스페이스 — 트랙 스테퍼 + 단계별 상세 (개요·근거 / 스펙·산출물 / 산출물 목록 / 에이전트 흐름도)
// v0.8: 상단 [내 AI용 컨텍스트 복사] · [외부 작업 결과 붙여넣기 & 커밋], 아이디어방은 [정식 프로젝트 발의] 모달
// 아이디어방(IDEA)이면 개요서 + [정식 과제 발의] 패널, 정식 과제면 트랙 변경 · 모범 과제 등록 (팀장)
// 3.1.0: 모든 탭 맨 위에 과제 GPS 바 + 「과제 계획」 탭 (합의형 맞춤 계획). 계획이 없는 과제는 트랙 스테퍼 · 개요서 그대로
// 4.29.0: 머리에 과제 썸네일(누르면 바꾸기) · 마지막으로 고친 사람 · 함께 보는 사람, 「변경 이력」 탭 (ADR 049)
import { useCallback, useEffect, useState } from "react";
import { ArrowLeft, Check, CheckCircle2, ChevronDown, Info, MoreHorizontal, Pencil, RefreshCw, UserCheck, X } from "lucide-react";
import { useIsMobile } from "../hooks/useIsMobile";
import MobileBottomSheet, { MemoSheet } from "../components/MobileBottomSheet";
import { api, dday, fmtAgo, type BriefInfo, type BusEvent, type Evidence, type Flow, type MMItem, type PlanResponse, type Project, type ProjectPm, type TrackInfo } from "../api/client";
import { BriefView, EvidenceTable, TrackStepper } from "../components/Workspace";
import { SchematicViewer } from "../components/ecad/SchematicViewer";
import DesignBox from "../components/DesignBox";
import FwBuildPanel from "../components/FwBuildPanel";
import PartsAdvisor from "../components/PartsAdvisor";
import { PageTabs, pageTabPanelProps } from "../components/PageTabs";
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
import StageLine, { stageNow } from "../components/StageLine";
import SegmentedTrackBar from "../components/SegmentedTrackBar";
import { backToHome, useEntryState } from "../lib/viewState";
import { flashHighlight, PROJECT_TAB_EVENT, reportProjectView, takePendingTab, type ProjectTabDetail } from "../lib/copilotBus";
import ProjectGpsBanner from "../components/ProjectGpsBanner";
import RunHealthPanel from "../components/RunHealthPanel";
import PlanReviewBoard from "../components/PlanReviewBoard";
import ProjectDialogPanel from "../components/ProjectDialogPanel";
import { OwnerSelect, useTeamPeople } from "../components/People";
import { ProjectHistory } from "../components/ChangeHistory";
import { LastEdited, ViewersNow } from "../components/ProjectPeople";
import { ThumbButton } from "../components/ProjectThumb";

type Sub = "brief" | "plan" | "spec" | "ecad" | "design" | "fw" | "files" | "flow" | "history";
const SUBS: Sub[] = ["brief", "plan", "spec", "ecad", "design", "fw", "files", "flow", "history"];
const asSub = (t: string): Sub | "" => (SUBS.includes(t as Sub) ? (t as Sub) : "");

export default function ProjectWorkspace({ projectId, project, tick, progress, toast, reload }: {
  projectId: string; project?: Project; tick: number; progress: BusEvent[];
  toast: (t: string, tone?: "info" | "ok" | "err") => void; reload: () => void;
}) {
  const { can } = useAuth();
  const [flow, setFlow] = useState<Flow | null>(null);
  const [info, setInfo] = useState<BriefInfo | null>(null);
  const [tracks, setTracks] = useState<TrackInfo[]>([]);
  const [evError, setEvError] = useState(false);
  const [evs, setEvs] = useState<Evidence[]>([]);
  const [designView, setDesignView] = useState("");
  // 3.0.0: 코파일럿이 「이 과제 ○○ 탭 열어줘」로 연 경우 그 탭으로 시작한다
  useEffect(() => {
    const jump = () => {
      const q = new URLSearchParams(location.hash.split("?")[1]);
      const id = q.get("collab");
      if (id && /^[a-zA-Z0-9_-]+$/.test(id)) { setSub("plan"); flashHighlight("collab-" + id); }
      const view = q.get("design"); // 4.22.0: 설계함 공유 보기
      if (view && /^[a-zA-Z0-9_-]+$/.test(view)) { setSub("design"); setDesignView(view); }
    };
    jump();
    window.addEventListener("hashchange", jump);
    return () => window.removeEventListener("hashchange", jump);
  }, [projectId]);
  const [firstTab] = useState(() => asSub(takePendingTab(projectId)));
  const [sub, setSub] = useEntryState<Sub>("project.tab", "brief"); // 뒤로 오면 떠날 때 탭
  useEffect(() => { if (firstTab) setSub(firstTab); }, [firstTab, setSub]);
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
  const [lessons, setLessons] = useState("");
  const [err, setErr] = useState("");
  const [promoting, setPromoting] = useState(false);
  const mobile = useIsMobile();
  const [reviseOpen, setReviseOpen] = useState(false);
  const [mobileToolsOpen, setMobileToolsOpen] = useState(false);
  const [mobileStepsOpen, setMobileStepsOpen] = useState(false);
  const [gateBusy, setGateBusy] = useState(false);
  // 1.11.0: AI 작업 진행 표시 — 누른 순간부터 끝날 때까지
  const [technology, setTechnology] = useState("");
  const [selectedStep, setSelectedStep] = useState("");
  const [starting, setStarting] = useState(false);
  const [observed, setObserved] = useState(0);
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
  const pmEmail = pm?.pm_email ?? project?.owner?.email ?? "", pmName = pm?.pm_name ?? project?.owner?.name; // 읽는 동안에는 과제 목록의 담당자(같은 사람)
  // 3.5.0: 과제 대화에서 AI가 개요서를 고치면 바뀐 항목을 왼쪽 개요서에 잠시 표시한다
  const [briefChanged, setBriefChanged] = useState<string[]>([]);
  const onBriefChanged = useCallback((keys: string[]) => {
    setBriefChanged(keys);
    api.brief(projectId).then(setInfo).catch(() => undefined);
  }, [projectId]);
  useEffect(() => {
    if (!briefChanged.length) return;
    const t = window.setTimeout(() => setBriefChanged([]), 90 * 1000);
    return () => window.clearTimeout(t);
  }, [briefChanged]);
  useEffect(() => { setBriefChanged([]); }, [projectId]);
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
    if (can("view_artifacts")) api.evidences({ project_id: projectId }).then((r) => { setEvs(r.items); setEvError(false); }).catch(() => setEvError(true));
    if (mobile && can("view_milestones_meetings")) {
      api.milestones(projectId, false).then((r) => setNextMs(
        r.milestones.filter((m) => m.status !== "done" && m.due_date).sort((a, b) => a.due_date.localeCompare(b.due_date))[0] ?? null,
      )).catch(() => undefined);
    }
  }, [projectId, can, mobile]);
  useEffect(() => { load(); }, [load, tick, project?.busy]);
  useEffect(() => { api.tracks().then(setTracks).catch(() => undefined); }, []);

  const busy = flow?.busy ?? project?.busy ?? false;
  useEffect(() => {
    if (!busy && !job) { setObserved(0); return; }
    const first = Date.now();
    setObserved(first);
    let live = true;
    const t = window.setInterval(() => {
      api.flow(projectId).then(f => {
        if (!live) return;
        setFlow(f);
        if (!f.busy && !starting) { setJob(null); reload(); }
      }).catch(() => undefined);
    }, 4000);
    return () => { live = false; window.clearInterval(t); };
  }, [busy, job, flow?.run_id, projectId, starting]);
  useEffect(() => { setTechnology(""); setSelectedStep(""); setJob(null); }, [projectId]);
  if (err && !flow) return <Card><Empty>{err}</Empty></Card>;
  const incubating = (info?.lifecycle_stage ?? project?.lifecycle_stage) === "IDEA";
  const name = info?.project_name || project?.project_name || "과제";
  const step = flow ? Math.min(flow.current_index + 1, flow.stages.length) : 0;
  const working = busy ? { title: job?.title || "AI가 이 과제를 처리하는 중", since: Date.parse(flow?.running_since || "") || job?.since || observed || Date.now() } : job;
  const chooseStage = (key: string) => {
    setSelectedStep(key);
    setSub(key === "ideation" ? "brief" : key === "verify" ? "plan" : can("view_artifacts") ? "files" : "flow");
  };
  const design = async () => {
    if (!technology.trim() || starting || busy) return;
    setStarting(true);
    try {
      await api.startDesign(projectId, technology.trim());
      setJob({title:"회로·펌웨어 설계 및 검증 계획", since:Date.now()});
      setSub("flow"); load(); reload();
    } catch (e: any) { toast(e.message, "err"); } finally { setStarting(false); }
  };
  const lastState = ({completed:"완료", direct:"답변 완료", gate:"승인 대기", error:"실패", failed:"실패", interrupted:"중단", cancelled:"취소", blocked:"차단", clarify:"답변 대기", running:busy ? "진행 중" : "실행 상태 확인 필요"} as Record<string,string>)[flow?.last_run_status || ""] || "기록 확인";
  const selected = flow?.stages.find(s => s.key === selectedStep);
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
  const subs: { id: Sub; label: string; show: boolean; hint?: string }[] = [
    { id: "brief", label: "개요 · 근거", show: true },
    { id: "plan", label: "과제 계획", show: true },
    { id: "spec", label: "목표 · 입력자료 · 산출물", show: can("view_artifacts") && !incubating, hint: "조건을 정하는 곳" },
    { id: "ecad", label: "회로", show: can("view_artifacts") && !incubating },
    { id: "design", label: "설계함", show: can("view_artifacts") && !incubating, hint: "PCB · 기구 파일을 겹쳐 보는 곳" },
    { id: "fw", label: "펌웨어 빌드", show: can("view_artifacts") && !incubating, hint: "소스 판본을 검증 빌드하는 곳" },
    { id: "files", label: "세부 산출물", show: can("view_artifacts") && (!incubating || !!project?.thread_ts), hint: "결과를 검토하는 곳" },
    { id: "flow", label: "AI 분석 흐름도", show: !incubating },
    { id: "history", label: "변경 이력", show: true },
  ];
  const curSub = subs.find((s) => s.id === sub && s.show) ? sub : "brief";
  const curHint = subs.find((s) => s.id === curSub)?.hint;
  const planUnread = planRes?.unread_ids?.length ?? 0;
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
  const now = incubating ? null : stageNow({ flow, plan: planRes, project, pmName: pm?.pm_name, busy, canApprove: can("approve_gates"), canArtifacts: can("view_artifacts") });
  const back = (
    <button type="button" onClick={backToHome} className="inline-flex min-h-[2.4rem] items-center gap-1 rounded-md pr-2 text-sm text-fg-muted hover:text-fg">
      <ArrowLeft className="h-4 w-4" aria-hidden />오늘 할 일
    </button>
  );
  const pct = flow?.stages.length ? Math.round((flow.stages.filter((s) => s.status === "done").length / flow.stages.length) * 100) : 0;

  return (
    <div className={`space-y-5 ${thumbBar ? "pb-20" : ""}`}>
      {mobile ? (
        <header className="space-y-3">
          <div className="rounded-2xl border border-line bg-surface p-4 space-y-3">
            <div className="flex items-start justify-between gap-2">
              <ThumbButton id={projectId} size={48} toast={toast} />
              <div className="min-w-0 flex-1 space-y-1">
                {editName === null ? (
                  <h1 className="break-keep text-[1.15rem] font-bold leading-snug text-fg-strong">
                    {name}
                    {can("run_commands") && (
                      <button className="ml-1.5 inline-flex align-middle text-fg-muted active:text-fg-strong"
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
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-fg-muted">
                  {incubating ? <span>아이디어방</span> : <TrackLabel className="text-fg" type={project?.track_type} name={flow?.track_name ?? project?.track_name} />}
                </div>
              </div>
              <button
                type="button"
                onClick={() => setMobileToolsOpen(true)}
                aria-label="과제 정보 및 추가 도구"
                className="touch-icon inline-flex shrink-0 items-center justify-center rounded-xl border border-line bg-overlay/[0.04] text-fg-secondary press"
              >
                <MoreHorizontal className="h-4 w-4" />
              </button>
            </div>
            {project && <div className="!mt-1 -mb-1 flex flex-wrap items-center gap-x-3 text-xs text-fg"><LastEdited short project={project} onOpen={() => setSub("history")} /><ViewersNow short projectId={projectId} /></div>}

            {!incubating && <StageLine now={now} onOpen={setSub} />}
            {(project?.bottleneck_tag || nextMs) && (
              <div className="flex flex-wrap items-center gap-2 text-xs text-fg-secondary">
                {nextMs && (
                  <span className="break-keep">다음 일정 · {nextMs.title} <span className="mono text-fg-muted">{dday(nextMs.due_date)?.label ?? nextMs.due_date}</span></span>
                )}
                {project?.bottleneck_tag && <span className={`bn-tag ${project.bottleneck_alert === "red" ? "bn-tag-red" : ""}`}>{project.bottleneck_tag}</span>}
              </div>
            )}

            {/* 모바일 1줄 컴팩트 진행 바 (탭 시 전체 단계 시트 펼침) */}
            {!incubating && flow && (
              <button
                type="button"
                onClick={() => setMobileStepsOpen(true)}
                className="w-full rounded-xl border border-line bg-overlay/[0.03] px-3 py-2.5 text-left press-card"
              >
                <div className="mb-1.5 flex items-center justify-between gap-2 text-xs">
                  <span className="flex items-center gap-1.5 font-semibold text-fg-strong">
                    {project && <SignalBadge signal={project.signal} />}
                    <span>{step}/{flow.stages.length}단계 · {curStage?.label || "진행 중"}</span>
                  </span>
                  <span className="inline-flex items-center gap-0.5 text-meta text-fg-muted">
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
          {working && <AiWorking projectId={projectId} title={working.title} events={progress} since={working.since} asker={project?.busy_by?.name} />}
        </header>
      ) : (
        <header className="space-y-3">
          <div className="flex items-center justify-between gap-4">{back}<ViewersNow projectId={projectId} /></div>
          {/* 과제 썸네일(그림이 없으면 트랙 기본 그림) + 머리 세 줄 */}
          <div className="flex items-start gap-5">
          <ThumbButton id={projectId} size={72} toast={toast} className="mt-0.5" />
          <div className="min-w-0 flex-1 space-y-3">
          {/* 4.14.0 10.3 머리 1줄: 제목(연필은 hover · 초점 때만) + 코드 + 병목 칩 */}
          <div className="group flex flex-wrap items-baseline gap-x-3 gap-y-1">
            {editName === null ? (
              <h1 className="page-t inline-flex items-baseline gap-2">{name}
                {can("run_commands") && <button className="self-center text-fg-subtle opacity-0 transition-opacity duration-hover hover:text-fg focus-visible:opacity-100 group-hover:opacity-100" aria-label="과제 이름 고치기" title="과제 이름 고치기"
                  onClick={() => setEditName(name)}><Pencil className="h-4 w-4" /></button>}</h1>
            ) : (
              <span className="flex items-center gap-1.5">
                <input autoFocus className="input h-10 w-[22rem] max-w-full text-lg" maxLength={80} value={editName} aria-label="과제 이름"
                  onChange={(e) => setEditName(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") saveName(); if (e.key === "Escape") setEditName(null); }} />
                <button className="btn-primary px-2" onClick={saveName} aria-label="이름 저장"><Check className="h-4 w-4" /></button>
                <button className="btn-ghost px-2" onClick={() => setEditName(null)} aria-label="취소"><X className="h-4 w-4" /></button>
              </span>
            )}
            {project?.channel_name && <span className="text-sm text-fg-muted">{project.channel_name}</span>}
            {info?.project_code && <span className="tag mono">{info.project_code}</span>}
            {project?.bottleneck_tag && <span className="chip max-w-full truncate" data-tone={project.bottleneck_alert === "red" ? "danger" : "warn"}>{project.bottleneck_tag}</span>}
          </div>
          {incubating ? <p className="page-d">의견과 자료를 모아 제안서로 키우는 아이디어방</p> : <StageLine now={now} onOpen={setSub} />}
          {/* 머리 3줄: 라벨 t5 fg-muted · 값 t4-sub fg */}
          <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-t4-sub text-fg">
            <span className="inline-flex items-center gap-1.5">
              <UserCheck className="h-4 w-4 text-fg-subtle" aria-hidden />
              <span className="text-t5 text-fg-muted">PM</span>
              {can("approve_gates") || can("edit_project_plans") ? (
                <span className="inline-block w-32">
                  <OwnerSelect value={pmEmail} people={people} label="과제 PM 지정" onChange={async (em) => {
                    try { const res = await api.setProjectPm(projectId, em); setPm(res); toast(res.pm_name ? `과제 PM을 ${res.pm_name}님으로 지정했습니다.` : "PM 지정을 해제했습니다.", "ok"); }
                    catch (e: any) { toast(e.message, "err"); }
                  }} />
                </span>
              ) : (
                <span className="font-medium text-fg">{pmName || "미지정"}</span>
              )}
            </span>
            <span className="inline-flex items-center gap-1.5"><span className="text-t5 text-fg-muted">트랙</span>{incubating ? <span className="text-fg">미확정 (아이디어방)</span> : <TrackLabel className="text-fg" type={project?.track_type} name={flow?.track_name ?? project?.track_name} />}</span>
            {incubating && <span className="text-fg-muted">아이디어방 단계</span>}
            {!incubating && project && <span className="inline-flex items-center gap-1.5"><span className="text-t5 text-fg-muted">신호</span><SignalBadge signal={project.signal} /></span>}
            {project && <LastEdited project={project} onOpen={() => setSub("history")} />}
            {project?.release && <span className="inline-flex h-6 w-6 items-center justify-center rounded text-fg-subtle hover:text-fg" tabIndex={0} role="img"
              title={`생성 당시 Platform v${project.release.platform_version} · AX Engine v${project.release.engine_version}${project.release.build ? ` · ${project.release.build}` : ""}`}
              aria-label={`생성 당시 Platform v${project.release.platform_version} · AX Engine v${project.release.engine_version}`}><Info className="h-4 w-4" aria-hidden /></span>}
            {project?.main_channel_id && project.thread_ts && (
              <a className="text-sm text-fg-muted underline-offset-2 hover:text-fg hover:underline" target="_blank" rel="noreferrer"
                href={`https://app.slack.com/archives/${encodeURIComponent(project.main_channel_id)}/p${project.thread_ts.replace(".", "")}`}>Slack 스레드</a>
            )}
            {(info?.canvas_url || project?.canvas_url) && (
              <a className="text-sm text-fg-muted underline-offset-2 hover:text-fg hover:underline" target="_blank" rel="noreferrer" href={info?.canvas_url || project?.canvas_url}>Slack Canvas</a>
            )}
            {!incubating && <div className="ml-auto"><ExternalWorkBar projectId={projectId} toast={toast} onCommitted={() => { reload(); load(); }} /></div>}
          </div>
          </div>
          </div>
          {gpsBar}
          {!incubating && <TrackStepper flow={flow} selected={selectedStep} onSelect={chooseStage} />}
          {working && <AiWorking projectId={projectId} title={working.title} events={progress} since={working.since} asker={project?.busy_by?.name} />}
        </header>
      )}

      {!incubating && flow && <section className="panel space-y-3 p-4 text-sm" aria-label="작업 GPS">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-t3 text-fg-strong">작업 GPS</h2>
          <span className="chip" data-tone={["error", "failed", "blocked"].includes(flow.last_run_status || "") ? "danger" : flow.last_run_status === "gate" ? "warn" : flow.last_run_status ? "neutral" : "neutral"}>
            {flow.last_run_status ? lastState : "첫 실행 전"}</span>
          {flow.last_run_status && <span className="min-w-0 truncate">{flow.last_intent || (flow.health?.damaged ? "이전 지시를 읽을 수 없습니다" : "AI 작업")}</span>}
          {flow.last_activity && <span className="text-t5 text-fg-muted">{fmtAgo(flow.last_activity)}</span>}
          <button className="btn-ghost ml-auto" onClick={() => setSub("flow")}>{flow.health?.can_retry ? "실행 이력 · 재시도" : "실행 이력"}</button>
        </div>
        <RunHealthPanel projectId={projectId} health={flow.health} canRun={can("run_commands")} toast={toast}
          onOpenFiles={can("view_artifacts") ? () => setSub("files") : undefined} onStarted={() => { setSub("flow"); load(); reload(); }} />
        {flow.recent_done?.length ? <div className="text-t5 text-fg-muted">
          최근 완료 · {flow.recent_done.map(r => <span key={r.id} className="mr-3 inline-block">{r.title} ({fmtAgo(r.at)})</span>)}
        </div> : null}
        {selected && <div className="text-fg-muted">{selected.label} · {selected.artifacts.slice(0,3).map(a => a.title).join(" / ") || "표시할 산출물이 없습니다."}</div>}
        {flow.gate_kind && can("approve_gates") && flow.gate_kind === "ppt_approval" &&
          <button className="btn-primary" disabled={busy || gateBusy} onClick={approveNow}>검토 후 PPT 생성 승인</button>}
        {flow.design_ready && can("approve_gates") && can("run_commands") ?
          <div className="space-y-2 border-t border-line pt-3">
            <p>확정 기술 → 구동·충전 회로와 MCU 선정 → 펌웨어 → 검증 계획</p>
            <div className="flex flex-wrap gap-2">
              <input className="input min-w-0 flex-1" maxLength={600} aria-label="확정 기술" value={technology} onChange={e => setTechnology(e.target.value)} placeholder="확정 기술과 조건 입력" />
              <button className="btn-primary" disabled={busy || starting || !technology.trim()} onClick={design}>기술 확정 · 설계 실행</button>
            </div>
            <p className="text-xs text-fg-muted">AI가 설계 초안과 일정을 작성합니다. 실물 제작과 시험은 별도로 진행하세요.</p>
          </div> : <p className="text-fg-muted">{flow.design_reason || "설계 시작에는 산출물 열람·실행·승인 권한이 필요합니다."}</p>}
      </section>}

      {incubating && (
        <Card>
          <div className="flex flex-wrap items-end gap-3 px-5 py-4">
            <div className="min-w-[240px] flex-1">
              <div className="text-sm font-medium text-fg-strong">아이디어방</div>
              <div className="mt-0.5 text-xs text-fg-muted">발의하면 리서치 · 전문 에이전트가 제안서를 이어 받습니다.</div>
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
            <div className="border-t border-line px-5 py-2.5 text-xs text-fg-muted">
              {(() => { const t = tracks.find((x) => x.track_type === track); return t ? `단계: ${t.stages.map((s) => s.label).join(" → ")} · 제외: ${t.excluded_label}` : ""; })()}
            </div>
          )}
        </Card>
      )}

      {/* 4.19.0: 휴대폰도 같은 탭(44px 이상, 방향키 · 낭독기 규칙 동일). 결과를 어디서 여는지 헷갈리는 두 탭은 한 줄로 알려 준다 */}
      <div className="space-y-2">
        <PageTabs label="과제 화면" idBase="ws" value={curSub} onChange={setSub} className={mobile ? "-mx-4 px-4" : "w-full"}
          items={subs.filter((s) => s.show).map((s) => ({ id: s.id, label: s.label, title: s.hint, count: s.id === "plan" ? planUnread : 0 }))}
          right={!mobile && !incubating && can("approve_gates") ? (
            <select className="input w-48 py-1 text-xs" value={info?.track_type ?? ""} title="트랙 변경 (이후 실행부터 적용)" aria-label="트랙 변경"
              onChange={(e) => act(() => api.setTrack(projectId, e.target.value), "트랙을 바꿨습니다. 다음 실행부터 적용됩니다.")}>
              {tracks.map((t) => <option key={t.track_type} value={t.track_type}>{t.name}</option>)}
            </select>) : undefined} />
        {curHint && <p className="text-t5 text-fg-muted">{curHint}</p>}
      </div>

      <div {...pageTabPanelProps("ws", curSub)} className="space-y-5 focus:outline-none">

      {curSub === "brief" && (
        <div className="space-y-5">
          <IdeaRoomPanel key={projectId} projectId={projectId} tick={tick} progress={progress} toast={toast} archived={!incubating} />
          <div className={`grid gap-5 ${incubating ? "" : "xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]"}`}>
            <Card title="프로젝트 개요서" right={info?.brief?.updated_at ? <span className="text-xs font-normal text-fg-muted">{fmtAgo(info.brief.updated_at)} 갱신</span> : null}>
              <div className="px-5 py-4">
                {info?.brief && Object.keys(info.brief).length
                  ? <BriefView brief={info.brief} tracks={tracks} changed={briefChanged} />
                  : <Empty>아직 개요서가 없습니다. 「개요서 다시 만들기」로 만드세요.</Empty>}
              </div>
            </Card>
            <div className={incubating || mobile ? "hidden" : "space-y-5"}>
              {!incubating && (
                <ProjectDialogPanel projectId={projectId} tick={tick} progress={progress} busy={!!busy}
                  canCommand={can("run_commands")} gps={planRes?.gps} toast={toast}
                  onBriefChanged={onBriefChanged} onOpenTab={(t) => setSub(t)} />
              )}
              {!incubating && can("manage_rules") && (
                <Card title="표준 레퍼런스 과제로 지정">
                  <div className="space-y-2 px-4 py-3">
                    <div className="text-xs text-fg-muted">다음 아이디어방 개요서의 기준선으로 씁니다.</div>
                    <textarea className="input h-16" placeholder="핵심 시사점 (예: GaN 보드 외주 리드타임 3주, 프로브 접지 길이 주의)"
                      value={lessons} onChange={(e) => setLessons(e.target.value)} />
                    <button className="btn-ghost" onClick={() => act(() => api.addGolden(projectId, lessons), "표준 레퍼런스 과제로 지정했습니다.")}>표준 레퍼런스 과제로 지정</button>
                  </div>
                </Card>
              )}
            </div>
          </div>
          {can("view_artifacts") && !incubating && (
            <Card title="근거 매트릭스" right={<span className="num text-xs font-normal text-fg-muted">
              {evError ? "조회 실패" : "검증 " + verified.length} · A등급 {verified.filter((e) => e.evidence_grade === "A").length} · B등급 {verified.filter((e) => e.evidence_grade === "B").length} · C등급 {verified.filter((e) => e.evidence_grade === "C").length}
            </span>}>
              {evError ? <button className="btn-ghost" onClick={load}>근거 조회 실패 · 다시 불러오기</button> : <EvidenceTable items={evs} onDecide={(id, d) => act(() => api.decideEvidenceRevision(id, d),
                d === "correction" ? "이전 결과의 정정으로 표시했습니다. 인용한 보고서에 값 변경을 알립니다." : "별도 측정으로 표시했습니다. 두 자료를 모두 유지합니다.")} />}
            </Card>
          )}
        </div>
      )}
      {promoting && <PromoteModal projectId={projectId} onClose={() => setPromoting(false)} toast={toast}
        onDone={() => { reload(); load(); }} />}
      {curSub === "plan" && <PlanReviewBoard projectId={projectId} data={planRes} onData={setPlanRes} toast={toast}
        onConvert={convertPlan} converting={converting} pmEmail={pm?.pm_email || ""} tick={tick} />}
      {curSub === "spec" && <ArtifactStudio projectId={projectId} project={project} tick={tick} toast={toast} />}
      {curSub === "ecad" && <SchematicViewer key={projectId} projectId={projectId} tick={tick} />}
      {curSub === "ecad" && <PartsAdvisor key={`parts-${projectId}`} projectId={projectId} toast={toast} />}
      {curSub === "fw" && <FwBuildPanel key={projectId} projectId={projectId} tick={tick} toast={toast} />}
      {curSub === "design" && <DesignBox key={projectId} projectId={projectId} tick={tick} toast={toast} viewToken={designView} />}
      {curSub === "files" && <ArtifactLibrary projects={project ? [project] : []} lockProject={projectId} tick={tick} toast={toast} />}
      {curSub === "flow" && <LivePipeline projectId={projectId} project={project} tick={tick} progress={progress} toast={toast} />}
      {curSub === "history" && <ProjectHistory key={projectId} projectId={projectId} tick={tick} />}
      </div>

      {thumbBar && (
        <div className="glass-thin fixed inset-x-0 z-dock border-t border-line px-3 py-2" style={{ bottom: "var(--tabbar-h)" }}
          ref={(el) => { if (el) document.documentElement.dataset.thumbbar = "1"; else delete document.documentElement.dataset.thumbbar; }}>
          <div className="mb-1.5 truncate text-xs text-danger">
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
            <TrackStepper flow={flow} onSelect={key => { setMobileStepsOpen(false); chooseStage(key); }} />
          </div>
        </MobileBottomSheet>
      )}

      {/* 모바일 전용: PC 메타 · 링크 · 트랙 변경 정리 시트 (첫 화면 과밀 제거) */}
      {mobile && (
        <MobileBottomSheet open={mobileToolsOpen} onClose={() => setMobileToolsOpen(false)} title="과제 정보 · 추가 도구" kicker={info?.project_code || undefined}>
          <div className="space-y-4 px-4 py-4 text-sm">
            {project?.release && (
              <div className="rounded-xl border border-line bg-overlay/[0.03] px-3 py-2.5 text-xs text-fg-muted">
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
              <div className="border-t border-line pt-3">
                <div className="mb-2 text-xs text-fg-muted">외부 작업 도구 (PC 권장)</div>
                <ExternalWorkBar projectId={projectId} toast={toast} onCommitted={() => { setMobileToolsOpen(false); reload(); load(); }} />
              </div>
            )}
          </div>
        </MobileBottomSheet>
      )}
    </div>
  );
}

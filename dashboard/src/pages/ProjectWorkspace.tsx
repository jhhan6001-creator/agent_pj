// v0.91 모바일: 팀장 승인 대기 상태면 하단 엄지 영역(Thumb Zone)에 [보완 요청] / [승인] 50:50 고정 바
// v0.8 과제 워크스페이스 — 트랙 스테퍼 + 단계별 상세 (개요·근거 / 스펙·산출물 / 산출물 목록 / 에이전트 흐름도)
// v0.8: 상단 [내 AI용 컨텍스트 복사] · [외부 작업 결과 붙여넣기 & 커밋], 아이디어방은 [정식 프로젝트 등록] 창
// 아이디어방(IDEA)이면 제안서 초안 · 자유의견 + [정식 프로젝트 등록], 정식 과제면 트랙 변경 · 모범 과제 등록 (팀장)
// 3.1.0: 모든 탭 맨 위에 과제 GPS 바 + 「과제 계획」 탭 (합의형 맞춤 계획). 계획이 없는 과제는 트랙 단계 · 개요서 그대로
// 4.30.0 (ADR 050): 머리에서 진행을 다섯 번 되풀이하던 것(한 줄 요약 · 신호 · GPS 바 · 스테퍼 · 작업 GPS)을 계기판 하나와 「최근 AI 작업」 한 줄로 줄였다
import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, Check, X } from "lucide-react";
import { IconApprove, IconComment, IconEdit, IconInfo, IconMore, IconOpen, IconOwner, IconRefresh } from "../components/icons/AxIcons";
import { useIsMobile } from "../hooks/useIsMobile";
import { AnswerSheet, ReviseSheet } from "../components/GateSheets";
import MobileBottomSheet from "../components/MobileBottomSheet";
import { api, dayWord, fmtAgo, type BriefInfo, type BusEvent, type Evidence, type Flow, type MMItem, type PlanResponse, type Project, type ProjectPm, type TrackInfo } from "../api/client";
import { BriefView, EvidenceTable, GradeCounts, TrackStepper } from "../components/Workspace";
import { SchematicViewer } from "../components/ecad/SchematicViewer";
import CardBoundary from "../components/CardBoundary";
import BaselinePanel from "../components/BaselinePanel";
import ProposalPanel from "../components/ProposalPanel";
import LabPanel from "../components/LabPanel";
import AiObservePanel from "../components/AiObservePanel";
import PurchasePanel from "../components/PurchasePanel";
import DesignBox from "../components/DesignBox";
import SolidCheckPanel from "../components/SolidCheckPanel";
import FwBuildPanel from "../components/FwBuildPanel";
import PartsAdvisor from "../components/PartsAdvisor";
import { PageTabs, pageTabPanelProps } from "../components/PageTabs";
import { Card, DueWord, Empty, Word } from "../components/ui";
import LoadState, { NotFresh } from "../components/LoadState";
import { useAuth } from "../context/AuthContext";
import ExternalWorkBar from "../components/ExternalWorkBar";
import PromoteModal from "../components/PromoteModal";
import ArtifactStudio from "./ArtifactStudio";
import ArtifactLibrary from "./ArtifactLibrary";
import LivePipeline from "./LivePipeline";
import { TrackLabel } from "../components/Glyphs";
import AiWorking from "../components/AiWorking";
import { endOfRun } from "../components/fx/fxClips";
import { useLinger } from "../hooks/useLinger";
import { personalFor, useAiActivity } from "../lib/aiActivity";
import { resultTone } from "../lib/mobileToday";
import IdeaRoomPanel, { IdeaCourse, type IdeaSpot } from "../components/IdeaRoomPanel";
import { useIdeaRoom } from "../hooks/useIdeaRoom";
import SegmentedTrackBar from "../components/SegmentedTrackBar";
import { backToHome, useEntryState } from "../lib/viewState";
import { gateText, gateWord, needsAnswer } from "../lib/gate";
import { revealElement } from "../lib/motion";
import { flashHighlight, pendingTabFor, PROJECT_TAB_EVENT, reportProjectView, takePendingTab, type ProjectTabDetail } from "../lib/copilotBus";
import { useSelectionCapture } from "../lib/axSelection";
import ProjectGpsBanner from "../components/ProjectGpsBanner";
import LastRunStrip, { LastRunText } from "../components/LastRunStrip";
import RunHealthPanel from "../components/RunHealthPanel";
import PlanReviewBoard from "../components/PlanReviewBoard";
import ProjectDialogPanel from "../components/ProjectDialogPanel";
import { useTeamPeople, OwnerSelect } from "../components/People";
import { ProjectHistory } from "../components/ChangeHistory";
import { ViewersNow, LastEdited } from "../components/ProjectPeople";
import { useSwipeTabs } from "../hooks/useSwipeTabs";
import { ThumbButton } from "../components/ProjectThumb";

type Sub = "brief" | "plan" | "spec" | "base" | "props" | "ecad" | "design" | "solid" | "fw" | "lab" | "aio" | "buy" | "files" | "flow" | "history";
const SUBS: Sub[] = ["brief", "plan", "spec", "base", "props", "ecad", "design", "solid", "fw", "lab", "aio", "buy", "files", "flow", "history"];
const asSub = (t: string): Sub | "" => (SUBS.includes(t as Sub) ? (t as Sub) : "");

export default function ProjectWorkspace({ projectId, project, tick, progress, toast, reload }: {
  projectId: string; project?: Project; tick: number; progress: BusEvent[];
  toast: (t: string, tone?: "info" | "ok" | "err") => void; reload: () => void;
}) {
  const { can } = useAuth();
  const [flow, setFlow] = useState<Flow | null>(null);
  const [info, setInfo] = useState<BriefInfo | null>(null);
  const [tracks, setTracks] = useState<TrackInfo[]>([]);
  const [evs, setEvs] = useState<Evidence[] | null>(null);
  const [lost, setLost] = useState<{ flow?: string; brief?: string; plan?: string; ev?: string }>({}); // 읽지 못한 부분과 그 이유
  const [designView, setDesignView] = useState("");
  const [planarView, setPlanarView] = useState("");
  // 3.0.0: 코파일럿이 「이 과제 ○○ 탭 열어줘」로 연 경우 그 탭으로 시작한다
  useEffect(() => {
    const jump = () => {
      const q = new URLSearchParams(location.hash.split("?")[1]);
      const id = q.get("collab");
      if (id && /^[a-zA-Z0-9_-]+$/.test(id)) { setSub("plan"); flashHighlight("collab-" + id); }
      const view = q.get("design"); // 4.22.0: 설계함 공유 보기
      if (view && /^[a-zA-Z0-9_-]+$/.test(view)) { setSub("design"); setDesignView(view); }
      const pl = q.get("planar"); // 4.92.0: 평면 검토 기록 공유 주소(5.0 단위 13)
      if (pl && /^[a-zA-Z0-9_-]+$/.test(pl)) { setSub("base"); setPlanarView(pl); }
    };
    jump();
    window.addEventListener("hashchange", jump);
    return () => window.removeEventListener("hashchange", jump);
  }, [projectId]);
  const [sub, setSub] = useEntryState<Sub>("project.tab", () => asSub(pendingTabFor(projectId)) || "brief"); // 뒤로 오면 떠날 때 탭
  useEffect(() => { const t = asSub(takePendingTab(projectId)); if (t) setSub(t); }, [projectId, setSub]);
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
  useSelectionCapture(projectId, sub); // 4.88.0 (ADR 090): 고른 문단 · 행을 코파일럿의 「현재 선택」으로
  const [lessons, setLessons] = useState("");
  const [promoting, setPromoting] = useState(false);
  const [ideaGo, setIdeaGo] = useState<{ at: IdeaSpot; say?: string } | null>(null); // 머리의 계기판 · 개요서의 질문에서 아이디어방의 그 자리로
  const mobile = useIsMobile();
  const [sheet, setSheet] = useState<"" | "revise" | "answer">(""); // 휴대폰에서 멈춘 과제를 잇는 시트
  const [mobileToolsOpen, setMobileToolsOpen] = useState(false);
  const [mobileStepsOpen, setMobileStepsOpen] = useState(false);
  const [gateBusy, setGateBusy] = useState(false);
  const approvedAt = useRef(0);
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
    /** 부분마다 따로 읽는다. 못 읽은 부분만 lost 에 이유를 적고, 이미 보이던 값은 지우지 않는다 */
    const read = <T,>(part: keyof typeof lost, ask: Promise<T>, put: (d: T) => void) => {
      const why = (say: string) => setLost((l) => ((l[part] ?? "") === say ? l : { ...l, [part]: say }));
      return ask.then((d) => { put(d); why(""); }).catch((e) => why(e.message));
    };
    const jobs: Promise<unknown>[] = [
      read("flow", api.flow(projectId), setFlow), read("brief", api.brief(projectId), setInfo), read("plan", api.plan(projectId), setPlanRes),
      api.projectPm(projectId).then(setPm).catch(() => undefined),
    ];
    if (can("view_artifacts")) jobs.push(read("ev", api.evidences({ project_id: projectId }), (r) => setEvs(r.items)));
    if (mobile && can("view_milestones_meetings")) {
      jobs.push(api.milestones(projectId, false).then((r) => setNextMs(
        r.milestones.filter((m) => m.status !== "done" && m.due_date).sort((a, b) => a.due_date.localeCompare(b.due_date))[0] ?? null,
      )).catch(() => undefined));
    }
    return Promise.all(jobs);
  }, [projectId, can, mobile]);
  useEffect(() => { void load(); }, [load, tick, project?.busy]);
  useEffect(() => { api.tracks().then(setTracks).catch(() => undefined); }, []);

  const busy = flow?.busy ?? project?.busy ?? false;
  useEffect(() => {
    if (!busy && !job) { setObserved(0); return; }
    const first = Date.now();
    setObserved(first);
    let live = true;
    const t = window.setInterval(() => {
      if (document.hidden) return; // 다시 볼 때 App 이 화면을 한 번 새로 읽는다
      api.flow(projectId).then(f => {
        if (!live) return;
        setFlow(f);
        if (!f.busy && !starting) { setJob(null); reload(); }
      }).catch(() => undefined);
    }, 4000);
    return () => { live = false; window.clearInterval(t); };
  }, [busy, job, flow?.run_id, projectId, starting]);
  useEffect(() => { setTechnology(""); setSelectedStep(""); setJob(null); }, [projectId]);
  const incubating = (info?.lifecycle_stage ?? project?.lifecycle_stage) === "IDEA";
  // 4.52.0: 주 탭 다섯(개요 · 계획 · 목표 · 산출물 · 흐름도) 뒤에 「도구」 묶음(과제 기준 · 회로 · 설계함 · 펌웨어 빌드 · 변경 이력)을 작게 둔다
  const subs: { id: Sub; label: string; show: boolean; hint?: string; tool?: boolean }[] = [
    { id: "brief", label: "개요 · 근거", show: true },
    { id: "plan", label: "과제 계획", show: true },
    { id: "spec", label: "목표 · 입력자료 · 산출물", show: can("view_artifacts") && !incubating, hint: "조건을 정하는 곳" },
    { id: "files", label: "세부 산출물", show: can("view_artifacts") && (!incubating || !!project?.thread_ts), hint: "결과를 검토하는 곳" },
    { id: "flow", label: "AI 분석 흐름도", show: !incubating },
    { id: "base", label: "과제 기준", show: can("view_artifacts") && !incubating, hint: "팀이 함께 쓰는 판본과 변경 영향을 보는 곳", tool: true },
    { id: "props", label: "검토할 제안", show: can("view_artifacts") && !incubating, hint: "팀원이 보낸 변경 제안을 검토 · 반영하고 결과를 회신하는 곳", tool: true },
    { id: "ecad", label: "회로", show: can("view_artifacts") && !incubating, tool: true },
    { id: "design", label: "설계함", show: can("view_artifacts") && !incubating, hint: "PCB · 기구 파일을 겹쳐 보는 곳", tool: true },
    { id: "solid", label: "정밀 검사", show: can("view_artifacts") && !incubating, hint: "등록한 솔리드 쌍의 겹침 · 접촉 · 최단거리를 보는 곳(시범)", tool: true }, // 4.97.0 단위 17
    { id: "fw", label: "펌웨어 빌드", show: can("view_artifacts") && !incubating, hint: "소스 판본을 검증 빌드하는 곳", tool: true },
    { id: "lab", label: "시험 대조", show: can("view_artifacts") && !incubating, hint: "계측 파일을 기준 · 단위 · 시간축과 대조하는 곳", tool: true },
    { id: "aio", label: "AI 관측", show: can("view_artifacts"), hint: "같은 입력의 답변 · 처리 시간 · 호출을 비교하는 곳", tool: true },
    { id: "buy", label: "구매 품의", show: can("view_artifacts") && !incubating, hint: "승인 BOM · 재고 · 견적으로 부족분 품의 초안을 만들고 이카운트와 잇는 곳", tool: true },
    { id: "history", label: "변경 이력", show: true, tool: true },
  ];
  const curSub = subs.find((s) => s.id === sub && s.show) ? sub : "brief";
  const overview = curSub === "brief";
  const idea = useIdeaRoom(projectId, tick, incubating || curSub === "brief");
  const bigTitle = useRef<HTMLHeadingElement>(null);
  useEffect(() => { // 4.30.0: 휴대폰은 과제 이름을 한 번만 보여 준다. 큰 이름이 화면에 있는 동안 위 줄의 이름을 감춘다(layouts/MobileAppShell)
    const el = bigTitle.current, root = document.documentElement;
    if (!mobile || !el) return;
    const io = new IntersectionObserver(([e]) => { root.dataset.titleSeen = e.isIntersecting ? "1" : ""; }, { rootMargin: "-56px 0px 0px" });
    io.observe(el);
    return () => { io.disconnect(); delete root.dataset.titleSeen; };
  }, [mobile, editName === null, !flow && !!lost.flow]); // eslint-disable-line react-hooks/exhaustive-deps
  const name = info?.project_name || project?.project_name || "과제";
  const back = (
    <button type="button" onClick={backToHome} className="inline-flex min-h-[2.4rem] items-center gap-1 rounded-md pr-2 text-sm text-fg-muted hover:text-fg">
      <ArrowLeft className="h-4 w-4" aria-hidden />오늘 할 일
    </button>
  );
  // 4.30.0: 실행 알림은 시킨 일을 제목으로 쓴다. PC 에서는 이 알림이 「최근 AI 작업」 줄의 자리를 대신해 같은 일을 두 번 적지 않는다
  const doing = flow?.last_run_status === "running" ? flow.last_intent : "";
  const working = busy ? { title: job?.title || doing || "AI가 이 과제를 처리하는 중", since: Date.parse(flow?.running_since || "") || job?.since || observed || Date.now() } : job;
  // 4.59.0: 실행이 끝나면 어떻게 끝났는지 이펙트를 한 번 보이고 카드가 사라진다. 결과와 산출물은 기다리지 않고 아래에 함께 나온다
  const aiNow = useAiActivity(), sinceRef = useRef(0);
  if (working) sinceRef.current = working.since;
  const ending = useLinger(working, endOfRun(progress, projectId, sinceRef.current, (k) => resultTone(k).tone, personalFor(aiNow, projectId)?.state), projectId);
  if (lost.flow && !flow) return ( // 과제를 못 읽어도 어느 과제인지와 돌아갈 길은 남긴다. 휴대폰은 위 줄에 둘 다 있다
    <div className="space-y-5">
      {!mobile && <header className="space-y-3">{back}<h1 className="page-t">{name}</h1></header>}
      <LoadState whole what="과제를" lost={lost.flow} retry={load} />
    </div>
  );
  /** 보이는 값은 있는데 새로 읽지 못한 까닭 */
  const behind = (flow && lost.flow) || (info && lost.brief) || (planRes && lost.plan) || "";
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
  const canDesign = can("approve_gates") && can("run_commands");
  const unhealthy = !!flow?.health && (flow.health.damaged || flow.health.failed.length > 0);
  const designing = !!flow?.design_ready && canDesign && !busy;
  const attention = unhealthy || designing; // 사람이 이어 갈 일이 있을 때만 「최근 AI 작업」 줄이 판으로 떠오른다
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

  const act = async (fn: () => Promise<unknown>, ok: string) => {
    try { await fn(); toast(ok, "ok"); reload(); load(); } catch (e: any) { toast(e.message, "err"); }
  };
  const brief = info?.brief && Object.keys(info.brief).length ? info.brief : null;
  const planUnread = planRes?.unread_ids?.length ?? 0;
  const tabs = subs.filter((s) => s.show).map((s) => ({
    id: s.id, label: s.label, title: s.hint, count: s.id === "plan" ? planUnread : 0, group: s.tool ? ("tool" as const) : undefined,
  }));
  /* 멈춘 과제를 잇는 일. 휴대폰은 아래 엄지 자리에서, PC 는 승인할 것은 목표 탭에서 · 물은 것은 과제 대화에서 한다 */
  const gateKind = flow?.gate_kind || project?.gate_kind || "", asked = needsAnswer(gateKind);
  const thumbBar = mobile && !incubating && !busy && (asked ? can("run_commands") : can("approve_gates") && (!!gateKind || project?.signal === "gate_waiting"));
  const refreshAll = () => { reload(); load(); };
  const answerNow = () => { if (mobile) setSheet("answer"); else { setSub("brief"); flashHighlight("dialog-answer"); } };
  /** 이미 그 탭이면 본문으로 데려간다: 눌러도 아무 일이 없는 단추를 두지 않는다 */
  const swipeTabs = useSwipeTabs(mobile, (dir) => {
    const i = tabs.findIndex((t) => t.id === curSub), next = tabs[i + dir];
    if (next) { setSub(next.id); window.scrollTo({ top: 0, behavior: "auto" }); }
  });
  const openTab = (t: Sub) => (t === curSub ? revealElement(document.getElementById(pageTabPanelProps("ws", t).id), "start") : setSub(t));
  const track = tracks.find((t) => t.track_type === info?.brief?.recommended_track)?.name;
  const goIdea = (at: IdeaSpot, say?: string) => { setSub("brief"); setIdeaGo({ at, say }); };
  const gpsBar = incubating ? <IdeaCourse data={idea} mobile={mobile} busy={busy} track={track} onGo={goIdea} onPromote={can("approve_gates") ? () => setPromoting(true) : undefined} />
    : curSub === "plan" && !planRes && lost.plan ? null // 계획 탭의 판이 같은 까닭과 다시 부르는 단추를 보여 준다: 머리에서 한 번 더 말하지 않는다
    : <ProjectGpsBanner flow={flow} data={planRes} lost={lost.plan} retry={load} project={project} pmName={pm?.pm_name} busy={busy} mobile={mobile} converting={converting}
    canApprove={can("approve_gates")} canAnswer={can("run_commands")} canArtifacts={can("view_artifacts")} onOpenPlan={() => setSub("plan")} onConvert={convertPlan} onOpen={(t) => (t === "brief" ? answerNow() : openTab(t))} quiet={thumbBar || curSub === "spec"}
    onStation={(key, kind) => { if (kind !== "plan") return chooseStage(key); setSub("plan"); flashHighlight(`plan-stage-${key}`); }} />;
  const writeBrief = () => {
    setJob({ title: "AI가 개요서를 쓰는 중", since: Date.now() });
    act(() => api.regenerateBrief(projectId), "개요서를 만들기 시작했습니다.");
  };
  const approveNow = async () => {
    setGateBusy(true);
    try {
      const r = await api.approve(projectId);
      approvedAt.current = Date.now();
      toast(`승인했습니다${r.slack_delivery?.status === "queued" ? " · Slack 스레드 알림을 보내는 중입니다" : ""}. 다음 단계를 실행합니다.`, "ok");
      reload(); load();
    } catch (e: any) { toast(e.message, "err"); } finally { setGateBusy(false); }
  };

  const pmPick = (can("approve_gates") || can("edit_project_plans")) && (
    <OwnerSelect value={pmEmail} people={people} label="과제 PM 지정" onChange={async (em) => {
      try { const res = await api.setProjectPm(projectId, em); setPm(res); toast(res.pm_name ? `과제 PM을 ${res.pm_name}님으로 지정했습니다.` : "PM 지정을 해제했습니다.", "ok"); }
      catch (e: any) { toast(e.message, "err"); }
    }} />
  );
  const slackUrl = project?.main_channel_id && project.thread_ts && `https://app.slack.com/archives/${encodeURIComponent(project.main_channel_id)}/p${project.thread_ts.replace(".", "")}`;
  const canvasUrl = info?.canvas_url || project?.canvas_url;

  const pct = flow?.stages.length ? Math.round((flow.stages.filter((s) => s.status === "done").length / flow.stages.length) * 100) : 0;
  const headTone = project?.bottleneck_alert === "red" || project?.signal === "gate_waiting" ? "danger"
    : project?.signal === "review_rejected" || project?.bottleneck_tag ? "warn"
    : busy ? "run" : undefined;

  return (
    <div className={`space-y-5 ${thumbBar ? "pb-20" : ""}`}>
      {mobile ? (
        <header className="space-y-3">
          <div className="card ws-top">
            <div className="ws-id">
              <ThumbButton id={projectId} size={48} toast={toast} />
              <div className="min-w-0 flex-1">
                {editName === null ? (
                  <h1 ref={bigTitle}>{name}
                    {can("run_commands") && <button type="button" className="pointer-coarse-44" aria-label="과제 이름 고치기" onClick={() => setEditName(name)}><IconEdit className="h-4 w-4" /></button>}</h1>
                ) : (
                  <span className="flex min-w-0 flex-wrap justify-end gap-1.5">
                    <input autoFocus className="input min-w-0 basis-full" maxLength={80} value={editName} aria-label="과제 이름"
                      onChange={(e) => setEditName(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") saveName(); if (e.key === "Escape") setEditName(null); }} />
                    <button type="button" className="btn-primary px-2.5" onClick={saveName} aria-label="이름 저장"><Check className="h-4 w-4" /></button>
                    <button type="button" className="btn-quiet is-icon" onClick={() => setEditName(null)} aria-label="취소"><X className="h-4 w-4" /></button>
                  </span>
                )}
                {/* 4.52.0: 병목은 따로 한 줄을 쓰지 않고 트랙 줄 끝의 짧은 표시로(전문은 읽어 주는 글 · 길게 누를 때의 제목) */}
                <p className="ws-sub">{incubating ? "아이디어방" : <TrackLabel type={project?.track_type} name={flow?.track_name ?? project?.track_name} />}
                  {project?.bottleneck_tag && <span title={dayWord(project.bottleneck_tag, true)}><Word tone={project.bottleneck_alert === "red" ? "danger" : "warn"} shape={project.bottleneck_alert === "red" ? "stop" : "warn"}>
                    병목 {project.bottleneck_count || 1}건<span className="sr-only">: {dayWord(project.bottleneck_tag, true)}</span></Word></span>}</p>
                <span className="light-beam-rule" data-tone={headTone} aria-hidden="true" />
              </div>
              <button type="button" className="btn-quiet is-icon" onClick={() => setMobileToolsOpen(true)} aria-label="과제 정보 및 추가 도구"><IconMore className="h-5 w-5" /></button>
            </div>
            {overview && project && <div className="ws-seen"><LastEdited short project={project} onOpen={() => setSub("history")} /><ViewersNow short projectId={projectId} /></div>}
            {overview && nextMs && <p className="ws-note"><span>다음 일정</span><b>{nextMs.title}</b><DueWord due={nextMs.due_date} /></p>}
            {behind && <p className="ws-note"><NotFresh lost={behind} /></p>}
          </div>
        </header>
      ) : (
        <header className="space-y-3">
          {/* 과제 전체에 하는 일은 늘 오른쪽 위에 있다. 사실 줄 끝에 두면 좁은 창에서 혼자 한 줄을 차지했다 */}
          <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">{back}
            <div className="-my-1.5 ml-auto flex flex-wrap items-center justify-end gap-x-4">
              <ViewersNow projectId={projectId} />
              {!incubating && <ExternalWorkBar projectId={projectId} toast={toast} onCommitted={() => { reload(); load(); }} />}
            </div>
          </div>
          {/* 과제 썸네일(그림이 없으면 트랙 기본 그림) + 머리 세 줄 */}
          <div className="flex items-start gap-5">
          <ThumbButton id={projectId} size={72} toast={toast} className="mt-0.5" />
          <div className="min-w-0 flex-1 space-y-3">
          {/* 4.14.0 10.3 머리 1줄: 제목(연필은 hover · 초점 때만) + 코드 + 병목 칩 */}
          <div className="group flex flex-wrap items-baseline gap-x-3 gap-y-1">
            {editName === null ? (
              <h1 className="page-t inline-flex items-baseline gap-2">{name}
                {can("run_commands") && <button className="self-center text-fg-subtle opacity-0 transition-opacity duration-hover hover:text-fg focus-visible:opacity-100 group-hover:opacity-100" aria-label="과제 이름 고치기" title="과제 이름 고치기"
                  onClick={() => setEditName(name)}><IconEdit className="h-4 w-4" /></button>}</h1>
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
            {project?.bottleneck_tag && <Word tone={project.bottleneck_alert === "red" ? "danger" : "warn"} shape={project.bottleneck_alert === "red" ? "stop" : "warn"} wrap className="self-center">{dayWord(project.bottleneck_tag, true)}</Word>}
          </div>
          <span className="light-beam-rule" data-tone={headTone} aria-hidden="true" />
          {incubating && <p className="page-d">의견과 자료를 모아 제안서로 키우는 아이디어방</p>}
          {/* 머리 3줄: 라벨 t5 fg-muted · 값 t4-sub fg */}
          <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-t4-sub text-fg">
            <span className="inline-flex items-center gap-1.5">
              <IconOwner className="h-4 w-4 text-fg-subtle" aria-hidden />
              <span className="text-t5 text-fg-muted">PM</span>
              {pmPick ? <span className="inline-block w-32">{pmPick}</span> : <span className="font-medium text-fg">{pmName || "미지정"}</span>}
            </span>
            {/* 4.30.0: 팀장은 이 자리에서 바로 바꾼다. 탭 줄 오른쪽에 같은 이름을 한 번 더 적던 고르기 칸을 없앴다. 아이디어방의 트랙은 등록할 때 정한다 */}
            {!incubating && <span className="inline-flex items-center gap-1.5"><span className="text-t5 text-fg-muted">트랙</span>{can("approve_gates") && tracks.length > 0 ? <span className="inline-block w-44"><select className="input" value={info?.track_type ?? ""} title="트랙 변경 (이후 실행부터 적용)" aria-label="트랙 변경"
                  onChange={(e) => act(() => api.setTrack(projectId, e.target.value), "트랙을 바꿨습니다. 다음 실행부터 적용됩니다.")}>
                  {tracks.map((t) => <option key={t.track_type} value={t.track_type}>{t.name}</option>)}</select></span>
              : <TrackLabel className="text-fg" type={project?.track_type} name={flow?.track_name ?? project?.track_name} />}</span>}
            {project && <LastEdited project={project} onOpen={() => setSub("history")} />}
            <NotFresh lost={behind} />
            {project?.release && <span className="inline-flex h-6 w-6 items-center justify-center rounded text-fg-subtle hover:text-fg" tabIndex={0} role="img"
              title={`생성 당시 Platform v${project.release.platform_version} · AX Engine v${project.release.engine_version}${project.release.build ? ` · ${project.release.build}` : ""}`}
              aria-label={`생성 당시 Platform v${project.release.platform_version} · AX Engine v${project.release.engine_version}`}><IconInfo className="h-4 w-4" aria-hidden /></span>}
            {slackUrl && <a className="text-sm text-fg-muted underline-offset-2 hover:text-fg hover:underline" target="_blank" rel="noreferrer" href={slackUrl}>Slack 스레드</a>}
            {canvasUrl && <a className="text-sm text-fg-muted underline-offset-2 hover:text-fg hover:underline" target="_blank" rel="noreferrer" href={canvasUrl}>Slack Canvas</a>}
          </div>
          </div>
          </div>
        </header>
      )}

      <PageTabs label="과제 화면" idBase="ws" value={curSub} onChange={setSub} className="ws-view-tabs w-full" items={tabs} />
      <select className="input ws-view-pick w-full" aria-label="과제 화면" aria-controls="ws-panel"
        value={curSub} onChange={(e) => setSub(e.target.value as Sub)}>
        {tabs.filter((t) => !t.group).map((t) => <option key={t.id} value={t.id}>{t.label}{t.count > 0 && " (" + t.count + ")"}</option>)}
        {tabs.some((t) => t.group) && <optgroup label="도구">{tabs.filter((t) => t.group).map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}</optgroup>}
      </select>

      {ending.value && <AiWorking key={projectId} projectId={projectId} title={ending.value.title} events={progress} since={ending.value.since} end={ending.end} approved={Date.now() - approvedAt.current < 20_000} asker={project?.busy_by?.name} />}
      {overview && gpsBar && (mobile ? <div className="card ws-course">{gpsBar}</div> : gpsBar)}

      {!incubating && flow && (overview || attention) && (mobile || !ending.value || attention) && (
        <LastRunStrip flow={flow} busy={busy} compact={mobile} onHistory={() => setSub("flow")} onSteps={() => setMobileStepsOpen(true)}
          note={canDesign && !flow.design_ready ? flow.design_reason : ""}
          track={planRes?.gps?.agreed && <SegmentedTrackBar fluid pct={pct} segments={flow.stages.map((st) => ({ key: st.key, label: st.label, status: st.status, artifact_count: st.artifact_count, rejections: 0, reject_reason: "" }))} />}>
          {attention ? (
            <>
              <RunHealthPanel projectId={projectId} health={flow.health} canRun={can("run_commands")} quiet={curSub === "plan"} toast={toast}
                onOpenFiles={can("view_artifacts") ? () => setSub("files") : undefined} onStarted={() => { setSub("flow"); load(); reload(); }} />
              {designing && (
                <div className="run-design">
                  <label className="label" htmlFor="ws-technology">확정한 기술과 조건</label>
                  <div className="flex flex-wrap gap-2">
                    <input id="ws-technology" className="input min-w-0 flex-1" maxLength={600} value={technology} onChange={e => setTechnology(e.target.value)} placeholder="예: 바이폴라 RF 1 MHz, 배터리로 30분 사용" />
                    <button type="button" className="btn-primary" disabled={busy || starting || !technology.trim()} onClick={design}>확정하고 설계 시작</button>
                  </div>
                  <p>AI가 구동 · 충전 회로와 MCU, 펌웨어, 검증 계획의 초안을 차례로 만듭니다. 실물 제작과 시험은 따로 진행하세요.</p>
                </div>
              )}
            </>
          ) : null}
        </LastRunStrip>
      )}

      {/* 4.55.0: 휴대폰은 본문을 좌우로 밀어 이웃 탭으로(도면 · 표 · 가로 스크롤 위에서는 받지 않는다) */}
      <div {...pageTabPanelProps("ws", curSub)} {...swipeTabs} className="space-y-5 focus:outline-none">

      {curSub === "brief" && (
        <div className="space-y-5">
          {incubating && <CardBoundary name="아이디어방" k={projectId}><IdeaRoomPanel key={projectId} projectId={projectId} data={idea} progress={progress} toast={toast} go={ideaGo} onWent={() => setIdeaGo(null)} /></CardBoundary>}
          <div className={`grid gap-5 ${incubating ? "" : "xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]"}`}>
            <section className={`card ${brief ? "" : "self-start"}`} aria-label="프로젝트 개요서">
              <div className="sec-h"><h2>프로젝트 개요서</h2>
                {brief && <div className="sec-acts">{brief.updated_at && <span className="sec-note">{fmtAgo(brief.updated_at)} 갱신</span>}
                  {incubating && can("run_commands") && <button type="button" className="btn-quiet" title="모인 의견과 자료로 개요서를 다시 씁니다" disabled={!!busy} onClick={writeBrief}><IconRefresh className="h-4 w-4" />다시 쓰기</button>}</div>}
              </div>
              {brief ? <BriefView brief={brief} tracks={tracks} changed={briefChanged} onAnswer={incubating ? (q) => goIdea("compose", q) : undefined} />
                : !info ? <LoadState what="개요서를" lost={lost.brief} retry={load} rows={4} cols={[6, 22]} />
                : <Empty compact={incubating} row={!incubating} art={incubating ? undefined : "artifacts"} title="아직 개요서가 없습니다"
                    action={can("run_commands") && <button type="button" className={incubating ? "btn-ghost" : "btn-primary"} disabled={!!busy} onClick={writeBrief}><IconEdit className="h-4 w-4" />개요서 만들기</button>}>
                    {incubating ? "모인 의견과 자료에서 목적, 필요한 것, 일정, 추천 트랙을 한 장으로 정리합니다." : "모인 대화와 자료를 읽어 목적 · 대상 · 최종 결과물을 정리합니다."}</Empty>}
            </section>
            <div className={incubating || mobile ? "hidden" : "space-y-5"}>
              {!incubating && (
                <CardBoundary name="과제 대화" k={projectId}><ProjectDialogPanel projectId={projectId} tick={tick} progress={progress} busy={!!busy}
                  canCommand={can("run_commands")} gps={planRes?.gps} toast={toast}
                  onBriefChanged={onBriefChanged} onOpenTab={(t) => setSub(t)} /></CardBoundary>
              )}
              {!incubating && can("manage_rules") && (
                <Card title="표준 레퍼런스 과제로 지정">
                  <div className="space-y-2.5 px-5 py-4">
                    <label className="part-note block" htmlFor="ws-lessons">다음 아이디어방의 개요서가 이 과제를 기준으로 삼습니다. 이어받을 점을 적어 두세요.</label>
                    <textarea id="ws-lessons" className="input h-20" placeholder="예: GaN 보드 외주는 3주 걸림, 프로브 접지 길이 주의"
                      value={lessons} onChange={(e) => setLessons(e.target.value)} />
                    <div className="flex justify-end"><button type="button" className="btn-ghost" onClick={() => act(() => api.addGolden(projectId, lessons), "표준 레퍼런스 과제로 지정했습니다.")}>지정</button></div>
                  </div>
                </Card>
              )}
            </div>
          </div>
          {can("view_artifacts") && !incubating && (
            <Card title="모은 근거" right={!!evs?.length && <><NotFresh lost={lost.ev ?? ""} /><GradeCounts items={evs} /></>}>
              {!evs ? <LoadState what="근거를" lost={lost.ev} retry={load} /> : <EvidenceTable items={evs} onDecide={(id, d) => act(() => api.decideEvidenceRevision(id, d),
                d === "correction" ? "이전 결과의 정정으로 표시했습니다. 인용한 보고서에 값 변경을 알립니다." : "별도 측정으로 표시했습니다. 두 자료를 모두 유지합니다.")} />}
            </Card>
          )}
          {!incubating && <CardBoundary name="아이디어방 기록" k={projectId}><IdeaRoomPanel key={projectId} projectId={projectId} data={idea} progress={progress} toast={toast} archived /></CardBoundary>}
        </div>
      )}
      {promoting && <PromoteModal projectId={projectId} onClose={() => setPromoting(false)} toast={toast}
        onDone={() => { reload(); load(); }} />}
      {curSub === "plan" && <CardBoundary name="과제 계획" k={projectId}><PlanReviewBoard projectId={projectId} data={planRes} lost={lost.plan} reload={load} onData={setPlanRes} toast={toast}
        onConvert={convertPlan} converting={converting} pmEmail={pm?.pm_email || ""} tick={tick} /></CardBoundary>}
      {curSub === "spec" && <CardBoundary name="목표 · 입력자료 · 산출물" k={projectId}><ArtifactStudio projectId={projectId} busy={busy} tick={tick} toast={toast} /></CardBoundary>}
      {curSub === "base" && <CardBoundary name="과제 기준" k={projectId}><BaselinePanel key={projectId} projectId={projectId} tick={tick} toast={toast} planarId={planarView} /></CardBoundary>}
      {curSub === "props" && <CardBoundary name="검토할 제안" k={projectId}><ProposalPanel key={projectId} projectId={projectId} tick={tick} toast={toast} /></CardBoundary>}
      {curSub === "lab" && <CardBoundary name="시험 대조" k={projectId}><LabPanel key={projectId} projectId={projectId} tick={tick} toast={toast} /></CardBoundary>}
      {curSub === "aio" && <CardBoundary name="AI 관측" k={projectId}><AiObservePanel key={projectId} projectId={projectId} tick={tick} toast={toast} /></CardBoundary>}
      {curSub === "buy" && <CardBoundary name="구매 품의" k={projectId}><PurchasePanel key={projectId} projectId={projectId} tick={tick} toast={toast} /></CardBoundary>}
      {curSub === "ecad" && <CardBoundary name="회로" k={projectId}><SchematicViewer key={projectId} projectId={projectId} tick={tick} toast={toast} /></CardBoundary>}
      {curSub === "ecad" && <CardBoundary name="부품 추천" k={projectId}><PartsAdvisor key={`parts-${projectId}`} projectId={projectId} toast={toast} /></CardBoundary>}
      {curSub === "fw" && <CardBoundary name="펌웨어 빌드" k={projectId}><FwBuildPanel key={projectId} projectId={projectId} tick={tick} toast={toast} /></CardBoundary>}
      {curSub === "solid" && <CardBoundary name="정밀 검사" k={projectId}><SolidCheckPanel key={projectId} projectId={projectId} tick={tick} toast={toast} /></CardBoundary>}
      {curSub === "design" && <CardBoundary name="설계함" k={projectId}><DesignBox key={projectId} projectId={projectId} tick={tick} toast={toast} viewToken={designView} /></CardBoundary>}
      {curSub === "files" && <CardBoundary name="세부 산출물" k={projectId}><ArtifactLibrary projects={project ? [project] : []} lockProject={projectId} tick={tick} toast={toast} /></CardBoundary>}
      {curSub === "flow" && <CardBoundary name="AI 분석 흐름도" k={projectId}><LivePipeline projectId={projectId} project={project} tick={tick} toast={toast} /></CardBoundary>}
      {curSub === "history" && <CardBoundary name="변경 이력" k={projectId}><ProjectHistory key={projectId} projectId={projectId} tick={tick} /></CardBoundary>}
      </div>

      {thumbBar && (
        <div className="glass-thin fixed inset-x-0 z-dock border-t border-line px-3 py-2" style={{ bottom: "var(--tabbar-h)" }}
          ref={(el) => { if (el) document.documentElement.dataset.thumbbar = "1"; else delete document.documentElement.dataset.thumbbar; }}>
          <p className="mb-1.5 text-t4-sub text-fg-secondary"><Word tone="danger" shape="stop" className="mr-1.5">{gateWord(gateKind)}</Word>{gateText(gateKind)}</p>
          {asked ? <button className="btn-primary w-full justify-center" onClick={() => setSheet("answer")}><IconComment className="h-4 w-4" />질문에 답하기</button> : (
            <div className="grid grid-cols-2 gap-2">
              <button className="btn-ghost justify-center" disabled={gateBusy} onClick={() => setSheet("revise")}><IconEdit className="h-4 w-4" />보완 요청</button>
              <button className="btn-primary justify-center" disabled={gateBusy} onClick={approveNow}><IconApprove className="h-4 w-4" />승인</button>
            </div>
          )}
        </div>
      )}
      <ReviseSheet project={sheet === "revise" ? { project_id: projectId, project_name: name } : null} onClose={() => setSheet("")} onSent={refreshAll} toast={toast} />
      <AnswerSheet project={sheet === "answer" ? { project_id: projectId, project_name: name } : null} onClose={() => setSheet("")} onSent={refreshAll} toast={toast} readOnly={!can("run_commands")} />

      {/* 모바일 전용: AI 산출물 단계와 최근 지시 */}
      {mobile && flow && (
        <MobileBottomSheet open={mobileStepsOpen} onClose={() => setMobileStepsOpen(false)} title="AI 산출물 단계" kicker={name}>
          <div className="space-y-4 px-4 py-4 text-t4-sub">
            <TrackStepper vertical flow={flow} selected={selectedStep} onSelect={key => { setMobileStepsOpen(false); chooseStage(key); }} />
            {flow.last_run_status && <p className="last-run-more"><span>최근 지시</span><LastRunText flow={flow} /></p>}
            {canDesign && !flow.design_ready && flow.design_reason && <p className="text-t4-sub text-fg-muted">{flow.design_reason}</p>}
            <button type="button" className="btn-ghost w-full justify-center" onClick={() => { setMobileStepsOpen(false); setSub("flow"); }}>{flow.health?.can_retry ? "실행 이력 · 재시도" : "실행 이력"}</button>
          </div>
        </MobileBottomSheet>
      )}

      {/* 모바일 전용: PC 메타 · 링크 · 트랙 변경 정리 시트 (첫 화면 과밀 제거) */}
      {mobile && (
        <MobileBottomSheet open={mobileToolsOpen} onClose={() => setMobileToolsOpen(false)} title="과제 정보 · 추가 도구" kicker={info?.project_code || undefined}>
          <div className="win-form">
            <div className="wide"><span className="label" id="ws-pm">PM</span>{pmPick || <b className="font-medium text-fg-strong">{pmName || "미지정"}</b>}</div>
            {!incubating && can("approve_gates") && tracks.length > 0 && (
              <label className="wide block"><span className="label">트랙<span>다음 실행부터 적용</span></span>
                <select className="input" value={info?.track_type ?? ""} onChange={(e) => { act(() => api.setTrack(projectId, e.target.value), "트랙을 바꿨습니다."); setMobileToolsOpen(false); }}>
                  {tracks.map((t) => <option key={t.track_type} value={t.track_type}>{t.name}</option>)}
                </select></label>
            )}
            {(slackUrl || canvasUrl) && <div className="wide ws-links">{slackUrl && <a className="btn-ghost" target="_blank" rel="noreferrer" href={slackUrl}><IconOpen className="h-4 w-4" />Slack 스레드</a>}{canvasUrl && <a className="btn-ghost" target="_blank" rel="noreferrer" href={canvasUrl}><IconOpen className="h-4 w-4" />Slack Canvas</a>}</div>}
            {!incubating && <div className="wide"><span className="label">다른 AI로 한 작업<span>PC에서 쓰기 편합니다</span></span><ExternalWorkBar projectId={projectId} toast={toast} onCommitted={() => { setMobileToolsOpen(false); reload(); load(); }} /></div>}
            {project?.release && <p className="wide num">만들 때 버전 Platform v{project.release.platform_version} · AX Engine v{project.release.engine_version}</p>}
          </div>
        </MobileBottomSheet>
      )}
    </div>
  );
}

// Platform 4.30.0 (ADR 050): 팀 보기의 KPI 카드 6장 · 가로 막대 → 수치 띠(StatStrip) 한 줄과 「정식 과제」 머리의 과제 눈금(StatusBreakdown).
//   거르기를 누르면 남는 줄이 제자리로 미끄러진다(lib/flip.ts). 갱신 시각은 머리 한 곳에만 쓴다.
// Platform 1.15.0: 상태 막대 → 표 거르기 — 고른 막대 · 단추 · 표 머리에 같은 Teal 선과 체크. 표 제목에 조건과 건수를 쓰고
//   (화면 낭독기에는 한 번 알림), 거르기를 풀면 고르기 전 스크롤 위치와 누른 단추로 돌아간다. 거르기는 이미 받은 목록을
//   같은 함수로 나눌 뿐 새 요청이 없어 이전 수치가 새 조건 값처럼 보일 일이 없다. 표 행은 자주 바뀌어 등장 애니메이션을 뺐다.
//   라이브 오피스는 큰 그림이 근거 목록 사이에서 시선을 끌어 AI 작업 · 팀원 활동 아래로 옮겼다.
// Platform 1.14.0: 첫 화면 읽는 순서 = 지금 확인할 항목 → 진행 현황(숫자 · 상태별 막대) → 근거 목록(정식 과제 표 · 아이디어방)
//   → 라이브 오피스 · AI 작업 · 팀원 활동. 데이터 갱신 시각은 시계(사이드바 KST)와 따로 머리글에 쓴다.
// v0.91: 768px 미만이면 MobileStatusHome (2×2 KPI · 필터 칩 · 세그먼트 탭 · 2줄 스와이프 리스트 · 당겨서 새로고침)
// Platform 1.16.0: 헤어라인 직각 그리드 → 벤토(16px 구역 · 12px 카드 · gap-4/5). 첫 줄에 Engine 2.5 「오늘 할 일」을 더했다
// (이력) v0.85 현황 홈 — 1px 헤어라인 직각 분할 그리드
//  ┌ 헤더: 현황 홈 + 1줄 설명 ··················· [병목·지연 보고] [+ 새 아이디어방]
//  ├ KPI 스트립 (클릭 → 우측 480px 인스펙터): 정식 과제 · 아이디어방 · 승인 대기 · 병목·지연 · AI 분석 작업 · 오늘 활동
//  ├ 정식 과제 52px 테이블: 과제명(+병목 인라인 태그) · 트랙 · 진행 단계 · 상태 (과제 코드는 과제 화면에서 본다)
//  ├ 아이디어방 52px 테이블 + [정식 등록]
//  └ AGENT RUNTIME TELEMETRY (24h) │ TEAM PULSE (Slack 7일 스파크바)
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { List, Send, X } from "lucide-react";
import { IconBottleneck, IconIdea, IconImage, IconNewProject, IconOpen } from "../components/icons/AxIcons";
import AttentionList from "../components/AttentionList";
import StatStrip, { type Stat } from "../components/StatStrip";
import StatusBreakdown from "../components/StatusBreakdown";
import { attentionItems, countByStatus, missing, projectStatus, statusMeta, type HomeLost, type HomePart, type ProjStatus } from "../lib/homeSignals";
import {
  api, dayWord, fmtClock, fmtAgo, type AgentTelemetry, type BnList, type BusEvent, type ExecEvent, type PendingAction, type Project, type ProjectSegments, type Pulse8,
} from "../api/client";
import ActionRadarWidget from "../components/ActionRadarWidget";
import CardBoundary from "../components/CardBoundary";
import BottleneckModal from "../components/BottleneckModal";
import AgentTelemetryPanel from "../components/AgentTelemetryPanel";
import InspectorDrawer, { readInspect, writeInspect, type InspectKey } from "../components/InspectorDrawer";
import ProjectGallery from "../components/ProjectGallery";
import { LastEditor } from "../components/ProjectPeople";
import { ProjectThumb } from "../components/ProjectThumb";
import PromoteModal from "../components/PromoteModal";
import SegmentedTrackBar from "../components/SegmentedTrackBar";
import TeamPulseMatrix from "../components/TeamPulseMatrix";
import { Empty, PageHeader, Word, clean } from "../components/ui";
import { useAuth } from "../context/AuthContext";
import { useProjects } from "../context/ProjectsContext";
import { useIsMobile } from "../hooks/useIsMobile";
import usePoll from "../hooks/usePoll";
import MobileStatusHome, { type MobileHomeView } from "../components/MobileStatusHome";
import { AnimatedNumber, SkeletonRows } from "../components/motion";
import { StatusMark, TrackLabel } from "../components/Glyphs";
import OnboardingCard, { OnboardingReopen } from "../components/OnboardingCard";
import LiveOffice from "../components/LiveOffice";
import DecisionDeck from "../components/DecisionDeck";
import { EngineGlyph } from "../components/AiSignals";
import { OpticalPrism } from "../components/fx";
import DailyBriefingCard from "../components/DailyBriefingCard";
import MorningDesk from "../components/MorningDesk";
import { SegTabs } from "../components/SegTabs";
import { SheetDialog, useSheet } from "../components/SheetDialog";
import NewProjectKickoffModal from "../components/NewProjectKickoffModal";
import { requestProjectTab } from "../lib/copilotBus";
import { useDeskLayout } from "../lib/deskLayout";
import { useFlip } from "../lib/flip";
import PullToRefresh, { pullPause } from "../components/PullToRefresh";
import Scramble from "../components/Scramble";

/** 4.30.0 「정식 과제」 머리: 제목과 이 화면의 가장 큰 숫자 하나. 누르면 오른쪽에 목록이 열린다 */
function KpiCell({ label, value, onClick }: { label: string; value: number; onClick: () => void }) {
  return (
    <div className="bench-lead">
      <h2 id="proj-h" className="t-section">{label}</h2>
      {value > 0 && <button type="button" className="bench-num" onClick={onClick} aria-label={`${label} ${value}건, 옆에 목록 열기`}>
        <AnimatedNumber value={value} className="num text-fg-strong" />건<IconOpen className="stat-open h-4 w-4" />
      </button>}
    </div>
  );
}

function NewIdeaModal({ onClose, onCreated, toast }: {
  onClose: () => void; onCreated: (id: string) => void; toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const sheet = useSheet(onClose);
  const [name, setName] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try { const r = await api.newIdea(name.trim(), note.trim()); toast("아이디어방을 열었습니다.", "ok"); onCreated(r.project_id); }
    catch (e: any) { toast(e.message, "err"); setBusy(false); }
  };
  return (
    <SheetDialog sheet={sheet} title="새 아이디어방" width={520} locked={busy} note="의견과 자료를 모아 제안서로 키웁니다" footer={<>
      <button type="button" className="btn-ghost" disabled={busy} onClick={sheet.close}>취소</button>
      <button type="button" className="btn-primary" disabled={!name.trim() || busy} onClick={() => void save()}>{busy ? "여는 중" : "열기"}</button>
    </>}>
      <div className="win-form">
        <label className="wide"><span className="label">이름</span>
          <input data-autofocus className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="예: 실리콘 접착 신소재 검토" /></label>
        <label className="wide"><span className="label">첫 메모<span>선택</span></span>
          <textarea className="input h-28" value={note} onChange={(e) => setNote(e.target.value)} placeholder="배경, 떠오른 아이디어, 참고 자료" /></label>
      </div>
    </SheetDialog>
  );
}

type HomeTab = "desk" | "team";
const HOME_TAB_KEY = "rdax.homeTab";
function readHomeTab(): HomeTab {
  try { return localStorage.getItem(HOME_TAB_KEY) === "team" ? "team" : "desk"; } catch { return "desk"; }
}
function writeHomeTab(t: HomeTab) { try { localStorage.setItem(HOME_TAB_KEY, t); } catch { /* ignore */ } }
type ProjectView = "list" | "grid";
const PROJECT_VIEW_KEY = "rdax.projectView";
function readProjectView(): ProjectView {
  try { return localStorage.getItem(PROJECT_VIEW_KEY) === "grid" ? "grid" : "list"; } catch { return "list"; }
}
const TEAM_FILTERS_KEY = "rdax.teamFilters";
function readTeamFilters(): { status: string; track: string } {
  try { const v = JSON.parse(sessionStorage.getItem(TEAM_FILTERS_KEY) || "{}"); return { status: String(v.status || ""), track: String(v.track || "") }; }
  catch { return { status: "", track: "" }; }
}
function writeTeamFilters(patch: Partial<{ status: string; track: string }>) {
  try { sessionStorage.setItem(TEAM_FILTERS_KEY, JSON.stringify({ ...readTeamFilters(), ...patch })); } catch { /* ignore */ }
}

/** 4.51.0: 현황 홈의 판 위에서 마우스 자리를 빛 좌표로 옮긴다(styles/motion-hover.css 3절). 좌표는 판에만, 물려주지 않는 변수로 */
function glowFollow(e: React.PointerEvent<HTMLDivElement>) {
  if (e.pointerType !== "mouse") return;
  const p = (e.target as Element).closest<HTMLElement>(".panel, [data-glow]");
  if (!p) return;
  const r = p.getBoundingClientRect();
  p.style.setProperty("--gx", `${Math.round(e.clientX - r.left)}px`);
  p.style.setProperty("--gy", `${Math.round(e.clientY - r.top)}px`);
}

export default function StatusHome({ projects, tick, progress, execs = [], onOpen, toast, reload, mobileView = "today", onMobileView }: {
  projects: Project[]; tick: number; progress: BusEvent[]; execs?: ExecEvent[]; onOpen: (id: string) => void;
  toast: (t: string, tone?: "info" | "ok" | "err") => void; reload: () => void;
  /** 1.24.0: 모바일 「오늘」 · 「과제」 화면 */ mobileView?: MobileHomeView; onMobileView?: (v: MobileHomeView | "urgent") => void;
}) {
  const { can } = useAuth();
  const { ready, lost: listLost } = useProjects();
  const mobile = useIsMobile();
  // 3.2.0: 첫 화면 [내 업무 데스크](기본) | [팀 전체 현황] — 마지막 선택을 기억한다
  const [homeTab, setHomeTabState] = useState<HomeTab>(() => readHomeTab());
  const [pulled, setPulled] = useState(0); // 4.47.0: 휴대폰 내 업무 데스크를 당겨서 새로고침한 횟수
  const setHomeTab = (t: HomeTab) => { setHomeTabState(t); writeHomeTab(t); };
  const homeTabs = <SegTabs<HomeTab> label="첫 화면 보기" value={homeTab} onChange={setHomeTab} grow={mobile}
    items={[{ id: "desk", label: "내 업무 데스크" }, { id: "team", label: "팀 전체 현황" }]} />;
  const [projectView, setProjectViewState] = useState<ProjectView>(() => readProjectView());
  useEffect(() => {
    const sync = (e: StorageEvent) => {
      if (e.key === HOME_TAB_KEY) setHomeTabState(readHomeTab());
      if (e.key === PROJECT_VIEW_KEY) setProjectViewState(readProjectView());
    };
    window.addEventListener("storage", sync);
    return () => window.removeEventListener("storage", sync);
  }, []);
  const setProjectView = (v: ProjectView) => { setProjectViewState(v); try { localStorage.setItem(PROJECT_VIEW_KEY, v); } catch { /* ignore */ } };
  const [inspect, setInspectState] = useState<InspectKey | null>(() => readInspect());
  const [segments, setSegments] = useState<ProjectSegments[]>([]);
  const [telemetry, setTelemetry] = useState<AgentTelemetry | null>(null);
  const [pending, setPending] = useState<PendingAction[]>([]);
  const [pulse, setPulse] = useState<Pulse8 | null>(null);
  const [promoteId, setPromoteId] = useState("");
  const [newIdea, setNewIdea] = useState(false);
  const [kickoff, setKickoff] = useState(false); // 3.1.0 새 과제 킥오프 (최종 산출물 계약 → AI 맞춤 단계 초안)
  const [trackFilter, setTrackFilterState] = useState(() => readTeamFilters().track);
  const [msg, setMsg] = useState("");
  const [bn, setBn] = useState<BnList | null>(null);
  const [bnModal, setBnModal] = useState(false);
  const [statusFilter, setStatusFilterState] = useState<ProjStatus | "">(() => readTeamFilters().status as ProjStatus | "");
  // 4.14.0 10.2 「Keep scroll, sort and filters per view」: 데스크 ↔ 팀을 오가도 팀 보기 필터를 기억(sessionStorage)
  const setStatusFilter = (v: ProjStatus | "") => { setStatusFilterState(v); writeTeamFilters({ status: v }); };
  const setTrackFilter = (v: string) => { setTrackFilterState(v); writeTeamFilters({ track: v }); };
  // 1.14.0: 데이터를 마지막으로 받은 시각(현재 시각과 구분). 첫 응답 전에는 "주의 항목 없음"을 단정하지 않는다
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);

  const setInspect = useCallback((k: InspectKey | null) => { setInspectState(k); writeInspect(k); }, []);
  const { ref: rowsRef, capture } = useFlip<HTMLTableSectionElement>(); // 4.30.0: 거를 때만 줄이 새 자리로 미끄러진다
  // 1.15.0: 거르기 전 위치(스크롤 · 누른 단추)를 기억했다가 풀 때 돌려준다
  const before = useRef<{ y: number; el: HTMLElement | null } | null>(null);
  const pickStatus = useCallback((k: ProjStatus | "", from?: HTMLElement | null) => {
    const b = before.current;
    if (k) {
      // 4.30.0: 자리는 거르기 전 것, 단추는 마지막에 누른 것. 다른 상태로 갈아탄 뒤 풀면 초점이 처음 단추로 건너뛰었다
      before.current = { y: b?.y ?? window.scrollY, el: from ?? b?.el ?? null };
      capture(); setStatusFilter(k);
      return;
    }
    const back = from ?? b?.el ?? document.querySelector<HTMLElement>("[data-pick][aria-pressed=true]"); // 끝의 것은 지난번에 거른 채 다시 들어왔을 때
    before.current = null;
    capture(); setStatusFilter("");
    requestAnimationFrame(() => {
      if (b) window.scrollTo({ top: b.y });
      if (back?.isConnected) back.focus({ preventScroll: true });
    });
  }, [capture]);
  // 4.30.0: 못 받은 자료를 「0건」이나 「없습니다」로 보이지 않게 이름과 이유를 들고 있는다. 한 번이라도 받은 자료는 다시 읽다 실패해도 보던 값을 둔다
  const [lost, setLost] = useState<HomeLost>({});
  const had = useRef(new Set<HomePart>());
  const load = useCallback(async () => {
    const asks: [HomePart, Promise<void> | null][] = [
      ["segments", api.segments().then(setSegments)],
      ["runs", api.agentTelemetry(24).then(setTelemetry)],
      ["pending", api.pendingActions().then(setPending)],
      // 1.24.0: 모바일은 팀 활동 표를 보여 주지 않으므로 팀 활동 집계를 받지 않는다
      ["pulse", can("view_team_pulse") && !mobile ? api.pulse(7).then(setPulse) : null],
      ["bn", can("view_milestones_meetings") ? api.bottlenecks().then(setBn) : null],
    ];
    const got = await Promise.allSettled(asks.map(([, ask]) => ask));
    const why: HomeLost = {};
    got.forEach((r, i) => {
      const part = asks[i][0];
      if (r.status === "fulfilled") had.current.add(part);
      why[part] = r.status === "fulfilled" || had.current.has(part) ? "" : r.reason?.message || "서버가 답하지 않습니다.";
    });
    setLost(why);
    if (got.some((r) => r.status === "fulfilled")) setUpdatedAt(new Date());
  }, [can, mobile]);
  // 4.83.0 (ADR 083): 팀 자료는 팀 화면이나 옆 창이 열려 있을 때만 읽는다. 내 업무 데스크는 자기 자료를 따로 읽는다
  const onDesk = homeTab === "desk" && (!mobile || mobileView === "today");
  const teamShown = !onDesk || !!inspect;
  useEffect(() => { if (teamShown) void load(); }, [load, tick, teamShown]);
  usePoll(load, 30000, teamShown);
  const [deskAt, setDeskAt] = useState<Date | null>(null);
  const deskRead = useCallback(() => setDeskAt(new Date()), []);

  const active = projects.filter((p) => (p.lifecycle_stage ?? "ACTIVE") === "ACTIVE");
  const ideas = projects.filter((p) => p.lifecycle_stage === "IDEA");
  const tracks = useMemo(() => Array.from(new Set(active.map((p) => p.track_name).filter(Boolean))) as string[], [active]);
  const byTrack = trackFilter ? active.filter((p) => p.track_name === trackFilter) : active;
  const shown = statusFilter ? byTrack.filter((p) => projectStatus(p) === statusFilter) : byTrack;
  const statusRows = useMemo(() => countByStatus(byTrack), [byTrack]);
  const attention = useMemo(() => attentionItems(pending, bn?.items ?? [], projects, can("view_milestones_meetings")),
    [pending, bn, projects, can]);
  // 4.14.0 10.2 「Announce … stale data」: 마지막 갱신이 90초 넘게 지나면 지연 칩
  const [nowMs, setNowMs] = useState(() => Date.now());
  useEffect(() => { const t = window.setInterval(() => setNowMs(Date.now()), 30000); return () => window.clearInterval(t); }, []);
  const readAt = onDesk ? deskAt : updatedAt;
  const staleMin = readAt && nowMs - readAt.getTime() > 90000 ? Math.max(2, Math.round((nowMs - readAt.getTime()) / 60000)) : 0;
  const stamp = fmtClock(readAt, true);
  const every = `${onDesk ? "1분" : "30초"}마다, 실행의 시작 · 끝과 승인 대기는 알림이 오면 바로 갱신`;
  const segOf = (pid: string) => segments.find((s) => s.project_id === pid);
  // 4.19.0: 진행 중 과제가 없는 새 사용자에게만 시작 안내를 위에 펼친다. 목록을 다 불러오기 전에는 판단하지 않는다
  const [layout] = useDeskLayout();
  const next = layout === "next";
  const newcomer = ready && active.length === 0;
  const todayActs = (pulse?.members ?? []).reduce((n, m) => n + (m.today_count || 0), 0);
  const gates = pending.filter((p) => p.kind === "gate").length;
  const runningN = telemetry?.running.length ?? projects.filter((p) => p.busy).length;

  /** 수치 띠 한 칸. 아직 못 받은 값은 0이 아니라 빈칸이다 */
  const figure = (part: HomePart, n: number, note?: string, tone?: "danger" | "warn"): Pick<Stat, "value" | "note" | "tone"> =>
    lost[part] ? { value: "", note: "불러오지 못했습니다", tone: "warn" } : { value: updatedAt ? n : "", note: updatedAt ? note : undefined, tone };

  const start = async () => {
    if (!msg.trim()) return;
    const id = `web_${Date.now().toString(36)}`;
    try { await api.command(id, msg.trim()); toast("지시를 보냈습니다.", "ok"); setMsg(""); reload(); onOpen(id); }
    catch (e: any) { toast(e.message, "err"); }
  };

  const modals = (
    <>
      <CardBoundary name="옆 창" k={inspect ?? ""}><InspectorDrawer inspect={inspect} onClose={() => setInspect(null)} projects={projects} segments={segments}
        pending={pending} telemetry={telemetry} progress={progress} toast={toast} bottlenecks={bn} lost={lost}
        reload={() => Promise.all([reload(), load()])}
        onOpen={(id) => { setInspect(null); onOpen(id); }} onPromote={(id) => setPromoteId(id)} /></CardBoundary>
      {promoteId && <PromoteModal projectId={promoteId} onClose={() => setPromoteId("")} toast={toast}
        onDone={() => { reload(); load(); setInspect(null); }} />}
      {bnModal && <BottleneckModal projects={projects} toast={toast} onClose={() => setBnModal(false)}
        onSaved={() => { setBnModal(false); reload(); load(); setInspect("bottlenecks"); }} />}
      {newIdea && <NewIdeaModal onClose={() => setNewIdea(false)} toast={toast}
        onCreated={(id) => { setNewIdea(false); reload(); onOpen(id); }} />}
      {kickoff && <NewProjectKickoffModal onClose={() => setKickoff(false)} toast={toast}
        onCreated={(id) => { setKickoff(false); reload(); requestProjectTab(id, "plan"); onOpen(id); }} />}
    </>
  );

  if (mobile && mobileView === "today" && homeTab === "desk") {
    return (
      <PullToRefresh onRefresh={async () => { setPulled((n) => n + 1); await pullPause(); }}>
      <div className="min-h-app space-y-4 px-3.5 pb-4 pt-3">
        {homeTabs}
        <MorningDesk tick={tick + pulled} mobile onOpen={onOpen} onUrgent={() => onMobileView?.("urgent")} onProjects={() => onMobileView?.("projects")} toast={toast} />
        {modals}
      </div>
      </PullToRefresh>
    );
  }

  if (mobile) {
    return (
      <div className="min-h-app">
        {mobileView === "today" && <div className="px-3.5 pt-3">{homeTabs}</div>}
        {/* 1.24.0: 라이브 오피스 · 팀 활동은 데스크톱에서만. 모바일은 오늘(현황) · 과제 두 화면 */}
        <MobileStatusHome projects={projects} segments={segments} pending={pending} bn={bn} telemetry={telemetry}
          progress={progress} tick={tick} setInspect={setInspect} onOpen={onOpen} toast={toast}
          lost={lost} refresh={async () => { await Promise.all([reload(), load()]); }} view={mobileView} onView={onMobileView}
          onNewIdea={can("create_ideas") ? () => setNewIdea(true) : undefined}
          top={mobileView === "today" ? <DecisionDeck pending={pending} bn={bn} toast={toast} onOpen={onOpen} reload={() => { reload(); load(); }} /> : undefined} />
        {modals}
      </div>
    );
  }

  return (
    <div className="min-h-app status-home" onPointerMove={glowFollow}>
      {/* 4.19.0 새 배치: 제목 · 보기 전환 · 갱신 시각을 한 줄에. 첫 업무가 1366×768 첫 화면에 들어온다 */}
      {next ? (
        <header className="mx-auto flex w-full max-w-[var(--page-max)] flex-wrap items-center gap-x-4 gap-y-2 px-7 pb-4 pt-5">
          <h1 className="page-t"><Scramble text="현황 홈" onHover /></h1>
          {homeTabs}
          {staleMin >= 2 ? <span className="chip" data-tone="warn" role="status">갱신 지연 · {staleMin}분 전</span>
            : <span className="text-t5 text-fg-muted" title={every}><time className="num">{stamp ? <Scramble text={stamp.slice(0, 5)} onMount={false} /> : "확인 중"}</time> 갱신</span>}
          <div className="ml-auto flex flex-wrap items-center gap-2">
            {can("report_bottlenecks") && <button className="btn-ghost" onClick={() => setBnModal(true)}><IconBottleneck className="h-4 w-4" />병목·지연 보고</button>}
            {can("create_ideas") && <button className="btn-ghost" onClick={() => setNewIdea(true)}><IconIdea className="h-4 w-4" />새 아이디어방</button>}
            {can("run_commands") && <button className="btn-ghost" onClick={() => setKickoff(true)}><IconNewProject className="h-4 w-4" />새 과제</button>}
          </div>
        </header>
      ) : <PageHeader padded hideRule title="현황 홈"
        desc={<>과제 · 승인 · 병목 · AI 작업을 한눈에 봅니다.
          <span className="ml-2 text-t5 text-fg-subtle" title={every}><time className="num">{stamp ?? "확인 중"}</time> 갱신</span></>}
        right={<>
          {can("report_bottlenecks") && (
            <button className="btn-ghost" onClick={() => setBnModal(true)}><IconBottleneck className="h-4 w-4" />병목·지연 보고</button>
          )}
          {can("create_ideas") && (
            <button className="btn-ghost" onClick={() => setNewIdea(true)}><IconIdea className="h-4 w-4" />새 아이디어방</button>
          )}
          {can("run_commands") && (
            <button className="btn-primary" onClick={() => setKickoff(true)}><IconNewProject className="h-4 w-4" />새 과제</button>
          )}
        </>} />}

      <div className="page-wrap pt-1">
      {(!next || newcomer) && <OnboardingCard onNewIdea={can("create_ideas") ? () => setNewIdea(true) : undefined} />}
      {!next && homeTabs}

      {homeTab === "desk" ? (<>
        <MorningDesk tick={tick} onRead={deskRead} onOpen={onOpen} onUrgent={() => onMobileView?.("urgent")} toast={toast} />
        {next && !newcomer && <OnboardingCard collapsed onNewIdea={can("create_ideas") ? () => setNewIdea(true) : undefined} />}
      </>) : (<>

      {/* 1.16.0 첫 벤토 줄: 팀 전체 「지금 확인할 항목」 + 나에게 온 「오늘 할 일」(Engine 2.5) */}
      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
        <CardBoundary name="지금 확인할 항목"><AttentionList items={attention} loaded={!!updatedAt} lost={missing(lost, ["pending", "bn"])} retry={load}
          onOpen={(id, tab) => { if (tab) requestProjectTab(id, tab); onOpen(id); }} onBottlenecks={() => setInspect("bottlenecks")}
          criteria={`기준: 승인 대기 · 빨간 병목 · 실행이 멈춘 과제 · 보완 요청 · 해소 예정일이 지났거나 주의 표시된 병목${can("view_milestones_meetings") ? "" : " (병목은 일정 보기 권한이 있어야 보입니다)"}`} /></CardBoundary>
        <CardBoundary name="오늘 할 일"><DailyBriefingCard tick={tick} onOpen={onOpen} onUrgent={() => onMobileView?.("urgent")} toast={toast} onCaptured={() => { reload(); load(); }} /></CardBoundary>
      </div>

      <StatStrip label="팀 현황 수치" items={[
        { key: "pending", label: "승인 · 보완", unit: "건", onClick: () => setInspect("pending_actions"),
          ...figure("pending", pending.length, gates ? `승인 대기 ${gates}` : undefined, "danger") },
        ...(can("view_milestones_meetings") ? [{ key: "bn", label: "병목 · 지연", unit: "건", onClick: () => setInspect("bottlenecks"),
          ...figure("bn", bn?.summary.open ?? 0, bn?.summary.open ? `최장 ${dayWord(`D+${bn.summary.max_days}`, true)}${bn.summary.escalated ? ` · 팀장 개입 ${bn.summary.escalated}` : ""}` : undefined,
            bn?.summary.alert ? "danger" : "warn") }] : []),
        { key: "runs", label: "진행 중인 AI 작업", unit: "건", onClick: () => setInspect("agent_runs"), ...figure("runs", runningN) },
        { key: "ideas", label: "아이디어방", value: ready ? ideas.length : "", unit: "개", onClick: () => setInspect("idea_rooms") },
        ...(can("view_team_pulse") ? [{ key: "acts", label: "오늘 팀 활동", unit: "건", ...figure("pulse", todayActs, "Slack · 대시보드") }] : []),
      ]} />

      {/* 목록이 아직 없을 때: 기다리는 동안은 회색 줄, 못 받았으면 화면 맨 위 줄이 이미 말하고 있다 */}
      {!ready && !listLost && <div className="panel overflow-hidden"><SkeletonRows rows={4} cols={[2.7, 18, 8, 6]} /></div>}
      {ready && <section className="panel overflow-hidden" aria-labelledby="proj-h">
        <div className="bench-head">
          <div className="bench-grid">
            <KpiCell label="정식 과제" value={active.length} onClick={() => setInspect("active_projects")} />
            {active.length > 0 && <StatusBreakdown rows={statusRows} projects={byTrack} loaded={segments.length > 0 || !!updatedAt} filter={statusFilter} onFilter={pickStatus} onOpen={onOpen} />}
            <div className="bench-tools">
              {/* 상태만 골랐을 때는 눈금 아래의 체크와 건수가 이미 같은 말을 한다. 트랙까지 고르면 남은 줄 수를 적는다 */}
              <span className={trackFilter ? "num text-sm text-fg-muted" : "sr-only"} role="status">
                {statusFilter && `${statusMeta(statusFilter).label} `}{shown.length}건 / 전체 {active.length}건</span>
              {statusFilter && <button type="button" className="btn-ghost" onClick={() => pickStatus("")}>전체 보기<X className="h-4 w-4" aria-hidden /></button>}
              {tracks.length > 1 && (
                <select className="input h-9 w-44 py-0 text-sm" value={trackFilter} onChange={(e) => { capture(); setTrackFilter(e.target.value); }} aria-label="트랙 필터">
                  <option value="">전체 트랙</option>
                  {tracks.map((t) => <option key={t} value={t}>{t}</option>)}
                </select>
              )}
              <SegTabs<ProjectView> label="정식 과제 보기" size="sm" value={projectView} onChange={setProjectView}
                items={[{ id: "list", label: <><List className="h-4 w-4" strokeWidth={1.75} aria-hidden />목록</> }, { id: "grid", label: <><IconImage className="h-4 w-4" />그림</> }]} />
            </div>
          </div>
        </div>
        {shown.length === 0 ? (
          active.length === 0
            ? <Empty art="track" title="아직 정식 과제가 없습니다" action={can("run_commands") && <button type="button" className="btn-ghost" onClick={() => setKickoff(true)}><IconNewProject className="h-4 w-4" />새 과제 만들기</button>}>아이디어방에서 의견을 모아 정식 과제로 등록하거나, 최종 산출물을 정하고 바로 시작하세요.</Empty>
            : <Empty art="search" compact action={<button type="button" className="btn-ghost" onClick={() => { pickStatus(""); setTrackFilter(""); }}>전체 과제 보기</button>}>조건에 맞는 과제가 없습니다.</Empty>
        ) : projectView === "grid" ? <ProjectGallery projects={shown} onOpen={onOpen} toast={toast} /> : (
          <table className="w-full table-fixed text-sm">
            <thead className="thead-band">
              <tr className="h-11 border-b border-line text-left">
                <th className="eyebrow px-5">과제명</th>
                <th className="eyebrow w-44 px-4 max-xl:w-36 2xl:w-48">트랙</th><th className="eyebrow w-[270px] px-4 max-xl:w-[200px] 2xl:w-[340px]">진행 단계</th>
                <th className="eyebrow w-36 px-4 2xl:w-40">상태</th><th className="eyebrow th-num w-36 px-5 max-xl:hidden">마지막 수정</th>
              </tr>
            </thead>
            <tbody ref={rowsRef} className="divide-y divide-line">
              {shown.map((p) => {
                const s = segOf(p.project_id);
                const cur = s?.segments[s.current_index];
                const st = statusMeta(projectStatus(p));
                const rowTone = p.busy ? "run" : st.tone === "danger" ? "danger" : st.tone === "warn" ? "warn" : undefined;
                return (
                  <tr key={p.project_id} data-flip={p.project_id} data-tone={rowTone} className="trow hotspot-row cursor-pointer" onClick={() => onOpen(p.project_id)}>
                    <td className="px-5" title={clean(p.latest_intent)}>
                      {/* 1.6.1 (R3): 병목 태그가 과제명을 밀어내 "L…"처럼 잘리던 문제 → 과제명 아래 줄로 내린다 */}
                      <div className="flex min-w-0 items-center gap-3 py-1.5">
                      <ProjectThumb id={p.project_id} size={40} />
                      <div className="flex min-w-0 flex-1 flex-col items-start gap-1">
                        <button className="line-clamp-2 max-w-full break-keep text-left text-t3 font-semibold text-fg-strong hover:underline hover:underline-offset-4"
                          onClick={(e) => { e.stopPropagation(); onOpen(p.project_id); }}>{p.project_name}</button>
                        {p.bottleneck_tag && (
                          <button className="word max-w-full py-[3px] text-left hover:underline hover:underline-offset-4" data-wrap data-tone={p.bottleneck_alert === "red" ? "danger" : "warn"}
                            onClick={(e) => { e.stopPropagation(); setInspect("bottlenecks"); }} title="병목·지연 목록 보기">
                            <StatusMark shape={p.bottleneck_alert === "red" ? "stop" : "warn"} /><span className="min-w-0">{dayWord(p.bottleneck_tag, true)}</span>
                          </button>
                        )}
                      </div>
                      </div>
                    </td>
                    <td className="px-4 text-fg-secondary"><TrackLabel type={p.track_type} name={p.track_name} /></td>
                    <td className="px-4">
                      <SegmentedTrackBar segments={s?.segments ?? []} pct={s?.progress_pct} note={cur?.label} />
                    </td>
                    <td className="px-4">
                      {p.busy ? <Word tone="run"><EngineGlyph size={14} />{st.label}</Word> : <Word tone={st.tone} shape={st.shape}>{st.label}{s?.rejections ? <span className="num">{s.rejections}건</span> : null}</Word>}
                    </td>
                    <td className="td-num px-5 text-fg-subtle max-xl:hidden">
                      <span className="inline-flex items-center gap-2"><LastEditor project={p} /><span className="num whitespace-nowrap">{fmtAgo(p.last_change?.at || p.latest_run_updated_at || p.updated_at)}</span></span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </section>}

      {ideas.length > 0 && (
        <section className="panel overflow-hidden">
          <div className="sec-h"><h2 className="t-section">아이디어방</h2><span className="sec-n num">{ideas.length}개</span></div>
          <div className="divide-y divide-line">
            {ideas.map((p) => (
              <div key={p.project_id} className="drow hover-row">
                <ProjectThumb id={p.project_id} size={32} />
                <button className="line-clamp-2 min-w-0 flex-1 break-keep py-1 text-left text-t3 font-semibold text-fg-strong" onClick={() => onOpen(p.project_id)}>{p.project_name}</button>
                <span className="w-64 shrink-0 truncate text-xs text-fg-muted">
                  {p.has_brief ? `개요서 · 추천 ${p.track_name}` : "자유 논의 중"}{p.channel_name ? ` · ${p.channel_name}` : ""}
                </span>
                <span className="inline-flex w-28 shrink-0 items-center justify-end gap-2 text-fg-subtle"><LastEditor project={p} /><span className="num whitespace-nowrap text-sm">{fmtAgo(p.last_change?.at || p.updated_at)}</span></span>
                {can("approve_gates") && (
                  <button className="btn-ghost shrink-0" onClick={() => setPromoteId(p.project_id)} aria-label={`정식 등록: ${p.project_name}`} title="정식 프로젝트 등록">정식 등록</button>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      <div className="grid gap-5 xl:grid-cols-2">
        <div className="panel overflow-hidden">
          <CardBoundary name="AI 분석 작업 현황"><AgentTelemetryPanel data={telemetry} lost={lost.runs} retry={load} onRow={() => setInspect("agent_runs")} /></CardBoundary>
        </div>
        <div className="panel overflow-hidden">
          {can("view_team_pulse") ? <CardBoundary name="팀원 활동"><TeamPulseMatrix pulse={pulse} lost={lost.pulse} retry={load} onMember={(m) => setInspect(`member:${m.key}`)} /></CardBoundary>
            : <Empty art="locked">팀원 활동 보기 권한이 없습니다. 팀장에게 요청하세요.</Empty>}
        </div>
      </div>

      <div className="panel overflow-hidden">
        <CardBoundary name="에이전트 라이브 오피스"><LiveOffice execs={execs} projects={projects} tick={tick} onOpen={onOpen} toast={toast} /></CardBoundary>
      </div>

      {can("view_milestones_meetings") && (
        <CardBoundary name="할 일 레이더"><ActionRadarWidget projects={projects} tick={tick} toast={toast} /></CardBoundary>
      )}

      {can("run_commands") && (
        // 4.30.0: 데스크의 한 줄 명령과 같은 막대. 산출물을 만드는 일이라 표시는 프리즘이다
        <form className="optical-bar flex h-12 items-center gap-2.5 pl-3.5 pr-1.5" onSubmit={(e) => { e.preventDefault(); void start(); }}>
          <OpticalPrism size={19} className="shrink-0 text-accent-icon" />
          <input className="h-full min-w-0 flex-1 bg-transparent text-sm text-fg-strong outline-none placeholder:text-fg-subtle" value={msg} onChange={(e) => setMsg(e.target.value)}
            aria-label="한 줄로 새 과제 시작하기" placeholder="한 줄로 새 과제 시작하기 (예: 저출력 RF 리프팅 디바이스 시제품 제안서 만들어줘)" />
          <button className="optical-push inline-flex h-9 w-9 shrink-0 items-center justify-center" disabled={!msg.trim()} aria-label="새 과제로 지시 보내기" title="새 과제로 지시 보내기"><Send className="h-4 w-4" aria-hidden /></button>
        </form>
      )}

      </>)}

      <div className="flex justify-end"><OnboardingReopen /></div>
      </div>

      {modals}
    </div>
  );
}

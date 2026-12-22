// Platform 4.28.0: 정식 과제를 표로도 그림으로도 본다(과제 썸네일, 고른 보기는 이 브라우저에 기억). 갱신 칸에 마지막으로 고친 사람을 함께 보인다.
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
//  ├ KPI 스트립 (클릭 → 우측 480px 인스펙터): 정식 과제 · 아이디어방 · 팀장 승인 대기 · 병목·지연 · AI 분석 작업 · 오늘 활동
//  ├ 정식 과제 52px 테이블: 코드 · 과제명(+병목 인라인 태그) · 트랙 · 진행 세그먼트 · 상태
//  ├ 아이디어방 52px 테이블 + [정식 프로젝트 발의]
//  └ AGENT RUNTIME TELEMETRY (24h) │ TEAM PULSE (Slack 7일 스파크바)
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useModalPresence } from "../lib/motion";
import { AlertTriangle, ArrowUpRight, Check, LayoutGrid, List, Plus, X } from "lucide-react";
import AttentionList from "../components/AttentionList";
import StatusBreakdown from "../components/StatusBreakdown";
import { attentionItems, countByStatus, projectStatus, statusMeta, type ProjStatus } from "../lib/homeSignals";
import {
  api, fmtAgo, type AgentTelemetry, type BnList, type BusEvent, type ExecEvent, type PendingAction, type Project, type ProjectSegments, type Pulse8,
} from "../api/client";
import ActionRadarWidget from "../components/ActionRadarWidget";
import BottleneckModal from "../components/BottleneckModal";
import AgentTelemetryPanel from "../components/AgentTelemetryPanel";
import InspectorDrawer, { readInspect, writeInspect, type InspectKey } from "../components/InspectorDrawer";
import ProjectGallery from "../components/ProjectGallery";
import { LastEditor } from "../components/ProjectPeople";
import { ProjectThumb } from "../components/ProjectThumb";
import PromoteModal from "../components/PromoteModal";
import SegmentedTrackBar from "../components/SegmentedTrackBar";
import TeamPulseMatrix from "../components/TeamPulseMatrix";
import { PageHeader, clean, alertBorder } from "../components/ui";
import { useAuth } from "../context/AuthContext";
import { useIsMobile } from "../hooks/useIsMobile";
import MobileStatusHome, { type MobileHomeView } from "../components/MobileStatusHome";
import { AnimatedNumber } from "../components/motion";
import { EmptyNoPermission, EmptyTrackRail } from "../components/EmptyArt";
import { StatusMark, TrackLabel } from "../components/Glyphs";
import OnboardingCard, { OnboardingReopen } from "../components/OnboardingCard";
import LiveOffice from "../components/LiveOffice";
import DecisionDeck from "../components/DecisionDeck";
import { EngineGlyph } from "../components/AiSignals";
import DailyBriefingCard from "../components/DailyBriefingCard";
import MorningDesk from "../components/MorningDesk";
import { SegTabs } from "../components/SegTabs";
import { SpotlightCard } from "../components/fx/SpotlightCard";
import { useDialogFocus } from "../hooks/useDialogFocus";
import NewProjectKickoffModal from "../components/NewProjectKickoffModal";
import { requestProjectTab } from "../lib/copilotBus";
import { useDeskLayout } from "../lib/deskLayout";

// 4.14.0 KPI 칸(계획안 10.2): 라벨 → 숫자(t6-kpi Pretendard, 늘 fg-strong) + 단위. 경고는 숫자 색이 아니라
//   라벨 줄 아래 칩(「게이트 승인 2」 danger · 「최장 D+5」 warn)과 경계 색으로만 알린다
function KpiCell({ label, value, unit = "건", onClick, sub, alert, alertText }: {
  label: string; value: number | string; unit?: string; onClick?: () => void; sub?: string;
  alert?: "danger" | "warn"; alertText?: string;
}) {
  return (
    <SpotlightCard onClick={onClick} className={`min-h-[7.4rem] px-5 py-4 ${alertBorder(alert)}`}>
      <div className="flex items-center gap-1 text-t5 text-fg-muted">
        {label}{onClick && <ArrowUpRight className="ml-auto h-4 w-4 text-fg-subtle transition-colors group-hover:text-accent-icon" aria-hidden />}
      </div>
      {alert && alertText && <span className="chip mt-1.5" data-tone={alert}>{alertText}</span>}
      <div className="mt-2 flex items-baseline gap-1">
        <AnimatedNumber value={value} className="num text-t6-kpi text-fg-strong" />
        <span className="text-t5 text-fg-muted">{unit}</span>
      </div>
      {sub && <div className="mt-1.5 truncate text-t5 text-fg-muted" title={sub}>{sub}</div>}
    </SpotlightCard>
  );
}

function NewIdeaModal({ onClose: closeNow, onCreated, toast }: {
  onClose: () => void; onCreated: (id: string) => void; toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const { state: presence, close: onClose } = useModalPresence(closeNow); // 4.13.0 M-06: 닫힘 전환 180ms
  const [name, setName] = useState("");
  const [note, setNote] = useState("");
  const dialogRef = useRef<HTMLDivElement>(null);
  useDialogFocus(dialogRef, { onEscape: onClose });
  const save = async () => {
    try { const r = await api.newIdea(name.trim(), note.trim()); toast("아이디어방을 열었습니다.", "ok"); onCreated(r.project_id); }
    catch (e: any) { toast(e.message, "err"); }
  };
  return (
    <div data-state={presence} className="scrim fixed inset-0 z-modal flex items-center justify-center bg-scrim/60 p-6" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={dialogRef} role="dialog" aria-modal="true" aria-label="새 아이디어방" data-state={presence} className="modal w-[520px] max-w-full overflow-hidden rounded-2xl border border-line bg-surface-raised">
        <div className="flex h-14 items-center border-b border-line px-5">
          <span className="t-card">새 아이디어방</span>
          <button className="ml-auto rounded-lg p-1.5 text-fg-muted hover:bg-overlay/[0.06]" onClick={onClose} aria-label="닫기"><X className="h-4 w-4" /></button>
        </div>
        <div className="space-y-3 px-5 py-4">
          <label className="block"><span className="label">이름</span>
            <input autoFocus className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="예: 실리콘 접착 신소재 검토" /></label>
          <label className="block"><span className="label">첫 메모 (선택)</span>
            <textarea className="input h-24" value={note} onChange={(e) => setNote(e.target.value)} placeholder="배경 · 떠오른 아이디어 · 참고 자료" /></label>
          <div className="text-xs text-fg-muted">의견과 자료를 모아 제안서로 키웁니다.</div>
        </div>
        <div className="flex justify-end gap-2 border-t border-line px-5 py-3">
          <button className="btn-ghost" onClick={onClose}>취소</button>
          <button className="btn-primary" disabled={!name.trim()} onClick={save}>열기</button>
        </div>
      </div>
    </div>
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

export default function StatusHome({ projects, tick, progress, execs = [], onOpen, toast, reload, mobileView = "today", onMobileView }: {
  projects: Project[]; tick: number; progress: BusEvent[]; execs?: ExecEvent[]; onOpen: (id: string) => void;
  toast: (t: string, tone?: "info" | "ok" | "err") => void; reload: () => void;
  /** 1.24.0: 모바일 「오늘」 · 「과제」 화면 */ mobileView?: MobileHomeView; onMobileView?: (v: MobileHomeView | "urgent") => void;
}) {
  const { can } = useAuth();
  const mobile = useIsMobile();
  // 3.2.0: 첫 화면 [내 업무 데스크](기본) | [팀 전체 현황] — 마지막 선택을 기억한다
  const [homeTab, setHomeTabState] = useState<HomeTab>(() => readHomeTab());
  const setHomeTab = (t: HomeTab) => { setHomeTabState(t); writeHomeTab(t); };
  const homeTabs = <SegTabs<HomeTab> label="첫 화면 보기" value={homeTab} onChange={setHomeTab} grow={mobile}
    items={[{ id: "desk", label: "내 업무 데스크" }, { id: "team", label: "팀 전체 현황" }]} />;
  const [projectView, setProjectViewState] = useState<ProjectView>(() => readProjectView());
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
  // 1.15.0: 거르기 전 위치(스크롤 · 누른 단추)를 기억했다가 풀 때 돌려준다
  const before = useRef<{ y: number; el: HTMLElement | null } | null>(null);
  const pickStatus = useCallback((k: ProjStatus | "", from?: HTMLElement | null) => {
    if (k) {
      if (!before.current) before.current = { y: window.scrollY, el: from ?? null };
      setStatusFilter(k);
      return;
    }
    const b = before.current;
    before.current = null;
    setStatusFilter("");
    if (b) requestAnimationFrame(() => {
      window.scrollTo({ top: b.y });
      if (b.el?.isConnected) b.el.focus({ preventScroll: true });
    });
  }, []);
  const load = useCallback(() => {
    Promise.allSettled([
      api.segments().then(setSegments),
      api.agentTelemetry(24).then(setTelemetry),
      api.pendingActions().then(setPending),
      // 1.24.0: 모바일은 팀 활동 표를 보여 주지 않으므로 팀 활동 집계를 받지 않는다
      can("view_team_pulse") && !mobile ? api.pulse(7).then(setPulse) : null,
      can("view_milestones_meetings") ? api.bottlenecks().then(setBn) : null,
    ]).then((r) => { if (r.some((x) => x.status === "fulfilled")) setUpdatedAt(new Date()); });
  }, [can, mobile]);
  useEffect(() => { load(); }, [load, tick]);
  useEffect(() => { const t = window.setInterval(load, 30000); return () => window.clearInterval(t); }, [load]);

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
  const staleMin = updatedAt && nowMs - updatedAt.getTime() > 90000 ? Math.max(2, Math.round((nowMs - updatedAt.getTime()) / 60000)) : 0;
  const stamp = updatedAt?.toLocaleTimeString("ko-KR", { timeZone: "Asia/Seoul", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
  const segOf = (pid: string) => segments.find((s) => s.project_id === pid);
  // 4.19.0: 진행 중 과제가 없는 새 사용자에게만 시작 안내를 위에 펼친다. 목록을 다 불러오기 전에는 판단하지 않는다
  const [layout] = useDeskLayout();
  const next = layout === "next";
  const newcomer = !!updatedAt && active.length === 0;
  const todayActs = (pulse?.members ?? []).reduce((n, m) => n + (m.today_count || 0), 0);
  const runningN = telemetry?.running.length ?? projects.filter((p) => p.busy).length;

  const start = async () => {
    if (!msg.trim()) return;
    const id = `web_${Date.now().toString(36)}`;
    try { await api.command(id, msg.trim()); toast("지시를 보냈습니다.", "ok"); setMsg(""); reload(); onOpen(id); }
    catch (e: any) { toast(e.message, "err"); }
  };

  const modals = (
    <>
      <InspectorDrawer inspect={inspect} onClose={() => setInspect(null)} projects={projects} segments={segments}
        pending={pending} telemetry={telemetry} progress={progress} toast={toast} bottlenecks={bn}
        reload={() => { reload(); load(); }}
        onOpen={(id) => { setInspect(null); onOpen(id); }} onPromote={(id) => setPromoteId(id)} />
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
      <div className="min-h-app space-y-4 px-3.5 pb-4 pt-3">
        {homeTabs}
        <MorningDesk tick={tick} mobile onOpen={onOpen} onUrgent={() => onMobileView?.("urgent")} onProjects={() => onMobileView?.("projects")} toast={toast} />
        {modals}
      </div>
    );
  }

  if (mobile) {
    return (
      <div className="min-h-app">
        {mobileView === "today" && <div className="px-3.5 pt-3">{homeTabs}</div>}
        {/* 1.24.0: 라이브 오피스 · 팀 활동은 데스크톱에서만. 모바일은 오늘(현황) · 과제 두 화면 */}
        <MobileStatusHome projects={projects} segments={segments} pending={pending} bn={bn} telemetry={telemetry}
          progress={progress} tick={tick} setInspect={setInspect} onOpen={onOpen} toast={toast}
          refresh={async () => { reload(); load(); }} view={mobileView} onView={onMobileView}
          onNewIdea={can("create_ideas") ? () => setNewIdea(true) : undefined}
          top={mobileView === "today" ? <DecisionDeck pending={pending} bn={bn} toast={toast} onOpen={onOpen} reload={() => { reload(); load(); }} /> : undefined} />
        {modals}
      </div>
    );
  }

  return (
    <div className="min-h-app">
      {/* 4.19.0 새 배치: 제목 · 보기 전환 · 갱신 시각을 한 줄에. 첫 업무가 1366×768 첫 화면에 들어온다 */}
      {next ? (
        <header className="flex flex-wrap items-center gap-x-4 gap-y-2 px-7 pb-4 pt-5">
          <h1 className="page-t">현황 홈</h1>
          {homeTabs}
          <span className="text-t5 text-fg-muted" title="30초마다, 실시간 알림이 오면 바로 갱신"><time className="num">{stamp?.slice(0, 5) ?? "확인 중"}</time> 갱신</span>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            {can("report_bottlenecks") && <button className="btn-ghost" onClick={() => setBnModal(true)}><AlertTriangle className="h-4 w-4" />병목·지연 보고</button>}
            {can("create_ideas") && <button className="btn-ghost" onClick={() => setNewIdea(true)}><Plus className="h-4 w-4" />새 아이디어방</button>}
            {can("run_commands") && <button className="btn-ghost" onClick={() => setKickoff(true)}><Plus className="h-4 w-4" />새 과제</button>}
          </div>
        </header>
      ) : <PageHeader padded title="현황 홈"
        desc={<>과제 · 승인 · 병목 · AI 작업을 한눈에 봅니다.
          <span className="ml-2 text-t5 text-fg-subtle" title="30초마다, 실시간 알림이 오면 바로 갱신"><time className="num">{stamp ?? "확인 중"}</time> 갱신</span></>}
        right={<>
          {can("report_bottlenecks") && (
            <button className="btn-ghost" onClick={() => setBnModal(true)}><AlertTriangle className="h-4 w-4" />병목·지연 보고</button>
          )}
          {can("create_ideas") && (
            <button className="btn-ghost" onClick={() => setNewIdea(true)}><Plus className="h-4 w-4" />새 아이디어방</button>
          )}
          {can("run_commands") && (
            <button className="btn-primary" onClick={() => setKickoff(true)}><Plus className="h-4 w-4" />새 과제</button>
          )}
        </>} />}

      <div className="page-wrap pt-1">
      {(!next || newcomer) && <OnboardingCard onNewIdea={can("create_ideas") ? () => setNewIdea(true) : undefined} />}
      {(!next || homeTab === "team") && <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        {!next && homeTabs}
        {homeTab === "team" && (
          <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-t5 text-fg-muted" role="status">
            <span>선행연구팀 · 정식 과제 <span className="num">{active.length}</span> · 아이디어방 <span className="num">{ideas.length}</span></span>
            {staleMin >= 2 ? <span className="chip" data-tone="warn">갱신 지연 · {staleMin}분 전</span>
              : <span><time className="num">{stamp ?? "확인 중"}</time> 갱신</span>}
          </p>
        )}
      </div>}

      {homeTab === "desk" ? (<>
        <MorningDesk tick={tick} onOpen={onOpen} onUrgent={() => onMobileView?.("urgent")} toast={toast} />
        {next && !newcomer && <OnboardingCard collapsed onNewIdea={can("create_ideas") ? () => setNewIdea(true) : undefined} />}
      </>) : (<>

      {/* 1.16.0 첫 벤토 줄: 팀 전체 「지금 확인할 항목」 + 나에게 온 「오늘 할 일」(Engine 2.5) */}
      <div className="grid items-stretch gap-5 xl:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
        <AttentionList items={attention} loaded={!!updatedAt} onOpen={onOpen} onBottlenecks={() => setInspect("bottlenecks")}
          criteria={`기준: 팀장 승인 대기 · 빨간 병목 · 실행이 멈춘 과제 · 보완 요청 · 해소 예정일이 지났거나 주의 표시된 병목${can("view_milestones_meetings") ? "" : " (병목은 일정 보기 권한이 있어야 보입니다)"}`} />
        <DailyBriefingCard tick={tick} onOpen={onOpen} toast={toast} onCaptured={() => { reload(); load(); }} />
      </div>

      <h2 className="sr-only">진행 현황</h2>
      <div className="grid grid-cols-2 gap-3.5 md:grid-cols-3 xl:grid-cols-6">
        <KpiCell label="정식 과제" value={active.length} onClick={() => setInspect("active_projects")}
          sub={segments.some((s) => s.rejections) ? `보완 필요 ${segments.reduce((n, s) => n + s.rejections, 0)}` : undefined} />
        <KpiCell label="아이디어방" value={ideas.length} unit="개" onClick={() => setInspect("idea_rooms")} />
        <KpiCell label="팀장 승인 대기" value={pending.length} onClick={() => setInspect("pending_actions")}
          alert={pending.some((p) => p.kind === "gate") ? "danger" : undefined}
          alertText={`게이트 승인 ${pending.filter((p) => p.kind === "gate").length}`} />
        {can("view_milestones_meetings") && (
          <KpiCell label="병목·지연" value={bn?.summary.open ?? 0} onClick={() => setInspect("bottlenecks")}
            alert={bn?.summary.alert ? "danger" : bn?.summary.open ? "warn" : undefined}
            alertText={bn?.summary.open ? `최장 D+${bn.summary.max_days}` : undefined}
            sub={bn?.summary.escalated ? `팀장 개입 ${bn.summary.escalated}` : undefined} />
        )}
        <KpiCell label="AI 분석 작업" value={runningN} onClick={() => setInspect("agent_runs")} />
        <KpiCell label="오늘 활동" value={todayActs} sub="Slack · 대시보드" />
      </div>

      <section className="panel overflow-hidden" aria-labelledby="proj-h">
        <div className="sec-h">
          <h2 id="proj-h" className="t-section">정식 과제</h2>
          <span className="chip num font-normal" role="status">
            {statusFilter ? <><span className="text-fg-strong">{statusMeta(statusFilter).label}</span> {shown.length}건 / 전체 {active.length}건</>
              : <>{shown.length}건{trackFilter ? ` / 전체 ${active.length}건` : ""}</>}
          </span>
          {statusFilter && (
            <button aria-pressed="true" className="pick btn-ghost ml-2 py-1 text-sm font-normal" onClick={() => pickStatus("")}>
              <Check className="h-3.5 w-3.5 text-accent-icon" aria-hidden />{statusMeta(statusFilter).label}만 보는 중 · 전체 보기<X className="h-3.5 w-3.5" aria-hidden />
            </button>
          )}
          <div className="ml-auto flex items-center gap-2">
          {tracks.length > 1 && (
            <select className="input h-9 w-44 py-0 text-xs font-normal normal-case tracking-normal" value={trackFilter}
              onChange={(e) => setTrackFilter(e.target.value)} aria-label="트랙 필터">
              <option value="">필터: 전체 트랙</option>
              {tracks.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
          )}
          <SegTabs<ProjectView> label="정식 과제 보기" size="sm" value={projectView} onChange={setProjectView}
            items={[{ id: "list", label: <><List className="h-4 w-4" aria-hidden />목록</> }, { id: "grid", label: <><LayoutGrid className="h-4 w-4" aria-hidden />그림</> }]} />
          </div>
        </div>
        {active.length > 0 && (
          <div className="border-b border-line">
            <p className="px-5 pt-3 text-xs text-fg-muted">상태별 과제 수 · 현재 기준{trackFilter ? ` · ${trackFilter} 트랙` : ""} · 상태 이름이나 막대를 누르면 아래 표가 걸러집니다</p>
            <StatusBreakdown rows={statusRows} total={byTrack.length} loaded={segments.length > 0 || !!updatedAt}
              filter={statusFilter} onFilter={pickStatus} />
          </div>
        )}
        {shown.length === 0 ? (
          <div className="px-6 py-8 text-center text-sm text-fg-muted">
            {active.length === 0 ? <><div className="mb-3"><EmptyTrackRail /></div>정식 과제가 없습니다. 아이디어방에서 발의하세요.</>
              : <>조건에 맞는 과제가 없습니다. <button className="underline underline-offset-2 hover:text-fg" onClick={() => { pickStatus(""); setTrackFilter(""); }}>필터 풀기</button></>}
          </div>
        ) : projectView === "grid" ? <ProjectGallery projects={shown} onOpen={onOpen} toast={toast} /> : (
          <table className="w-full table-fixed text-sm">
            <thead className="thead-band">
              <tr className="h-11 border-b border-line text-left">
                <th className="eyebrow w-32 px-5 max-xl:hidden">코드</th><th className="eyebrow px-4">과제명</th>
                <th className="eyebrow w-44 px-4 max-xl:w-36 2xl:w-48">트랙</th><th className="eyebrow w-[270px] px-4 max-xl:w-[200px] 2xl:w-[340px]">진행 세그먼트</th>
                <th className="eyebrow w-36 px-4 2xl:w-40">상태</th><th className="eyebrow th-num w-32 px-5 max-xl:hidden">마지막 수정</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {shown.map((p) => {
                const s = segOf(p.project_id);
                const cur = s?.segments[s.current_index];
                const st = statusMeta(projectStatus(p));
                return (
                  <tr key={p.project_id} className="trow cursor-pointer" onClick={() => onOpen(p.project_id)}>
                    <td className="mono truncate px-5 text-fg-subtle max-xl:hidden">{p.project_code || "-"}</td>
                    <td className="px-4" title={clean(p.latest_intent)}>
                      {/* 1.6.1 (R3): 병목 태그가 과제명을 밀어내 "L…"처럼 잘리던 문제 → 과제명 아래 줄로 내린다 */}
                      <div className="flex min-w-0 items-center gap-3 py-1.5">
                      <ProjectThumb id={p.project_id} size={40} />
                      <div className="flex min-w-0 flex-1 flex-col items-start gap-1">
                        <button className="line-clamp-2 max-w-full break-keep text-left text-t3 font-semibold text-fg-strong hover:underline hover:underline-offset-4"
                          onClick={(e) => { e.stopPropagation(); onOpen(p.project_id); }}>{p.project_name}</button>
                        {p.bottleneck_tag && (
                          <button className="chip max-w-full truncate" data-tone={p.bottleneck_alert === "red" ? "danger" : "warn"}
                            onClick={(e) => { e.stopPropagation(); setInspect("bottlenecks"); }} title="병목·지연 목록 보기">
                            {p.bottleneck_tag}
                          </button>
                        )}
                      </div>
                      </div>
                    </td>
                    <td className="px-4 text-fg-secondary"><TrackLabel type={p.track_type} name={p.track_name} /></td>
                    <td className="px-4">
                      <SegmentedTrackBar segments={s?.segments ?? []} pct={s?.progress_pct}
                        note={cur ? `(${s && s.rejections ? `보완 필요 ${s.rejections}` : cur.label})` : undefined} />
                    </td>
                    <td className="px-4">
                      <span className={`inline-flex items-center gap-1.5 whitespace-nowrap ${st.text}`}>
                        {p.busy ? <EngineGlyph size={14} /> : <StatusMark shape={st.shape} className={st.mark} />}
                        {st.label}
                      </span>
                    </td>
                    <td className="td-num px-5 text-fg-subtle max-xl:hidden">
                      <span className="inline-flex items-center gap-2"><LastEditor project={p} /><span className="mono">{fmtAgo(p.last_change?.at || p.latest_run_updated_at || p.updated_at).replace(" 전", "")}</span></span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </section>

      {ideas.length > 0 && (
        <section className="panel overflow-hidden">
          <div className="sec-h"><h2 className="t-section">아이디어방</h2> <span className="chip num font-normal">{ideas.length}개</span></div>
          <div className="divide-y divide-line">
            {ideas.map((p) => (
              <div key={p.project_id} className="drow hover-row">
                <ProjectThumb id={p.project_id} size={32} />
                <button className="line-clamp-2 min-w-0 flex-1 break-keep py-1 text-left text-t3 font-semibold text-fg-strong" onClick={() => onOpen(p.project_id)}>{p.project_name}</button>
                <span className="w-64 shrink-0 truncate text-xs text-fg-muted">
                  {p.has_brief ? `개요서 · 추천 ${p.track_name}` : "자유 논의 중"}{p.channel_name ? ` · ${p.channel_name}` : ""}
                </span>
                <span className="inline-flex w-24 shrink-0 items-center justify-end gap-2 text-fg-subtle"><LastEditor project={p} /><span className="mono td-num">{fmtAgo(p.last_change?.at || p.updated_at).replace(" 전", "")}</span></span>
                {can("approve_gates") && (
                  <button className="btn-ghost shrink-0 px-2.5 py-1 text-xs" onClick={() => setPromoteId(p.project_id)} aria-label={`${p.project_name} 정식 프로젝트 발의`}>발의</button>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      <div className="grid gap-5 xl:grid-cols-2">
        <div className="panel overflow-hidden">
          <AgentTelemetryPanel data={telemetry} onRow={() => setInspect("agent_runs")} />
        </div>
        <div className="panel overflow-hidden">
          {can("view_team_pulse") ? <TeamPulseMatrix pulse={pulse} onMember={(m) => setInspect(`member:${m.key}`)} />
            : <div className="px-6 py-8 text-center text-xs text-fg-muted"><div className="mb-3"><EmptyNoPermission /></div>팀원 활동 보기 권한이 없습니다.</div>}
        </div>
      </div>

      <div className="panel overflow-hidden">
        <LiveOffice execs={execs} projects={projects} tick={tick} onOpen={onOpen} toast={toast} />
      </div>

      {can("view_milestones_meetings") && (
        <div className="panel overflow-hidden [&_.card]:rounded-none [&_.card]:border-0 [&_.card]:shadow-none">
          <ActionRadarWidget projectId="" projects={projects} tick={tick} toast={toast} />
        </div>
      )}

      {can("run_commands") && (
        <div className="panel flex min-h-[3.8rem] items-center gap-3 px-5 py-3">
          <span className="eyebrow shrink-0">웹 지시</span>
          <input className="input h-9 flex-1 py-0" placeholder="Slack 없이 새 과제 지시 (예: 저출력 RF 리프팅 디바이스 시제품 제안서 만들어줘)"
            value={msg} onChange={(e) => setMsg(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") start(); }} aria-label="웹 지시" />
          <button className="btn-primary h-9 py-0" disabled={!msg.trim()} onClick={start}>지시</button>
        </div>
      )}

      </>)}

      <div className="flex justify-end"><OnboardingReopen /></div>
      </div>

      {modals}
    </div>
  );
}

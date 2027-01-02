// v0.91: 모바일(<768px) 자동 전환 · 복귀 자동 재동기화 · 5초 실행 취소 · Cloudflare 세션 만료 배너
// v0.85 이지템 선행연구팀 AX — 현황 홈(드릴다운 인스펙터) · 일정 및 달력 · 과제 워크스페이스 · 리서치·근거 DB · 지식·기준 관리 · 내 AI 연결
import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { feedAiEvent, resultLine, setBusyProjects } from "./lib/aiActivity";
import { LIST_POLL_MS, listMark, refreshKind, refreshScope, SOFT_REFRESH_MS } from "./lib/mobileToday";
import { lazy, warmOnIntent, warmPages } from "./lib/pageFiles";
import usePoll from "./hooks/usePoll";
import CardBoundary from "./components/CardBoundary";
import { useTeamNowFeed } from "./lib/teamNow";
import { useRolloutFeed } from "./lib/rollout";
import { useIsMobile } from "./hooks/useIsMobile";
import { useSessionExpired } from "./lib/apiClient";
import { feedBgJob, setBgJobs } from "./lib/bgJobs";
import { clearExecs, feedExec } from "./lib/liveExecs";
import { reloadMyJobs } from "./lib/myWork";
import { emitProactiveUpdate } from "./lib/copilotBus";
import { api, useEventStream, type BusEvent, type ExecEvent, type Health, type Project } from "./api/client";
import AppShell, { hashToRoute, routeToHash, type Route } from "./layouts/AppShell";
import { canLeadDesk } from "./api/lead";
import StatusHome from "./pages/StatusHome";
import PageBoundary from "./components/PageBoundary";
// 1.24.0: 첫 화면(현황 홈)에 필요 없는 화면은 들어갈 때 받는다 → 폰에서 첫 화면이 빨리 뜬다
const ProjectWorkspace = lazy(() => import("./pages/ProjectWorkspace"));
const ResearchDbPage = lazy(() => import("./pages/ResearchDbPage"));
const PipelineImprovePage = lazy(() => import("./pages/PipelineImprovePage"));
const MyAiConnectionPage = lazy(() => import("./pages/MyAiConnectionPage"));
const MyRoomsPage = lazy(() => import("./pages/MyRoomsPage")); // 4.83.0 나의 워크스페이스 (5.0 단위 05)
const ScheduleCalendarPage = lazy(() => import("./pages/ScheduleCalendarPage"));
const UrgentTasksPage = lazy(() => import("./pages/UrgentTasksPage"));
const LiveOfficePage = lazy(() => import("./pages/LiveOfficePage"));
const MySettingsPage = lazy(() => import("./pages/MySettingsPage"));
const HistoryPage = lazy(() => import("./pages/HistoryPage"));
const LeadDeskPage = lazy(() => import("./pages/LeadDeskPage")); // 4.87.0 팀 운영(5.0 단위 12)
const GlobalCopilot = lazy(() => import("./components/GlobalCopilot"));
/** 4.84.0 (ADR 084): 메뉴에 손이 닿으면 받을 파일 */
const FILES: Partial<Record<Route["page"], { preload: () => Promise<void> }>> = {
  project: ProjectWorkspace, calendar: ScheduleCalendarPage, urgent: UrgentTasksPage, research: ResearchDbPage, models: MyAiConnectionPage,
  settings: MySettingsPage, history: HistoryPage, office: LiveOfficePage, improve: PipelineImprovePage, rooms: MyRoomsPage,
};
import { Word, clean } from "./components/ui";
import { StatusMark } from "./components/Glyphs";
import { Retry } from "./components/LoadState";
import { arriveNav, initNav, pushNav, settle } from "./lib/viewState";
import { PageEnter } from "./components/motion";
import { BeamSlotProvider } from "./components/fx/BorderBeam";
import { useAuth } from "./context/AuthContext";
import { ProjectsProvider } from "./context/ProjectsContext";
import MorePage from "./pages/MorePage";
import { UndoProvider } from "./components/SwipeableRow";
import { haptic } from "./lib/haptics";
import AskHost from "./components/AskHost";
import { useMobileReconnect } from "./hooks/useMobileReconnect";

export interface Toast { id: number; text: string; tone: "info" | "ok" | "err"; leaving?: boolean }
const TOAST_MS = 6000;
const TOAST_OUT_MS = 200; // 4.13.0 M-07: --dur-toast-out 과 같다

/** 1.7.0: PWA 가 백그라운드에서 돌아왔을 때 멈춘 채 남은 등장·전환 애니메이션을 끝 상태로 보낸다 (무한 반복은 그대로) */
export function finishStuckAnimations(): number {
  if (typeof document === "undefined" || !document.getAnimations) return 0;
  let n = 0;
  for (const a of document.getAnimations()) {
    const t = a.effect?.getComputedTiming();
    if (t && t.endTime !== Infinity && a.playState !== "finished") { try { a.finish(); n += 1; } catch { /* 무한·취소된 애니메이션 */ } }
  }
  return n;
}

/** 4.13.0 M-07: 토스트는 키프레임 대신 전환. 붙은 다음 프레임에 data-mounted=true, 닫힐 때 들어온 아래쪽으로 나간다 */
function ToastItem({ t, onDismiss }: { t: Toast; onDismiss: () => void }) {
  const [mounted, setMounted] = useState(false);
  useEffect(() => { const r = requestAnimationFrame(() => setMounted(true)); return () => cancelAnimationFrame(r); }, []);
  return (
    <div role="status" onClick={onDismiss} title="누르면 닫힙니다" data-mounted={mounted} data-leaving={!!t.leaving}
      className={`toast glass-thick relative cursor-pointer overflow-hidden rounded-lg border px-4 py-2.5 text-sm ${
        t.tone === "err" ? "border-danger-icon/40 text-danger" : "border-line-strong text-fg-strong"}`}>
      {(t.tone === "ok" || t.tone === "err") && <StatusMark shape={t.tone === "ok" ? "ok" : "stop"} className={`mr-2 inline-block align-[0.05em] ${t.tone === "ok" ? "text-accent-icon" : "text-danger-icon"}`} />}
      {t.text}
      <span className="toast-bar" style={{ ["--toast-ms" as string]: `${TOAST_MS}ms` }} />
    </div>
  );
}

export default function App() {
  const { me, can, error: authError, reload: reloadAuth } = useAuth();
  const expired = useSessionExpired();
  const [route, setRoute] = useState<Route>(() => hashToRoute(location.hash));
  const [projects, setProjects] = useState<Project[]>([]);
  const [list, setList] = useState({ ready: false, lost: "" });
  const [health, setHealth] = useState<Health | null>(null);
  const [tick, setTick] = useState(0);
  const [progress, setProgress] = useState<BusEvent[]>([]);
  const [execs, setExecs] = useState<ExecEvent[]>([]); // 1.7.0 라이브 오피스
  const [toasts, setToasts] = useState<Toast[]>([]);
  const refreshTimer = useRef<number | undefined>(undefined);
  const lastSoft = useRef(0);
  const softTimer = useRef<number | undefined>(undefined);
  const softPage = useRef(false); // 묶어 둔 알림 가운데 지금 화면을 다시 읽어야 할 것이 있는지
  const missed = useRef(false); // 숨긴 탭에서 건너뛴 새로 고침이 있는지
  const isMobile = useIsMobile();

  useEffect(() => { document.title = "이지템 선행연구팀 AX 현황"; }, []);

  const toast = useCallback((text: string, tone: Toast["tone"] = "info") => {
    const id = Date.now() + Math.random();
    if (tone === "err") haptic("warn"); // 4.47.0: 실패는 휴대폰에서 짧게 두 번 떨린다(지원 기기만)
    setToasts((t) => [...t, { id, text: clean(text), tone }]);
    window.setTimeout(() => dismissToast(id), TOAST_MS);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  // Platform 1.0.2: 사라질 때도 오른쪽으로 빠지는 짧은 퇴장 애니메이션 후 제거 (누르면 바로 닫힘)
  function dismissToast(id: number) {
    setToasts((t) => t.map((x) => (x.id === id ? { ...x, leaving: true } : x)));
    window.setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), TOAST_OUT_MS);
  }

  const mark = useRef(""); // 마지막으로 받은 목록의 시작 · 끝 · 승인 대기 · 병목
  const loadProjects = useCallback(async () => {
    try {
      const got = await api.projects();
      mark.current = listMark(got); setProjects(got); setList({ ready: true, lost: "" });
    } catch (e: any) {
      console.warn(e); setList((l) => ({ ...l, lost: l.ready ? "" : e.message })); // 보던 목록이 있으면 그대로 둔다
    }
  }, []);

  const bump = useCallback(() => {
    if (document.hidden) { missed.current = true; return; } // 4.84.0: 안 보는 탭은 다시 볼 때 한 번만 읽는다
    window.clearTimeout(refreshTimer.current);
    refreshTimer.current = window.setTimeout(() => {
      setTick((t) => t + 1);
      loadProjects();
    }, 400);
  }, [loadProjects]);

  /** 목록만 다시 읽는다. 실행의 시작 · 끝이나 승인 대기가 바뀌었으면 화면의 다른 자료도 다시 읽게 한다 */
  const refreshList = useCallback(async () => {
    const before = mark.current;
    await loadProjects();
    if (before && before !== mark.current) setTick((t) => t + 1);
  }, [loadProjects]);
  useEffect(() => {
    const back = () => {
      if (document.hidden || !missed.current) return;
      missed.current = false; softPage.current = false;
      window.clearTimeout(softTimer.current); softTimer.current = undefined; lastSoft.current = Date.now(); // 이번 한 번이 묶어 둔 것까지 대신한다
      bump();
    };
    document.addEventListener("visibilitychange", back);
    return () => document.removeEventListener("visibilitychange", back);
  }, [bump]);
  /** AI 진행 알림 묶음 하나를 처리한다: 지금 화면과 관계없는 과제의 진행이면 목록만 다시 읽는다 */
  const softRefresh = useCallback(() => {
    lastSoft.current = Date.now();
    const page = softPage.current; softPage.current = false;
    if (page || document.hidden) bump(); else void refreshList();
  }, [bump, refreshList]);

  const nameOf = useCallback((pid?: string) => projects.find((p) => p.project_id === pid)?.project_name || "과제", [projects]);

  // 1.12.0: 지금 도는 AI(엔진 · 내 AI)를 한곳에 모은다 → 사이드바 · 과제 목록 · 진행 표시가 같은 값을 쓴다
  useEffect(() => { setBusyProjects(projects.filter((p) => p.busy)); }, [projects]);

  const connected = useEventStream((e) => {
    if (e.type === "hello") return;
    if (e.type === "settings_changed") {
      window.dispatchEvent(new CustomEvent("rdax:settings", { detail: e.kind }));
      if (e.kind === "admin" || e.kind === "account") void reloadAuth();
      if (e.kind !== "ui" && e.kind !== "mail") bump();
      return;
    }
    feedAiEvent(e);
    if (e.type === "personal_ai") return; // 목록을 다시 불러올 필요 없음
    if (e.type === "copilot_proactive") { emitProactiveUpdate(e); return; } // 4.2.0 능동형 코파일럿 (본인에게만 온다 · 목록 갱신 없음)
    if (e.type === "bg_job") { // 3.2.0 내 백그라운드 AI 작업함 (본인 화면에만 온다)
      const ended = feedBgJob(e);
      if (ended) toast(`${ended.status === "done" ? "AI 작업 완료" : "AI 작업 실패"}: ${ended.title}`, ended.status === "done" ? "ok" : "err");
      return;
    }
    if (e.type === "permissions") reloadAuth();
    if (e.type === "execution") { setExecs((x) => [...x.slice(-199), e as unknown as ExecEvent]); feedExec(e as unknown as ExecEvent); }
    if (e.type === "progress" || e.type === "result" || e.type === "audit" || e.type === "bottleneck") {
      setProgress((p) => [...p.slice(-199), { ...e, created_at: e.created_at || new Date().toISOString() }]);
    }
    if (e.type === "result") {
      toast(`${nameOf(e.project_id)}: ${resultLine(e)}`, ["error", "blocked", "cancelled"].includes(e.kind ?? "") ? "err" : "ok"); // 첫 줄만. 전문은 과제 대화와 최근 AI 결과에 있다
    }
    if (e.type === "cost_limit") toast(e.message ?? "일일 비용 한도 초과", "err");
    // 3.5.0: 나에게만 온 알림 (협조 요청 차례 · AI 계획 재정리 실패 등) — 서버가 본인에게만 보낸다
    // design-lint-disable-next-line L12: 서버 문구의 머리 기호로 오류 알림을 가린다(화면 아이콘 아님)
    if (e.type === "personal_notice" && e.message) toast(e.message, String(e.message).startsWith("⚠️") ? "err" : "info");
    // 1.21: 저장 · 승인은 끝났지만 Slack 알림 전송이 실패한 경우 (스튜디오의 헌장 카드에서 알림만 재시도)
    if (e.type === "notify" && e.status === "failed") toast(`${nameOf(e.project_id)}: ${e.message ?? "Slack 전송 실패"}`, "err");
    // 1.24.0: 진행 메시지 · 실행 로그마다 목록 전체를 다시 받지 않는다 (진행 표시는 이벤트로 바로 갱신, 목록은 5초에 한 번)
    const kind = refreshKind(e.type);
    if (kind === "none") return;
    if (kind === "soft") {
      if (document.hidden) { missed.current = true; return; }
      if (refreshScope(e.type, e.project_id, route.page === "project" ? route.id : "") === "page") softPage.current = true;
      const wait = lastSoft.current + SOFT_REFRESH_MS - Date.now();
      if (wait > 0) { // 창 안에서는 끝에 한 번만 (마지막 변화도 놓치지 않게)
        if (!softTimer.current) softTimer.current = window.setTimeout(() => { softTimer.current = undefined; softRefresh(); }, wait);
        return;
      }
      softRefresh();
      return;
    }
    bump();
  }, () => {
    api.health().then(setHealth).catch(() => undefined);
    bump();
    void reloadMyJobs(); // 4.80.0: 끊긴 동안 끝난 작업도 어느 화면에서든 작업함 · 오른쪽 「내 작업」에 보인다
  });

  // v0.91: 폰 화면을 다시 켜거나 다른 앱에서 돌아오면 과제 · AI 작업 · 병목을 소리 없이 다시 불러온다 (세션 만료도 여기서 감지)
  useMobileReconnect(() => {
    api.health().then(setHealth).catch(() => undefined);
    bump();
    void reloadMyJobs();
    finishStuckAnimations();
  });

  useEffect(() => {
    loadProjects();
    api.health().then(setHealth).catch(() => setHealth(null));
  }, [loadProjects]);
  usePoll(refreshList, connected ? LIST_POLL_MS.live : LIST_POLL_MS.lost);

  // 4.84.0 (ADR 084): 첫 목록이 뜬 뒤 자주 가는 화면부터 한가할 때 받아 둔다. 크고 드문 화면(기준 관리 · 라이브 오피스)은 손이 닿을 때만
  useEffect(() => warmOnIntent((hash) => FILES[hashToRoute(hash).page]), []);
  useEffect(() => {
    if (!list.ready) return;
    return warmPages([ProjectWorkspace, UrgentTasksPage, ...(can("view_milestones_meetings") ? [ScheduleCalendarPage] : []),
      ...(can("view_artifacts") ? [ResearchDbPage] : []), MySettingsPage, MyAiConnectionPage, ...(can("view_team_pulse") ? [HistoryPage] : [])]);
  }, [list.ready]); // eslint-disable-line react-hooks/exhaustive-deps

  // 4.19.0 5장: 같은 화면을 다시 눌러도 조회 · 스크롤을 건드리지 않는다. 새 화면은 맨 위 제목, 뒤로 가면 떠났던 행과 스크롤로
  const here = useRef(routeToHash(route));
  const go = useCallback((r: Route, replace = false) => {
    const h = routeToHash(r);
    if (here.current === h) return;
    here.current = h;
    pushNav(h, replace);
    setRoute(r);
    settle("push");
  }, []);
  useEffect(() => initNav(), []);
  useEffect(() => {
    const onHash = (e: HashChangeEvent) => {
      const how = arriveNav(e.oldURL);
      const r = hashToRoute(location.hash);
      const h = routeToHash(r);
      if (!how || here.current === h) return; // 같은 화면 안의 표시(?collab=)는 그 화면이 스스로 처리한다
      here.current = h;
      setRoute(r);
      settle(how);
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  // 권한이 없는 메뉴로 들어오면 현황 홈으로
  const isLead = can("manage_rules") || can("manage_users_permissions");
  useEffect(() => {
    if (!me) return;
    if (route.page === "projects" && !isMobile) { go({ page: "home" }, true); return; }
    if ((route.page === "improve" && !isLead) || (route.page === "research" && !can("view_artifacts"))
      || (route.page === "history" && !can("view_team_pulse"))
      || (route.page === "lead" && !canLeadDesk(me, can))
      || (route.page === "calendar" && !can("view_milestones_meetings"))) go({ page: "home" }, true);
  }, [me, route, isLead, can, go, isMobile]);
  useEffect(() => { if (me) { loadProjects(); setTick((t) => t + 1); } }, [me?.role, me?.preview, me?.permissions, loadProjects]); // eslint-disable-line react-hooks/exhaustive-deps
  // 4.80.0 (5.0 작업 단위 11, ADR 080): 작업함은 홈에서만 읽지 않는다. 계정이 정해지면 어느 화면에서 시작해도 읽는다
  //  계정이 바뀌면 앞 사람의 작업 줄을 먼저 비운다(ADR 078 · 같은 PC 사용자 전환)
  useEffect(() => { setBgJobs([]); clearExecs(); if (me?.active) void reloadMyJobs(); }, [me?.email, me?.active]); // eslint-disable-line react-hooks/exhaustive-deps

  useTeamNowFeed(route.page === "project" ? route.id : "", !!me?.active); // 4.29.0 지금 누가 접속해 무엇을 보는지
  useRolloutFeed(me?.active ? me.email || "" : ""); // 4.91.0 운영 전환 상태 · 화면 세대 (ADR 095)

  const project = route.page === "project" ? projects.find((p) => p.project_id === route.id) : undefined;
  const open = (projectId: string) => go({ page: "project", id: projectId });

  return (
    <ProjectsProvider projects={projects} {...list} reload={loadProjects}>
    <UndoProvider onError={(m) => toast(m, "err")} onDone={bump}>
    <AppShell route={route} go={go} projects={projects} connected={connected} health={health} toast={toast} onChanged={bump}>
      {authError && !expired && ( // 로그인 만료는 위 띠가 이미 알린다
        <div role="alert" className="load-note"><Word tone="warn" shape="warn">계정을 확인하지 못했습니다</Word><span>{authError}</span>
          <button type="button" className="btn-ghost" onClick={() => void reloadAuth()}>다시 확인</button></div>
      )}
      {list.lost && !authError && !expired && (
        <div role="alert" className="load-note"><Word tone="warn" shape="warn">과제 목록을 불러오지 못했습니다</Word><span>{list.lost}</span><Retry go={loadProjects} /></div>
      )}
      <PageEnter k={route.page === "project" ? `p/${route.id}` : route.page}>
      <BeamSlotProvider>
      <PageBoundary page={route.page === "project" ? `p/${route.id}` : route.page}>
      <Suspense fallback={<div className="page-wait" role="status" data-page-loading>화면을 불러오는 중입니다.</div>}>
      {(route.page === "home" || (route.page === "projects" && isMobile)) && (
        <StatusHome projects={projects} tick={tick} progress={progress} execs={execs} onOpen={open} toast={toast} reload={loadProjects}
          mobileView={route.page === "projects" ? "projects" : "today"}
          onMobileView={(v) => go(v === "urgent" ? { page: "urgent" } : v === "projects" ? { page: "projects" } : { page: "home" })} />
      )}
      {route.page === "urgent" && <UrgentTasksPage tick={tick} toast={toast} onChanged={bump} />}
      {route.page === "calendar" && <ScheduleCalendarPage projects={projects} tick={tick} onOpen={open} toast={toast} />}
      {route.page === "research" && <ResearchDbPage projects={projects} tick={tick} onOpen={open} toast={toast} />}
      {route.page === "models" && <MyAiConnectionPage toast={toast} />}
      {route.page === "rooms" && <MyRoomsPage roomId={route.id} go={(id) => go({ page: "rooms", id })} toast={toast} openModels={() => go({ page: "models" })} />}
      {route.page === "more" && <MorePage go={go} connected={connected} health={health} />}
      {route.page === "settings" && <MySettingsPage toast={toast} go={go} />}
      {route.page === "history" && <HistoryPage by={route.by} go={go} tick={tick} />}
      {route.page === "lead" && <LeadDeskPage tick={tick} toast={toast} />}
      {route.page === "office" && <LiveOfficePage execs={execs} projects={projects} tick={tick} onOpen={open} toast={toast} />}
      {route.page === "improve" && <PipelineImprovePage projects={projects} tick={tick} toast={toast} reloadProjects={loadProjects} />}
      {route.page === "project" && (
        <ProjectWorkspace key={route.id} projectId={route.id} project={project} tick={tick} progress={progress}
          toast={toast} reload={loadProjects} />
      )}
      </Suspense>
      </PageBoundary>
      </BeamSlotProvider>
      </PageEnter>

      {/* 3.0.0: 전역 AI 코파일럿 (1.24.0 플로팅 비서 대체). 데스크톱 · 모바일 공통, 모바일에서는 유일한 AI 진입점이다 */}
      <CardBoundary name="AX 코파일럿" k={routeToHash(route)} quiet>
      <Suspense fallback={null}>
        <GlobalCopilot route={route} nameOf={nameOf} tick={tick} onOpenProject={open} onGo={go} onRefresh={bump} toast={toast} />
      </Suspense>
      </CardBoundary>

      <div className="notes fixed inset-x-3 z-toast flex flex-col gap-2 max-md:!bottom-[calc(var(--tabbar-h)+0.75rem)] md:inset-x-auto md:bottom-4 md:right-4 md:w-96">
        {toasts.map((t) => <ToastItem key={t.id} t={t} onDismiss={() => dismissToast(t.id)} />)}
      </div>
    </AppShell>
    <AskHost />
    </UndoProvider>
    </ProjectsProvider>
  );
}

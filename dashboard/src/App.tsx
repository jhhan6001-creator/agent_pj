// v0.85 이지템 선행연구팀 AX — 현황 홈(드릴다운 인스펙터) · 일정·병목 달력 · 과제 워크스페이스 · 리서치·근거 DB · 지식·기준 관리 · 내 AI 연결
import { useCallback, useEffect, useRef, useState } from "react";
import { api, useEventStream, type BusEvent, type Health, type Project } from "./api/client";
import AppShell, { hashToRoute, routeToHash, type Route } from "./layouts/AppShell";
import StatusHome from "./pages/StatusHome";
import ProjectWorkspace from "./pages/ProjectWorkspace";
import ResearchDbPage from "./pages/ResearchDbPage";
import PipelineImprovePage from "./pages/PipelineImprovePage";
import MyAiConnectionPage from "./pages/MyAiConnectionPage";
import ScheduleCalendarPage from "./pages/ScheduleCalendarPage";
import { clean } from "./components/ui";
import { useAuth } from "./context/AuthContext";

export interface Toast { id: number; text: string; tone: "info" | "ok" | "err" }

export default function App() {
  const { me, can, error: authError, reload: reloadAuth } = useAuth();
  const [route, setRoute] = useState<Route>(() => hashToRoute(location.hash));
  const [projects, setProjects] = useState<Project[]>([]);
  const [health, setHealth] = useState<Health | null>(null);
  const [tick, setTick] = useState(0);
  const [progress, setProgress] = useState<BusEvent[]>([]);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const refreshTimer = useRef<number | undefined>(undefined);

  useEffect(() => { document.title = "이지템 선행연구팀 AX 현황"; }, []);

  const toast = useCallback((text: string, tone: Toast["tone"] = "info") => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t, { id, text: clean(text), tone }]);
    window.setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 6000);
  }, []);

  const loadProjects = useCallback(async () => {
    try {
      setProjects(await api.projects());
    } catch (e) {
      console.warn(e);
    }
  }, []);

  const bump = useCallback(() => {
    window.clearTimeout(refreshTimer.current);
    refreshTimer.current = window.setTimeout(() => {
      setTick((t) => t + 1);
      loadProjects();
    }, 400);
  }, [loadProjects]);

  const nameOf = useCallback((pid?: string) => projects.find((p) => p.project_id === pid)?.project_name || "과제", [projects]);

  const connected = useEventStream((e) => {
    if (e.type === "hello") return;
    if (e.type === "permissions") reloadAuth();
    if (e.type === "progress" || e.type === "result" || e.type === "audit" || e.type === "bottleneck") {
      setProgress((p) => [...p.slice(-199), { ...e, created_at: e.created_at || new Date().toISOString() }]);
    }
    if (e.type === "result") {
      toast(`${nameOf(e.project_id)}: ${e.message ?? ""}`, ["error", "blocked", "cancelled"].includes(e.kind ?? "") ? "err" : "ok");
    }
    if (e.type === "cost_limit") toast(e.message ?? "일일 비용 한도 초과", "err");
    bump();
  }, () => {
    api.health().then(setHealth).catch(() => undefined);
    bump();
  });

  useEffect(() => {
    loadProjects();
    api.health().then(setHealth).catch(() => setHealth(null));
    const t = window.setInterval(loadProjects, 15000);
    return () => window.clearInterval(t);
  }, [loadProjects]);

  const go = useCallback((r: Route) => {
    setRoute(r);
    const h = routeToHash(r);
    if (location.hash.slice(1) !== h) location.hash = h;
    window.scrollTo(0, 0);
  }, []);
  useEffect(() => {
    const onHash = () => setRoute(hashToRoute(location.hash));
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  // 권한이 없는 메뉴로 들어오면 현황 홈으로
  const isLead = can("manage_rules") || can("manage_users_permissions");
  useEffect(() => {
    if (!me) return;
    if ((route.page === "improve" && !isLead) || (route.page === "research" && !can("view_artifacts"))
      || (route.page === "calendar" && !can("view_milestones_meetings"))) go({ page: "home" });
  }, [me, route, isLead, can, go]);
  useEffect(() => { if (me) { loadProjects(); setTick((t) => t + 1); } }, [me?.role, me?.preview, me?.permissions, loadProjects]); // eslint-disable-line react-hooks/exhaustive-deps

  const project = route.page === "project" ? projects.find((p) => p.project_id === route.id) : undefined;
  const open = (projectId: string) => go({ page: "project", id: projectId });

  return (
    <AppShell route={route} go={go} projects={projects} connected={connected} health={health}>
      {authError && <div className="mb-4 rounded-sm border border-rose-900/70 px-4 py-2 text-sm text-rose-300">{authError}</div>}
      {me && !me.active && <div className="mb-4 rounded-sm border border-rose-900/70 px-4 py-2 text-sm text-rose-300">비활성화된 계정입니다. 팀장에게 문의하세요.</div>}
      {route.page === "home" && <StatusHome projects={projects} tick={tick} progress={progress} onOpen={open} toast={toast} reload={loadProjects} />}
      {route.page === "calendar" && <ScheduleCalendarPage projects={projects} tick={tick} onOpen={open} toast={toast} />}
      {route.page === "research" && <ResearchDbPage projects={projects} tick={tick} onOpen={open} toast={toast} />}
      {route.page === "models" && <MyAiConnectionPage toast={toast} />}
      {route.page === "improve" && <PipelineImprovePage projects={projects} tick={tick} toast={toast} reloadProjects={loadProjects} />}
      {route.page === "project" && (
        <ProjectWorkspace key={route.id} projectId={route.id} project={project} tick={tick} progress={progress}
          toast={toast} reload={loadProjects} />
      )}

      <div className="fixed bottom-4 right-4 z-50 flex w-96 flex-col gap-2">
        {toasts.map((t) => (
          <div key={t.id}
            className={`rounded-sm border bg-ink-850 px-4 py-2.5 text-sm shadow-lg ${
              t.tone === "err" ? "border-rose-900/80 text-rose-200" : "border-line-strong text-zinc-100"}`}>
            {t.text}
          </div>
        ))}
      </div>
    </AppShell>
  );
}

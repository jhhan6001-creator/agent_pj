import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Activity, Brain, FileStack, LayoutDashboard, Radio, Workflow } from "lucide-react";
import { api, useEventStream, type BusEvent, type Health, type Me, type Project } from "./api/client";
import MissionOverview from "./pages/MissionOverview";
import LivePipeline from "./pages/LivePipeline";
import ArtifactStudio from "./pages/ArtifactStudio";
import BrainAndCost from "./pages/BrainAndCost";
import { SignalBadge } from "./components/ui";

type Tab = "overview" | "pipeline" | "studio" | "brain";
const TABS: { id: Tab; label: string; icon: typeof LayoutDashboard }[] = [
  { id: "overview", label: "전 과제 관제판", icon: LayoutDashboard },
  { id: "pipeline", label: "실시간 에이전트 흐름도", icon: Workflow },
  { id: "studio", label: "스펙·산출물 스튜디오", icon: FileStack },
  { id: "brain", label: "AX 두뇌 & 비용", icon: Brain },
];

export interface Toast { id: number; text: string; tone: "info" | "ok" | "err" }

export default function App() {
  const [tab, setTab] = useState<Tab>(() => (location.hash.slice(1) as Tab) || "overview");
  const [projects, setProjects] = useState<Project[]>([]);
  const [selected, setSelected] = useState<string>(() => localStorage.getItem("rdax.project") || "");
  const [health, setHealth] = useState<Health | null>(null);
  const [me, setMe] = useState<Me | null>(null);
  const [tick, setTick] = useState(0);
  const [progress, setProgress] = useState<BusEvent[]>([]);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const refreshTimer = useRef<number | undefined>(undefined);

  const toast = useCallback((text: string, tone: Toast["tone"] = "info") => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t, { id, text, tone }]);
    window.setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 6000);
  }, []);

  const loadProjects = useCallback(async () => {
    try {
      const ps = await api.projects();
      setProjects(ps);
      setSelected((cur) => cur || ps[0]?.project_id || "");
    } catch (e) {
      console.warn(e);
    }
  }, []);

  // 이벤트가 몰려도 0.4초에 한 번만 새로고침
  const bump = useCallback(() => {
    window.clearTimeout(refreshTimer.current);
    refreshTimer.current = window.setTimeout(() => {
      setTick((t) => t + 1);
      loadProjects();
    }, 400);
  }, [loadProjects]);

  const connected = useEventStream((e) => {
    if (e.type === "hello") return;
    if (e.type === "progress" || e.type === "result" || e.type === "audit") {
      setProgress((p) => [...p.slice(-199), { ...e, created_at: e.created_at || new Date().toISOString() }]);
    }
    if (e.type === "result") {
      toast(`${e.project_id ?? ""}: ${e.message ?? ""}`, e.kind === "error" ? "err" : "ok");
    }
    bump();
  }, () => {
    // 재연결되면 놓친 상태를 다시 불러온다
    api.health().then(setHealth).catch(() => undefined);
    bump();
  });

  useEffect(() => {
    loadProjects();
    api.health().then(setHealth).catch(() => setHealth(null));
    api.me().then(setMe).catch(() => setMe(null));
    const t = window.setInterval(loadProjects, 15000);
    return () => window.clearInterval(t);
  }, [loadProjects]);

  useEffect(() => {
    if (location.hash.slice(1) !== tab) location.hash = tab;
  }, [tab]);
  useEffect(() => {
    const onHash = () => {
      const h = location.hash.slice(1) as Tab;
      if (TABS.some((t) => t.id === h)) setTab(h);
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  useEffect(() => {
    if (selected) localStorage.setItem("rdax.project", selected);
  }, [selected]);

  const current = useMemo(() => projects.find((p) => p.project_id === selected), [projects, selected]);
  const open = (projectId: string, to: Tab = "pipeline") => {
    setSelected(projectId);
    setTab(to);
  };

  return (
    <div className="flex min-h-full flex-col">
      <header className="sticky top-0 z-20 border-b border-slate-800 bg-slate-950/90 backdrop-blur">
        <div className="flex flex-wrap items-center gap-4 px-5 py-3">
          <div className="flex items-center gap-2">
            <Radio className="h-5 w-5 text-sky-400" />
            <div>
              <div className="text-sm font-bold tracking-wide text-slate-100">RD-AX 지휘통제실</div>
              <div className="text-[11px] text-slate-500">뷰티디바이스 선행연구팀 · v0.5</div>
            </div>
          </div>
          <nav className="flex flex-wrap gap-1">
            {TABS.map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                onClick={() => setTab(id)}
                className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm transition ${
                  tab === id ? "bg-sky-600/20 text-sky-200 ring-1 ring-sky-600/50" : "text-slate-400 hover:bg-slate-800 hover:text-slate-200"
                }`}
              >
                <Icon className="h-4 w-4" />
                {label}
              </button>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3">
            <select className="input w-64" value={selected} onChange={(e) => setSelected(e.target.value)}>
              {projects.length === 0 && <option value="">(과제 없음)</option>}
              {projects.map((p) => (
                <option key={p.project_id} value={p.project_id}>
                  {p.project_name} ({p.project_id})
                </option>
              ))}
            </select>
            {current && <SignalBadge signal={current.signal} />}
            <span
              className={`flex items-center gap-1.5 text-xs ${connected ? "text-emerald-400" : "text-rose-400"}`}
              title="실시간 WebSocket 연결 상태"
            >
              <Activity className="h-3.5 w-3.5" />
              {connected ? "실시간" : "재연결 중"}
            </span>
            {me?.email && !me.local && (
              <span className="hidden text-xs text-slate-400 lg:inline" title="Cloudflare Access 로그인 계정">
                👤 {me.email}
              </span>
            )}
            {health && (
              <span className="hidden text-xs text-slate-500 xl:inline">
                {health.mock ? "모의 LLM · " : ""}Slack {health.slack ? "연결" : "꺼짐"} · MCP {health.mcp_transport}
              </span>
            )}
          </div>
        </div>
      </header>

      <main className="flex-1 p-5">
        {tab === "overview" && (
          <MissionOverview projects={projects} progress={progress} tick={tick} onOpen={open} toast={toast} reload={loadProjects} />
        )}
        {tab === "pipeline" && <LivePipeline projectId={selected} project={current} tick={tick} progress={progress} toast={toast} />}
        {tab === "studio" && <ArtifactStudio projectId={selected} project={current} tick={tick} toast={toast} />}
        {tab === "brain" && <BrainAndCost tick={tick} toast={toast} projects={projects} />}
      </main>

      <div className="fixed bottom-4 right-4 z-50 flex w-96 flex-col gap-2">
        {toasts.map((t) => (
          <div
            key={t.id}
            className={`rounded-lg border px-4 py-2.5 text-sm shadow-lg ${
              t.tone === "err"
                ? "border-rose-600 bg-rose-950 text-rose-100"
                : t.tone === "ok"
                  ? "border-emerald-600 bg-emerald-950 text-emerald-100"
                  : "border-slate-600 bg-slate-900 text-slate-100"
            }`}
          >
            {t.text}
          </div>
        ))}
      </div>
    </div>
  );
}

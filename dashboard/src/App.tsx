import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Activity, Brain, FileStack, Home, LayoutDashboard, Library, Lock, Radio, Workflow } from "lucide-react";
import { api, useEventStream, type BusEvent, type Health, type Perm, type Project } from "./api/client";
import OperationsHome from "./pages/OperationsHome";
import MissionOverview from "./pages/MissionOverview";
import LivePipeline from "./pages/LivePipeline";
import ArtifactStudio from "./pages/ArtifactStudio";
import ArtifactLibrary from "./pages/ArtifactLibrary";
import BrainAndCost from "./pages/BrainAndCost";
import AdminConsole from "./pages/AdminConsole";
import { SignalBadge } from "./components/ui";
import { useAuth } from "./context/AuthContext";

type Tab = "home" | "overview" | "pipeline" | "studio" | "library" | "brain" | "admin";
// any: 이 중 하나라도 있으면 탭 표시
const TABS: { id: Tab; label: string; icon: typeof LayoutDashboard; any?: Perm[] }[] = [
  { id: "home", label: "운영 홈", icon: Home },
  { id: "overview", label: "전 과제 관제판", icon: LayoutDashboard },
  { id: "pipeline", label: "에이전트 흐름도", icon: Workflow },
  { id: "studio", label: "스펙·산출물 스튜디오", icon: FileStack, any: ["view_artifacts"] },
  { id: "library", label: "산출물 라이브러리", icon: Library, any: ["view_artifacts"] },
  { id: "brain", label: "AX 두뇌", icon: Brain },
  { id: "admin", label: "관리자 모드", icon: Lock, any: ["manage_users_permissions", "view_rag_map", "view_api_costs"] },
];

export interface Toast { id: number; text: string; tone: "info" | "ok" | "err" }

export default function App() {
  const { me, can, error: authError, reload: reloadAuth, setPreview } = useAuth();
  const [tab, setTab] = useState<Tab>(() => (location.hash.slice(1) as Tab) || "home");
  const [projects, setProjects] = useState<Project[]>([]);
  const [selected, setSelected] = useState<string>(() => localStorage.getItem("rdax.project") || "");
  const [health, setHealth] = useState<Health | null>(null);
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
    if (e.type === "permissions") reloadAuth();
    if (e.type === "progress" || e.type === "result" || e.type === "audit") {
      setProgress((p) => [...p.slice(-199), { ...e, created_at: e.created_at || new Date().toISOString() }]);
    }
    if (e.type === "result") {
      toast(`${e.project_id ?? ""}: ${e.message ?? ""}`, ["error", "blocked", "cancelled"].includes(e.kind ?? "") ? "err" : "ok");
    }
    if (e.type === "cost_limit") toast(`⛔ ${e.message ?? "일일 비용 한도 초과"}`, "err");
    bump();
  }, () => {
    // 재연결되면 놓친 상태를 다시 불러온다
    api.health().then(setHealth).catch(() => undefined);
    bump();
  });

  useEffect(() => {
    loadProjects();
    api.health().then(setHealth).catch(() => setHealth(null));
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
  const tabs = TABS.filter((t) => !t.any || t.any.some((p) => can(p)));
  // 권한이 바뀌어 지금 탭이 사라지면 운영 홈으로
  useEffect(() => {
    if (me && !tabs.some((t) => t.id === tab)) setTab("home");
  }, [me, tab, tabs]);
  // 역할이 바뀌면(미리보기·권한 변경) 과제 목록과 화면을 다시 불러온다
  useEffect(() => { if (me) { loadProjects(); setTick((t) => t + 1); } }, [me?.role, me?.preview, me?.permissions, loadProjects]); // eslint-disable-line react-hooks/exhaustive-deps
  // 선택한 과제가 목록에서 사라지면(비공개 전환 등) 첫 과제로
  useEffect(() => {
    if (projects.length && !projects.some((p) => p.project_id === selected)) setSelected(projects[0].project_id);
  }, [projects, selected]);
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
              <div className="text-[11px] text-slate-500">뷰티디바이스 선행연구팀 · v0.62</div>
            </div>
          </div>
          <nav className="flex flex-wrap gap-1">
            {tabs.map(({ id, label, icon: Icon }) => (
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
              className={`flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs ${
                connected ? "border-emerald-700/60 bg-emerald-950/40 text-emerald-300" : "border-amber-700/60 bg-amber-950/40 text-amber-300"}`}
              title="실시간 WebSocket 연결 상태 (끊기면 자동으로 다시 연결합니다)"
            >
              <Activity className="h-3.5 w-3.5" />
              {connected ? "🟢 실시간 연결됨" : "🟡 재연결 중..."}
            </span>
            {me?.local && (
              <label className="flex items-center gap-1 rounded-lg border border-dashed border-slate-600 px-2 py-0.5 text-[11px] text-slate-400"
                title="이 PC(127.0.0.1)에서 접속할 때만 보입니다. Cloudflare 외부 접속에서는 자동으로 숨겨집니다.">
                개발용 뷰
                <select className="bg-transparent text-slate-200 outline-none" value={me.preview ? me.role : "lead"}
                  onChange={(e) => setPreview(e.target.value === "lead" ? null : e.target.value)}>
                  <option value="lead">팀장(lead)</option>
                  <option value="member">팀원(member)</option>
                </select>
              </label>
            )}
            {me && (
              <span className="hidden items-center gap-1.5 text-xs text-slate-400 lg:flex" title={me.local ? "이 PC 에서 직접 접속" : "Cloudflare Access 로그인 계정"}>
                👤 {me.local ? "이 PC" : me.email}
                <span className={`rounded px-1.5 py-0.5 text-[11px] ${me.role === "lead" ? "bg-amber-900/60 text-amber-200" : "bg-slate-800 text-slate-300"}`}>
                  {me.role === "lead" ? "팀장" : me.role === "member" ? "팀원" : me.role}
                </span>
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

      {me?.preview && (
        <div className="flex items-center gap-3 border-b border-amber-700/50 bg-amber-950/60 px-5 py-2 text-sm text-amber-100">
          👀 '{me.role}' 권한 화면 미리보기 중입니다. 숨겨진 메뉴·버튼이 실제 팀원 화면과 같습니다.
          <button className="btn-ghost py-0.5 text-xs" onClick={() => setPreview(null)}>미리보기 끝내기</button>
        </div>
      )}
      {authError && <div className="border-b border-rose-800 bg-rose-950/60 px-5 py-2 text-sm text-rose-200">{authError}</div>}
      {me && !me.active && <div className="border-b border-rose-800 bg-rose-950/60 px-5 py-2 text-sm text-rose-200">비활성화된 계정입니다. 팀장에게 문의하세요.</div>}

      <main className="flex-1 p-5">
        {tab === "home" && (
          <OperationsHome projects={projects} selected={selected} setSelected={setSelected} tick={tick} onOpen={open} toast={toast} />
        )}
        {tab === "library" && <ArtifactLibrary projects={projects} tick={tick} toast={toast} />}
        {tab === "admin" && <AdminConsole tick={tick} projects={projects} toast={toast} reloadProjects={loadProjects} />}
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

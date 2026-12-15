import SeoulClock from "../components/SeoulClock";
// v0.91: 768px 미만이면 MobileAppShell(슬림 상단 헤더 + 하단 4탭 바 + 과제 전환 시트 + 빠른 입력 FAB)로 자동 분기
// v0.85 좌측 사이드바(16rem) — "이지템 선행연구팀 AX" · 1px 헤어라인 분할 · 현황 홈/내 AI 연결은 전체 폭(bleed)
// 메뉴: 현황 홈 · 일정 및 달력 · 리서치·근거 DB · 지식·기준 관리(팀장) · 내 AI 연결 / 정식 과제 · 아이디어방 목록
// 하단: 내 AI 워커 상태 · 실시간 연결 · 글자 크기 [기본 | 크게] · 사용자 · 팀원 뷰 미리보기
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { CalendarDays, Database, Home, Lock, Plug, Sparkles } from "lucide-react";
import { api, type ConnectStatus, type Health, type MyWorker, type Project } from "../api/client";
import { ProviderMark } from "../components/ProviderMark";
import { useAuth } from "../context/AuthContext";
import { useIsMobile } from "../hooks/useIsMobile";
import { SessionExpiredBanner } from "../components/SessionExpiredBanner";
import MobileAppShell from "./MobileAppShell";
import { BottleneckMark } from "../components/Glyphs";
import { AiDock, ProjectAiMark } from "../components/AiSignals";

export type Route = { page: "home" } | { page: "calendar" } | { page: "research" } | { page: "improve" } | { page: "models" }
  | { page: "more" } | { page: "project"; id: string };

export const routeToHash = (r: Route) => (r.page === "project" ? `p/${encodeURIComponent(r.id)}` : r.page);
export const hashToRoute = (h: string): Route => {
  const v = h.replace(/^#/, "");
  if (v.startsWith("p/")) return { page: "project", id: decodeURIComponent(v.slice(2)) };
  if (v.startsWith("research")) return { page: "research" };
  if (v === "calendar" || v === "improve" || v === "models" || v === "more") return { page: v };
  return { page: "home" };
};

const FONT_KEY = "rdax.fontSize";
export function useFontSize(): [string, (v: string) => void] {
  const [size, setSize] = useState(() => { try { return localStorage.getItem(FONT_KEY) || "base"; } catch { return "base"; } });
  useEffect(() => {
    if (size === "large") document.documentElement.dataset.font = "large"; else delete document.documentElement.dataset.font;
    try { localStorage.setItem(FONT_KEY, size); } catch { /* ignore */ }
  }, [size]);
  return [size, setSize];
}

export function WorkerStatus({ go }: { go: () => void }) {
  const [w, setW] = useState<MyWorker | null>(null);
  const [pc, setPc] = useState<ConnectStatus | null>(null);
  useEffect(() => {
    const load = () => {
      api.myWorker().then(setW).catch(() => setW(null));
      api.connectStatus().then(setPc).catch(() => setPc(null));
    };
    load();
    const t = window.setInterval(load, 20000);
    return () => window.clearInterval(t);
  }, []);
  if (!w) return null;
  // 1.8.0: 내 PC(Connect)를 쓰면 그 PC 상태와 GPT·Claude 응답 확인 결과를, 아니면 서버 구독 · 레거시 워커 상태를 보여 준다
  const selected = pc?.devices.find((d) => d.id === pc.route);
  const pcOn = !!selected?.online;
  const hostedLabel = w.hosted?.active_label;
  const expired = (w.hosted?.expired ?? []).length > 0;
  const on = pcOn || !!hostedLabel || w.online;
  const text = pcOn ? `내 AI 연결됨 (내 PC)`
    : selected ? "내 PC 꺼짐 · Connect 확인"
    : hostedLabel ? `내 AI 연결됨 (${hostedLabel} 구독)`
    : w.online ? `내 AI 연결됨 (PC 워커 · ${w.active_label || "구독"})`
      : expired ? "내 AI 로그인 만료 · 재연결" : "내 AI 미연결";
  const marks = pcOn ? (["codex", "claude"] as const).filter((k) => k === "codex" ? pc!.codex_allowed : pc!.claude_allowed)
    : hostedLabel ? [w.hosted?.active_engine || ""] : [];
  const checkTitle = (k: string) => {
    const c = pc?.checks?.[k as "codex" | "claude"];
    const name = k === "claude" ? "Claude" : "GPT";
    return !c ? `${name} · 응답 확인 전` : c.ok ? `${name} · 답변 확인됨` : `${name} · ${c.detail}`;
  };
  return (
    <button onClick={go} title="내 AI 연결 열기"
      className={`flex w-full items-center gap-2 rounded-sm px-1 py-1 text-left text-sm hover:bg-ink-850 ${on ? "text-emerald-400" : expired ? "text-amber-300" : "text-zinc-400"}`}>
      <span className={`h-2 w-2 shrink-0 rounded-full ${on ? "bg-emerald-500" : expired || selected ? "bg-amber-500" : "border border-zinc-500"}`} />
      <span className="truncate">{text}</span>
      {marks.length > 0 && <span className="ml-auto inline-flex shrink-0 items-center gap-1">
        {marks.map((k) => <span key={k} className={`relative ${pcOn && !pc?.checks?.[k as "codex" | "claude"]?.ok ? "opacity-50" : ""}`}>
          <ProviderMark provider={k} size={16} title={pcOn ? checkTitle(k) : undefined} /></span>)}
      </span>}
    </button>
  );
}


function ProjectRow({ p, active, onClick, hollow = false }: { p: Project; active: boolean; onClick: () => void; hollow?: boolean }) {
  return (
    <button onClick={onClick} title={p.channel_name || p.project_name}
      className={`flex w-full items-center gap-2 rounded-sm px-2 py-1.5 text-left text-sm transition-colors duration-150 ${
        active ? "bg-ink-800 text-zinc-100" : "text-zinc-400 hover:bg-ink-850 hover:text-zinc-200"}`}>
      <ProjectAiMark p={p} hollow={hollow} />
      <span className="min-w-0 flex-1 truncate">{p.project_name}</span>
      {!!p.bottleneck_count && <BottleneckMark red={p.bottleneck_alert === "red"} title={p.bottleneck_tag} />}
      {p.project_code && <span className="num shrink-0 text-xs text-zinc-400">{p.project_code.replace(/^[A-Z]+-\d{2,4}-/, "")}</span>}
    </button>
  );
}

export interface ShellProps {
  route: Route; go: (r: Route) => void; projects: Project[]; connected: boolean; health: Health | null; children: ReactNode;
  /** v0.91 모바일 빠른 입력(FAB) 결과 알림 · 목록 새로고침 */
  toast?: (t: string, tone?: "info" | "ok" | "err") => void; onChanged?: () => void;
}

export default function AppShell(props: ShellProps) {
  const mobile = useIsMobile();
  return mobile ? <MobileAppShell {...props} /> : <DesktopShell {...props} />;
}

function DesktopShell({ route, go, projects, connected, health, children }: ShellProps) {
  const { me, can, setPreview } = useAuth();
  const isLead = can("manage_rules") || can("manage_users_permissions");
  const active = projects.filter((p) => (p.lifecycle_stage ?? "ACTIVE") === "ACTIVE");
  const incubating = projects.filter((p) => p.lifecycle_stage === "IDEA"); // v0.8 아이디어방
  const [font, setFont] = useFontSize();
  const menu: { r: Route; label: string; icon: typeof Home; show: boolean; lock?: boolean }[] = [
    { r: { page: "home" }, label: "현황 홈", icon: Home, show: true },
    { r: { page: "calendar" }, label: "일정 및 달력", icon: CalendarDays, show: can("view_milestones_meetings") },
    { r: { page: "research" }, label: "리서치 · 근거 DB", icon: Database, show: can("view_artifacts") },
    { r: { page: "improve" }, label: "지식·기준 관리", icon: Sparkles, show: isLead, lock: true },
    { r: { page: "models" }, label: "내 AI 연결", icon: Plug, show: can("use_personal_llm") },
  ];
  const bleed = route.page === "home" || route.page === "models";
  const name = me?.display_name || (me?.local ? "이 PC" : me?.email || "");
  const isOn = (r: Route) => r.page === route.page;
  const projectId = route.page === "project" ? route.id : "";
  // Platform 1.0.2: 활성 메뉴 왼쪽 2px 선이 메뉴 사이를 미끄러져 이동한다 (과제 화면에서는 숨김)
  const navRef = useRef<HTMLElement>(null);
  const [ind, setInd] = useState({ y: 0, h: 0 });
  useLayoutEffect(() => {
    const el = navRef.current?.querySelector<HTMLElement>("button[data-on]");
    setInd(el ? { y: el.offsetTop, h: el.offsetHeight } : (v) => ({ ...v, h: 0 }));
  }, [route.page, font, menu.filter((m) => m.show).length]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="min-h-app flex h-full bg-ink-950 text-zinc-200">
      <aside className="h-app sticky top-0 flex w-[16rem] max-lg:w-[13rem] shrink-0 flex-col border-r border-line bg-ink-900">
        <div className="flex min-h-[5rem] flex-col justify-center gap-1.5 px-4 py-3">
          {/* Platform 1.0.3: EASYTEM 로고(다크 배경용) + 서비스 이름 */}
          <button onClick={() => go({ page: "home" })} className="-mx-1 w-fit rounded-sm px-1" aria-label="이지템 선행연구팀 AX 현황 홈">
            <img src="/brand/easytem-logo-horizontal-darkbg.svg" alt="EASYTEM" className="h-[18px] w-auto" draggable={false} />
          </button>
          <div className="text-base font-semibold tracking-tight text-zinc-100">선행연구팀 AX</div>
          <SeoulClock />
          {health?.version && <div className="text-xs text-zinc-400" title={health.build || undefined}>
            Platform v{health.platform_version || health.version}
            {health.engine_version && <> · AX Engine v{health.engine_version}</>}
          </div>}
        </div>
        <nav ref={navRef} className="relative space-y-0.5 border-t border-line px-2 py-2">
          <span className="nav-ind" aria-hidden style={{ top: 0, height: ind.h, transform: `translateY(${ind.y}px)`, opacity: ind.h ? 1 : 0 }} />
          {menu.filter((m) => m.show).map(({ r, label, icon: Icon, lock }) => (
            <button key={label} onClick={() => go(r)} data-on={isOn(r) || undefined} aria-current={isOn(r) ? "page" : undefined}
              className={`group flex w-full items-center gap-2.5 rounded-sm px-2 py-2 text-base transition-colors duration-150 ${
                isOn(r) ? "bg-ink-800 text-zinc-100" : "text-zinc-400 hover:bg-ink-850 hover:text-zinc-200"}`}>
              <Icon className={`h-4 w-4 transition-colors duration-150 ${isOn(r) ? "text-zinc-100" : "text-zinc-400 group-hover:text-zinc-200"}`} />
              <span className="flex-1 text-left">{label}</span>
              {lock && <Lock className="h-3 w-3 text-zinc-400" />}
            </button>
          ))}
        </nav>
        <div className="min-h-0 flex-1 overflow-y-auto border-t border-line px-2 py-2">
          <div className="px-2 pb-1 pt-1 text-xs font-medium text-[#A1A1AA]">정식 과제 <span className="mono normal-case">({active.length})</span></div>
          {active.length === 0 && <div className="px-2 py-1 text-xs text-zinc-400">없음</div>}
          {active.map((p) => (
            <ProjectRow key={p.project_id} p={p} active={projectId === p.project_id} onClick={() => go({ page: "project", id: p.project_id })} />
          ))}
          <div className="px-2 pb-1 pt-4 text-xs font-medium text-[#A1A1AA]">아이디어방 <span className="mono normal-case">({incubating.length})</span></div>
          {incubating.length === 0 && <div className="px-2 py-1 text-xs text-zinc-400">없음</div>}
          {incubating.map((p) => (
            <ProjectRow key={p.project_id} p={p} hollow active={projectId === p.project_id}
              onClick={() => go({ page: "project", id: p.project_id })} />
          ))}
        </div>
        <AiDock open={(id) => go({ page: "project", id })} />
        <div className="space-y-2 border-t border-line px-4 py-3 text-sm">
          {can("use_personal_llm") && <WorkerStatus go={() => go({ page: "models" })} />}
          <div className="flex items-center gap-2" role="group" aria-label="글자 크기">
            <span className="text-zinc-400">글자 크기</span>
            <div className="ml-auto flex rounded-sm border border-line p-0.5">
              <button className={`seg px-2.5 py-0.5 text-xs ${font !== "large" ? "seg-on" : ""}`} onClick={() => setFont("base")}>기본</button>
              <button className={`seg px-2.5 py-0.5 text-xs ${font === "large" ? "seg-on" : ""}`} onClick={() => setFont("large")}>크게</button>
            </div>
          </div>
          <div className="flex items-center gap-2 text-zinc-400" title="실시간 연결 (끊기면 자동으로 다시 연결합니다)">
            <span className={`h-1.5 w-1.5 rounded-full transition-colors duration-300 ${connected ? "bg-emerald-500" : "live-dot bg-amber-500"}`} />
            {connected ? "실시간 연결됨" : "재연결 중"}
            {health?.mock && <span className="ml-auto text-zinc-400">모의 LLM</span>}
          </div>
          {me && (
            <div className="flex items-center gap-2">
              <span className="flex h-6 w-6 items-center justify-center rounded bg-ink-800 text-xs font-semibold text-zinc-300">
                {(name || "?").slice(0, 1)}
              </span>
              <div className="min-w-0 flex-1 truncate text-zinc-300">
                {name} <span className="text-zinc-400">· {me.role === "lead" ? "관리자" : me.role === "member" ? "팀원" : me.role}</span>
              </div>
            </div>
          )}
          {me?.local && (
            <button className="w-full rounded-sm border border-line px-2 py-1 text-left text-xs text-zinc-400 hover:bg-ink-850"
              title="이 PC(127.0.0.1)에서 접속할 때만 보입니다"
              onClick={() => setPreview(me.preview ? null : "member")}>
              {me.preview ? "팀원 뷰 미리보기 끝내기" : "팀원 뷰 미리보기"}
            </button>
          )}
        </div>
      </aside>
      <main className="min-w-0 flex-1">
        <SessionExpiredBanner />
        {me?.preview && (
          <div className="border-b border-line bg-ink-900 px-8 py-2 text-xs text-zinc-400">
            팀원 권한 화면을 미리 보는 중입니다. 숨겨진 메뉴와 버튼은 실제 팀원 화면과 같습니다.
          </div>
        )}
        {bleed ? children : <div className="mx-auto max-w-[1360px] px-8 py-6">{children}</div>}
      </main>
    </div>
  );
}

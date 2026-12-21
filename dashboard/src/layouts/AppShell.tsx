import SeoulClock from "../components/SeoulClock";
// v0.91: 768px 미만이면 MobileAppShell(슬림 상단 헤더 + 하단 4탭 바 + 과제 전환 시트 + 빠른 입력 FAB)로 자동 분기
// v0.85 좌측 사이드바(16rem) — "이지템 선행연구팀 AX" · 1px 헤어라인 분할 · 현황 홈/내 AI 연결은 전체 폭(bleed)
// 메뉴: 현황 홈 · 일정 및 달력 · 리서치·근거 DB · 지식·기준 관리(팀장) · 내 AI 연결 / 정식 과제 · 아이디어방 목록
// 하단: 내 AI 워커 상태 · 실시간 연결 · 글자 크기 [기본 | 크게] · 사용자 · 팀원 뷰 미리보기
import { useEffect, useState, type ReactNode } from "react";
import * as m from "motion/react-m";
import { CalendarDays, Database, Home, Lock, Plug, Sparkles, Zap, Settings } from "lucide-react";
import { api, type ConnectStatus, type Health, type MyWorker, type Project } from "../api/client";
import { ProviderMark } from "../components/ProviderMark";
import { useAuth } from "../context/AuthContext";
import { useIsMobile } from "../hooks/useIsMobile";
import { SessionExpiredBanner } from "../components/SessionExpiredBanner";
import MobileAppShell from "./MobileAppShell";
import { BottleneckMark } from "../components/Glyphs";
import { AiDock, ProjectAiMark } from "../components/AiSignals";

// 1.24.0: projects = 모바일 「과제」 탭 (데스크톱에서는 현황 홈으로 넘긴다)
export type Route = { page: "home" } | { page: "projects" } | { page: "urgent" } | { page: "calendar" } | { page: "research" } | { page: "improve" } | { page: "models" }
  | { page: "more" } | { page: "office" } | { page: "settings" } | { page: "project"; id: string };

export const routeToHash = (r: Route) => (r.page === "project" ? `p/${encodeURIComponent(r.id)}` : r.page);
export const hashToRoute = (h: string): Route => {
  const v = h.replace(/^#/, "");
  if (v.startsWith("p/")) return { page: "project", id: decodeURIComponent(v.slice(2).split("?")[0]) };
  if (v.startsWith("research")) return { page: "research" };
  if (v === "projects" || v === "urgent" || v === "calendar" || v === "improve" || v === "models" || v === "more" || v === "office" || v === "settings") return { page: v };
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
  const selected = pc?.devices.find((d) => pc.route === "@auto" ? d.online && d.version === pc.version : d.id === pc.route);
  const pcOn = !!selected?.online;
  const hostedLabel = w.hosted?.active_label;
  const expired = (w.hosted?.expired ?? []).length > 0;
  const on = pcOn || !!hostedLabel || w.online;
  const text = pcOn ? `내 AI 연결됨 (내 PC)`
    : selected ? "내 PC 꺼짐 · Connect 확인"
    : hostedLabel ? `내 AI 연결됨 (${hostedLabel} 구독)`
    : w.online ? `내 AI 연결됨 (PC 워커 · ${w.active_label || "구독"})`
      : expired ? "내 AI 로그인 만료 · 재연결" : "내 AI 미연결";
  const marks = pcOn ? (["codex", "claude", "agy"] as const).filter((k) => pc![`${k}_allowed`])
    : hostedLabel ? [w.hosted?.active_engine || ""] : [];
  const checkTitle = (k: string) => {
    const c = pc?.checks?.[k as "codex" | "claude" | "agy"];
    const name = k === "agy" ? "Gemini" : k === "claude" ? "Claude" : "GPT";
    return !c ? `${name} · 응답 확인 전` : c.ok ? `${name} · 답변 확인됨` : `${name} · ${c.detail}`;
  };
  return (
    <button onClick={go} title="내 AI 연결 열기"
      className={`flex w-full items-center gap-2 rounded-md px-1 py-1 text-left text-sm hover:bg-surface ${on ? "text-ok" : expired ? "text-warn" : "text-fg-muted"}`}>
      <span className={`h-2 w-2 shrink-0 rounded-full ${on ? "bg-ok-led" : expired || selected ? "bg-warn-led" : "border border-line-control"}`} />
      <span className="truncate">{text}</span>
      {marks.length > 0 && <span className="ml-auto inline-flex shrink-0 items-center gap-1">
        {marks.map((k) => <span key={k} className={`relative ${pcOn && !pc?.checks?.[k as "codex" | "claude" | "agy"]?.ok ? "opacity-50" : ""}`}>
          <ProviderMark provider={k} size={16} title={pcOn ? checkTitle(k) : undefined} /></span>)}
      </span>}
    </button>
  );
}


function ProjectRow({ p, active, onClick, hollow = false }: { p: Project; active: boolean; onClick: () => void; hollow?: boolean }) {
  // 1.16.0 L4 하위 목록: 14px Regular · 대메뉴(15.5px SemiBold)보다 작고 옅게, 왼쪽 들여쓰기로 위계를 나눈다
  return (
    <button onClick={onClick} title={p.channel_name || p.project_name} aria-current={active ? "page" : undefined}
      className={`group flex w-full items-center gap-2 rounded-lg py-1.5 pl-2.5 pr-2 text-left text-t4-sub transition-colors duration-150 ${
        active ? "bg-overlay/[0.06] text-fg-strong shadow-[inset_2px_0_0_rgb(var(--c-brand))]" : "text-fg-secondary hover:bg-overlay/[0.035] hover:text-fg-strong"}`}>
      <ProjectAiMark p={p} hollow={hollow} />
      <span className="min-w-0 flex-1 truncate">{p.project_name}</span>
      {!!p.bottleneck_count && <BottleneckMark red={p.bottleneck_alert === "red"} title={p.bottleneck_tag} />}
      {p.project_code && <span className="num shrink-0 rounded-md bg-overlay/[0.04] px-1.5 font-mono text-[0.8rem] text-fg-subtle">{p.project_code.replace(/^[A-Z]+-\d{2,4}-/, "")}</span>}
    </button>
  );
}

/** 1.16.0 L5 묶음 이름: 13px SemiBold · 넓은 자간 · 옅은 색 + 위쪽 구분선과 여백 + 둥근 개수 칩 */
function GroupLabel({ children, count, first = false }: { children: ReactNode; count: number; first?: boolean }) {
  return (
    <div className={`flex items-center gap-2 px-2.5 pb-1.5 ${first ? "pt-1" : "mt-4 border-t border-line pt-4"}`}>
      <span className="eyebrow">{children}</span>
      <span className="num ml-auto rounded-full bg-overlay/[0.05] px-2 font-mono text-[0.8rem] text-fg-muted">{count}</span>
    </div>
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
    { r: { page: "urgent" }, label: "긴급 · 단기업무", icon: Zap, show: true },
    { r: { page: "calendar" }, label: "일정 및 달력", icon: CalendarDays, show: can("view_milestones_meetings") },
    { r: { page: "research" }, label: "리서치 · 근거 DB", icon: Database, show: can("view_artifacts") },
    { r: { page: "improve" }, label: "지식·기준 관리", icon: Sparkles, show: isLead, lock: true },
    { r: { page: "models" }, label: "내 AI 연결", icon: Plug, show: can("use_personal_llm") },
    { r: { page: "settings" }, label: "내 설정 · 메일", icon: Settings, show: true },
  ];
  const bleed = route.page === "home" || route.page === "urgent" || route.page === "models";
  const name = me?.display_name || (me?.local ? "이 PC" : me?.email || "");
  const isOn = (r: Route) => r.page === route.page;
  const projectId = route.page === "project" ? route.id : "";
  // 1.16.0: 대메뉴 알림 칩 — 승인 대기(현황 홈) · 열린 병목(일정 및 달력). 메뉴를 열지 않아도 보인다
  const gateN = projects.filter((p) => p.signal === "gate_waiting").length;
  const bnN = projects.reduce((n, p) => n + (p.bottleneck_count || 0), 0);
  const bnRed = projects.some((p) => p.bottleneck_alert === "red");
  const badge = (page: Route["page"]) => {
    if (page === "home" && gateN) return { n: gateN, red: true, title: `팀장 승인 대기 ${gateN}건` };
    if (page === "calendar" && bnN) return { n: bnN, red: bnRed, title: `열린 병목·지연 ${bnN}건` };
    return null;
  };

  return (
    <div className="min-h-app flex h-full bg-canvas text-fg">
      <aside className="h-app sticky top-0 flex w-[16.5rem] max-lg:w-[14rem] shrink-0 flex-col border-r border-line bg-sidebar">
        {/* 1.16.0 브랜드 머리: 은은한 Teal · 네이비 앰비언트 워시 위에 로고 + 서비스 이름(Bold) + 버전 모노 칩 */}
        <div className="relative flex min-h-[5.5rem] flex-col justify-center gap-1.5 overflow-hidden px-4 py-4" style={{ backgroundImage: "var(--grad-surface-hero)" }}>
          <button onClick={() => go({ page: "home" })} className="-mx-1 w-fit rounded-md px-1" aria-label="이지템 선행연구팀 AX 현황 홈">
            <img src="/brand/easytem-logo-horizontal-darkbg.svg" alt="EASYTEM" className="only-dark h-[18px] w-auto" draggable={false} />
            <img src="/brand/easytem-logo-horizontal-color.svg" alt="EASYTEM" className="only-light h-[18px] w-auto" draggable={false} />
          </button>
          <div className="text-t3 font-bold text-fg-strong">선행연구팀 AX</div>
          <SeoulClock />
          {health?.version && <div className="flex flex-wrap gap-1" title={health.build || undefined}>
            <span className="rounded-md border border-line bg-overlay/[0.03] px-1.5 font-mono text-[0.8rem] text-fg-muted">Platform v{health.platform_version || health.version}</span>
            {health.engine_version && <span className="rounded-md border border-line bg-overlay/[0.03] px-1.5 font-mono text-[0.8rem] text-fg-muted">Engine v{health.engine_version}</span>}
          </div>}
        </div>
        {/* 1.16.0 L3 대메뉴: 42px · 18px 아이콘 · 15.5px SemiBold. 활성 필(그라데이션 + 왼쪽 3px Teal 글로우 막대)이 motion layoutId 로 미끄러진다 */}
        <nav aria-label="주 메뉴" className="space-y-1 px-2.5 py-3">
          {menu.filter((m) => m.show).map(({ r, label, icon: Icon, lock }) => {
            const on = isOn(r);
            const b = badge(r.page);
            return (
              <button key={label} onClick={() => go(r)} data-on={on || undefined} aria-current={on ? "page" : undefined}
                className={`group relative flex h-[2.8rem] w-full items-center gap-3 rounded-lg px-3 text-t3 transition-colors duration-150 ${
                  on ? "font-bold text-fg-strong" : "font-semibold text-fg-muted hover:bg-overlay/[0.035] hover:text-fg-strong"}`}>
                {on && <m.span layoutId="nav-pill" aria-hidden className="absolute inset-0 rounded-lg border border-accent-line/30"
                  style={{ background: "linear-gradient(90deg, rgb(1 178 186 / 0.18), rgb(1 178 186 / 0.04))" }}
                  transition={{ duration: 0.28, ease: [0.16, 1, 0.3, 1] }}>
                  <span className="absolute -left-px top-2 bottom-2 w-[3px] rounded-full bg-brand" style={{ boxShadow: "var(--glow-teal-sm)" }} />
                </m.span>}
                <Icon className={`relative h-[18px] w-[18px] shrink-0 transition-colors duration-150 ${on ? "text-accent" : "text-fg-muted group-hover:text-fg"}`} strokeWidth={1.75} />
                <span className="relative flex-1 text-left">{label}</span>
                {b && <span title={b.title} className={`relative num min-w-[1.5rem] rounded-full px-1.5 text-center font-mono text-[0.8rem] font-semibold ${
                  b.red ? "bg-danger-led/15 text-danger" : "bg-warn-led/15 text-warn"}`} style={b.red ? { boxShadow: "var(--glow-danger-sm)" } : undefined}>
                  <span className="sr-only">{b.title} · </span>{b.n}</span>}
                {lock && <Lock className="relative h-3.5 w-3.5 text-fg-muted" aria-label="관리자 전용" />}
              </button>
            );
          })}
        </nav>
        <div className="min-h-0 flex-1 overflow-y-auto border-t border-line px-2.5 pb-3 pt-3">
          <GroupLabel count={active.length} first>정식 과제</GroupLabel>
          {active.length === 0 && <div className="px-2.5 py-1 text-t4-sub text-fg-subtle">없음</div>}
          <div className="space-y-0.5">
            {active.map((p) => (
              <ProjectRow key={p.project_id} p={p} active={projectId === p.project_id} onClick={() => go({ page: "project", id: p.project_id })} />
            ))}
          </div>
          <GroupLabel count={incubating.length}>아이디어방</GroupLabel>
          {incubating.length === 0 && <div className="px-2.5 py-1 text-t4-sub text-fg-subtle">없음</div>}
          <div className="space-y-0.5">
            {incubating.map((p) => (
              <ProjectRow key={p.project_id} p={p} hollow active={projectId === p.project_id}
                onClick={() => go({ page: "project", id: p.project_id })} />
            ))}
          </div>
        </div>
        <AiDock open={(id) => go({ page: "project", id })} office={() => go({ page: "office" })} />
        {/* 1.16.0 하단 상태 독: 내 AI 연결 미니 카드 → 글자 크기 · 실시간 연결 → 사용자 */}
        <div className="space-y-2.5 border-t border-line px-3 py-3 text-sm">
          {can("use_personal_llm") && <div className="rounded-xl border border-line bg-overlay/[0.03] p-1.5"><WorkerStatus go={() => go({ page: "models" })} /></div>}
          <div className="flex items-center gap-2 px-1" role="group" aria-label="글자 크기">
            <span className="text-fg-muted">글자 크기</span>
            <div className="ml-auto flex rounded-lg border border-line p-0.5">
              <button className={`seg px-2.5 py-0.5 text-xs ${font !== "large" ? "seg-on" : ""}`} aria-pressed={font !== "large"} onClick={() => setFont("base")}>기본</button>
              <button className={`seg px-2.5 py-0.5 text-xs ${font === "large" ? "seg-on" : ""}`} aria-pressed={font === "large"} onClick={() => setFont("large")}>크게</button>
            </div>
          </div>
          <div className="flex items-center gap-2 px-1 text-fg-muted" title="실시간 연결 (끊기면 자동으로 다시 연결합니다)">
            <span className={`h-2 w-2 rounded-full transition-colors duration-300 ${connected ? "bg-ok-led shadow-glow" : "live-dot bg-warn-led"}`} />
            {connected ? "실시간 연결됨" : "재연결 중"}
            {health?.mock && <span className="ml-auto rounded-md bg-overlay/[0.04] px-1.5 text-xs text-fg-muted">모의 LLM</span>}
          </div>
          {me && (
            <div className="flex items-center gap-2 px-1">
              <span className="flex h-7 w-7 items-center justify-center rounded-full bg-surface-subtle text-xs font-bold text-fg ring-1 ring-line">
                {(name || "?").slice(0, 1)}
              </span>
              <div className="min-w-0 flex-1 truncate font-medium text-fg">{name}</div>
              <span className={`shrink-0 rounded-full px-2 text-xs font-semibold ${me.role === "lead" ? "bg-brand/15 text-ok" : "bg-overlay/[0.05] text-fg-muted"}`}>
                {me.role === "lead" ? "관리자" : me.role === "member" ? "팀원" : me.role}
              </span>
            </div>
          )}
          {me?.local && (
            <button className="w-full rounded-lg border border-line px-2 py-1 text-left text-xs text-fg-muted hover:bg-overlay/[0.04]"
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
          <div className="border-b border-line bg-surface px-8 py-2 text-xs text-fg-muted">
            팀원 권한 화면을 미리 보는 중입니다. 숨겨진 메뉴와 버튼은 실제 팀원 화면과 같습니다.
          </div>
        )}
        {bleed ? children : <div className="mx-auto max-w-[1440px] px-7 py-6">{children}</div>}
      </main>
    </div>
  );
}

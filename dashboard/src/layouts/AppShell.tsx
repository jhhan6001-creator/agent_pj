import SeoulClock from "../components/SeoulClock";
// v0.91: 768px 미만이면 MobileAppShell(슬림 상단 헤더 + 하단 4탭 바 + 과제 전환 시트 + 빠른 입력 FAB)로 자동 분기
// v0.85 좌측 사이드바(16rem) — "이지템 선행연구팀 AX" · 1px 헤어라인 분할 · 현황 홈/내 AI 연결은 전체 폭(bleed)
// 4.19.0 메뉴 순서: 업무(현황 홈 … 지식·기준 관리) → 참여 과제(정식 과제 · 아이디어방) → 개인 설정(내 AI 연결 · 내 설정)
// 하단: 내 AI 워커 상태 · 실시간 연결 · 글자 크기 [기본 | 크게] · 사용자 · 팀원 뷰 미리보기
import { useEffect, useState, type ReactNode } from "react";
import { IconCalendar, IconConnect, IconHome, IconLock, IconResearch, IconSettings, IconUrgent } from "../components/icons/AxIcons";
import { BrandNameplate, OpticalDial } from "../components/fx";
import { api, type ConnectStatus, type Health, type MyWorker, type Project } from "../api/client";
import { ProviderMark } from "../components/ProviderMark";
import { useAuth } from "../context/AuthContext";
import { useIsMobile } from "../hooks/useIsMobile";
import { SessionExpiredBanner } from "../components/SessionExpiredBanner";
import MobileAppShell from "./MobileAppShell";
import { BottleneckMark } from "../components/Glyphs";
import { AiDock, ProjectAiMark } from "../components/AiSignals";
import { NavGroup, linkTo } from "../components/NavGroup";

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

/** 내 AI 연결 상태 한 줄. go 가 없으면 단추 안에 들어가는 글 줄이다(더보기) */
export function WorkerStatus({ go }: { go?: () => void }) {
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
  const tone = on ? "text-ok" : expired ? "text-warn" : "text-fg-muted";
  const body = <>
      <span className={`h-2 w-2 shrink-0 rounded-full ${on ? "bg-ok-led" : expired || selected ? "bg-warn-led" : "border border-line-control"}`} />
      <span className="truncate">{text}</span>
      {marks.length > 0 && <span className="ml-auto inline-flex shrink-0 items-center gap-1">
        {marks.map((k) => <span key={k} className={`relative ${pcOn && !pc?.checks?.[k as "codex" | "claude" | "agy"]?.ok ? "opacity-50" : ""}`}>
          <ProviderMark provider={k} size={16} title={pcOn ? checkTitle(k) : undefined} /></span>)}
      </span>}
  </>;
  return go
    ? <button onClick={go} title="내 AI 연결 열기" className={`flex w-full items-center gap-2 rounded-md px-1 py-1 text-left text-sm hover:bg-surface ${tone}`}>{body}</button>
    : <span className={`mt-0.5 flex items-center gap-2 text-sm ${tone}`}>{body}</span>;
}


function ProjectRow({ p, active, onClick, hollow = false }: { p: Project; active: boolean; onClick: () => void; hollow?: boolean }) {
  // 1.16.0 L4 하위 목록: 14px Regular · 대메뉴(15.5px SemiBold)보다 작고 옅게, 왼쪽 들여쓰기로 위계를 나눈다
  return (
    <a {...linkTo(routeToHash({ page: "project", id: p.project_id }), onClick)} data-nav-row={p.project_id}
      title={p.channel_name || p.project_name} aria-current={active ? "page" : undefined}
      className={`group relative flex min-h-[2.4rem] w-full items-center gap-2 rounded-lg py-1.5 pl-2.5 pr-2 text-left text-t4-sub transition-colors duration-hover ${
        active ? "font-semibold text-fg-strong" : "text-fg-secondary hover:bg-overlay/[0.035] hover:text-fg-strong"}`}>
      <ProjectAiMark p={p} hollow={hollow} />
      <span className="min-w-0 flex-1 truncate">{p.project_name}</span>
      {!!p.bottleneck_count && <BottleneckMark red={p.bottleneck_alert === "red"} title={p.bottleneck_tag} />}
      {p.project_code && <span className="num code-etch shrink-0 rounded-md px-1.5 font-mono text-meta text-fg-subtle">{p.project_code.replace(/^[A-Z]+-\d{2,4}-/, "")}</span>}
    </a>
  );
}

/** 1.16.0 L5 묶음 이름: 13px SemiBold · 넓은 자간 · 옅은 색 + 위쪽 구분선과 여백 + 둥근 개수 칩 */
function GroupLabel({ children, count, first = false }: { children: ReactNode; count: number; first?: boolean }) {
  return (
    <div className={`flex items-center gap-2 px-2.5 pb-1.5 ${first ? "pt-1" : "mt-4 border-t border-line pt-4"}`}>
      <span className="eyebrow">{children}</span>
      <span className="num ml-auto rounded-full bg-overlay/[0.05] px-2 text-meta text-fg-muted">{count}</span>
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
  type Item = { r: Route; label: string; icon: typeof IconHome | typeof OpticalDial; show: boolean; lock?: boolean };
  const work: Item[] = [
    { r: { page: "home" }, label: "현황 홈", icon: IconHome, show: true },
    { r: { page: "urgent" }, label: "긴급 · 단기업무", icon: IconUrgent, show: true },
    { r: { page: "calendar" }, label: "일정 및 달력", icon: IconCalendar, show: can("view_milestones_meetings") },
    { r: { page: "research" }, label: "리서치 · 근거 DB", icon: IconResearch, show: can("view_artifacts") },
    { r: { page: "improve" }, label: "지식·기준 관리", icon: OpticalDial, show: isLead, lock: true },
  ];
  const personal: Item[] = [
    { r: { page: "models" }, label: "내 AI 연결", icon: IconConnect, show: can("use_personal_llm") },
    { r: { page: "settings" }, label: "내 설정 · 메일", icon: IconSettings, show: true },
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
  const rowKey = route.page === "project" ? "" : route.page;
  const menuRow = ({ r, label, icon: Icon, lock }: Item) => {
    const on = isOn(r);
    const b = badge(r.page);
    return (
      <a key={label} {...linkTo(routeToHash(r), () => go(r))} data-nav-row={r.page} aria-current={on ? "page" : undefined}
        className={`group relative flex min-h-[2.8rem] w-full items-center gap-3 rounded-lg px-3 text-t3 transition-colors duration-hover ${
          on ? "font-semibold text-fg-strong" : "font-medium text-fg-secondary hover:bg-overlay/[0.04] hover:text-fg-strong"}`}>
        <Icon className={`relative h-[18px] w-[18px] shrink-0 group-active:opacity-60 ${on ? "text-accent-icon" : "text-fg-muted group-hover:text-fg-secondary"}`} strokeWidth={1.75} aria-hidden />
        <span className="relative flex-1 text-left">{label}</span>
        {/* 세 자리 폭을 미리 잡아 숫자가 바뀌어도 이름이 밀리지 않는다 */}
        {b && <span title={b.title} className={`relative num min-w-[2.6rem] shrink-0 rounded-full px-1.5 text-center text-meta font-semibold ${
          b.red ? "bg-danger-led/15 text-danger" : "bg-warn-led/15 text-warn"}`}>
          <span className="sr-only">{b.title}</span><span aria-hidden>{b.n > 99 ? "99+" : b.n}</span></span>}
        {lock && <IconLock className="relative h-3.5 w-3.5 shrink-0 text-fg-muted" aria-label="관리자 전용" />}
      </a>
    );
  };

  return (
    <div className="min-h-app flex h-full bg-canvas text-fg">
      <aside className="app-sidebar h-app sticky top-0 flex w-[16.5rem] max-lg:w-[14rem] shrink-0 flex-col border-r border-line bg-sidebar">
        {/* 4.26.0: 회사 로고를 맨 위에 크게(이전 14px 높이 · 명판 아래). 4.21.0 브랜드 명판: 브러시드 알루미늄 + 6날 조리개 + 하단 음각 그루브 */}
        <div className="relative flex flex-col justify-center gap-2 px-3 pb-3 pt-3">
          <img src="/brand/easytem-logo-horizontal-color.svg" alt="EASYTEM" className="h-auto w-[200px] max-w-full" draggable={false} />
          <BrandNameplate onClick={() => go({ page: "home" })} />
          <div className="brand-groove" aria-hidden />
          <div className="flex items-start justify-between gap-2 px-1">
            {health?.version && <div className="flex min-w-0 flex-col items-start gap-1" title={health.build || undefined}>
              <span className="code-etch rounded-md px-1.5 font-mono text-meta text-fg-muted">Platform v{health.platform_version || health.version}</span>
              {health.engine_version && <span className="code-etch rounded-md px-1.5 font-mono text-meta text-fg-muted">Engine v{health.engine_version}</span>}
            </div>}
            <SeoulClock />
          </div>
        </div>
        {/* 4.19.0 5장: 업무 → 참여 과제 → 개인 설정. 과제만 길어지면 가운데만 스크롤하고, 높이가 모자라면(낮은 창 · 확대) 셋이 한 스크롤 영역이 된다 */}
        <nav aria-label="주 메뉴" className="side-groups">
          <div className="side-groups-in">
            <NavGroup label="업무" active={rowKey} className="shrink-0 px-2.5 py-3">{work.filter((m) => m.show).map(menuRow)}</NavGroup>
            <div className="side-projects border-t border-line px-2.5 pb-3 pt-3">
              <GroupLabel count={active.length} first>정식 과제</GroupLabel>
              {active.length === 0 && <div className="px-2.5 py-1 text-t4-sub text-fg-subtle">없음</div>}
              <NavGroup label="정식 과제" active={projectId} className="space-y-0.5">
                {active.map((p) => (
                  <ProjectRow key={p.project_id} p={p} active={projectId === p.project_id} onClick={() => go({ page: "project", id: p.project_id })} />
                ))}
              </NavGroup>
              <GroupLabel count={incubating.length}>아이디어방</GroupLabel>
              {incubating.length === 0 && <div className="px-2.5 py-1 text-t4-sub text-fg-subtle">없음</div>}
              <NavGroup label="아이디어방" active={projectId} className="space-y-0.5">
                {incubating.map((p) => (
                  <ProjectRow key={p.project_id} p={p} hollow active={projectId === p.project_id}
                    onClick={() => go({ page: "project", id: p.project_id })} />
                ))}
              </NavGroup>
            </div>
            <NavGroup label="개인 설정" active={rowKey} className="shrink-0 border-t border-line px-2.5 py-2">{personal.filter((m) => m.show).map(menuRow)}</NavGroup>
          </div>
        </nav>
        <AiDock open={(id) => go({ page: "project", id })} office={() => go({ page: "office" })} />
        {/* 1.16.0 하단 상태 독: 내 AI 연결 미니 카드 → 글자 크기 · 실시간 연결 → 사용자 */}
        <div className="space-y-2.5 border-t border-line px-3 py-3 text-sm">
          {can("use_personal_llm") && <div className="rounded-xl border border-line bg-overlay/[0.03] p-1.5"><WorkerStatus go={() => go({ page: "models" })} /></div>}
          <div className="flex items-center gap-2 px-1" role="group" aria-label="글자 크기">
            <span className="text-fg-muted">글자 크기</span>
            <div className="ml-auto seg-bar">
              <button className={`seg px-2.5 py-0.5 text-xs ${font !== "large" ? "seg-on" : ""}`} aria-pressed={font !== "large"} onClick={() => setFont("base")}>기본</button>
              <button className={`seg px-2.5 py-0.5 text-xs ${font === "large" ? "seg-on" : ""}`} aria-pressed={font === "large"} onClick={() => setFont("large")}>크게</button>
            </div>
          </div>
          <div className="flex items-center gap-2 px-1 text-fg-muted" title="실시간 연결 (끊기면 자동으로 다시 연결합니다)">
            <span className="led" data-tone={connected ? "ok" : "warn"} aria-hidden />
            {connected ? "실시간 연결됨" : "재연결 중"}
            {health?.mock && <span className="ml-auto rounded-md bg-overlay/[0.04] px-1.5 text-xs text-fg-muted">모의 LLM</span>}
          </div>
          {me && (
            <div className="flex items-center gap-2 px-1">
              <span className="flex h-7 w-7 items-center justify-center rounded-full bg-surface-subtle text-xs font-bold text-fg ring-1 ring-line">
                {(name || "?").slice(0, 1)}
              </span>
              <div className="min-w-0 flex-1 truncate font-medium text-fg">{name}</div>
              <span className={`shrink-0 rounded-md px-2 py-0.5 text-xs font-semibold ${me.role === "lead" ? "badge-role-metal" : "code-etch text-fg-muted"}`}>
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
      <main className="min-w-0 flex-1 pb-16">{/* 아래 여백: 오른쪽 아래 AI 단추가 마지막 줄의 단추를 가리지 않게 */}
        <SessionExpiredBanner />
        {me?.preview && (
          <div className="border-b border-line bg-surface px-8 py-2 text-xs text-fg-muted">
            팀원 권한 화면을 미리 보는 중입니다. 숨겨진 메뉴와 버튼은 실제 팀원 화면과 같습니다.
          </div>
        )}
        {bleed ? children : <div className={`mx-auto px-7 py-6 ${route.page === "calendar" ? "max-w-[1880px]" : "max-w-[1440px]"}`}>{children}</div>}
      </main>
    </div>
  );
}

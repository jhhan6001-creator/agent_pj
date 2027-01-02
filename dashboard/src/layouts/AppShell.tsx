import useSettingsChange from "../hooks/useSettingsChange";
import SeoulClock from "../components/SeoulClock";
// v0.91: 768px 미만이면 MobileAppShell(슬림 상단 헤더 + 하단 4탭 바 + 과제 전환 시트 + 빠른 입력 FAB)로 자동 분기
// v0.85 좌측 사이드바(16rem) — "이지템 선행연구팀 AX" · 1px 헤어라인 분할 · 현황 홈/내 AI 연결은 전체 폭(bleed)
// 4.19.0 메뉴 순서: 업무(현황 홈 … 지식·기준 관리) → 참여 과제(정식 과제 · 아이디어방) → 개인 설정(내 AI 연결 · 내 설정)
// 4.29.0 내 계정과 접속 중인 사람은 로고 바로 아래(AccountCard). 하단: 글자 크기와 시계 · 버전
// 4.30.0 과제 목록이 가장 길게 보이게: 명판 한 줄, 과제 이름이 자리를 다 쓰고(코드는 과제 머리와 도움말), 내 AI 상태는 메뉴 줄 하나로
import { useEffect, useRef, useState, type ReactNode } from "react";
import { IconCalendar, IconConnect, IconDigest, IconHistory, IconHome, IconLock, IconResearch, IconSettings, IconTeam, IconUrgent } from "../components/icons/AxIcons";
import { canLeadDesk } from "../api/lead";
import { BrandNameplate, OpticalDial } from "../components/fx";
import { api, type ConnectStatus, type Health, type MyWorker, type Project } from "../api/client";
import { ProviderMark } from "../components/ProviderMark";
import { useAuth } from "../context/AuthContext";
import { useProjects } from "../context/ProjectsContext";
import { useIsMobile } from "../hooks/useIsMobile";
import usePoll from "../hooks/usePoll";
import { SessionExpiredBanner } from "../components/SessionExpiredBanner";
import { AccountCard, AccountNotice } from "../components/AccountCard";
import RolloutNotice from "../components/RolloutNotice";
import { useRollout } from "../lib/rollout";
import { Word, type WordTone } from "../components/ui";
import { ProjectFace } from "../components/ProjectThumb";
import MobileAppShell from "./MobileAppShell";
import { BottleneckMark } from "../components/Glyphs";
import { AiDock } from "../components/AiSignals";
import { StatusLegend } from "../components/StatusLegend";
import { NavGroup, linkTo } from "../components/NavGroup";

// 1.24.0: projects = 모바일 「과제」 탭 (데스크톱에서는 현황 홈으로 넘긴다)
export type Route = { page: "home" } | { page: "projects" } | { page: "urgent" } | { page: "calendar" } | { page: "research" } | { page: "improve" } | { page: "models" }
  /** 4.87.0 팀 운영(팀장 전용 결정 · 지원 · 근거, 5.0 단위 12) */ | { page: "lead" }
  | { page: "more" } | { page: "office" } | { page: "settings" } | { page: "project"; id: string }
  /** 4.29.0 팀 전체 변경 이력. by: 한 사람만 (이메일 · 나는 "me" · AI 가 바꾼 것은 "ai") */ | { page: "history"; by?: string }
  /** 4.83.0 나의 워크스페이스(5.0 단위 05). id: 연 방 */ | { page: "rooms"; id?: string };

export const routeToHash = (r: Route) => (r.page === "project" ? `p/${encodeURIComponent(r.id)}`
  : r.page === "history" && r.by ? `history?by=${encodeURIComponent(r.by)}` : r.page === "rooms" && r.id ? `rooms/${encodeURIComponent(r.id)}` : r.page);
export const hashToRoute = (h: string): Route => {
  const v = h.replace(/^#/, "");
  if (v.startsWith("p/")) return { page: "project", id: decodeURIComponent(v.slice(2).split("?")[0]) };
  if (v.startsWith("research")) return { page: "research" };
  if (v.startsWith("rooms")) return { page: "rooms", id: v.startsWith("rooms/") ? decodeURIComponent(v.slice(6).split("?")[0]) || undefined : undefined };
  if (v.split("?")[0] === "history") return { page: "history", by: new URLSearchParams(v.split("?")[1]).get("by") || undefined };
  const page = v.split("?")[0]; // 4.52.0: Slack 알림의 항목 링크는 뒤에 ?item= · ?task= 를 단다
  if (page === "projects" || page === "urgent" || page === "calendar" || page === "improve" || page === "models" || page === "more" || page === "office" || page === "settings" || page === "lead") return { page };
  return { page: "home" };
};

const FONT_KEY = "rdax.fontSize";
export function useFontSize(): [string, (v: string) => void] {
  const [size, setSize] = useState(() => { try { return localStorage.getItem(FONT_KEY) || "base"; } catch { return "base"; } });
  useEffect(() => {
    if (size === "large") document.documentElement.dataset.font = "large"; else delete document.documentElement.dataset.font;
    try { localStorage.setItem(FONT_KEY, size); } catch { /* ignore */ }
  }, [size]);
  useEffect(() => {
    const sync = (e: StorageEvent) => { if (e.key === FONT_KEY) setSize(e.newValue === "large" ? "large" : "base"); };
    window.addEventListener("storage", sync);
    return () => window.removeEventListener("storage", sync);
  }, []);
  return [size, setSize];
}

/** 내 AI 연결 상태. 왼쪽 메뉴의 「내 AI 연결」 줄과 휴대폰 더보기가 같은 판정을 쓴다 */
function useMyAi(enabled = true) {
  const [revision, setRevision] = useState(0);
  useSettingsChange("connect admin account", () => setRevision(n => n + 1));
  const [w, setW] = useState<MyWorker | null>(null);
  const [pc, setPc] = useState<ConnectStatus | null>(); // undefined = 아직 모름, null = 이 계정은 Connect 를 쓰지 않음
  const load = () => { // 한 번 못 읽었다고 보던 상태를 지우지 않는다. 20초 뒤 다시 읽는다
    api.myWorker().then(setW).catch(() => undefined);
    api.connectStatus().then(setPc).catch((e) => { if (e?.status === 403) setPc(null); });
  };
  useEffect(() => { if (enabled) load(); }, [enabled, revision]);
  usePoll(load, 20000, enabled);
  if (!w) return null;
  // 1.8.0: 내 PC(Connect)를 쓰면 그 PC 상태와 GPT·Claude 응답 확인 결과를, 아니면 서버 구독 · 레거시 워커 상태를 보여 준다
  const selected = pc?.devices.find((d) => pc.route === "@auto" ? d.online && d.version === pc.version : d.id === pc.route);
  const pcOn = !!selected?.online;
  const hostedLabel = w.hosted?.active_label;
  const expired = (w.hosted?.expired ?? []).length > 0;
  if (pc === undefined && !hostedLabel && !w.online && !expired) return null; // 내 PC 상태를 모르면서 「연결 전」이라고 적지 않는다
  const [tone, word, text]: [WordTone, string, string] = pcOn ? ["accent", "연결됨", "내 AI 연결됨 (내 PC)"]
    : selected ? ["warn", "PC 꺼짐", "내 PC 꺼짐 · Connect 확인"]
    : hostedLabel ? ["accent", "연결됨", `내 AI 연결됨 (${hostedLabel} 구독)`]
    : w.online ? ["accent", "연결됨", `내 AI 연결됨 (PC 워커 · ${w.active_label || "구독"})`]
      : expired ? ["warn", "다시 로그인", "내 AI 로그인 만료 · 재연결"] : ["muted", "연결 전", "내 AI 연결 전"];
  const marks = (pcOn ? (["codex", "claude", "agy"] as const).filter((k) => pc![`${k}_allowed`]) : hostedLabel ? [w.hosted?.active_engine || ""] : [])
    .map((k) => {
      const c = pcOn ? pc?.checks?.[k as "codex" | "claude" | "agy"] : undefined;
      const name = k === "agy" ? "Gemini" : k === "claude" ? "Claude" : "GPT";
      return { k, faint: pcOn && !c?.ok, title: !pcOn ? undefined : !c ? `${name} · 응답 확인 전` : c.ok ? `${name} · 답변 확인됨` : `${name} · ${c.detail}` };
    });
  return { tone, word, text, marks };
}

const SHAPE: Partial<Record<WordTone, "ok" | "warn" | "idle">> = { accent: "ok", warn: "warn", muted: "idle" };

/** 4.30.0: 왼쪽 메뉴에서는 「내 AI 연결」 줄 오른쪽에 붙는다. 이어졌으면 어떤 AI인지(로고), 아니면 무엇이 문제인지(말) 하나만 적는다 */
export function WorkerStatus({ tail = false }: { tail?: boolean }) {
  const ai = useMyAi();
  if (!ai) return null;
  const marks = ai.marks.length > 0 && <span className="inline-flex shrink-0 items-center gap-1">
    {ai.marks.map((m) => <span key={m.k} className={m.faint ? "opacity-50" : undefined}><ProviderMark provider={m.k} size={16} title={m.title} /></span>)}</span>;
  if (tail) return <span className="relative shrink-0" title={ai.text}><span className="sr-only">{ai.text}</span>
    <span aria-hidden className="flex items-center">{marks || <Word tone={ai.tone} shape={SHAPE[ai.tone]}>{ai.word}</Word>}</span></span>;
  return <span className="mt-0.5 flex items-center gap-2 text-sm"><Word tone={ai.tone} shape={SHAPE[ai.tone]} className="min-w-0 truncate">{ai.text}</Word>{marks && <span className="ml-auto">{marks}</span>}</span>;
}

function ProjectRow({ p, active, onClick, hollow = false }: { p: Project; active: boolean; onClick: () => void; hollow?: boolean }) {
  // 1.16.0 L4 하위 목록: 14px Regular · 대메뉴(15.5px SemiBold)보다 작고 옅게, 왼쪽 들여쓰기로 위계를 나눈다
  return (
    <a {...linkTo(routeToHash({ page: "project", id: p.project_id }), onClick)} data-nav-row={p.project_id}
      title={[p.project_code, p.channel_name || p.project_name].filter(Boolean).join(" · ")} aria-current={active ? "page" : undefined}
      className={`group relative flex min-h-[2.4rem] w-full items-center gap-2 rounded-lg py-1 pl-2.5 pr-2 text-left text-t4-sub transition-colors duration-hover ${
        active ? "font-semibold text-fg-strong" : "text-fg-secondary hover:bg-overlay/[0.035] hover:text-fg-strong"}`}>
      <ProjectFace p={p} size={26} hollow={hollow} />
      <span className="nav-label line-clamp-2 min-w-0 flex-1 break-keep leading-snug">{p.project_name}</span>
      {!!p.bottleneck_count && <BottleneckMark red={p.bottleneck_alert === "red"} title={p.bottleneck_tag} />}
    </a>
  );
}

/** 1.16.0 L5 묶음 이름과 개수. 4.30.0: 하나도 없으면 개수 자리에 「없음」 이라고만 적는다(아래에 줄을 더 만들지 않는다). 목록을 받기 전에는 비워 둔다 */
function GroupLabel({ children, count, first = false }: { children: ReactNode; count: number; first?: boolean }) {
  const { ready } = useProjects();
  return (
    <div className={`flex items-center gap-1.5 px-2.5 pb-1.5 text-t5 ${first ? "pt-0.5" : "mt-2.5 border-t border-line pt-3"}`}>
      <span className="nav-label font-semibold text-fg-muted">{children}</span>
      <span className="nav-label num text-fg-muted">{count || (ready ? "없음" : "")}</span>
      {first && <span className="nav-label ml-auto -my-1"><StatusLegend /></span>}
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

function DesktopShell({ route, go, projects, connected, health, children, toast }: ShellProps) {
  const { me, can } = useAuth();
  const rollout = useRollout(); // 4.93.0: 이전 화면이면 5.0 메뉴를 숨긴다(자료는 그대로, 안내 띠에서 연다)
  const isLead = can("manage_rules") || can("manage_users_permissions");
  const active = projects.filter((p) => (p.lifecycle_stage ?? "ACTIVE") === "ACTIVE");
  const incubating = projects.filter((p) => p.lifecycle_stage === "IDEA"); // v0.8 아이디어방
  useFontSize(); // 저장된 글자 크기를 화면 전체에 붙인다(고르는 곳은 내 설정 › 화면)
  // 4.51.0: 과제 목록 아래에 더 있을 때만 끝을 흐린다(motion-hover.css 9절)
  const sideList = useRef<HTMLDivElement>(null);
  const sideMore = () => { const el = sideList.current; if (el) el.toggleAttribute("data-more", el.scrollHeight - el.clientHeight - el.scrollTop > 2); };
  useEffect(() => {
    const el = sideList.current; if (!el) return;
    sideMore();
    const ro = new ResizeObserver(sideMore); ro.observe(el); Array.from(el.children).forEach((c) => ro.observe(c));
    return () => ro.disconnect();
  }, [projects.length]); // eslint-disable-line react-hooks/exhaustive-deps
  type Item = { r: Route; label: string; icon: typeof IconHome | typeof OpticalDial; show: boolean; lock?: boolean };
  const work: Item[] = [
    { r: { page: "home" }, label: "현황 홈", icon: IconHome, show: true },
    { r: { page: "urgent" }, label: "긴급 · 단기업무", icon: IconUrgent, show: true },
    { r: { page: "calendar" }, label: "일정 및 달력", icon: IconCalendar, show: can("view_milestones_meetings") },
    { r: { page: "research" }, label: "리서치 · 근거 DB", icon: IconResearch, show: can("view_artifacts") },
    { r: { page: "history" }, label: "변경 이력", icon: IconHistory, show: can("view_team_pulse") },
    { r: { page: "lead" }, label: "팀 운영", icon: IconTeam, show: canLeadDesk(me, can) && !rollout.classic },
    { r: { page: "improve" }, label: "지식·기준 관리", icon: OpticalDial, show: isLead, lock: true },
  ];
  const personal: Item[] = [
    { r: { page: "rooms" }, label: "나의 워크스페이스", icon: IconDigest, show: !rollout.classic },
    { r: { page: "models" }, label: "내 AI 연결", icon: IconConnect, show: can("use_personal_llm") },
    { r: { page: "settings" }, label: "내 설정 · 메일", icon: IconSettings, show: true },
  ];
  const bleed = route.page === "home" || route.page === "urgent" || route.page === "models";
  const isOn = (r: Route) => r.page === route.page;
  const projectId = route.page === "project" ? route.id : "";
  // 1.16.0: 대메뉴 알림 칩 — 승인 대기(현황 홈) · 열린 병목(일정 및 달력). 메뉴를 열지 않아도 보인다
  const gateN = projects.filter((p) => p.signal === "gate_waiting").length;
  const bnN = projects.reduce((n, p) => n + (p.bottleneck_count || 0), 0);
  const bnRed = projects.some((p) => p.bottleneck_alert === "red");
  const badge = (page: Route["page"]) => {
    if (page === "home" && gateN) return { n: gateN, red: true, title: `승인 대기 ${gateN}건` };
    if (page === "calendar" && bnN) return { n: bnN, red: bnRed, title: `열린 병목·지연 ${bnN}건` };
    return null;
  };
  const rowKey = route.page === "project" ? "" : route.page;
  const menuRow = ({ r, label, icon: Icon, lock }: Item) => {
    const on = isOn(r);
    const b = badge(r.page);
    return (
      <a key={label} {...linkTo(routeToHash(r), () => go(r))} data-nav-row={r.page} data-tip={label} aria-current={on ? "page" : undefined}
        className={`group relative flex min-h-[2.4rem] w-full items-center gap-3 rounded-lg px-3 text-t3 transition-colors duration-hover ${
          on ? "font-semibold text-fg-strong" : "font-medium text-fg-secondary hover:bg-overlay/[0.04] hover:text-fg-strong"}`}>
        <Icon className={`relative h-[18px] w-[18px] shrink-0 group-active:opacity-60 ${on ? "text-accent-icon" : "text-fg-muted group-hover:text-fg-secondary"}`} strokeWidth={1.75} aria-hidden />
        <span className="nav-label relative flex-1 text-left">{label}</span>
        {/* 이름 칸이 남는 폭을 모두 쓰므로 숫자 자릿수가 바뀌어도 이름이 밀리지 않는다 */}
        {b && <span title={b.title} className={`nav-count num relative ${b.red ? "text-danger" : "text-warn"}`}>
          <span className="sr-only">{b.title}</span><span aria-hidden>{b.n > 99 ? "99+" : b.n}</span></span>}
        {r.page === "models" && <WorkerStatus tail />}
        {lock && <IconLock className="relative h-3.5 w-3.5 shrink-0 text-fg-muted" aria-label="관리자 전용" />}
      </a>
    );
  };

  return (
    // 높이를 화면에 묶지 않는다: 묶으면 긴 화면을 내릴 때 메뉴와 내 계정이 함께 밀려 올라간다
    <div className="min-h-app flex bg-canvas text-fg">
      <aside className="app-sidebar h-app sticky top-0 flex w-[16.5rem] max-lg:w-[14rem] shrink-0 flex-col border-r border-line bg-sidebar">
        {/* 4.26.0: 회사 로고를 맨 위에 크게(이전 14px 높이 · 명판 아래). 4.30.0: 아래 한 줄은 AX 글자 표시와 팀 이름 */}
        <div className="side-brand flex flex-col gap-2 px-3 pb-2.5 pt-3">
          <img src="/brand/easytem-logo-horizontal-color.svg" alt="EASYTEM" className="h-auto w-[200px] max-w-full" draggable={false} />
          <BrandNameplate onClick={() => go({ page: "home" })} />
        </div>
        <AccountCard go={go} connected={connected} />
        {/* 4.19.0 5장: 업무 → 참여 과제 → 개인 설정. 과제만 길어지면 가운데만 스크롤하고, 높이가 모자라면(낮은 창 · 확대) 셋이 한 스크롤 영역이 된다 */}
        <nav aria-label="주 메뉴" className="side-groups">
          <div className="side-groups-in">
            <NavGroup label="업무" active={rowKey} className="shrink-0 px-2.5 py-2">{work.filter((m) => m.show).map(menuRow)}</NavGroup>
            <div ref={sideList} onScroll={sideMore} className="side-projects border-t border-line px-2.5 pb-6 pt-2.5">
              <GroupLabel count={active.length} first>정식 과제</GroupLabel>
              <NavGroup label="정식 과제" active={projectId} className="space-y-0.5">
                {active.map((p) => (
                  <ProjectRow key={p.project_id} p={p} active={projectId === p.project_id} onClick={() => go({ page: "project", id: p.project_id })} />
                ))}
              </NavGroup>
              <GroupLabel count={incubating.length}>아이디어방</GroupLabel>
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
        {/* 4.52.0: 하단은 한 줄. 판본(왼쪽) · 서울 시계(오른쪽). 글자 크기는 「내 설정 › 화면」에 있다 */}
        <div className="side-foot flex items-center gap-2 border-t border-line px-4 py-2.5 text-meta text-fg-muted">
          {health?.version && <span className="num min-w-0 truncate" title={`Platform v${health.platform_version || health.version}${health.engine_version ? ` · Engine v${health.engine_version}` : ""}${health.build ? ` · ${health.build}` : ""}`}>
            v{health.platform_version || health.version}{health.mock && <span title="모의 LLM으로 실행 중"> · 모의</span>}</span>}
          <span className="ml-auto shrink-0"><SeoulClock /></span>
        </div>
      </aside>
      <main className="min-w-0 flex-1 pb-32">{/* 아래 여백: 오른쪽 아래 AI 단추(바닥에서 최대 40px + 높이 60px)가 마지막 줄의 단추를 가리지 않게 (4.49.0: 96 → 128px) */}
        <SessionExpiredBanner />
        <AccountNotice />
        <RolloutNotice go={go} toast={toast} />
        {me?.preview && (
          <div className="border-b border-line bg-surface px-8 py-2 text-xs text-fg-muted">
            팀원 권한 화면을 미리 보는 중입니다. 숨겨진 메뉴와 버튼은 실제 팀원 화면과 같습니다.
          </div>
        )}
        {bleed ? children : <div className={`mx-auto px-7 py-6 ${route.page === "calendar" ? "max-w-[1880px]" : "max-w-[var(--page-max)]"}`}>{children}</div>}
      </main>
    </div>
  );
}

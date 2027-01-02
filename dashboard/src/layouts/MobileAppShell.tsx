// Platform 1.16.0 → 1.24.0 모바일 레이아웃 (< 768px)
//  ┌ 슬림 헤더: [☰ 전환 | 과제 화면에서는 ← 과제 목록] 2줄 허용 제목 ··· [AI 비서]
//  ├ 본문 (가로 스크롤 금지 · 하단 플로팅 글래스 탭바 여백)
//  ├ AI 진입점은 머리줄 「AI 비서」 하나 — 시트의 「AI에게 지시」가 MobileAiCommandSheet를 연다 (전 화면)
//  │  (4.19.0: 떠 있던 단추가 본문 단추 · 마지막 줄을 가려 머리줄로 옮겼다. 내 AI 연결 확인은 시트의 「연결 정보」와 더보기)
//  └ 4탭 바: 오늘 · 과제 · 일정 · 더보기 (리서치·근거 DB는 더보기로)
import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { ChevronLeft, Menu } from "lucide-react";
import { IconBottleneck, IconCalendar, IconCamera, IconHome, IconMore, IconNext, IconOpen, IconProjects } from "../components/icons/AxIcons";
import { api, pickLabel, type Bottleneck, type Project } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { useScrolled } from "../hooks/useScrolled";
import BottleneckModal from "../components/BottleneckModal";
import MobileBottomSheet from "../components/MobileBottomSheet";
import PullToRefresh, { pullPause } from "../components/PullToRefresh";
import { SessionExpiredBanner } from "../components/SessionExpiredBanner";
import { AccountButton, AccountNotice } from "../components/AccountCard";
import { ProjectThumb } from "../components/ProjectThumb";
import { projectStatus, statusMeta } from "../lib/homeSignals";
import { dayWord } from "../lib/dates";
import { Word } from "../components/ui";
import { backToHome, cameFrom } from "../lib/viewState";
import type { Route, ShellProps } from "./AppShell";
import { AiHeaderChip } from "../components/AiSignals";
import { OpticalAperture } from "../components/fx";
import { openCopilot, useCopilotStatus } from "../lib/copilotBus";
import { named } from "../lib/text";
import AiQuickSheet from "../components/AiQuickSheet";
import { FieldCapture, VoiceMemo } from "../components/FieldCapture";
import MobileAiCommandSheet, { useMobileAiTrigger, type QuickToolAction } from "../components/MobileAiCommandSheet";
import { onProjectQuick } from "../lib/projectQuick";
import { haptic } from "../lib/haptics";
import RolloutNotice from "../components/RolloutNotice";

const PAGE_TITLE: Record<string, string> = {
  home: "선행연구팀 AX", projects: "과제", urgent: "긴급 · 단기업무", calendar: "일정 및 달력", research: "리서치 · 근거 DB",
  improve: "지식·기준 관리", models: "내 AI 연결", settings: "내 설정", office: "라이브 오피스", more: "더보기", history: "변경 이력",
};

/** 과제와 아이디어방을 오가는 목록. 이름 아래 한 줄은 지금 눈여겨볼 상태이고, 없으면 진행 단계다 */
function ProjectSwitchSheet({ open, onClose, projects, current, go }: {
  open: boolean; onClose: () => void; projects: Project[]; current: string; go: (r: Route) => void;
}) {
  const state = (p: Project) => {
    const s = statusMeta(projectStatus(p));
    if (s.key !== "ok") return <Word tone={s.tone} shape={s.shape}>{s.label}</Word>;
    if (p.bottleneck_count) return <Word tone={p.bottleneck_alert === "red" ? "danger" : "warn"} shape={p.bottleneck_alert === "red" ? "stop" : "warn"}>{dayWord(p.bottleneck_tag || `병목 ${p.bottleneck_count}건`, true)}</Word>;
    return p.phase_label;
  };
  const list = (label: string, items: Project[], none: string, idea = false) => (
    <section className="to-part" aria-label={label}>
      <h3>{label} <span className="num">{items.length || "없음"}</span></h3>
      {items.length ? items.map((p) => (
        <button key={p.project_id} type="button" aria-current={current === p.project_id ? "page" : undefined}
          onClick={() => { onClose(); go({ page: "project", id: p.project_id }); }}>
          <ProjectThumb id={p.project_id} size={40} />
          <span><b>{p.project_name}</b>{!idea && <small>{state(p)}</small>}</span>
        </button>
      )) : <p>{none}</p>}
    </section>
  );
  return (
    <MobileBottomSheet open={open} onClose={onClose} title="과제 · 아이디어방 전환">
      {list("정식 과제", projects.filter((p) => (p.lifecycle_stage ?? "ACTIVE") === "ACTIVE"), "진행 중인 과제가 없습니다.")}
      {list("아이디어방", projects.filter((p) => p.lifecycle_stage === "IDEA"), "아이디어방이 없습니다.", true)}
    </MobileBottomSheet>
  );
}

/** 4.19.0 모바일 AI 호출 단추: 머리줄에 고정한다. 본문 단추를 가리지 않고, 시트를 닫으면 초점이 여기로 돌아온다 */
/** 4.55.0: AI 비서는 하단 메뉴 가운데(엄지 자리). 누르면 비서가 열리고, 길게 누르면(450ms) 음성 메모로 바로 들어간다 */
function CopilotTab({ connected, onHold }: { connected: boolean; onHold: () => void }) {
  const s = useCopilotStatus();
  const hold = useRef(0), held = useRef(false);
  const start = () => { held.current = false; hold.current = window.setTimeout(() => { held.current = true; haptic("tick"); onHold(); }, 450); };
  const stop = () => window.clearTimeout(hold.current);
  return (
    <button type="button" data-copilot-open onClick={() => { if (held.current) { held.current = false; return; } haptic("select"); openCopilot(); }}
      onPointerDown={start} onPointerUp={stop} onPointerLeave={stop} onPointerCancel={stop} onContextMenu={(e) => e.preventDefault()}
      aria-haspopup="dialog" aria-expanded={s.open}
      aria-label={named("AI 비서 열기", s.count > 0 && `제안 ${s.count}건`, s.answers > 0 && `새 답변 ${s.answers}건`, !connected && "서버 재연결 중", "길게 누르면 음성 메모")}
      className="tab-ai relative z-10 flex min-h-[44px] flex-col items-center justify-center gap-0.5 rounded-xl text-meta press">
      <span className="tab-ai-orb" data-busy={s.sending || undefined}><OpticalAperture size={22} strokeWidth={1.75} state={s.sending ? "thinking" : "idle"} />
        {s.count > 0 && <span className="corner-n num" data-n={s.count > 9 ? "9+" : s.count} aria-hidden />}
        {s.answers > 0 && <span className="led absolute -bottom-0.5 -right-0.5" data-tone="ok" title="새 답변" aria-hidden />}
        {!connected && <span className="led absolute -bottom-0.5 -left-0.5" data-tone="warn" title="재연결 중" aria-hidden />}</span>
      <span className="font-semibold text-accent-strong">AI 비서</span>
    </button>
  );
}

type Quick = "" | "idea" | "milestone" | "photo" | "voice";
const todayStr = () => new Date().toLocaleDateString("sv-SE");

export default function MobileAppShell({ route, go, projects, connected, children, toast, onChanged }: ShellProps) {
  const { me, can } = useAuth();
  const [switcher, setSwitcher] = useState(false);

  // 전역 AI 컴포저 시트 상태 (어느 화면에서든 1탭으로 오픈)
  const [aiOpen, setAiOpen] = useState(false);
  const [aiTargetId, setAiTargetId] = useState("");
  const [aiInitPrompt, setAiInitPrompt] = useState("");

  // 보조 빠른 입력 시트 상태 (사진 · 병목 · 아이디어 · 마일스톤)
  const [mode, setMode] = useState<Quick>("");
  const [bn, setBn] = useState(false);
  const [bnInit, setBnInit] = useState<Partial<Bottleneck> | undefined>(undefined);
  const [pid, setPid] = useState("");
  const [text, setText] = useState("");
  const [titleText, setTitleText] = useState("");
  const [due, setDue] = useState(todayStr());
  const [busy, setBusy] = useState(false);

  const projectId = route.page === "project" ? route.id : "";
  const activeProject = projectId ? projects.find((p) => p.project_id === projectId) : undefined;
  const title = activeProject ? activeProject.project_name : PAGE_TITLE[route.page] ?? "이지템 AX";
  const ideas = projects.filter((p) => p.lifecycle_stage === "IDEA");

  const openAiSheet = useCallback((target?: string, prompt?: string) => {
    haptic("select");
    setAiTargetId(target ?? projectId ?? "");
    setAiInitPrompt(prompt ?? "");
    setAiOpen(true);
  }, [projectId]);

  // 4.55.0: 과제 줄을 길게 누르면 그 과제의 빠른 메뉴
  const [quickPid, setQuickPid] = useState("");
  useEffect(() => onProjectQuick((id) => setQuickPid(id)), []);
  const quickP = quickPid ? projects.find((p) => p.project_id === quickPid) : undefined;
  const quickSlack = quickP?.main_channel_id && quickP.thread_ts ? `https://app.slack.com/archives/${encodeURIComponent(quickP.main_channel_id)}/p${quickP.thread_ts.replace(".", "")}` : "";

  useMobileAiTrigger(useCallback((detail) => {
    openAiSheet(detail.projectId, detail.prompt);
  }, [openAiSheet]));

  const closeQuick = () => { setMode(""); setText(""); setTitleText(""); setPid(""); setDue(todayStr()); };
  const handleQuickTool = (tool: QuickToolAction) => {
    if (tool === "bottleneck") {
      if (!can("report_bottlenecks")) { toast?.("병목 보고 권한이 없습니다.", "err"); return; }
      setBn(true);
      return;
    }
    if (tool === "milestone" && !can("manage_milestones_meetings")) {
      toast?.("마일스톤 추가 권한이 없습니다.", "err");
      return;
    }
    setMode(tool);
  };
  const runQuick = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    try { await fn(); toast?.(ok, "ok"); closeQuick(); onChanged?.(); } catch (e: any) { toast?.(e.message, "err"); } finally { setBusy(false); }
  };
  const saveIdea = () => runQuick(async () => {
    if (pid === "__new") {
      const r = await api.newIdea(text.trim().split("\n")[0].slice(0, 40), text.trim());
      go({ page: "project", id: r.project_id });
    } else await api.addNote(pid, text.trim());
  }, pid === "__new" ? "새 아이디어방을 열었습니다." : "아이디어방에 메모를 남겼습니다.");

  const tabs: { r: Route; label: string; icon: typeof IconHome; show: boolean; on: boolean }[] = [
    { r: { page: "home" }, label: "오늘", icon: IconHome, show: true, on: route.page === "home" },
    { r: { page: "projects" }, label: "과제", icon: IconProjects, show: true, on: ["projects", "project", "urgent"].includes(route.page) },
    { r: { page: "calendar" }, label: "일정", icon: IconCalendar, show: can("view_milestones_meetings"), on: route.page === "calendar" },
    { r: { page: "more" }, label: "더보기", icon: IconMore, show: true, on: ["more", "models", "improve", "research", "office", "settings", "history"].includes(route.page) },
  ];
  const shown = tabs.filter((t) => t.show);
  const AI_AT = Math.min(2, shown.length); // 오늘 · 과제 · [AI 비서] · 일정 · 더보기
  const activeTabIdx = Math.max(0, shown.findIndex((x) => x.on));
  const bleed = ["home", "projects", "more", "urgent", "models"].includes(route.page); // 스스로 여백을 두는 화면
  const backToProjects = route.page === "project" || route.page === "urgent";
  const fromToday = backToProjects && cameFrom() === "home"; // 「오늘」에서 들어왔으면 누른 행으로 돌아간다
  const scrolled = useScrolled();
  const pullable = route.page === "calendar" || route.page === "urgent" || route.page === "project"; // 「오늘」 · 과제 목록은 화면이 직접 둔다

  return (
    <div className="min-h-app bg-canvas text-fg">
      {/* 슬림 3요소 헤더: SeoulClock 제거 · 상태 칩 통합으로 제목 가용 폭 극대화 */}
      <header data-scrolled={scrolled || undefined} className="topbar glass-thin pt-safe sticky top-0 z-sticky">
        <div className="flex min-h-[3.35rem] items-center gap-2 px-2 py-1">
          {/* 4.30.0: 첫 화면은 로고에서 시작한다. 과제 전환은 바로 아래 「과제」 탭이 맡고, AI가 일할 때도 로고 크기가 그대로다 */}
          {route.page === "home" ? null : backToProjects ? (
            <button className="touch-icon shrink-0 rounded-xl text-fg active:bg-overlay/[0.08]"
              aria-label={fromToday ? "오늘 할 일로 돌아가기" : "과제 목록으로"} onClick={() => (fromToday ? backToHome() : go({ page: "projects" }))}>
              <ChevronLeft className="h-5 w-5" />
            </button>
          ) : (
            <button className="touch-icon shrink-0 rounded-xl text-fg active:bg-overlay/[0.08]"
              aria-label="과제 · 아이디어방 전환" onClick={() => setSwitcher(true)}>
              <Menu className="h-5 w-5" />
            </button>
          )}
          {route.page === "home" ? (
            <div className="flex min-w-0 flex-1 items-center pl-2">
              {/* 4.26.0: 좁은 머리줄에서는 잘리던 명판 대신 회사 로고를 크게 */}
              <img src="/brand/easytem-logo-horizontal-color.svg" alt="EASYTEM 선행연구팀 AX" className="h-auto w-[132px] shrink-0 min-[375px]:w-[144px]" draggable={false} />
            </div>
          ) : (
            <div className="min-w-0 flex-1 pr-1">
              {/* 4.30.0: 과제 화면은 큰 제목이 보이는 동안 이 자리를 비운다(ProjectWorkspace 의 data-title-seen). 같은 이름을 두 번 적지 않는다 */}
              <span className={`topbar-title line-clamp-2 break-keep font-bold text-fg-strong ${projectId ? "text-t4-sub leading-[1.26]" : "text-t3 leading-tight [text-wrap:balance]"}`}>{title}</span>
            </div>
          )}
          <div className="flex shrink-0 items-center gap-1.5 pr-1">
            <AiHeaderChip open={(id) => go({ page: "project", id })} />
            <AiQuickSheet onOpenFull={() => go({ page: "models" })} />
            <AccountButton go={go} />
          </div>
        </div>
      </header>

      <SessionExpiredBanner />
      <AccountNotice />
      <RolloutNotice go={go} toast={toast} />
      {me?.preview && (
        <div className="border-b border-line bg-surface px-4 py-2 text-xs text-fg-muted">팀원 권한 화면을 미리 보는 중입니다.</div>
      )}

      <main className="pb-tabbar min-w-0 overflow-x-clip">
        {/* 4.47.0: 달력 · 긴급업무 · 과제 화면도 당겨서 새로고침. 홈 화면 앱(standalone)에는 브라우저 새로고침이 없다 */}
        {pullable
          ? <PullToRefresh onRefresh={async () => { onChanged?.(); await pullPause(); }}>{bleed ? children : <div className="px-4 py-4">{children}</div>}</PullToRefresh>
          : bleed ? children : <div className="px-4 py-4">{children}</div>}
      </main>

      {/* 1.24.0: 별도 「AI 지시」 버튼은 두지 않는다 — 모바일 AI 진입점은 머리줄 「AI 비서」 하나. 지시 시트는 비서가 openMobileAiComposer로 연다 */}

      {/* 4.14.0 10.13: 유리 하단 메뉴 + 흰 활성 알약(200ms --ease-in-out), 아이콘은 들리거나 커지지 않는다 */}
      <nav className="glass-thin pb-safe fixed inset-x-0 bottom-0 z-dock border-t border-line" aria-label="하단 메뉴">
        <div className="relative grid h-[var(--tabbar-row-h)] px-2 py-1" style={{ gridTemplateColumns: `repeat(${shown.length + 1}, minmax(0, 1fr))` }}>
          {shown.some((x) => x.on) && (
            <span
              aria-hidden
              className="pointer-events-none absolute inset-y-1.5 left-2 rounded-2xl bg-surface shadow-raised-pill transition-transform duration-tab ease-in-out motion-reduce:transition-none"
              style={{
                width: `calc((100% - 1rem) / ${shown.length + 1})`,
                transform: `translateX(${(activeTabIdx >= AI_AT ? activeTabIdx + 1 : activeTabIdx) * 100}%)`,
              }}
            />
          )}
          {shown.map(({ r, label, icon: Icon, on }, i) => (
            <Fragment key={label}>
            {i === AI_AT && <CopilotTab connected={connected} onHold={() => setMode("voice")} />}
            <button onClick={() => { haptic("tick"); go(r); }}
              aria-current={on ? "page" : undefined}
              className={`relative z-10 flex min-h-[44px] flex-col items-center justify-center gap-0.5 rounded-xl text-meta transition-colors press ${
                on ? "text-fg-strong" : "text-fg-muted"}`}>
              <Icon className={`h-[19px] w-[19px] ${on ? "text-accent-icon" : ""}`} />
              <span className={on ? "font-semibold text-fg-strong" : "font-medium"}>{label}</span>
            </button>
            </Fragment>
          ))}
        </div>
      </nav>

      <MobileBottomSheet open={!!quickP} onClose={() => setQuickPid("")} title={quickP?.project_name ?? "과제"}>
        <div className="quick-menu" role="group" aria-label="빠른 메뉴">
          <button type="button" onClick={() => { const id = quickPid; setQuickPid(""); openAiSheet(id); }}><OpticalAperture size={20} />AI 에게 지시</button>
          <button type="button" onClick={() => { setQuickPid(""); setMode("photo"); }}><IconCamera className="h-5 w-5" aria-hidden />현장 사진</button>
          {can("report_bottlenecks") && <button type="button" onClick={() => { setBnInit({ project_id: quickPid }); setQuickPid(""); setBn(true); }}><IconBottleneck className="h-5 w-5" aria-hidden />병목 · 지연 보고</button>}
          {quickSlack && <a href={quickSlack} target="_blank" rel="noreferrer" onClick={() => setQuickPid("")}><IconOpen className="h-5 w-5" aria-hidden />Slack 스레드 열기</a>}
          <button type="button" onClick={() => { const id = quickPid; setQuickPid(""); go({ page: "project", id }); }}><IconNext className="h-5 w-5" aria-hidden />과제 열기</button>
        </div>
      </MobileBottomSheet>

      <ProjectSwitchSheet open={switcher} onClose={() => setSwitcher(false)} projects={projects} current={projectId} go={go} />

      {/* 전역 모바일 AI 컴포저 시트 */}
      {toast && (
        <MobileAiCommandSheet
          open={aiOpen}
          onClose={() => setAiOpen(false)}
          projects={projects}
          initialProjectId={aiTargetId}
          initialPrompt={aiInitPrompt}
          toast={toast}
          onSent={(openPid, isNew) => {
            onChanged?.();
            // 1.24.0: 기존 과제 지시는 지금 화면에 머물며 「오늘」의 진행 단계 · 최근 결과로 확인한다
            if (openPid && isNew) go({ page: "project", id: openPid });
          }}
          onQuickTool={handleQuickTool}
        />
      )}

      {/* 보조 빠른 입력 시트들 (사진 · 병목 · 아이디어 · 마일스톤) */}
      <MobileBottomSheet open={mode === "idea"} onClose={closeQuick} title="아이디어방 메모" keyboardDock
        locked={busy}
        footer={<div className="win-f"><button className="btn-ghost" disabled={busy} onClick={closeQuick}>취소</button>
          <button className="btn-primary" disabled={busy || !pid || !text.trim()} onClick={saveIdea}>{busy ? "저장 중…" : "저장"}</button></div>}>
        <div className="win-form">
          <label className="wide"><span className="label">아이디어방</span>
            <select className="input" value={pid} onChange={(e) => setPid(e.target.value)}>
              <option value="">선택하세요</option>
              {ideas.map((p) => <option key={p.project_id} value={p.project_id}>{p.project_name}</option>)}
              {can("create_ideas") && <option value="__new">+ 새 아이디어방 열기 (첫 줄이 이름)</option>}
            </select></label>
          <label className="wide"><span className="label">메모</span>
            <textarea className="input h-32" value={text} onChange={(e) => setText(e.target.value)} placeholder="떠오른 아이디어, 참고 자료, 질문" /></label>
          <p className="wide">Slack 과제 채널에도 남습니다.</p>
        </div>
      </MobileBottomSheet>
      <MobileBottomSheet open={mode === "milestone"} onClose={closeQuick} title="마일스톤 추가" keyboardDock
        locked={busy}
        footer={<div className="win-f"><button className="btn-ghost" disabled={busy} onClick={closeQuick}>취소</button>
          <button className="btn-primary" disabled={busy || !titleText.trim() || !due}
            onClick={() => runQuick(() => api.createItem({ item_type: "milestone", title: titleText.trim(), project_id: pid, due_date: due }), "마일스톤을 추가했습니다.")}>{busy ? "추가 중…" : "추가"}</button></div>}>
        <div className="win-form">
          <label className="wide"><span className="label">과제</span>
            <select className="input" value={pid} onChange={(e) => setPid(e.target.value)}>
              <option value="">공통 일정 (과제 없음)</option>
              {projects.filter((p) => p.lifecycle_stage !== "IDEA").map((p) => <option key={p.project_id} value={p.project_id}>{pickLabel(p, projects)}</option>)}
            </select></label>
          <label className="wide"><span className="label">제목</span>
            <input className="input" value={titleText} onChange={(e) => setTitleText(e.target.value)} placeholder="예: 1차 목업 조립 완료" /></label>
          <label className="wide"><span className="label">날짜</span>
            <input type="date" className="input" value={due} onChange={(e) => setDue(e.target.value)} /></label>
        </div>
      </MobileBottomSheet>
      {bn && toast && <BottleneckModal projects={projects} toast={toast} onClose={() => { setBn(false); setBnInit(undefined); }} initial={bnInit}
        onSaved={() => { setBn(false); setBnInit(undefined); onChanged?.(); }} />}
      {toast && <FieldCapture open={mode === "photo"} onClose={closeQuick} projects={projects} toast={toast} onDone={onChanged ?? (() => undefined)} defaultProjectId={projectId} />}
      {toast && <VoiceMemo open={mode === "voice"} onClose={closeQuick} projects={projects} toast={toast} onDone={onChanged ?? (() => undefined)}
        onBottleneck={(init) => { setMode(""); setBnInit(init); setBn(true); }} />}
    </div>
  );
}

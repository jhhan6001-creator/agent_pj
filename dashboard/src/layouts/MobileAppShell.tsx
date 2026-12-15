import SeoulClock from "../components/SeoulClock";
// v0.91 모바일 레이아웃 (< 768px)
//  ┌ 슬림 상단 헤더 48px (sticky · 안전영역): [☰ 과제·아이디어방 전환 시트] 제목 ··· ● 실시간
//  ├ 본문 (가로 스크롤 금지 · 하단 탭 바 높이만큼 여백)
//  ├ 빠른 입력 FAB (+) — 하단 탭 바 바로 위 우측: [병목·지연 보고] [아이디어방 메모] [마일스톤 추가]
//  └ 하단 고정 4탭 바 56px + env(safe-area-inset-bottom): 현황 · 리서치 · 일정 · 더보기
import { useState } from "react";
import { AlertTriangle, CalendarDays, CalendarPlus, Camera, Database, Home, Menu, Mic, MoreHorizontal, NotebookPen, Plus } from "lucide-react";
import { api, type Bottleneck, type Project, projectLabel } from "../api/client";
import { useAuth } from "../context/AuthContext";
import BottleneckModal from "../components/BottleneckModal";
import MobileBottomSheet from "../components/MobileBottomSheet";
import { SessionExpiredBanner } from "../components/SessionExpiredBanner";
import type { Route, ShellProps } from "./AppShell";
import { BottleneckMark } from "../components/Glyphs";
import { AiHeaderChip, ProjectAiMark } from "../components/AiSignals";
import AiQuickSheet from "../components/AiQuickSheet";
import { FieldCapture, VoiceMemo } from "../components/FieldCapture";

const PAGE_TITLE: Record<string, string> = {
  home: "이지템 AX 현황", calendar: "일정 및 달력", research: "리서치 · 근거 DB", improve: "지식·기준 관리",
  models: "내 AI 연결", more: "더보기",
};

function ProjectSwitchSheet({ open, onClose, projects, current, go }: {
  open: boolean; onClose: () => void; projects: Project[]; current: string; go: (r: Route) => void;
}) {
  const active = projects.filter((p) => (p.lifecycle_stage ?? "ACTIVE") === "ACTIVE");
  const ideas = projects.filter((p) => p.lifecycle_stage === "IDEA");
  const row = (p: Project, hollow = false) => (
    <button key={p.project_id} onClick={() => { onClose(); go({ page: "project", id: p.project_id }); }}
      className={`touch flex w-full items-center gap-3 px-4 py-2 text-left ${current === p.project_id ? "bg-ink-800" : ""}`}>
      <ProjectAiMark p={p} hollow={hollow} />
      <span className="min-w-0 flex-1 truncate text-base text-zinc-100">{p.project_name}</span>
      {!!p.bottleneck_count && <BottleneckMark red={p.bottleneck_alert === "red"} title={p.bottleneck_tag} />}
      {p.project_code && <span className="num shrink-0 text-xs text-zinc-400">{p.project_code}</span>}
    </button>
  );
  return (
    <MobileBottomSheet open={open} onClose={onClose} title="과제 · 아이디어방 전환">
      <div className="px-4 pb-1 pt-3 text-xs font-medium text-[#A1A1AA]">정식 과제 ({active.length})</div>
      <div className="divide-y divide-line">{active.length ? active.map((p) => row(p)) : <div className="px-4 py-3 text-sm text-zinc-400">없음</div>}</div>
      <div className="px-4 pb-1 pt-4 text-xs font-medium text-[#A1A1AA]">아이디어방 ({ideas.length})</div>
      <div className="divide-y divide-line pb-3">{ideas.length ? ideas.map((p) => row(p, true)) : <div className="px-4 py-3 text-sm text-zinc-400">없음</div>}</div>
    </MobileBottomSheet>
  );
}

type Quick = "" | "menu" | "idea" | "milestone" | "photo" | "voice";
const todayStr = () => new Date().toLocaleDateString("sv-SE");

function QuickAdd({ projects, toast, onChanged, go }: {
  projects: Project[]; toast: (t: string, tone?: "info" | "ok" | "err") => void; onChanged: () => void; go: (r: Route) => void;
}) {
  const { can } = useAuth();
  const [mode, setMode] = useState<Quick>("");
  const [bn, setBn] = useState(false);
  const [bnInit, setBnInit] = useState<Partial<Bottleneck> | undefined>(undefined);
  const [pid, setPid] = useState("");
  const [text, setText] = useState("");
  const [title, setTitle] = useState("");
  const [due, setDue] = useState(todayStr());
  const [busy, setBusy] = useState(false);
  const ideas = projects.filter((p) => p.lifecycle_stage === "IDEA");
  const items = [
    { id: "photo", label: "실험 사진·파형 찍어 올리기", desc: "오실로스코프 파형 · 열화상 · 시제품 사진을 과제에 첨부", icon: Camera, show: can("run_commands") || can("report_bottlenecks") },
    { id: "voice", label: "10초 음성 메모", desc: "말하면 병목 보고 또는 아이디어방 메모로 정리", icon: Mic, show: can("run_commands") || can("report_bottlenecks") },
    { id: "bn", label: "병목·지연 보고", desc: "타 부서·업체·부품 지연을 한 줄로 등록", icon: AlertTriangle, show: can("report_bottlenecks") },
    { id: "idea", label: "아이디어방 메모", desc: "아이디어방에 떠오른 생각을 바로 기록", icon: NotebookPen, show: can("run_commands") },
    { id: "milestone", label: "마일스톤 추가", desc: "과제 일정(마일스톤)을 달력에 추가", icon: CalendarPlus, show: can("manage_milestones_meetings") },
  ].filter((x) => x.show);
  if (!items.length) return null;
  const close = () => { setMode(""); setText(""); setTitle(""); setPid(""); setDue(todayStr()); };
  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    try { await fn(); toast(ok, "ok"); close(); onChanged(); } catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };
  const saveIdea = () => run(async () => {
    if (pid === "__new") {
      const r = await api.newIdea(text.trim().split("\n")[0].slice(0, 40), text.trim());
      go({ page: "project", id: r.project_id });
    } else await api.addNote(pid, text.trim());
  }, pid === "__new" ? "새 아이디어방을 열었습니다." : "아이디어방에 메모를 남겼습니다.");

  return (
    <>
      <button aria-label="빠른 입력" onClick={() => setMode("menu")}
        className="fixed right-4 z-30 flex h-12 w-12 items-center justify-center rounded-sm bg-[#FAFAFA] text-[#09090B] shadow-lg active:bg-zinc-300"
        style={{ bottom: "calc(var(--tabbar-h) + 1rem)" }}>
        <Plus className="h-6 w-6" />
      </button>
      <MobileBottomSheet open={mode === "menu"} onClose={close} title="빠른 입력">
        <div className="divide-y divide-line pb-2">
          {items.map(({ id, label, desc, icon: Icon }) => (
            <button key={id} className="touch flex w-full items-center gap-3 px-4 py-3 text-left"
              onClick={() => { if (id === "bn") { setMode(""); setBn(true); } else setMode(id as Quick); }}>
              <Icon className="h-5 w-5 shrink-0 text-zinc-300" />
              <span className="min-w-0 flex-1"><span className="block text-base text-zinc-100">{label}</span>
                <span className="block truncate text-xs text-zinc-400">{desc}</span></span>
            </button>
          ))}
        </div>
      </MobileBottomSheet>
      <MobileBottomSheet open={mode === "idea"} onClose={close} title="아이디어방 메모"
        footer={<div className="grid grid-cols-2 gap-2"><button className="btn-ghost justify-center" onClick={close}>취소</button>
          <button className="btn-primary justify-center" disabled={busy || !pid || !text.trim()} onClick={saveIdea}>저장</button></div>}>
        <div className="space-y-3 px-4 py-3">
          <label className="block"><span className="label">아이디어방</span>
            <select className="input" value={pid} onChange={(e) => setPid(e.target.value)}>
              <option value="">선택하세요</option>
              {ideas.map((p) => <option key={p.project_id} value={p.project_id}>{p.project_name}</option>)}
              <option value="__new">+ 새 아이디어방 열기 (첫 줄이 이름)</option>
            </select></label>
          <textarea className="input h-32" value={text} onChange={(e) => setText(e.target.value)}
            placeholder="떠오른 아이디어 · 참고 자료 · 질문 (Slack 과제 채널에도 남습니다)" />
        </div>
      </MobileBottomSheet>
      <MobileBottomSheet open={mode === "milestone"} onClose={close} title="마일스톤 추가"
        footer={<div className="grid grid-cols-2 gap-2"><button className="btn-ghost justify-center" onClick={close}>취소</button>
          <button className="btn-primary justify-center" disabled={busy || !title.trim() || !due}
            onClick={() => run(() => api.createItem({ item_type: "milestone", title: title.trim(), project_id: pid, due_date: due }), "마일스톤을 추가했습니다.")}>추가</button></div>}>
        <div className="space-y-3 px-4 py-3">
          <label className="block"><span className="label">과제</span>
            <select className="input" value={pid} onChange={(e) => setPid(e.target.value)}>
              <option value="">공통 일정 (과제 없음)</option>
              {projects.filter((p) => p.lifecycle_stage !== "IDEA").map((p) => <option key={p.project_id} value={p.project_id}>{projectLabel(p)}</option>)}
            </select></label>
          <label className="block"><span className="label">제목</span>
            <input className="input" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="예: 1차 목업 조립 완료" /></label>
          <label className="block"><span className="label">날짜</span>
            <input type="date" className="input" value={due} onChange={(e) => setDue(e.target.value)} /></label>
        </div>
      </MobileBottomSheet>
      {bn && <BottleneckModal projects={projects} toast={toast} onClose={() => { setBn(false); setBnInit(undefined); }} initial={bnInit}
        onSaved={() => { setBn(false); setBnInit(undefined); onChanged(); }} />}
      <FieldCapture open={mode === "photo"} onClose={close} projects={projects} toast={toast} onDone={onChanged} />
      <VoiceMemo open={mode === "voice"} onClose={close} projects={projects} toast={toast} onDone={onChanged}
        onBottleneck={(init) => { setMode(""); setBnInit(init); setBn(true); }} />
    </>
  );
}

export default function MobileAppShell({ route, go, projects, connected, health, children, toast, onChanged }: ShellProps) {
  const { me, can } = useAuth();
  const [switcher, setSwitcher] = useState(false);
  const projectId = route.page === "project" ? route.id : "";
  const title = projectId ? (projects.find((p) => p.project_id === projectId)?.project_name ?? "과제") : PAGE_TITLE[route.page] ?? "이지템 AX";
  const tabs: { r: Route; label: string; icon: typeof Home; show: boolean; on: boolean }[] = [
    { r: { page: "home" }, label: "현황", icon: Home, show: true, on: route.page === "home" || route.page === "project" },
    { r: { page: "research" }, label: "리서치", icon: Database, show: can("view_artifacts"), on: route.page === "research" },
    { r: { page: "calendar" }, label: "일정", icon: CalendarDays, show: can("view_milestones_meetings"), on: route.page === "calendar" },
    { r: { page: "more" }, label: "더보기", icon: MoreHorizontal, show: true, on: ["more", "models", "improve"].includes(route.page) },
  ];
  const shown = tabs.filter((t) => t.show);
  const bleed = route.page === "home" || route.page === "more";
  const fab = ["home", "calendar"].includes(route.page); // 과제 화면은 하단 승인 바와 겹치지 않게 제외

  return (
    <div className="min-h-app bg-ink-950 text-zinc-200">
      <header className="pt-safe sticky top-0 z-30 border-b border-line bg-ink-950/95 backdrop-blur">
        <div className="flex h-12 items-center gap-1 pr-3">
          <button className="touch-icon text-zinc-200" aria-label="과제 · 아이디어방 전환" onClick={() => setSwitcher(true)}>
            <Menu className="h-5 w-5" />
          </button>
          <img src="/brand/easytem-symbol-ondark.svg" alt="" aria-hidden className="mr-1.5 h-6 w-6 shrink-0" draggable={false} />
          <span className="min-w-0 flex-1 truncate text-base font-semibold text-zinc-100">{title}</span>
          <SeoulClock />
          <AiHeaderChip open={(id) => go({ page: "project", id })} />
          <AiQuickSheet onOpenFull={() => go({ page: "models" })} />
          <span className="flex shrink-0 items-center gap-1.5 pl-1 text-xs text-zinc-400" title="실시간 연결 (끊기면 자동으로 다시 연결합니다)"
            aria-label={connected ? "실시간 연결됨" : "재연결 중"}>
            <span className={`h-2 w-2 rounded-full ${connected ? "bg-emerald-500" : "live-dot bg-amber-500"}`} />
            {health?.mock ? "모의" : ""}
          </span>
        </div>
      </header>
      <SessionExpiredBanner />
      {me?.preview && (
        <div className="border-b border-line bg-ink-900 px-4 py-2 text-xs text-zinc-400">팀원 권한 화면을 미리 보는 중입니다.</div>
      )}
      <main className="pb-tabbar min-w-0 overflow-x-clip">
        {bleed ? children : <div className="px-4 py-4">{children}</div>}
      </main>
      {fab && toast && <QuickAdd projects={projects} toast={toast} onChanged={onChanged ?? (() => undefined)} go={go} />}
      <nav className="pb-safe fixed inset-x-0 bottom-0 z-30 border-t border-line bg-ink-900/95 backdrop-blur" aria-label="하단 메뉴">
        <div className="relative grid h-14" style={{ gridTemplateColumns: `repeat(${shown.length}, minmax(0, 1fr))` }}>
          {/* Platform 1.0.2: 선택한 탭 위 1px 선이 탭 사이를 미끄러져 이동 */}
          {shown.some((x) => x.on) && (
            <span aria-hidden className="absolute -top-px left-0 h-px bg-brand transition-transform duration-300 ease-[cubic-bezier(0.16,1,0.3,1)]"
              style={{ width: `${100 / shown.length}%`, transform: `translateX(${shown.findIndex((x) => x.on) * 100}%)` }} />
          )}
          {shown.map(({ r, label, icon: Icon, on }) => (
            <button key={label} onClick={() => go(r)} aria-current={on ? "page" : undefined}
              className={`flex min-h-[44px] flex-col items-center justify-center gap-0.5 text-xs transition-colors active:bg-[#1C1C21] ${
                on ? "text-zinc-50" : "text-zinc-400"}`}>
              <Icon className={`h-5 w-5 transition-transform duration-200 ${on ? "-translate-y-px" : ""}`} />
              <span className={on ? "font-semibold" : ""}>{label}</span>
            </button>
          ))}
        </div>
      </nav>
      <ProjectSwitchSheet open={switcher} onClose={() => setSwitcher(false)} projects={projects} current={projectId} go={go} />
    </div>
  );
}

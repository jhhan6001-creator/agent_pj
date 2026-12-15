// v0.91 모바일 현황 (< 768px) — StatusHome 이 같은 데이터를 넘겨 준다
//  ┌ AI 작업 슬림 라이브 배너 (실행 중일 때만)
//  ├ 1px 헤어라인 2×2 KPI: 정식 과제 · 승인·보완 · 아이디어방 · 병목·지연 (누르면 바텀 시트)
//  ├ 가로 스냅 필터 칩: 전체 · 정식 과제 · 승인 대기 · 병목 · 마일스톤 · 아이디어방
//  ├ 세그먼트 탭: 과제 | 팀원활동 | AI작업
//  └ 2줄 고밀도 리스트(최소 64px) + 좌·우 스와이프 퀵 액션 (승인/보완 요청 · 해소/연기 · 완료/연기)
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowUpRight, ChevronRight } from "lucide-react";
import {
  api, dday, type AgentTelemetry, type BnList, type Bottleneck, type BusEvent, type MMItem, type PendingAction, type Project,
  type ProjectSegments, type Pulse8,
} from "../api/client";
import AgentTelemetryPanel from "./AgentTelemetryPanel";
import { MemoSheet } from "./MobileBottomSheet";
import MobileBottomSheet from "./MobileBottomSheet";
import PullToRefresh from "./PullToRefresh";
import SegmentedTrackBar from "./SegmentedTrackBar";
import SwipeableRow, { useUndo } from "./SwipeableRow";
import TeamPulseMatrix from "./TeamPulseMatrix";
import { SIGNAL_META, clean } from "./ui";
import type { InspectKey } from "./InspectorDrawer";
import { useAuth } from "../context/AuthContext";
import { AnimatedNumber } from "./motion";
import { BottleneckMark, StatusMark, TrackIcon } from "./Glyphs";
import OnboardingCard from "./OnboardingCard";
import { EngineGlyph } from "./AiSignals";

type Chip = "all" | "active" | "pending" | "bottleneck" | "milestone" | "idea";
type Tab = "projects" | "team" | "ai";
const CHIPS: { id: Chip; label: string }[] = [
  { id: "all", label: "전체" }, { id: "active", label: "정식 과제" }, { id: "pending", label: "승인 대기" },
  { id: "bottleneck", label: "병목" }, { id: "milestone", label: "마일스톤" }, { id: "idea", label: "아이디어방" },
];

/** 날짜 문자열(YYYY-MM-DD)에 n일 더하기 — 순수 함수 */
export function addDays(base: string, n: number): string {
  const d = base ? new Date(`${base}T00:00:00`) : new Date();
  if (isNaN(d.getTime())) return addDays("", n);
  d.setDate(d.getDate() + n);
  return d.toLocaleDateString("sv-SE");
}

function Kpi({ label, value, tone = "text-white", sub, onClick }: { label: string; value: number; tone?: string; sub?: string; onClick: () => void }) {
  return (
    <button onClick={onClick} className="flex min-h-[5.2rem] flex-col justify-center px-4 py-3 text-left transition-colors active:bg-[#1C1C21]">
      <span className="flex items-center gap-1 text-sm text-[#A1A1AA]">{label}<ArrowUpRight className="h-3.5 w-3.5 text-zinc-500" /></span>
      <span className="flex items-baseline gap-2">
        <AnimatedNumber value={value} className={`font-mono text-[1.75rem] font-semibold leading-tight tabular-nums transition-colors duration-300 ${tone}`} />
        {sub && <span className="truncate text-xs text-zinc-400">{sub}</span>}
      </span>
    </button>
  );
}

function SecH({ children, count }: { children: string; count: number }) {
  return (
    <div className="flex min-h-[2.6rem] items-center gap-2 border-b border-line px-4 text-xs font-semibold uppercase tracking-wide text-[#A1A1AA]">
      {children}<span className="mono font-normal normal-case">{count}</span>
    </div>
  );
}

const rowCls = "flex min-h-[64px] w-full items-center gap-3 px-4 py-2.5 text-left transition-colors active:bg-[#1C1C21]";

export default function MobileStatusHome({ projects, segments, pending, bn, telemetry, pulse, progress, setInspect, onOpen, toast, refresh, top }: {
  projects: Project[]; segments: ProjectSegments[]; pending: PendingAction[]; bn: BnList | null; telemetry: AgentTelemetry | null;
  pulse: Pulse8 | null; progress: BusEvent[]; setInspect: (k: InspectKey | null) => void; onOpen: (id: string) => void;
  toast: (t: string, tone?: "info" | "ok" | "err") => void; refresh: () => Promise<void> | void; top?: React.ReactNode;
}) {
  const { can } = useAuth();
  const undo = useUndo();
  const [chip, setChip] = useState<Chip>("all");
  const [tab, setTab] = useState<Tab>("projects");
  const [ms, setMs] = useState<MMItem[]>([]);
  const [msManage, setMsManage] = useState(false);
  const [revise, setRevise] = useState<PendingAction | null>(null);
  const [postpone, setPostpone] = useState<{ kind: "bn"; b: Bottleneck } | { kind: "ms"; m: MMItem } | null>(null);
  const [reason, setReason] = useState<Bottleneck | null>(null);

  const loadMs = useCallback(() => {
    if (!can("view_milestones_meetings")) return;
    api.milestones("", false).then((r) => { setMs(r.milestones); setMsManage(r.can_manage); }).catch(() => undefined);
  }, [can]);
  useEffect(() => { loadMs(); }, [loadMs, projects]);

  const active = projects.filter((p) => (p.lifecycle_stage ?? "ACTIVE") === "ACTIVE");
  const ideas = projects.filter((p) => p.lifecycle_stage === "IDEA");
  const segOf = (pid: string) => segments.find((s) => s.project_id === pid);
  const runs = telemetry?.running ?? [];
  const runningN = runs.length || projects.filter((p) => p.busy).length;
  const lastMsg = [...progress].reverse().find((e) => e.message && (!runs.length || runs.some((r) => r.project_id === e.project_id)));
  const pendingShown = pending.filter((a) => !undo.pending(`approve:${a.project_id}`));
  const bnItems = (bn?.items ?? []).filter((b) => !undo.pending(`bn:${b.id}`));
  const msItems = useMemo(() => ms.filter((m) => m.status !== "done" && m.due_date && !undo.pending(`ms:${m.id}`))
    .sort((a, b) => a.due_date.localeCompare(b.due_date)).slice(0, 8), [ms, undo]);
  const nextDue = (pid: string) => ms.filter((m) => m.project_id === pid && m.status !== "done" && m.due_date)
    .sort((a, b) => a.due_date.localeCompare(b.due_date))[0];
  const show = (c: Chip) => chip === "all" || chip === c;

  const approve = (a: PendingAction) => undo.schedule(`approve:${a.project_id}`, `'${a.project_name}' 승인`, async () => {
    const r = await api.approve(a.project_id);
    toast(`승인했습니다${r.slack_notified ? " · Slack 스레드에도 알렸습니다" : ""}.`, "ok");
  });
  const resolveBn = (b: Bottleneck) => undo.schedule(`bn:${b.id}`, `'${b.title}' 해소 처리`, async () => {
    await api.resolveBottleneck(b.id, "모바일에서 해소 처리");
    toast("병목을 해소 처리했습니다.", "ok");
  });
  const doneMs = (m: MMItem) => undo.schedule(`ms:${m.id}`, `'${m.title}' 완료 처리`, async () => {
    await api.updateItem(m.id, { status: "done" });
    toast("마일스톤을 완료 처리했습니다.", "ok");
    loadMs();
  });
  const doPostpone = async (n: number) => {
    if (!postpone) return;
    try {
      if (postpone.kind === "bn") {
        const to = addDays(postpone.b.expected_resolve_date || "", n);
        await api.updateBottleneck(postpone.b.id, { expected_resolve_date: to });
        toast(`해소 예정일을 ${to} 로 미뤘습니다.`, "ok");
      } else {
        const to = addDays(postpone.m.due_date, n);
        await api.updateItem(postpone.m.id, { due_date: to });
        toast(`'${postpone.m.title}' 일정을 ${to} 로 미뤘습니다.`, "ok");
        loadMs();
      }
      setPostpone(null);
      await refresh();
    } catch (e: any) { toast(e.message, "err"); }
  };
  const canGate = can("approve_gates");
  const canBn = !!bn?.can_report;

  const pendingRow = (a: PendingAction, key: string, body: React.ReactNode) => (
    <SwipeableRow key={key}
      onRight={a.can_approve && canGate ? { label: "즉시 승인", tone: "ok", run: () => approve(a) } : undefined}
      onLeft={a.can_approve && canGate ? { label: "보완 요청", tone: "warn", run: () => setRevise(a) } : undefined}>
      {body}
    </SwipeableRow>
  );

  return (
    <PullToRefresh onRefresh={async () => { await refresh(); loadMs(); }}>
      <OnboardingCard compact />
      {top}
      {runningN > 0 && (
        <button onClick={() => setInspect("agent_runs")}
          className="flex min-h-[44px] w-full items-center gap-2 border-b border-[#1E3A8A]/60 bg-[#0B1220] px-4 text-left text-sm text-[#BFDBFE]">
          <span className="h-2 w-2 shrink-0 live-dot rounded-full bg-[#73B956]" />
          <span className="shrink-0 font-semibold">AI 작업 {runningN}건 실행 중</span>
          <span className="min-w-0 flex-1 truncate text-xs text-[#93C5FD]">{clean(lastMsg?.message)}</span>
          <ChevronRight className="h-4 w-4 shrink-0" />
        </button>
      )}
      <div className="grid grid-cols-2 divide-x divide-line border-b border-line">
        <Kpi label="정식 과제" value={active.length} onClick={() => setInspect("active_projects")}
          sub={segments.some((s) => s.rejections) ? `보완 ${segments.reduce((n, s) => n + s.rejections, 0)}` : undefined} />
        <Kpi label="승인·보완" value={pending.length} onClick={() => setInspect("pending_actions")}
          tone={pending.some((p) => p.kind === "gate") ? "text-[#E94F45]" : "text-white"} />
      </div>
      <div className="grid grid-cols-2 divide-x divide-line border-b border-line">
        <Kpi label="아이디어방" value={ideas.length} onClick={() => setInspect("idea_rooms")} />
        {can("view_milestones_meetings")
          ? <Kpi label="병목·지연" value={bn?.summary.open ?? 0} onClick={() => setInspect("bottlenecks")}
            tone={bn?.summary.alert ? "text-[#E94F45]" : bn?.summary.open ? "text-[#F59E0B]" : "text-white"}
            sub={bn?.summary.open ? `최장 D+${bn.summary.max_days}` : undefined} />
          : <Kpi label="AI 작업" value={runningN} onClick={() => setInspect("agent_runs")} tone={runningN ? "text-[#73B956]" : "text-white"} />}
      </div>

      <div className="flex border-b border-line" role="tablist" aria-label="보기 전환">
        {([["projects", "과제"], ["team", "팀원활동"], ["ai", "AI작업"]] as [Tab, string][]).map(([id, label]) => (
          <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)}
            className={`min-h-[44px] flex-1 border-b-2 text-sm transition-colors active:bg-[#1C1C21] ${
              tab === id ? "border-brand font-semibold text-zinc-50" : "border-transparent text-zinc-400"}`}>{label}</button>
        ))}
      </div>

      {tab === "projects" && (
        <>
          <div className="no-scrollbar flex snap-x gap-2 overflow-x-auto border-b border-line px-4 py-2.5">
            {CHIPS.map((c) => (
              <button key={c.id} onClick={() => setChip(c.id)} aria-pressed={chip === c.id}
                className={`min-h-[36px] shrink-0 snap-start rounded-sm border px-3 text-sm transition-colors ${
                  chip === c.id ? "border-zinc-200 bg-zinc-100 text-zinc-900" : "border-line-strong text-zinc-300 active:bg-[#1C1C21]"}`}>
                {c.label}
              </button>
            ))}
          </div>
          {(canGate || canBn) && (
            <div className="border-b border-line px-4 py-1.5 text-xs text-zinc-400">항목을 오른쪽으로 밀면 승인·해소·완료, 왼쪽으로 밀면 보완 요청·연기입니다.</div>
          )}

          {show("pending") && pendingShown.length > 0 && (
            <section className="border-b border-line">
              <SecH count={pendingShown.length}>승인 대기</SecH>
              <div className="divide-y divide-line">
                {pendingShown.map((a) => pendingRow(a, a.project_id, (
                  <button className={rowCls} onClick={() => onOpen(a.project_id)}>
                    <StatusMark shape={a.kind === "gate" ? "stop" : "warn"} className={a.kind === "gate" ? "text-[#E94F45]" : "text-amber-500"} title={a.kind === "gate" ? "팀장 승인 필요" : "확인 필요"} />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-base text-zinc-100">{a.project_name}</span>
                      <span className="block truncate text-xs text-zinc-400">{a.label}{a.issue ? ` · ${clean(a.issue)}` : ""}</span>
                    </span>
                    <ChevronRight className="h-4 w-4 shrink-0 text-zinc-500" />
                  </button>
                )))}
              </div>
            </section>
          )}

          {show("bottleneck") && can("view_milestones_meetings") && (chip === "bottleneck" || bnItems.length > 0) && (
            <section className="border-b border-line">
              <SecH count={bnItems.length}>병목·지연</SecH>
              {bnItems.length === 0 && <div className="px-4 py-4 text-sm text-zinc-400">지금 걸려 있는 병목·지연이 없습니다.</div>}
              <div className="divide-y divide-line">
                {bnItems.map((b) => (
                  <SwipeableRow key={b.id}
                    onRight={canBn ? { label: "해소 처리", tone: "ok", run: () => resolveBn(b) } : undefined}
                    onLeft={canBn ? { label: "연기 · 사유", tone: "warn", run: () => setPostpone({ kind: "bn", b }) } : undefined}>
                    <button className={rowCls} onClick={() => setInspect("bottlenecks")}>
                      <BottleneckMark red={b.alert === "red"} />
                      <span className="min-w-0 flex-1">
                        <span className="flex items-center gap-2">
                          <span className="min-w-0 flex-1 truncate text-base text-zinc-100">{b.title}</span>
                          <span className={`mono shrink-0 ${b.alert === "red" ? "text-rose-300" : "text-amber-300"}`}>{b.d_label}</span>
                        </span>
                        <span className="block truncate text-xs text-zinc-400">
                          {b.project_name || "공통"} · {b.category_label}{b.counterparty ? ` · ${b.counterparty}` : ""}
                          {b.expected_resolve_date ? ` · 해소 예정 ${b.expected_resolve_date.slice(5)}${b.overdue ? " (초과)" : ""}` : ""}
                        </span>
                      </span>
                    </button>
                  </SwipeableRow>
                ))}
              </div>
            </section>
          )}

          {show("active") && (
            <section className="border-b border-line">
              <SecH count={active.length}>Active Projects</SecH>
              {active.length === 0 && <div className="px-4 py-5 text-sm text-zinc-400">정식 과제가 없습니다. 아이디어방에서 개요서가 정리되면 [정식 프로젝트 발의]로 전환하세요.</div>}
              <div className="divide-y divide-line">
                {active.map((p) => {
                  const s = segOf(p.project_id);
                  const cur = s?.segments[s.current_index];
                  const sig = SIGNAL_META[p.signal] ?? SIGNAL_META.ok;
                  const due = nextDue(p.project_id);
                  const dd = due ? dday(due.due_date) : null;
                  const pa = pending.find((a) => a.project_id === p.project_id);
                  const row = (
                    <button className={rowCls} onClick={() => onOpen(p.project_id)}>
                      <span className="min-w-0 flex-1">
                        <span className="flex items-center gap-2">
                          <span className="min-w-0 flex-1 truncate text-base font-medium text-zinc-100">{p.project_name}</span>
                          {p.track_name && <span className="tag max-w-[9rem] shrink-0 gap-1"><TrackIcon type={p.track_type} name={p.track_name} size={16} className="" /><span className="truncate">{p.track_name}</span></span>}
                        </span>
                        <span className="mt-1 flex items-center gap-2">
                          <SegmentedTrackBar segments={s?.segments ?? []} compact />
                          <span className="min-w-0 flex-1 truncate text-xs text-zinc-400">
                            {s ? `${s.progress_pct}%` : ""}{cur ? ` · ${s && s.rejections ? "보완 필요" : cur.label}` : ""}
                            {dd ? ` · ${dd.label}` : ""}
                          </span>
                          <span className={`inline-flex shrink-0 items-center gap-1 text-xs ${p.busy ? "text-[#5FD4DA]" : sig.text}`}>
                            {p.busy ? <EngineGlyph size={14} /> : <StatusMark shape={sig.shape} className={sig.mark} />}
                            {p.busy ? "엔진 실행 중" : sig.label}
                          </span>
                        </span>
                        {p.bottleneck_tag && <span className={`bn-tag mt-1 ${p.bottleneck_alert === "red" ? "bn-tag-red" : ""}`}>{p.bottleneck_tag}</span>}
                      </span>
                      <ChevronRight className="h-4 w-4 shrink-0 text-zinc-500" />
                    </button>
                  );
                  return pa && !undo.pending(`approve:${pa.project_id}`) ? pendingRow(pa, p.project_id, row) : <div key={p.project_id}>{row}</div>;
                })}
              </div>
            </section>
          )}

          {show("milestone") && can("view_milestones_meetings") && (chip === "milestone" || msItems.length > 0) && (
            <section className="border-b border-line">
              <SecH count={msItems.length}>다가오는 마일스톤</SecH>
              {msItems.length === 0 && <div className="px-4 py-4 text-sm text-zinc-400">예정된 마일스톤이 없습니다.</div>}
              <div className="divide-y divide-line">
                {msItems.map((m) => {
                  const dd = dday(m.due_date);
                  const pname = projects.find((p) => p.project_id === m.project_id)?.project_name || "공통";
                  return (
                    <SwipeableRow key={m.id}
                      onRight={msManage ? { label: "완료 처리", tone: "ok", run: () => doneMs(m) } : undefined}
                      onLeft={msManage ? { label: "일정 연기", tone: "warn", run: () => setPostpone({ kind: "ms", m }) } : undefined}>
                      <button className={rowCls} onClick={() => m.project_id && onOpen(m.project_id)}>
                        <span className="h-2 w-2 shrink-0 border border-zinc-300" />
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-base text-zinc-100">{m.title}</span>
                          <span className="block truncate text-xs text-zinc-400">{pname} · {m.due_date}</span>
                        </span>
                        {dd && <span className={`mono shrink-0 ${dd.n < 0 ? "text-rose-300" : dd.n <= 3 ? "text-amber-300" : "text-zinc-400"}`}>{dd.label}</span>}
                      </button>
                    </SwipeableRow>
                  );
                })}
              </div>
            </section>
          )}

          {show("idea") && ideas.length > 0 && (
            <section className="border-b border-line">
              <SecH count={ideas.length}>아이디어방</SecH>
              <div className="divide-y divide-line">
                {ideas.map((p) => (
                  <button key={p.project_id} className={rowCls} onClick={() => onOpen(p.project_id)}>
                    <StatusMark shape="idle" className="text-zinc-500" title="아이디어방" />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-base text-zinc-100">{p.project_name}</span>
                      <span className="block truncate text-xs text-zinc-400">{p.has_brief ? `개요서 · 추천 ${p.track_name}` : "자유 논의 중"}{p.channel_name ? ` · ${p.channel_name}` : ""}</span>
                    </span>
                    <ChevronRight className="h-4 w-4 shrink-0 text-zinc-500" />
                  </button>
                ))}
              </div>
            </section>
          )}
        </>
      )}

      {tab === "team" && (can("view_team_pulse")
        ? <TeamPulseMatrix pulse={pulse} onMember={(m) => setInspect(`member:${m.key}`)} limit={30} />
        : <div className="px-4 py-8 text-sm text-zinc-400">팀원 활동 보기 권한이 없습니다.</div>)}

      {tab === "ai" && (
        <>
          <AgentTelemetryPanel data={telemetry} onRow={() => setInspect("agent_runs")} />
          <div className="border-t border-line px-4 py-3">
            <button className="btn-ghost w-full justify-center" onClick={() => setInspect("agent_runs")}>실행 중 작업 · 실시간 로그 보기</button>
          </div>
        </>
      )}

      <MemoSheet open={!!revise} onClose={() => setRevise(null)} title={revise ? `보완 요청 · ${revise.project_name}` : "보완 요청"}
        placeholder="무엇을 보완할지 적어 주세요 (예: 예산 1,500만원으로 줄여서 다시)" submitLabel="보완 요청 보내기"
        onSubmit={async (t) => {
          if (!revise) return;
          try { await api.revise(revise.project_id, t); toast("보완 요청을 보냈습니다. 에이전트가 다시 작업합니다.", "ok"); setRevise(null); await refresh(); }
          catch (e: any) { toast(e.message, "err"); }
        }} />

      <MobileBottomSheet open={!!postpone} onClose={() => setPostpone(null)}
        title={postpone?.kind === "bn" ? `연기 · ${postpone.b.title}` : postpone ? `일정 연기 · ${postpone.m.title}` : "연기"}>
        <div className="space-y-3 px-4 py-4">
          <div className="text-sm text-zinc-400">
            {postpone?.kind === "bn" ? `현재 해소 예정일: ${postpone.b.expected_resolve_date || "미정"}` : postpone ? `현재 날짜: ${postpone.m.due_date}` : ""}
          </div>
          <div className="grid grid-cols-2 gap-2">
            <button className="btn-ghost justify-center" onClick={() => doPostpone(3)}>+3일</button>
            <button className="btn-ghost justify-center" onClick={() => doPostpone(7)}>+7일</button>
          </div>
          {postpone?.kind === "bn" && (
            <button className="btn-ghost w-full justify-center" onClick={() => { const b = postpone.b; setPostpone(null); setReason(b); }}>
              지연 사유 업데이트
            </button>
          )}
          <div className="pb-safe" />
        </div>
      </MobileBottomSheet>

      <MemoSheet open={!!reason} onClose={() => setReason(null)} title={reason ? `지연 사유 · ${reason.title}` : "지연 사유"}
        initial={reason?.impact_summary ?? ""} placeholder="지연 사유와 영향 (예: 도면 회신 대기로 목업 조립 1주 지연)" submitLabel="저장"
        onSubmit={async (t) => {
          if (!reason) return;
          try { await api.updateBottleneck(reason.id, { impact_summary: t }); toast("지연 사유를 업데이트했습니다.", "ok"); setReason(null); await refresh(); }
          catch (e: any) { toast(e.message, "err"); }
        }} />
    </PullToRefresh>
  );
}

// Platform 1.16.0 모바일 요약 우선 현황 홈 (< 768px)
//  ┌ Zone 1: Executive Briefing Hero 카드 (/api/me/daily-briefing 요약 + 3단 핵심 지표 + 원탭 [AI 바로 돌리기] 바)
//  ├ Zone 2: AI 실행 중 라이브 카드 (BorderBeam + EngineGlyph, 실행 중일 때만)
//  ├ Zone 3: 세그먼트 탭 (과제 요약 | 팀 활동 | AI 작업) + 필터 알약
//  └ 요약 카드 피드 (MobileTactileCard: 2줄 keep-all 제목 · 아코디언 미리보기 · 카드 내 [AI 지시] · 스와이프 퀵 액션)
//  ※ 데스크톱용 LiveOffice는 홈 첫 화면에서 빼고 [AI 작업] 탭 접이식 토글로 이동
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { ChevronDown, ChevronRight, Sparkles } from "lucide-react";
import {
  api, dday, type AgentTelemetry, type BnList, type Bottleneck, type BusEvent, type DailyBriefing,
  type MMItem, type PendingAction, type Project, type ProjectSegments, type Pulse8,
} from "../api/client";
import AgentTelemetryPanel from "./AgentTelemetryPanel";
import MobileBottomSheet, { MemoSheet } from "./MobileBottomSheet";
import PullToRefresh from "./PullToRefresh";
import SwipeableRow, { useUndo } from "./SwipeableRow";
import TeamPulseMatrix from "./TeamPulseMatrix";
import { SIGNAL_META, clean } from "./ui";
import type { InspectKey } from "./InspectorDrawer";
import { useAuth } from "../context/AuthContext";
import { AnimatedNumber } from "./motion";
import { BottleneckMark, StatusMark, TrackIcon } from "./Glyphs";
import { EngineGlyph } from "./AiSignals";
import { BorderBeam, MobileTactileCard } from "./fx";
import { openMobileAiComposer } from "./MobileAiCommandSheet";
import UrgentTaskPanel from "./UrgentTaskPanel";
import NextActionWidget from "./NextActionWidget";

type Chip = "all" | "active" | "pending" | "bottleneck" | "milestone" | "idea";
type Tab = "projects" | "team" | "ai";
const CHIPS: { id: Chip; label: string }[] = [
  { id: "all", label: "전체" },
  { id: "active", label: "진행 과제" },
  { id: "pending", label: "승인 대기" },
  { id: "bottleneck", label: "병목" },
  { id: "milestone", label: "마일스톤" },
  { id: "idea", label: "아이디어방" },
];

/** 날짜 문자열(YYYY-MM-DD)에 n일 더하기 — 순수 함수 */
export function addDays(base: string, n: number): string {
  const d = base ? new Date(`${base}T00:00:00`) : new Date();
  if (isNaN(d.getTime())) return addDays("", n);
  d.setDate(d.getDate() + n);
  return d.toLocaleDateString("sv-SE");
}

function SectionHeading({ title, count }: { title: string; count: number }) {
  return (
    <div className="mb-2.5 flex items-center justify-between px-1">
      <h2 className="text-[0.84rem] font-bold tracking-tight text-zinc-200">{title}</h2>
      <span className="mono rounded-full bg-white/[0.06] px-2 py-0.5 text-[11px] text-zinc-400">{count}</span>
    </div>
  );
}

export default function MobileStatusHome({
  projects, segments, pending, bn, telemetry, pulse, progress, tick = 0, setInspect, onOpen, toast, refresh, top, liveOffice,
}: {
  projects: Project[]; segments: ProjectSegments[]; pending: PendingAction[]; bn: BnList | null; telemetry: AgentTelemetry | null;
  pulse: Pulse8 | null; progress: BusEvent[]; tick?: number; setInspect: (k: InspectKey | null) => void; onOpen: (id: string) => void;
  toast: (t: string, tone?: "info" | "ok" | "err") => void; refresh: () => Promise<void> | void;
  top?: ReactNode; liveOffice?: ReactNode;
}) {
  const { me, can } = useAuth();
  const undo = useUndo();
  const [chip, setChip] = useState<Chip>("all");
  const [tab, setTab] = useState<Tab>("projects");
  const [ms, setMs] = useState<MMItem[]>([]);
  const [msManage, setMsManage] = useState(false);
  const [briefing, setBriefing] = useState<DailyBriefing | null>(null);
  const [officeOpen, setOfficeOpen] = useState(false);
  const [revise, setRevise] = useState<PendingAction | null>(null);
  const [postpone, setPostpone] = useState<{ kind: "bn"; b: Bottleneck } | { kind: "ms"; m: MMItem } | null>(null);
  const [reason, setReason] = useState<Bottleneck | null>(null);

  const loadMs = useCallback(() => {
    if (!can("view_milestones_meetings")) return;
    api.milestones("", false).then((r) => { setMs(r.milestones); setMsManage(r.can_manage); }).catch(() => undefined);
  }, [can]);
  const loadBriefing = useCallback(() => {
    api.dailyBriefing().then(setBriefing).catch(() => undefined);
  }, []);

  useEffect(() => { loadMs(); }, [loadMs, projects]);
  useEffect(() => { loadBriefing(); }, [loadBriefing, projects.length, pending.length]);

  const active = projects.filter((p) => (p.lifecycle_stage ?? "ACTIVE") === "ACTIVE");
  const ideas = projects.filter((p) => p.lifecycle_stage === "IDEA");
  const segOf = (pid: string) => segments.find((s) => s.project_id === pid);
  const runs = telemetry?.running ?? [];
  const runningN = runs.length || projects.filter((p) => p.busy).length;
  const lastMsg = [...progress].reverse().find((e) => e.message && (!runs.length || runs.some((r) => r.project_id === e.project_id)));
  const pendingShown = pending.filter((a) => !undo.pending(`approve:${a.project_id}`));
  const bnItems = (bn?.items ?? []).filter((b) => !undo.pending(`bn:${b.id}`));
  const msItems = useMemo(() => ms.filter((m) => m.status !== "done" && m.due_date && !undo.pending(`ms:${m.id}`))
    .sort((a, b) => a.due_date.localeCompare(b.due_date)).slice(0, 6), [ms, undo]);
  const nextDue = (pid: string) => ms.filter((m) => m.project_id === pid && m.status !== "done" && m.due_date)
    .sort((a, b) => a.due_date.localeCompare(b.due_date))[0];
  const show = (c: Chip) => chip === "all" || chip === c;
  const urgentCount = pendingShown.length + (bn?.summary.open ?? 0);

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
  const canRun = can("run_commands");
  const greetingName = briefing?.user?.name || me?.display_name || "연구팀";
  const topActions = (briefing?.priority_actions ?? []).slice(0, 2);

  const pendingRow = (a: PendingAction, key: string, body: ReactNode) => (
    <SwipeableRow key={key} className="rounded-2xl"
      onRight={a.can_approve && canGate ? { label: "즉시 승인", tone: "ok", run: () => approve(a) } : undefined}
      onLeft={a.can_approve && canGate ? { label: "보완 요청", tone: "warn", run: () => setRevise(a) } : undefined}>
      {body}
    </SwipeableRow>
  );

  return (
    <PullToRefresh onRefresh={async () => { await refresh(); loadMs(); loadBriefing(); }}>
      <div className="space-y-4 px-3.5 pb-4 pt-3">
        {/* Zone 1 · Executive Summary & 오늘의 요약 브리핑 카드 */}
        <section className="relative overflow-hidden rounded-2xl border border-white/[0.1] bg-[#0F1218] p-4 shadow-[0_12px_36px_-18px_rgba(1,178,186,0.35)]">
          <div
            aria-hidden
            className="pointer-events-none absolute inset-0 opacity-40"
            style={{
              backgroundImage: "url('/brand/hero-mesh-dark.webp')",
              backgroundSize: "cover",
              backgroundPosition: "center",
            }}
          />
          <div aria-hidden className="pointer-events-none absolute inset-0 bg-gradient-to-b from-[#0C1017]/55 via-[#0E1218]/80 to-[#0E1218]" />

          <div className="relative z-10 space-y-3.5">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-[#5EEAD4]">
                  {briefing?.date || "TODAY BRIEFING"}
                </p>
                <h1 className="mt-0.5 break-keep text-[1.18rem] font-bold leading-snug text-zinc-50">
                  {greetingName}님, 한눈에 보는 현황
                </h1>
              </div>
              {runningN > 0 && (
                <button
                  type="button"
                  onClick={() => setInspect("agent_runs")}
                  className="inline-flex min-h-[32px] shrink-0 items-center gap-1.5 rounded-full border border-[#01B2BA]/40 bg-[#01B2BA]/15 px-2.5 text-xs font-semibold text-[#6EE7EB] active:scale-95"
                >
                  <EngineGlyph size={14} />
                  <span>AI {runningN}건</span>
                </button>
              )}
            </div>

            {/* 3단 컴팩트 상태 지표 (기존 4칸 직각 표 대체) */}
            <div className="grid grid-cols-3 gap-2">
              <button
                type="button"
                onClick={() => { setTab("projects"); setChip("active"); }}
                className="rounded-xl border border-white/[0.08] bg-white/[0.04] px-3 py-2.5 text-left transition-transform active:scale-95"
              >
                <span className="block text-[11px] font-medium text-zinc-400">진행 과제</span>
                <AnimatedNumber value={active.length} className="mt-0.5 block font-mono text-xl font-bold tabular-nums text-zinc-50" />
              </button>
              <button
                type="button"
                onClick={() => setInspect(pendingShown.length ? "pending_actions" : "bottlenecks")}
                className={`rounded-xl border px-3 py-2.5 text-left transition-transform active:scale-95 ${
                  urgentCount > 0 ? "border-rose-500/35 bg-rose-500/10" : "border-white/[0.08] bg-white/[0.04]"
                }`}
              >
                <span className="block text-[11px] font-medium text-zinc-400">승인·병목</span>
                <AnimatedNumber value={urgentCount} className={`mt-0.5 block font-mono text-xl font-bold tabular-nums ${
                  urgentCount > 0 ? "text-rose-300" : "text-zinc-50"
                }`} />
              </button>
              <button
                type="button"
                onClick={() => { setTab("projects"); setChip("idea"); }}
                className="rounded-xl border border-white/[0.08] bg-white/[0.04] px-3 py-2.5 text-left transition-transform active:scale-95"
              >
                <span className="block text-[11px] font-medium text-zinc-400">아이디어</span>
                <AnimatedNumber value={ideas.length} className="mt-0.5 block font-mono text-xl font-bold tabular-nums text-zinc-50" />
              </button>
            </div>

            {/* 오늘의 최우선 브리핑 2건 (있을 때만 1줄 요약) */}
            {topActions.length > 0 && (
              <div className="space-y-1.5 rounded-xl border border-white/[0.07] bg-black/30 px-3 py-2.5">
                <div className="text-[11px] font-semibold text-zinc-400">오늘 먼저 챙길 일</div>
                {topActions.map((act, i) => (
                  <div key={`${act.ref_id}-${i}`} className="flex items-start gap-2 text-xs leading-snug text-zinc-200">
                    <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-[#2DD4BF]" />
                    <span className="line-clamp-2 break-keep">{act.label}</span>
                  </div>
                ))}
              </div>
            )}

            {/* 원탭 AI 실행 트리거 바 ("집에서도 바로 돌리기") */}
            {canRun && (
              <button
                type="button"
                onClick={() => openMobileAiComposer()}
                className="flex min-h-[48px] w-full items-center gap-2.5 rounded-xl border border-[#01B2BA]/40 bg-gradient-to-r from-[#01B2BA]/20 via-[#0F2429]/80 to-[#121620] px-3.5 text-left transition-transform active:scale-[0.98]"
              >
                <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-gradient-to-tr from-[#01B2BA] to-[#2DD4BF] text-[#041416]">
                  <Sparkles className="h-3.5 w-3.5" />
                </span>
                <span className="min-w-0 flex-1 break-keep text-sm font-semibold text-zinc-100">
                  AI에게 지시 · 분석 바로 돌리기
                </span>
                <ChevronRight className="h-4 w-4 shrink-0 text-[#5EEAD4]" />
              </button>
            )}
          </div>
        </section>

        {/* 긴급 의사결정 덱 (있을 때만 표시) */}
        {top}

        {/* Engine 2.8: AI 다음 작업 제안 모바일 위젯 + 회사 메일 초안 */}
        <NextActionWidget compact tick={tick} toast={toast} onOpenProject={onOpen} onRefresh={() => { void refresh(); loadBriefing(); }} />

        {/* Engine 2.7: `#긴급업무` 모바일 보드 (Slack #긴급업무 양방향 동기화) */}
        <UrgentTaskPanel compact tick={tick} toast={toast}
          onChanged={() => { void refresh(); loadBriefing(); }} />

        {/* Zone 2 · AI 라이브 실행 중 카드 (BorderBeam) */}
        {runningN > 0 && (
          <button
            type="button"
            onClick={() => setInspect("agent_runs")}
            className="relative flex w-full items-center gap-3 overflow-hidden rounded-2xl border border-[#01B2BA]/35 bg-[#0C171B] px-4 py-3 text-left transition-transform active:scale-[0.98]"
          >
            <BorderBeam durationSec={4.5} colorFrom="#01B2BA" colorTo="#38BDF8" />
            <EngineGlyph size={22} />
            <span className="min-w-0 flex-1">
              <span className="block text-sm font-bold text-[#7CEAEF]">AI 작업 {runningN}건 실행 중</span>
              <span className="mt-0.5 line-clamp-2 break-keep text-xs text-zinc-300">
                {clean(lastMsg?.message) || "에이전트가 단계별 분석을 진행하고 있습니다."}
              </span>
            </span>
            <ChevronRight className="h-4 w-4 shrink-0 text-[#5EEAD4]" />
          </button>
        )}

        {/* Zone 3 · 세그먼트 알약 탭 (과제 요약 | 팀 활동 | AI 작업) */}
        <div className="grid grid-cols-3 rounded-2xl border border-white/[0.08] bg-[#101218] p-1" role="tablist" aria-label="보기 전환">
          {([["projects", "과제 요약"], ["team", "팀 활동"], ["ai", "AI 작업"]] as [Tab, string][]).map(([id, label]) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={tab === id}
              onClick={() => { try { navigator.vibrate?.(5); } catch { /* ignore */ } setTab(id); }}
              className={`min-h-[40px] rounded-xl text-xs font-semibold transition-all ${
                tab === id
                  ? "bg-white/[0.11] text-zinc-50 shadow-sm"
                  : "text-zinc-400 active:text-zinc-200"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        {tab === "projects" && (
          <div className="space-y-5">
            {/* 가로 스크롤 필터 알약 */}
            <div className="no-scrollbar -mx-3.5 flex snap-x gap-1.5 overflow-x-auto px-3.5">
              {CHIPS.map((c) => {
                const on = chip === c.id;
                return (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => setChip(c.id)}
                    aria-pressed={on}
                    className={`min-h-[36px] shrink-0 snap-start rounded-full border px-3.5 text-xs font-semibold transition-all active:scale-95 ${
                      on
                        ? "border-[#01B2BA] bg-[#01B2BA]/20 text-[#7CEAEF]"
                        : "border-white/[0.09] bg-[#101218] text-zinc-300"
                    }`}
                  >
                    {c.label}
                  </button>
                );
              })}
            </div>

            {/* 승인 대기 */}
            {show("pending") && pendingShown.length > 0 && (
              <section>
                <SectionHeading title="승인 대기 · 확인 필요" count={pendingShown.length} />
                <div className="space-y-2.5">
                  {pendingShown.map((a) =>
                    pendingRow(
                      a,
                      a.project_id,
                      <MobileTactileCard
                        tone={a.kind === "gate" ? "danger" : "warn"}
                        title={a.project_name}
                        kicker={
                          <>
                            <StatusMark
                              shape={a.kind === "gate" ? "stop" : "warn"}
                              className={a.kind === "gate" ? "text-danger" : "text-amber-400"}
                            />
                            <span>{a.label}</span>
                          </>
                        }
                        summary={a.issue ? clean(a.issue) : "오른쪽으로 밀면 즉시 승인, 왼쪽으로 밀면 보완 요청"}
                        onPress={() => onOpen(a.project_id)}
                      />
                    )
                  )}
                </div>
              </section>
            )}

            {/* 병목·지연 */}
            {show("bottleneck") && can("view_milestones_meetings") && (chip === "bottleneck" || bnItems.length > 0) && (
              <section>
                <SectionHeading title="병목 · 지연" count={bnItems.length} />
                {bnItems.length === 0 ? (
                  <div className="rounded-2xl border border-white/[0.07] bg-[#101218] px-4 py-4 text-sm text-zinc-400">
                    지금 걸려 있는 병목·지연이 없습니다.
                  </div>
                ) : (
                  <div className="space-y-2.5">
                    {bnItems.map((b) => (
                      <SwipeableRow
                        key={b.id}
                        className="rounded-2xl"
                        onRight={canBn ? { label: "해소 처리", tone: "ok", run: () => resolveBn(b) } : undefined}
                        onLeft={canBn ? { label: "연기 · 사유", tone: "warn", run: () => setPostpone({ kind: "bn", b }) } : undefined}
                      >
                        <MobileTactileCard
                          tone={b.alert === "red" ? "danger" : "warn"}
                          title={b.title}
                          kicker={
                            <>
                              <BottleneckMark red={b.alert === "red"} />
                              <span className="truncate">{b.project_name || "공통"} · {b.category_label}</span>
                            </>
                          }
                          statusBadge={
                            <span className={`mono rounded-full px-2 py-0.5 text-xs font-semibold ${
                              b.alert === "red" ? "bg-rose-500/20 text-rose-300" : "bg-amber-500/20 text-amber-300"
                            }`}>
                              {b.d_label}
                            </span>
                          }
                          summary={
                            [
                              b.counterparty && `대상 ${b.counterparty}`,
                              b.expected_resolve_date && `해소 예정 ${b.expected_resolve_date.slice(5)}${b.overdue ? " (초과)" : ""}`,
                              b.impact_summary,
                            ].filter(Boolean).join(" · ")
                          }
                          onPress={() => setInspect("bottlenecks")}
                        />
                      </SwipeableRow>
                    ))}
                  </div>
                )}
              </section>
            )}

            {/* 진행 중인 과제 (요약 우선 카드 + 아코디언 미리보기 + 원탭 AI 지시) */}
            {show("active") && (
              <section>
                <SectionHeading title="진행 중인 과제" count={active.length} />
                {active.length === 0 ? (
                  <div className="rounded-2xl border border-white/[0.07] bg-[#101218] px-4 py-5 text-sm text-zinc-400">
                    진행 중인 과제가 없습니다. 아이디어방에서 개요서가 정리되면 정식 과제로 발의하세요.
                  </div>
                ) : (
                  <div className="space-y-3">
                    {active.map((p) => {
                      const s = segOf(p.project_id);
                      const cur = s?.segments[s.current_index];
                      const sig = SIGNAL_META[p.signal] ?? SIGNAL_META.ok;
                      const due = nextDue(p.project_id);
                      const dd = due ? dday(due.due_date) : null;
                      const pa = pending.find((a) => a.project_id === p.project_id);
                      const tone = p.busy ? "active" : p.signal === "gate_waiting" ? "danger" : p.bottleneck_alert === "red" ? "danger" : p.signal === "review_rejected" ? "warn" : "default";

                      const summaryText = [
                        cur ? (s && s.rejections ? `보완 필요 (${cur.label})` : `현재 단계: ${cur.label}`) : p.phase_label,
                        dd ? `다음 일정 ${dd.label}` : "",
                        p.bottleneck_tag ? p.bottleneck_tag : "",
                      ].filter(Boolean).join(" · ");

                      const previewLines = [
                        p.latest_intent ? clean(p.latest_intent) : "",
                        ...(p.issues ?? []).slice(0, 2).map((x) => `주의: ${clean(x)}`),
                      ].filter(Boolean);

                      const card = (
                        <MobileTactileCard
                          tone={tone}
                          title={p.project_name}
                          kicker={
                            <>
                              {p.track_name && (
                                <span className="inline-flex items-center gap-1 rounded-md bg-white/[0.06] px-2 py-0.5 text-[11px] text-zinc-300">
                                  <TrackIcon type={p.track_type} name={p.track_name} size={14} className="" />
                                  <span className="truncate max-w-[10rem]">{p.track_name}</span>
                                </span>
                              )}
                              {p.project_code && <span className="mono text-[11px] text-zinc-500">{p.project_code}</span>}
                            </>
                          }
                          statusBadge={
                            <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                              p.busy ? "bg-[#01B2BA]/20 text-[#7CEAEF]" : "bg-white/[0.06] " + sig.text
                            }`}>
                              {p.busy ? <EngineGlyph size={13} /> : <StatusMark shape={sig.shape} className={sig.mark} />}
                              {p.busy ? "실행 중" : sig.label}
                            </span>
                          }
                          summary={summaryText}
                          progressPct={s?.progress_pct}
                          onPress={() => onOpen(p.project_id)}
                          expandableDetail={
                            previewLines.length > 0 ? (
                              <div className="space-y-1.5 text-xs leading-relaxed text-zinc-300">
                                {previewLines.map((line, idx) => (
                                  <p key={idx} className="break-keep">{line}</p>
                                ))}
                              </div>
                            ) : undefined
                          }
                          footer={
                            canRun ? (
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  openMobileAiComposer(p.project_id);
                                }}
                                className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg bg-[#01B2BA]/15 px-3 text-xs font-semibold text-[#6EE7EB] transition-transform active:scale-95"
                              >
                                <Sparkles className="h-3.5 w-3.5" />
                                <span>이 과제 AI 지시</span>
                              </button>
                            ) : undefined
                          }
                        />
                      );

                      return pa && !undo.pending(`approve:${pa.project_id}`)
                        ? pendingRow(pa, p.project_id, card)
                        : <div key={p.project_id}>{card}</div>;
                    })}
                  </div>
                )}
              </section>
            )}

            {/* 다가오는 마일스톤 */}
            {show("milestone") && can("view_milestones_meetings") && (chip === "milestone" || msItems.length > 0) && (
              <section>
                <SectionHeading title="다가오는 마일스톤" count={msItems.length} />
                {msItems.length === 0 ? (
                  <div className="rounded-2xl border border-white/[0.07] bg-[#101218] px-4 py-4 text-sm text-zinc-400">
                    예정된 마일스톤이 없습니다.
                  </div>
                ) : (
                  <div className="space-y-2.5">
                    {msItems.map((m) => {
                      const dd = dday(m.due_date);
                      const pname = projects.find((p) => p.project_id === m.project_id)?.project_name || "공통";
                      return (
                        <SwipeableRow
                          key={m.id}
                          className="rounded-2xl"
                          onRight={msManage ? { label: "완료 처리", tone: "ok", run: () => doneMs(m) } : undefined}
                          onLeft={msManage ? { label: "일정 연기", tone: "warn", run: () => setPostpone({ kind: "ms", m }) } : undefined}
                        >
                          <MobileTactileCard
                            title={m.title}
                            kicker={<span className="truncate">{pname} · {m.due_date}</span>}
                            statusBadge={
                              dd && (
                                <span className={`mono rounded-full px-2 py-0.5 text-xs font-semibold ${
                                  dd.n < 0 ? "bg-rose-500/20 text-rose-300" : dd.n <= 3 ? "bg-amber-500/20 text-amber-300" : "bg-white/[0.06] text-zinc-300"
                                }`}>
                                  {dd.label}
                                </span>
                              )
                            }
                            onPress={() => m.project_id && onOpen(m.project_id)}
                          />
                        </SwipeableRow>
                      );
                    })}
                  </div>
                )}
              </section>
            )}

            {/* 아이디어방 */}
            {show("idea") && ideas.length > 0 && (
              <section>
                <SectionHeading title="아이디어방" count={ideas.length} />
                <div className="space-y-2.5">
                  {ideas.map((p) => (
                    <MobileTactileCard
                      key={p.project_id}
                      title={p.project_name}
                      kicker={
                        <>
                          <StatusMark shape="idle" className="text-zinc-400" />
                          <span>{p.has_brief ? `추천 ${p.track_name || "트랙 검토"}` : "자유 논의 중"}</span>
                        </>
                      }
                      summary={p.channel_name ? `Slack #${p.channel_name.replace(/^#/, "")}` : "의견과 자료를 모아 제안서 초안을 키웁니다."}
                      onPress={() => onOpen(p.project_id)}
                      footer={
                        canRun ? (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              openMobileAiComposer(p.project_id);
                            }}
                            className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg bg-white/[0.07] px-3 text-xs font-semibold text-zinc-200 active:scale-95"
                          >
                            <Sparkles className="h-3.5 w-3.5 text-[#5EEAD4]" />
                            <span>의견 · 초안 AI 실행</span>
                          </button>
                        ) : undefined
                      }
                    />
                  ))}
                </div>
              </section>
            )}
          </div>
        )}

        {tab === "team" && (
          <div className="overflow-hidden rounded-2xl border border-white/[0.08] bg-[#101218]">
            {can("view_team_pulse")
              ? <TeamPulseMatrix pulse={pulse} onMember={(m) => setInspect(`member:${m.key}`)} limit={30} />
              : <div className="px-4 py-8 text-sm text-zinc-400">팀원 활동 보기 권한이 없습니다.</div>}
          </div>
        )}

        {tab === "ai" && (
          <div className="space-y-3">
            <div className="overflow-hidden rounded-2xl border border-white/[0.08] bg-[#101218]">
              <AgentTelemetryPanel data={telemetry} onRow={() => setInspect("agent_runs")} />
              <div className="border-t border-white/[0.07] p-3">
                <button className="btn-ghost w-full justify-center rounded-xl" onClick={() => setInspect("agent_runs")}>
                  실행 중 작업 · 실시간 로그 보기
                </button>
              </div>
            </div>
            {/* 데스크톱 픽셀 라이브 오피스는 모바일 홈에서 빼고 필요할 때만 펼쳐 보기 */}
            {liveOffice && (
              <div className="overflow-hidden rounded-2xl border border-white/[0.08] bg-[#101218]">
                <button
                  type="button"
                  onClick={() => setOfficeOpen((v) => !v)}
                  aria-expanded={officeOpen}
                  className="flex min-h-[48px] w-full items-center justify-between px-4 text-sm font-semibold text-zinc-200 active:bg-white/[0.04]"
                >
                  <span>라이브 오피스 보기 (선택)</span>
                  <ChevronDown className={`h-4 w-4 text-zinc-400 transition-transform duration-200 ${officeOpen ? "rotate-180" : ""}`} />
                </button>
                {officeOpen && <div className="border-t border-white/[0.07]">{liveOffice}</div>}
              </div>
            )}
          </div>
        )}
      </div>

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
          <div className="grid grid-cols-2 gap-2.5">
            <button className="btn-ghost justify-center rounded-xl" onClick={() => doPostpone(3)}>+3일</button>
            <button className="btn-ghost justify-center rounded-xl" onClick={() => doPostpone(7)}>+7일</button>
          </div>
          {postpone?.kind === "bn" && (
            <button className="btn-ghost w-full justify-center rounded-xl" onClick={() => { const b = postpone.b; setPostpone(null); setReason(b); }}>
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

// Platform 1.16.0 → 1.24.0 모바일 현황 홈 (< 768px) — 「현황 파악 + 간단한 AI 처리」에 맞춰 두 화면으로 나눈다
//  ┌ 오늘(view="today"): 요약 카드(3지표 + 오늘 먼저 챙길 일) → 긴급 결정 덱 → AI 진행 단계 → 최근 AI 결과
//  │                    → 승인 대기 → 병목 → 다가오는 마일스톤(3) → 내 과제(우선 3건)
//  └ 과제(view="projects"): 긴급·단기업무 바로가기 → 진행 중인 과제 전체 → 아이디어방
//  ※ 1.24.0: 팀 활동 · AI 작업 탭, 필터 알약, 카드마다 붙던 AI 버튼, 라이브 오피스는 모바일에서 뺀다
//    (AI 지시는 화면 오른쪽 아래 버튼 하나로 모은다. 팀 활동 · 실행 로그 · 라이브 오피스는 데스크톱에서 본다)
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { ChevronRight, Plus, Zap } from "lucide-react";
import {
  api, dday, type AgentTelemetry, type BnList, type Bottleneck, type BusEvent, type DailyBriefing,
  type MMItem, type PendingAction, type Project, type ProjectSegments,
} from "../api/client";
import MobileBottomSheet, { MemoSheet } from "./MobileBottomSheet";
import PullToRefresh from "./PullToRefresh";
import SwipeableRow, { useUndo } from "./SwipeableRow";
import RecentAiResults from "./RecentAiResults";
import { SIGNAL_META, clean } from "./ui";
import type { InspectKey } from "./InspectorDrawer";
import { useAuth } from "../context/AuthContext";
import { AnimatedNumber } from "./motion";
import { BottleneckMark, StatusMark, TrackIcon } from "./Glyphs";
import { EngineGlyph } from "./AiSignals";
import { ProjectTag, ProjectThumb } from "./ProjectThumb";
import { BorderBeam, MobileTactileCard } from "./fx";
import { engineFor, personalFor, useAiActivity } from "../lib/aiActivity";
import { stageLabel, todayOrder } from "../lib/mobileToday";

export type MobileHomeView = "today" | "projects";

/** 날짜 문자열(YYYY-MM-DD)에 n일 더하기 — 순수 함수 */
export function addDays(base: string, n: number): string {
  const d = base ? new Date(`${base}T00:00:00`) : new Date();
  if (isNaN(d.getTime())) return addDays("", n);
  d.setDate(d.getDate() + n);
  return d.toLocaleDateString("sv-SE");
}

function SectionHeading({ title, count, action }: { title: string; count: number; action?: ReactNode }) {
  return (
    <div className="mb-2.5 flex items-center justify-between gap-2 px-1">
      <h2 className="text-t5 font-bold text-fg">{title}</h2>
      <span className="flex items-center gap-2">
        {action}
        <span className="mono rounded-full bg-overlay/[0.06] px-2 py-0.5 text-meta text-fg-muted">{count}</span>
      </span>
    </div>
  );
}

export default function MobileStatusHome({
  projects, segments, pending, bn, telemetry, progress, tick: _tick = 0, setInspect, onOpen, toast, refresh, top,
  view = "today", onView, onNewIdea,
}: {
  projects: Project[]; segments: ProjectSegments[]; pending: PendingAction[]; bn: BnList | null; telemetry: AgentTelemetry | null;
  progress: BusEvent[]; tick?: number; setInspect: (k: InspectKey | null) => void; onOpen: (id: string) => void;
  toast: (t: string, tone?: "info" | "ok" | "err") => void; refresh: () => Promise<void> | void;
  top?: ReactNode; view?: MobileHomeView; onView?: (v: MobileHomeView | "urgent") => void;
  /** 4.25.0: 새 아이디어방 만들기 권한이 있을 때만 넘어온다 */ onNewIdea?: () => void;
}) {
  const { me, can } = useAuth();
  const undo = useUndo();
  const ai = useAiActivity();
  const [ms, setMs] = useState<MMItem[]>([]);
  const [msManage, setMsManage] = useState(false);
  const [briefing, setBriefing] = useState<DailyBriefing | null>(null);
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
  useEffect(() => { if (view === "today") loadBriefing(); }, [loadBriefing, view, projects.length, pending.length]);

  const active = projects.filter((p) => (p.lifecycle_stage ?? "ACTIVE") === "ACTIVE");
  const ideas = projects.filter((p) => p.lifecycle_stage === "IDEA");
  const segOf = (pid: string) => segments.find((s) => s.project_id === pid);
  const nameOf = (pid: string) => projects.find((p) => p.project_id === pid)?.project_name || "과제";
  const pendingShown = pending.filter((a) => !undo.pending(`approve:${a.project_id}`));
  const bnItems = (bn?.items ?? []).filter((b) => !undo.pending(`bn:${b.id}`));
  const msItems = useMemo(() => ms.filter((m) => m.status !== "done" && m.due_date && !undo.pending(`ms:${m.id}`))
    .sort((a, b) => a.due_date.localeCompare(b.due_date)).slice(0, 3), [ms, undo]);
  const nextDue = (pid: string) => ms.filter((m) => m.project_id === pid && m.status !== "done" && m.due_date)
    .sort((a, b) => a.due_date.localeCompare(b.due_date))[0];
  const urgentCount = pendingShown.length + (bn?.summary.open ?? 0);

  // 1.24.0: 지시 접수 → 내 기기 대기 · 실행 승인 → 실행 중을 과제별 한 줄로 (빈 시간 없이 보이게)
  const runIds = useMemo(() => {
    const ids = new Set<string>();
    (telemetry?.running ?? []).forEach((r) => ids.add(r.project_id));
    projects.filter((p) => p.busy).forEach((p) => ids.add(p.project_id));
    ai.personal.filter((p) => !["done", "failed"].includes(p.state)).forEach((p) => p.project_id && ids.add(p.project_id));
    ai.accepted.forEach((a) => ids.add(a.project_id));
    return [...ids];
  }, [telemetry, projects, ai]);
  const stageOf = (pid: string) => stageLabel({
    accepted: ai.accepted.some((a) => a.project_id === pid),
    personal: personalFor(ai, pid)?.state ?? "",
    agent: engineFor(ai, pid)?.agent,
    busy: projects.some((p) => p.project_id === pid && p.busy) || (telemetry?.running ?? []).some((r) => r.project_id === pid),
  });

  const approve = (a: PendingAction) => undo.schedule(`approve:${a.project_id}`, `'${a.project_name}' 승인`, async () => {
    const r = await api.approve(a.project_id);
    toast(`승인했습니다${r.slack_delivery?.status === "queued" ? " · Slack 스레드 알림을 보내는 중입니다" : ""}.`, "ok");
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

  const sheetsBlock = (
    <>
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
            <div className="text-sm text-fg-muted">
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
    </>
  );

  const canGate = can("approve_gates");
  const canBn = !!bn?.can_report;
  const greetingName = briefing?.user?.name || me?.display_name || "연구팀";
  const topActions = (briefing?.priority_actions ?? []).slice(0, 3);
  const myTop = todayOrder(active, 3);

  const pendingRow = (a: PendingAction, key: string, body: ReactNode) => (
    <SwipeableRow key={key} className="rounded-2xl"
      onRight={a.can_approve && canGate ? { label: "즉시 승인", tone: "ok", run: () => approve(a) } : undefined}
      onLeft={a.can_approve && canGate ? { label: "보완 요청", tone: "warn", run: () => setRevise(a) } : undefined}>
      {body}
    </SwipeableRow>
  );

  const projectCard = (p: Project) => {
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
        media={<ProjectThumb id={p.project_id} size={48} />}
        kicker={
          <>
            {p.track_name && (
              <span className="inline-flex items-center gap-1 rounded-md bg-overlay/[0.06] px-2 py-0.5 text-meta text-fg-secondary">
                <TrackIcon type={p.track_type} name={p.track_name} size={14} className="" />
                <span className="truncate max-w-[10rem]">{p.track_name}</span>
              </span>
            )}
            {p.project_code && <span className="mono text-meta text-fg-subtle">{p.project_code}</span>}
          </>
        }
        statusBadge={
          <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-meta font-semibold ${
            p.busy ? "bg-brand/20 text-accent" : "bg-overlay/[0.06] " + sig.text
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
            <div className="space-y-1.5 text-xs leading-relaxed text-fg-secondary">
              {previewLines.map((line, idx) => (
                <p key={idx} className="break-keep">{line}</p>
              ))}
            </div>
          ) : undefined
        }
      />
    );
    return pa && !undo.pending(`approve:${pa.project_id}`)
      ? pendingRow(pa, p.project_id, card)
      : <div key={p.project_id}>{card}</div>;
  };

  if (view === "projects") {
    return (
      <PullToRefresh onRefresh={async () => { await refresh(); loadMs(); }}>
        <div className="space-y-5 px-3.5 pb-4 pt-3">
          <button type="button" onClick={() => onView?.("urgent")}
            className="flex min-h-[52px] w-full items-center gap-3 rounded-2xl border border-line bg-surface px-4 text-left press-card">
            <Zap className="h-4 w-4 shrink-0 text-warn" />
            <span className="min-w-0 flex-1 text-sm font-semibold text-fg-strong">긴급 · 단기업무</span>
            <ChevronRight className="h-4 w-4 shrink-0 text-fg-subtle" />
          </button>

          <section>
            <SectionHeading title="진행 중인 과제" count={active.length} />
            {active.length === 0 ? (
              <div className="rounded-2xl border border-line bg-surface px-4 py-5 text-sm text-fg-muted">
                진행 중인 과제가 없습니다. 아이디어방에서 개요서가 정리되면 정식 과제로 발의하세요.
              </div>
            ) : (
              <div className="space-y-3">{todayOrder(active, active.length).map(projectCard)}</div>
            )}
          </section>

          {(ideas.length > 0 || onNewIdea) && (
            <section>
              <SectionHeading title="아이디어방" count={ideas.length} action={onNewIdea && (
                <button type="button" className="btn-ghost min-h-[44px] rounded-xl" onClick={onNewIdea}><Plus className="h-4 w-4" />새 아이디어방</button>
              )} />
              <div className="space-y-2.5">
                {ideas.map((p) => (
                  <MobileTactileCard
                    key={p.project_id}
                    title={p.project_name}
                    media={<ProjectThumb id={p.project_id} size={48} />}
                    kicker={
                      <>
                        <StatusMark shape="idle" className="text-fg-muted" />
                        <span>{p.has_brief ? `추천 ${p.track_name || "트랙 검토"}` : "자유 논의 중"}</span>
                      </>
                    }
                    summary={p.channel_name ? `Slack #${p.channel_name.replace(/^#/, "")}` : "의견과 자료를 모아 제안서 초안을 키웁니다."}
                    onPress={() => onOpen(p.project_id)}
                  />
                ))}
              </div>
            </section>
          )}
        </div>
        {sheetsBlock}
      </PullToRefresh>
    );
  }

  return (
    <PullToRefresh onRefresh={async () => { await refresh(); loadMs(); loadBriefing(); }}>
      <div className="space-y-5 px-3.5 pb-4 pt-3">
        {/* 요약 카드 · 3지표 + 오늘 먼저 챙길 일 */}
        <section className="light-studio relative overflow-hidden p-4">
          <div className="space-y-3.5">
            <div className="min-w-0">
              <h1 className="break-keep text-[1.12rem] font-bold leading-snug text-fg-strong">
                {greetingName}님, 오늘 현황
              </h1>
              <p className="mt-0.5 text-t5 text-fg-muted">{briefing?.date || "오늘"}</p>
            </div>

            <div className="grid grid-cols-3 gap-2">
              <button type="button" onClick={() => onView?.("projects")}
                className="rounded-xl border border-line bg-overlay/[0.04] px-3 py-2.5 text-left press">
                <span className="block text-meta font-medium text-fg-muted">진행 과제</span>
                <AnimatedNumber value={active.length} className="mt-0.5 block font-mono text-xl font-bold tabular-nums text-fg-strong" />
              </button>
              <button type="button" onClick={() => setInspect(pendingShown.length ? "pending_actions" : "bottlenecks")}
                className={`rounded-xl border px-3 py-2.5 text-left press ${
                  urgentCount > 0 ? "border-danger-icon/35 bg-danger-led/10" : "border-line bg-overlay/[0.04]"
                }`}>
                <span className="block text-meta font-medium text-fg-muted">승인·병목</span>
                <AnimatedNumber value={urgentCount} className={`mt-0.5 block font-mono text-xl font-bold tabular-nums ${
                  urgentCount > 0 ? "text-danger" : "text-fg-strong"
                }`} />
              </button>
              <button type="button" onClick={() => onView?.("projects")}
                className="rounded-xl border border-line bg-overlay/[0.04] px-3 py-2.5 text-left press">
                <span className="block text-meta font-medium text-fg-muted">아이디어</span>
                <AnimatedNumber value={ideas.length} className="mt-0.5 block font-mono text-xl font-bold tabular-nums text-fg-strong" />
              </button>
            </div>

            {topActions.length > 0 && (
              <div className="space-y-1.5 rounded-xl border border-line bg-surface-subtle px-3 py-2.5">
                <div className="text-meta font-semibold text-fg-muted">오늘 먼저 챙길 일</div>
                {topActions.map((act, i) => (
                  <div key={`${act.ref_id}-${i}`} className="flex items-start gap-2 text-xs leading-snug text-fg">
                    <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-brand" />
                    <span className="line-clamp-2 break-keep">{act.label}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>

        {/* 긴급 의사결정 덱 (있을 때만) */}
        {top}

        {/* AI 진행 단계: 접수 → 내 기기 대기 · 실행 승인 → 실행 중 (실행 중인 것이 있을 때만) */}
        {runIds.length > 0 && (
          <section className="relative overflow-hidden rounded-2xl border border-accent-line/35 bg-surface">
            <BorderBeam />
            <div className="flex items-center gap-2 px-4 pt-3 text-sm font-bold text-accent">
              <EngineGlyph size={18} />
              <span>AI 작업 {runIds.length}건 진행 중</span>
            </div>
            <div className="mt-1.5">
              {runIds.slice(0, 4).map((pid) => (
                <button key={pid} type="button" onClick={() => onOpen(pid)}
                  className="flex min-h-[48px] w-full items-center gap-3 border-t border-line px-4 py-2 text-left active:bg-overlay/[0.04]">
                  <ProjectThumb id={pid} size={32} />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-semibold text-fg-strong">{nameOf(pid)}</span>
                    <span className="block truncate text-xs text-fg-muted">{stageOf(pid) || "AI가 처리 중"}</span>
                  </span>
                  <ChevronRight className="h-4 w-4 shrink-0 text-fg-subtle" />
                </button>
              ))}
            </div>
          </section>
        )}

        <RecentAiResults projects={projects} progress={progress} onOpen={onOpen} />

          {/* 승인 대기 */}
          {pendingShown.length > 0 && (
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
                      media={<ProjectThumb id={a.project_id} size={48} />}
                      kicker={
                        <>
                          <StatusMark
                            shape={a.kind === "gate" ? "stop" : "warn"}
                            className={a.kind === "gate" ? "text-danger" : "text-warn"}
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
          {can("view_milestones_meetings") && bnItems.length > 0 && (
            <section>
              <SectionHeading title="병목 · 지연" count={bnItems.length} />
              {bnItems.length === 0 ? (
                <div className="rounded-2xl border border-line bg-surface px-4 py-4 text-sm text-fg-muted">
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
                            <ProjectTag id={b.project_id} name={`${b.project_name || "공통"} · ${b.category_label}`} />
                          </>
                        }
                        statusBadge={
                          <span className={`mono rounded-full px-2 py-0.5 text-xs font-semibold ${
                            b.alert === "red" ? "bg-danger-led/20 text-danger" : "bg-warn-led/20 text-warn"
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

          {/* 다가오는 마일스톤 */}
          {can("view_milestones_meetings") && msItems.length > 0 && (
            <section>
              <SectionHeading title="다가오는 마일스톤" count={msItems.length} />
              {msItems.length === 0 ? (
                <div className="rounded-2xl border border-line bg-surface px-4 py-4 text-sm text-fg-muted">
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
                          kicker={<ProjectTag id={m.project_id} name={`${pname} · ${m.due_date}`} />}
                          statusBadge={
                            dd && (
                              <span className={`mono rounded-full px-2 py-0.5 text-xs font-semibold ${
                                dd.n < 0 ? "bg-danger-led/20 text-danger" : dd.n <= 3 ? "bg-warn-led/20 text-warn" : "bg-overlay/[0.06] text-fg-secondary"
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

        {/* 내 과제 · 먼저 볼 3건 */}
        <section>
          <SectionHeading title="내 과제" count={active.length} />
          {active.length === 0 ? (
            <div className="rounded-2xl border border-line bg-surface px-4 py-5 text-sm text-fg-muted">
              진행 중인 과제가 없습니다.
            </div>
          ) : (
            <div className="space-y-3">{myTop.map(projectCard)}</div>
          )}
          <button type="button" onClick={() => onView?.("projects")}
            className="mt-3 flex min-h-[44px] w-full items-center justify-center gap-1 rounded-xl border border-line text-sm font-semibold text-fg active:bg-overlay/[0.04]">
            과제 전체 보기 <ChevronRight className="h-4 w-4" />
          </button>
        </section>
      </div>
      {sheetsBlock}
    </PullToRefresh>
  );
}

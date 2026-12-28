// Platform 1.16.0 → 1.24.0 모바일 현황 홈 (< 768px) — 「현황 파악 + 간단한 AI 처리」에 맞춰 두 화면으로 나눈다
//  ┌ 오늘(view="today"): 요약 카드(3지표 + 오늘 먼저 챙길 일) → 긴급 결정 덱 → AI 진행 단계 → 최근 AI 결과
//  │                    → 승인 대기 → 병목 → 다가오는 마일스톤(3) → 내 과제(우선 3건)
//  └ 과제(view="projects"): 긴급·단기업무 바로가기 → 진행 중인 과제 전체 → 아이디어방
//  4.30.0 (ADR 050): 색을 칠한 카드 더미 대신 구역마다 흰 상자 하나, 그 안의 줄(.m-list). 상태는 글자 하나로 말하고
//    과제의 진행은 계기판을 줄인 작은 레일로 보인다. 줄을 처리하면 밀던 쪽으로 빠지고 아래가 올라온다(useFlip)
//  ※ 1.24.0: 팀 활동 · AI 작업 탭, 필터 알약, 카드마다 붙던 AI 버튼, 라이브 오피스는 모바일에서 뺀다
//    (AI 지시는 화면 오른쪽 아래 버튼 하나로 모은다. 팀 활동 · 실행 로그 · 라이브 오피스는 데스크톱에서 본다)
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { ChevronRight } from "lucide-react";
import { IconIdea, IconRevise, IconUrgent } from "./icons/AxIcons";
import {
  api, fmtDay, dday, type AgentTelemetry, type BnList, type Bottleneck, type BusEvent, type DailyBriefing,
  type MMItem, type PendingAction, type Project, type ProjectSegments,
} from "../api/client";
import MobileBottomSheet, { MemoSheet } from "./MobileBottomSheet";
import { ReviseSheet } from "./GateSheets";
import PullToRefresh from "./PullToRefresh";
import SwipeableRow, { useUndo } from "./SwipeableRow";
import RecentAiResults from "./RecentAiResults";
import StatStrip from "./StatStrip";
import { DueWord, Word, clean } from "./ui";
import type { InspectKey } from "./InspectorDrawer";
import { useAuth } from "../context/AuthContext";
import { useProjects } from "../context/ProjectsContext";
import { LoadFail } from "./LoadState";
import { SkeletonRows } from "./motion";
import { BottleneckRow, IdeaRow, PendingWord, ProjectRow } from "./ListRows";
import { EngineGlyph } from "./AiSignals";
import { ProjectThumb, ProjectTag } from "./ProjectThumb";
import { BorderBeam, MobileTactileCard } from "./fx";
import { engineFor, personalFor, useAiActivity } from "../lib/aiActivity";
import { briefLine } from "../lib/briefing";
import { useFlip } from "../lib/flip";
import { requestProjectTab } from "../lib/copilotBus";
import { missing, pendingTab, pendingWhy, type HomeLost } from "../lib/homeSignals";
import { stageLabel, todayOrder } from "../lib/mobileToday";
import { glue } from "../lib/text";
import { dateText, dayOf } from "../lib/when";

export type MobileHomeView = "today" | "projects";

/** 날짜 문자열(YYYY-MM-DD)에 n일 더하기 — 순수 함수 */
export function addDays(base: string, n: number): string {
  const d = base ? new Date(`${base}T00:00:00`) : new Date();
  if (isNaN(d.getTime())) return addDays("", n);
  d.setDate(d.getDate() + n);
  return d.toLocaleDateString("sv-SE");
}

/** 구역 하나: 제목 · 건수 · 흰 상자 안의 줄들 */
function Section({ id, title, count, action, hint, children }: { id: string; title: string; count?: number; action?: ReactNode; hint?: string; children: ReactNode }) {
  return (
    <section data-flip={`sec:${id}`} aria-labelledby={`mh-${id}`}>
      <div className="m-head"><h2 id={`mh-${id}`}>{title}</h2>{count !== undefined && <span className="sec-n num">{count}건</span>}{action}</div>
      <div className="m-list">{children}</div>
      {hint && <p className="m-hint">{hint}</p>}
    </section>
  );
}

export default function MobileStatusHome({
  projects, segments, pending, bn, telemetry, progress, tick: _tick = 0, setInspect, onOpen, toast, lost, refresh, top,
  view = "today", onView, onNewIdea,
}: {
  projects: Project[]; segments: ProjectSegments[]; pending: PendingAction[]; bn: BnList | null; telemetry: AgentTelemetry | null;
  progress: BusEvent[]; tick?: number; setInspect: (k: InspectKey | null) => void; onOpen: (id: string) => void;
  toast: (t: string, tone?: "info" | "ok" | "err") => void; /** 한 번도 못 받은 자료와 이유 */ lost: HomeLost; refresh: () => Promise<void> | void;
  top?: ReactNode; view?: MobileHomeView; onView?: (v: MobileHomeView | "urgent") => void;
  /** 4.25.0: 새 아이디어방 만들기 권한이 있을 때만 넘어온다 */ onNewIdea?: () => void;
}) {
  const { me, can } = useAuth();
  const { ready, lost: listLost } = useProjects();
  const undo = useUndo();
  const flip = useFlip<HTMLDivElement>();
  const ai = useAiActivity();
  const [ms, setMs] = useState<MMItem[]>([]);
  const [msManage, setMsManage] = useState(false);
  const [msLost, setMsLost] = useState("");
  const [briefing, setBriefing] = useState<DailyBriefing | null>(null);
  const [briefLost, setBriefLost] = useState("");
  const [revise, setRevise] = useState<PendingAction | null>(null);
  const [postpone, setPostpone] = useState<{ kind: "bn"; b: Bottleneck } | { kind: "ms"; m: MMItem } | null>(null);
  const [reason, setReason] = useState<Bottleneck | null>(null);

  const loadMs = useCallback(async () => {
    if (!can("view_milestones_meetings")) return;
    try { const r = await api.milestones("", false); setMs(r.milestones); setMsManage(r.can_manage); setMsLost(""); } catch (e: any) { setMsLost(e.message); }
  }, [can]);
  const loadBriefing = useCallback(async () => {
    try { setBriefing(await api.dailyBriefing()); setBriefLost(""); } catch (e: any) { setBriefLost(e.message); }
  }, []);

  useEffect(() => { void loadMs(); }, [loadMs, projects]);
  useEffect(() => { if (view === "today") void loadBriefing(); }, [loadBriefing, view, projects.length, pending.length]);
  const again = async () => { await Promise.all([refresh(), loadMs(), loadBriefing()]); };
  const gone = missing({ ...lost, brief: briefing ? "" : briefLost, ms: ms.length ? "" : msLost }, ["pending", "bn", "runs", "brief", "ms"]);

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

  /** 처리한 줄이 빠지고 아래 줄이 올라온다. 서버에는 5초 [실행 취소] 뒤에 확정 */
  const settleRow = (key: string, label: string, commit: () => Promise<void>) => { flip.capture(); undo.schedule(key, label, commit); };
  const approve = (a: PendingAction) => settleRow(`approve:${a.project_id}`, `'${a.project_name}' 승인`, async () => {
    const r = await api.approve(a.project_id);
    toast(`승인했습니다${r.slack_delivery?.status === "queued" ? " · Slack 스레드 알림을 보내는 중입니다" : ""}.`, "ok");
  });
  const resolveBn = (b: Bottleneck) => settleRow(`bn:${b.id}`, `'${b.title}' 해소 처리`, async () => {
    await api.resolveBottleneck(b.id, "모바일에서 해소 처리");
    toast("병목을 해소 처리했습니다.", "ok");
  });
  const doneMs = (m: MMItem) => settleRow(`ms:${m.id}`, `'${m.title}' 완료 처리`, async () => {
    await api.updateItem(m.id, { status: "done" });
    toast("마일스톤을 완료 처리했습니다.", "ok");
    loadMs();
  });
  const postponeFrom = (postpone?.kind === "bn" ? postpone.b.expected_resolve_date : postpone?.m.due_date) || "";
  const doPostpone = async (n: number) => {
    if (!postpone) return;
    const to = addDays(postponeFrom, n);
    try {
      if (postpone.kind === "bn") {
        await api.updateBottleneck(postpone.b.id, { expected_resolve_date: to });
        toast(`해소 예정일을 ${fmtDay(to)}로 미뤘습니다.`, "ok");
      } else {
        await api.updateItem(postpone.m.id, { due_date: to });
        toast(`'${postpone.m.title}' 일정을 ${fmtDay(to)}로 미뤘습니다.`, "ok");
        loadMs();
      }
      setPostpone(null);
      await refresh();
    } catch (e: any) { toast(e.message, "err"); }
  };

  const sheetsBlock = (
    <>
        <ReviseSheet project={revise} onClose={() => setRevise(null)} onSent={refresh} toast={toast} />

        <MobileBottomSheet open={!!postpone} onClose={() => setPostpone(null)}
          title={postpone?.kind === "bn" ? "해소 예정일 연기" : "일정 연기"} kicker={postpone?.kind === "bn" ? postpone.b.title : postpone?.m.title}>
          <div className="space-y-3 px-4 py-4">
            <p className="flex flex-wrap items-baseline gap-x-2 text-t4 text-fg-muted">
              <span>지금 {postponeFrom ? <b className="num font-semibold text-fg-strong">{fmtDay(postponeFrom)}</b> : "정한 날 없음"}</span>{postponeFrom && <DueWord due={postponeFrom} />}
            </p>
            <div className="grid grid-cols-2 gap-2.5">
              {[3, 7].map((n) => (
                <button key={n} type="button" className="btn-ghost" onClick={() => doPostpone(n)}>{n}일 뒤로<span className="num font-normal text-fg-muted">{fmtDay(addDays(postponeFrom, n))}</span></button>
              ))}
            </div>
            {postpone?.kind === "bn" && (
              <button type="button" className="btn-quiet w-full" onClick={() => { const b = postpone.b; setPostpone(null); setReason(b); }}>
                지연 사유만 적기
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

  const showMs = can("view_milestones_meetings") && msItems.length > 0;
  const showBn = can("view_milestones_meetings") && bnItems.length > 0;
  const gateRow = canGate && pendingShown.some((a) => a.can_approve);
  // 미는 방법은 한 화면에 한 번만, 밀 수 있는 첫 구역 아래에 적는다
  const hintAt = gateRow ? "gate" : canBn && showBn ? "bn" : msManage && showMs ? "ms" : "";

  // 같은 과제가 「승인 대기」와 「내 과제」에 함께 있을 수 있어 자리 이름을 구역마다 다르게 둔다
  const pendingRow = (a: PendingAction, body: ReactNode, where: "gate" | "p") => (
    <SwipeableRow key={a.project_id} flipId={`${where}:${a.project_id}`}
      onRight={a.can_approve && canGate ? { label: "승인", exits: true, run: () => approve(a) } : undefined}
      onLeft={a.can_approve && canGate ? { label: "보완 요청", icon: IconRevise, run: () => setRevise(a) } : undefined}>
      {body}
    </SwipeableRow>
  );

  const projectRow = (p: Project) => {
    const due = nextDue(p.project_id);
    const pa = pending.find((a) => a.project_id === p.project_id);
    const card = <ProjectRow p={p} seg={segOf(p.project_id)} next={due ? dday(due.due_date)?.label : ""} onOpen={() => onOpen(p.project_id)} />;
    return pa && !undo.pending(`approve:${pa.project_id}`) ? pendingRow(pa, card, "p") : <div key={p.project_id} data-flip={`p:${p.project_id}`}>{card}</div>;
  };

  if (view === "projects") {
    return (
      <PullToRefresh onRefresh={async () => { await refresh(); loadMs(); }}>
        <div ref={flip.ref} className="space-y-6 px-3.5 pb-4 pt-3">
          <div className="m-list">
            <button type="button" onClick={() => onView?.("urgent")} className="m-hit press-card !items-center">
              <IconUrgent className="h-5 w-5 shrink-0 text-fg-muted" />
              <span className="m-title">긴급 · 단기업무</span>
              <span className="m-end"><ChevronRight className="h-4 w-4" aria-hidden /></span>
            </button>
          </div>

          {!ready && !listLost && <div className="m-list"><SkeletonRows rows={5} cols={[3.2, 14]} /></div>}
          {ready && <Section id="active" title="진행 중인 과제" count={active.length} hint={gateRow && active.length ? "승인 대기 과제는 오른쪽으로 밀면 승인, 왼쪽으로 밀면 보완 요청입니다." : undefined}>
            {active.length === 0
              ? <p className="m-empty">진행 중인 과제가 없습니다. 아이디어방에서 개요서가 정리되면 정식 과제로 등록하세요.</p>
              : todayOrder(active, active.length).map(projectRow)}
          </Section>}

          {ready && (ideas.length > 0 || onNewIdea) && (
            <Section id="ideas" title="아이디어방" count={ideas.length}
              action={onNewIdea && <button type="button" className="btn-quiet -mr-2 min-h-[44px]" onClick={onNewIdea}><IconIdea className="h-5 w-5" />새 아이디어방</button>}>
              {ideas.length === 0 ? <p className="m-empty">아직 아이디어방이 없습니다.</p> : ideas.map((p) => (
                <IdeaRow key={p.project_id} p={p} onOpen={() => onOpen(p.project_id)} />
              ))}
            </Section>
          )}
        </div>
        {sheetsBlock}
      </PullToRefresh>
    );
  }

  return (
    <PullToRefresh onRefresh={again}>
      <div ref={flip.ref} className="space-y-6 px-3.5 pb-4 pt-3">
        {/* 요약: 수치 3개 → 오늘 먼저 챙길 일 → 판단함 단추(있을 때만, 이 화면의 채운 단추 하나) */}
        <section className="light-studio px-4 pb-4 pt-3.5">
          <h1 className="break-keep text-t3 text-fg-strong">{greetingName}님, 오늘 현황</h1>
          <p className="text-t5 text-fg-muted">{dateText(briefing?.date || dayOf(Date.now()))}</p>
          <StatStrip dense className="mt-3" label="팀 현황 수" items={[
            { key: "active", label: "진행 과제", value: ready ? active.length : "", onClick: () => onView?.("projects") },
            { key: "urgent", label: "승인·병목", value: lost.pending || lost.bn ? "" : urgentCount, onClick: () => setInspect(pendingShown.length ? "pending_actions" : "bottlenecks") },
            { key: "ideas", label: "아이디어", value: ready ? ideas.length : "", onClick: () => onView?.("projects") },
          ]} />
          {topActions.length > 0 && (
            <div className="mt-3 border-t border-line pt-3">
              <h2 className="text-t5 font-semibold text-fg-muted">오늘 먼저 챙길 일</h2>
              <ul className="mt-1.5 space-y-1.5">
                {topActions.map((act, i) => {
                  const k = briefLine(act);
                  return (
                    <li key={`${act.ref_id}-${i}`} className="grid grid-cols-[5.4rem_minmax(0,1fr)] items-baseline gap-2">
                      <Word tone={k.tone} shape={k.shape}>{k.label}</Word>
                      <span className="line-clamp-2 break-keep text-t4-sub text-fg">{glue(k.title)}{k.day && <span className="text-fg-muted">{glue(` · ${k.day}`)}</span>}</span>
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
          {top}
        </section>
        {gone && <div className="m-list"><LoadFail retry={again}>{gone}</LoadFail></div>}

        {/* AI 진행 단계: 접수 → 내 기기 대기 · 실행 승인 → 실행 중 (실행 중인 것이 있을 때만) */}
        {runIds.length > 0 && (
          <section data-flip="sec:run" aria-labelledby="mh-run">
            <div className="m-head"><h2 id="mh-run">AI 작업</h2><Word tone="run">{runIds.length}건 진행 중</Word></div>
            <div className="m-list relative">
              <BorderBeam />
              {runIds.slice(0, 4).map((pid) => (
                <button key={pid} type="button" onClick={() => onOpen(pid)} className="m-hit press-card !items-center">
                  <ProjectThumb id={pid} size={32} />
                  <span className="m-body">
                    <span className="line-clamp-2 break-keep text-t4 font-semibold text-fg-strong">{nameOf(pid)}</span>
                    <span className="flex min-w-0 items-center gap-1.5 text-t5 text-fg-muted"><EngineGlyph size={14} /><span className="truncate">{stageOf(pid) || "AI가 처리 중"}</span></span>
                  </span>
                  <span className="m-end"><ChevronRight className="h-4 w-4" aria-hidden /></span>
                </button>
              ))}
            </div>
          </section>
        )}

        <RecentAiResults projects={projects} progress={progress} onOpen={onOpen} />

        {/* 승인 대기 */}
        {pendingShown.length > 0 && (
          <Section id="pending" title="승인 대기 · 확인 필요" count={pendingShown.length} hint={hintAt === "gate" ? "줄을 오른쪽으로 밀면 승인, 왼쪽으로 밀면 보완 요청입니다." : undefined}>
            {pendingShown.map((a) => pendingRow(a, (
              <MobileTactileCard title={a.project_name} media={<ProjectThumb id={a.project_id} size={48} />}
                statusBadge={<PendingWord a={a} />}
                kicker={pendingWhy(a)} summary={a.issue ? clean(a.issue) : undefined}
                onPress={() => { requestProjectTab(a.project_id, pendingTab(a)); onOpen(a.project_id); }} />
            ), "gate"))}
          </Section>
        )}

        {/* 병목·지연 */}
        {showBn && (
          <Section id="bn" title="병목 · 지연" count={bnItems.length} hint={hintAt === "bn" ? "줄을 오른쪽으로 밀면 해소, 왼쪽으로 밀면 연기입니다." : undefined}>
            {bnItems.map((b) => (
              <SwipeableRow key={b.id} flipId={`bn:${b.id}`}
                onRight={canBn ? { label: "해소", exits: true, run: () => resolveBn(b) } : undefined}
                onLeft={canBn ? { label: "연기 · 사유", run: () => setPostpone({ kind: "bn", b }) } : undefined}>
                <BottleneckRow b={b} onOpen={() => setInspect("bottlenecks")} />
              </SwipeableRow>
            ))}
          </Section>
        )}

        {/* 다가오는 마일스톤 */}
        {showMs && (
          <Section id="ms" title="다가오는 마일스톤" count={msItems.length} hint={hintAt === "ms" ? "줄을 오른쪽으로 밀면 완료, 왼쪽으로 밀면 연기입니다." : undefined}>
            {msItems.map((m) => (
              <SwipeableRow key={m.id} flipId={`ms:${m.id}`}
                onRight={msManage ? { label: "완료", exits: true, run: () => doneMs(m) } : undefined}
                onLeft={msManage ? { label: "일정 연기", run: () => setPostpone({ kind: "ms", m }) } : undefined}>
                <MobileTactileCard title={m.title}
                  statusBadge={<DueWord due={m.due_date} />}
                  kicker={<><ProjectTag id={m.project_id} name={m.project_id ? nameOf(m.project_id) : "공통"} /><span className="num shrink-0">{fmtDay(m.due_date)}</span></>}
                  onPress={() => m.project_id && onOpen(m.project_id)} />
              </SwipeableRow>
            ))}
          </Section>
        )}

        {/* 내 과제 · 먼저 볼 3건 */}
        {ready && <Section id="mine" title="내 과제" count={active.length}>
          {active.length === 0 ? <p className="m-empty">진행 중인 과제가 없습니다.</p> : myTop.map(projectRow)}
          <button type="button" onClick={() => onView?.("projects")} className="m-more">과제 전체 보기 <ChevronRight className="h-4 w-4" aria-hidden /></button>
        </Section>}
      </div>
      {sheetsBlock}
    </PullToRefresh>
  );
}

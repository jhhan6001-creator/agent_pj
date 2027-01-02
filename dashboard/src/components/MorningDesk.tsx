// Platform 3.3.0 · RD-AX 3.3: 출근 첫 화면 「내 업무 데스크」 (GET /api/me/morning-desk · 한 번 호출, LLM 없음)
// 4.14.0 계획안 10.1(taste triage-desk): 이유별로 묶은 왼쪽 열 + 오른쪽 열.
//  ┌ 첫 패널(light-studio) — 인사 · 요약 한 문장 · 숫자 3개(집중 TASK · 진행 과제 · AI 작업) · 한 줄 명령(light-edge) · 추천 칩 3개
//  ├ 왼쪽 65%: 내 답이 필요한 협조 요청 → 오늘 먼저 볼 일 → 오늘의 집중 TASK(패널 안 행, 종류 칩 · 왼쪽 띠 없음)
//  └ 오른쪽 35%: 참여 과제 GPS(포인터 광원 · 진행 막대 9.18) + 내 백그라운드 AI 작업함(실행 중이면 BorderBeam)
//  모바일(<768px)은 한 줄 순서: 협조 요청 → 첫 패널(+ 오늘 먼저 볼 일) → 집중 TASK → GPS → 작업함. 제목은 두 줄까지(line-clamp-2 break-keep).
//  메일 버튼은 초안 모달까지만 연다(자동 발송 없음). 「단계 완료 · 다음 전환」은 한 번 더 눌러 확인해야 실행된다.
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Check, Loader2, Send } from "lucide-react";
import { IconApprove, IconCopy, IconNext, IconResearch, IconStage, IconToday } from "./icons/AxIcons";
import ActionButton from "./ActionButton";
import { copyText } from "../lib/clipboard";
import CardBoundary from "./CardBoundary";
import { useAuth } from "../context/AuthContext";
import usePoll from "../hooks/usePoll";
import { api, type BriefItem, type DeskAction, type DeskFocusCard, type DeskProjectCard, type MorningDesk as Desk } from "../api/client";
import CollabCard from "./CollabCard";
import { askCopilot, flashHighlight, openCopilot, requestProjectTab, useCopilotStatus } from "../lib/copilotBus";
import { mergeBgJobs, useBgJobs } from "../lib/bgJobs";
import BackgroundJobTray from "./BackgroundJobTray";
import { BorderBeam, OpticalAperture, SpotlightCard } from "./fx";
import { Disclosure } from "./motion";
import { SegTabs } from "./SegTabs";
import { Empty, Led } from "./ui";
import { NotFresh, Retry } from "./LoadState";
import { ProjectTagFor, ProjectThumb } from "./ProjectThumb";
import { briefText, DESK_ICON, deskState, deskTitle, deskWhy, handoffTarget, overdueLabel } from "../lib/deskKinds";
import { useDeskLayout } from "../lib/deskLayout";
import { gateLead, gateTab } from "../lib/gate";
import { taskIcon } from "../lib/workIcons";
import DeskNow from "./DeskNow";
import WeeklyDraftCard from "./WeeklyDraftCard";
import HomeSchedule from "./HomeSchedule";

type Tone = "info" | "ok" | "err";

/** 시간대 인사: 정오 전 · 18시 전 · 그 뒤 */
export function greetingFor(hour: number): string {
  if (hour < 12) return "좋은 아침입니다";
  if (hour < 18) return "오후 업무 화이팅입니다";
  return "오늘도 수고 많으셨습니다";
}

export default function MorningDesk({ tick, mobile = false, onOpen, onUrgent, onProjects, onRead, toast }: {
  /** 4.82.0: 데스크를 새로 받은 때(머리의 갱신 시각) */ onRead?: () => void;
  tick: number; mobile?: boolean; onOpen: (projectId: string) => void; onUrgent?: () => void;
  /** 4.19.0: 할 일이 없을 때 「참여 과제 보기」 (모바일은 과제 탭, 없으면 아래 과제 구역으로) */ onProjects?: () => void;
  toast: (t: string, tone?: Tone) => void;
}) {
  const { can } = useAuth();
  const [desk, setDesk] = useState<Desk | null>(null);
  const [err, setErr] = useState<{ text: string; denied: boolean } | null>(null);
  const [text, setText] = useState("");
  const [weekly, setWeekly] = useState(false);
  const [armed, setArmed] = useState(""); // 「단계 완료 · 다음 전환」 두 번째 누름 대기 중인 카드
  const [busy, setBusy] = useState("");
  const jobs = useBgJobs();
  const running = jobs.filter((j) => j.status === "running").length;

  const read = useRef(onRead); read.current = onRead;
  const load = useCallback(() => api.morningDesk()
    .then((d) => { setDesk(d); setErr(null); mergeBgJobs(d.jobs); read.current?.(); })
    .catch((e) => setErr({ text: e.message || "잠시 뒤 다시 불러와 주세요.", denied: e?.status === 403 })), []);
  useEffect(() => { void load(); }, [load, tick]);
  usePoll(load, 60000);

  const [layout] = useDeskLayout();
  const copilot = useCopilotStatus();

  const openPlan = (pid: string) => { if (!pid) return; requestProjectTab(pid, "plan"); onOpen(pid); };

  const run = async (card: DeskFocusCard, a: DeskAction) => {
    if (a.kind === "handoff") {
      if (armed !== card.id) { setArmed(card.id); return; }
      setArmed(""); setBusy(card.id);
      try {
        await api.planHandoff(card.project_id);
        toast(card.handoff?.final ? "마지막 단계를 완료했습니다." : `단계를 완료하고 다음 단계로 전환했습니다. ${handoffTarget(card.handoff?.text ?? "")}`, "ok");
        load();
      } catch (e: any) {
        toast(e.message || "다음 단계로 전환하지 못했습니다.", "err");
      } finally { setBusy(""); }
      return;
    }
    if (a.kind === "open") {
      if (card.kind === "urgent") onUrgent?.();
      else if (card.kind === "collab_ask" || card.kind === "collab") openPlan(card.project_id);
      else if (card.project_id) {
        // 승인할 것은 목표와 견줘 보는 탭에서, 물은 것은 과제 대화에서 답한다(과제 계기판의 다음 행동과 같은 자리)
        if (card.kind === "gate") requestProjectTab(card.project_id, gateTab(card.ref?.gate_kind, can("view_artifacts")));
        onOpen(card.project_id);
      }
      return;
    }
    askCopilot(a.prompt);
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const t = text.trim();
    if (!t) return;
    // 4.19.0: 대화가 받은 뒤에만 지운다. 아직 준비되지 않았으면 적은 글을 그대로 둔다
    if (askCopilot(t, "send")) setText("");
    else toast("코파일럿을 준비하는 중입니다. 잠시 뒤 다시 보내 주세요.", "info");
  };

  if (!desk) {
    return (
      <section aria-label="내 업무 데스크" className="panel" role="status">
        {err ? (
          <Empty art={err.denied ? "locked" : "offline"} title={err.denied ? "내 업무 데스크를 볼 권한이 없습니다" : "내 업무 데스크를 불러오지 못했습니다"}
            action={<Retry go={load} />}>
            {err.denied ? "팀장에게 권한을 요청한 뒤 다시 불러오세요." : err.text}
          </Empty>
        ) : (
          <div className="space-y-3 px-5 py-6" aria-busy="true">
            <span className="skel block h-5 w-44" />
            <span className="skel block h-10 w-full" />
            <span className="skel block h-10 w-3/4" />
            <span className="sr-only">내 업무 데스크를 불러오는 중입니다.</span>
          </div>
        )}
      </section>
    );
  }

  const brief = desk.assistant_brief;
  const respond = (item: BriefItem, outcome: "executed" | "dismissed") => {
    void api.nextActionFeedback({ suggestion_key: item.key, suggestion_type: "desk_" + item.kind,
      outcome, project_id: item.project_id }).then(() => {
      if (outcome === "dismissed") load();
    }).catch(() => toast("추천 설정을 저장하지 못했습니다.", "err"));
    if (outcome !== "executed") return;
    if (item.project_id) {
      requestProjectTab(item.project_id, item.tab);
      onOpen(item.project_id);
      if (item.highlight) flashHighlight(item.highlight);
    } else if (item.kind === "urgent") onUrgent?.();
    else askCopilot(item.title + " 일정 확인해 줘");
  };
  const behind = err ? (err.denied ? "내 업무 데스크를 볼 권한이 없습니다." : err.text) : ""; // 보던 데스크는 그대로인데 새로 읽지 못한 까닭
  const name = desk.user?.name || "";
  const greeting = greetingFor(new Date().getHours());
  const jobsRunning = Math.max(running, desk.jobs_running || 0);
  const stats = [
    { label: "집중 TASK", value: desk.focus_total },
    { label: "진행 과제", value: desk.projects_total },
    { label: "AI 작업", value: jobsRunning },
  ];
  const first = brief?.items?.[0];
  const summary = first ? briefText(first.kind, first.reason) : "";
  const pad = mobile ? "p-4" : "p-6";

  // ---------------------------------------------------------------- 한 줄 명령 (두 배치가 함께 쓴다)
  const commandBar = copilot.open ? (
    // 4.19.0: 대화가 열려 있으면 입력 줄을 두 곳에 두지 않는다
    <button type="button" className="optical-bar mt-4 flex h-12 w-full items-center gap-2.5 pl-3.5 pr-3 text-left text-sm font-semibold text-accent-strong" data-desk="commands" onClick={openCopilot}>
      <OpticalAperture size={19} state="idle" className="text-accent-icon" /><span className="flex-1">열린 대화로 이동</span><IconNext className="h-4 w-4" aria-hidden />
    </button>
  ) : (
      <form onSubmit={submit} className="optical-bar mt-4 flex h-12 items-center gap-2.5 pl-3.5 pr-1.5" data-desk="commands">
        <OpticalAperture size={19} state={jobsRunning > 0 ? "thinking" : "idle"} className="text-accent-icon" />
        <input className="h-full min-w-0 flex-1 bg-transparent text-sm text-fg-strong outline-none placeholder:text-fg-subtle" value={text}
          onChange={(e) => setText(e.target.value)} aria-label="AI에게 바로 시키기"
          placeholder={mobile ? "AI에게 한 줄로 묻기" : "조사 · 메일 · 보고서 · 긴급업무를 한 줄로 입력 (Ctrl+K)"} />
        <button className="optical-push inline-flex h-9 w-9 shrink-0 items-center justify-center"
          disabled={!text.trim()} aria-label="코파일럿에 보내기">
          <Send className="h-4 w-4" aria-hidden />
        </button>
      </form>
  );
  const chips = desk.commands.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-2">
          {desk.commands.slice(0, 3).map((c) => {
            const Icon = taskIcon(c.id);
            return (
            <button key={c.id} type="button" onClick={() => askCopilot(c.prompt)} className="chip press min-h-[36px] text-fg-secondary hover:text-fg-strong">
              <Icon className="h-4 w-4 text-accent-icon" />{c.label}
            </button>
            );
          })}
        </div>
      );

  // ---------------------------------------------------------------- 첫 패널: 인사 · 요약 · 숫자 · 명령
  const heroPanel = (
    <div data-desk="hero" className={`light-studio relative overflow-hidden ${pad}`}>
      <h1 className="break-keep text-t2 text-fg-strong">
        {name ? `${name}님, ` : ""}{greeting}
      </h1>
      <span className="light-beam-rule" data-tone={jobsRunning > 0 ? "run" : undefined} aria-hidden="true" />
      {summary && <p className="mt-1 line-clamp-2 break-keep text-t4 text-fg-secondary">{summary}</p>}
      {behind && <p className="mt-1"><NotFresh lost={behind} /></p>}
      <dl className="mt-4 flex divide-x divide-line" data-desk="pills">
        {stats.map((p) => (
          <div key={p.label} className="min-w-0 px-4 first:pl-0 last:pr-0">
            <dt className="text-t5 text-fg-muted">{p.label}</dt>
            <dd className="num text-t6-kpi text-fg-strong">{p.value}</dd>
          </div>
        ))}
      </dl>
      {commandBar}
      {chips}
    </div>
  );

  const drafts = brief ? (
      <Disclosure className="border-t border-line pt-2 text-xs text-fg-muted" summary="일일·주간 업무 초안">
        <SegTabs size="sm" className="mt-2" label="업무 초안 기간" value={weekly ? "week" : "today"}
          onChange={(v) => setWeekly(v === "week")} items={[{ id: "today", label: "오늘 할 일" }, { id: "week", label: "최근 7일" }]} />
        <pre className="raw my-2" data-prose tabIndex={0} aria-label="업무 초안 본문">{weekly ? brief.weekly : brief.draft}</pre>
        <ActionButton done="복사됨" icon={<IconCopy className="h-4 w-4" />} onAction={async () => {
          const ok = await copyText(weekly ? brief.weekly : brief.draft);
          if (!ok) toast("초안 내용을 선택해 복사해 주세요.", "info");
          return ok;
        }}>초안 복사</ActionButton>
      </Disclosure>
  ) : null;

  // ---------------------------------------------------------------- 오늘 먼저 볼 일 (서버 순위 그대로)
  const briefPanel = brief ? (
    <section className="panel overflow-hidden" aria-labelledby="desk-brief-h" data-desk="brief">
      <div className="sec-h">
        <h2 id="desk-brief-h">{desk.is_lead ? "팀 판단과 오늘의 우선순위" : "오늘 먼저 볼 일"}</h2>
        <span className="sec-n num">{brief.total}건</span>
      </div>
      <div className="px-5 max-md:px-4">
      {!brief.total && <p className="py-4 text-sm text-fg-muted">현재 표시할 우선 업무가 없습니다.</p>}
      <ul className="divide-y divide-line">
        {brief.items.map((item) => {
          const why = briefText(item.kind, item.reason);
          return (
          <li key={item.key} className="flex items-start gap-2 py-3">
            <button className="group flex min-w-0 flex-1 items-start gap-2 text-left" onClick={() => respond(item, "executed")}
              title={item.project_id ? "과제로 이동" : undefined}>
              <span className="mt-1.5 w-2 shrink-0">{item.level === 0 && <Led tone="danger" label="급함" />}</span>
              <span className="min-w-0 flex-1">
                <span className="flex min-h-5 text-t5 text-fg-muted"><ProjectTagFor id={item.project_id || ""} name={item.project_name || "공통"} title={item.title} /></span>
                <span className="mt-0.5 line-clamp-2 break-keep text-t4 font-semibold text-fg-strong group-hover:text-accent-strong">{item.title}</span>
                {why && <span className="mt-0.5 line-clamp-2 break-words text-t4-sub text-fg-secondary">{why}</span>}
              </span>
            </button>
            <button className="shrink-0 rounded-md px-2 py-1 text-xs text-fg-muted hover:bg-surface-hover hover:text-fg" aria-label={`오늘 숨김: ${item.title}`}
              onClick={() => respond(item, "dismissed")}>오늘 숨김</button>
          </li>
          );
        })}
      </ul>
      {drafts && <div className="pb-3">{drafts}</div>}
      </div>
    </section>
  ) : null;

  // 모바일은 첫 패널 바로 다음에 「오늘 먼저 볼 일」을 둔다(순서 문자열 {hero}{focus}{gps}{tray}는 그대로)
  // Engine 4.13.0: 주간보고 초안 카드 (맡은 보고 과제가 있을 때만 보인다)
  const weeklyCard = <CardBoundary name="주간보고 초안"><WeeklyDraftCard tick={tick} toast={toast} /></CardBoundary>;
  const hero = mobile ? <>{heroPanel}{weeklyCard}{briefPanel}</> : heroPanel;

  // ---------------------------------------------------------------- 오늘의 집중 TASK
  const focus = (
    <section className="panel overflow-hidden" data-desk="focus" aria-labelledby="desk-focus-h">
      <div className="sec-h">
        <h2 id="desk-focus-h">오늘의 집중 TASK</h2>
        <span className="sec-n num">
          {desk.focus_total > desk.focus.length ? `${desk.focus_total}건 중 먼저 볼 ${desk.focus.length}건` : `${desk.focus.length}건`}
        </span>
      </div>
      {desk.focus.length === 0 ? (
        <div className="px-5 py-5 max-md:px-4" data-desk="focus-empty">
          <p className="flex items-center gap-2 font-semibold text-fg-strong">
            <IconApprove className="h-5 w-5 shrink-0 text-accent-icon" aria-hidden />오늘의 집중 TASK를 모두 확인했습니다
          </p>
          <p className="mt-1 text-sm text-fg-muted">지금 내 담당 단계 · 마감 · 병목이 없습니다. 남은 시간은 AI와 함께 다음 일을 준비해 보세요.</p>
          <div className="mt-3 flex flex-wrap gap-2">
            <button type="button" className="btn-ghost" onClick={() => askCopilot("이번 주 내 과제 진행을 점검하고 미리 준비할 일을 정리해줘")}>
              <IconToday className="h-4 w-4" />이번 주 미리 준비할 일
            </button>
            <button type="button" className="btn-ghost" onClick={() => askCopilot("내 분야 최신 기술 동향을 빠르게 조사해줘")}>
              <IconResearch className="h-4 w-4" aria-hidden />최신 기술 동향 조사
            </button>
          </div>
        </div>
      ) : (
        <ol className="divide-y divide-line px-5 max-md:px-4">
          {desk.focus.map((c) => <FocusCard key={c.id} c={c} armed={armed === c.id} busy={busy === c.id}
            onProject={() => openPlan(c.project_id)} onRun={(a) => run(c, a)} onDisarm={() => setArmed("")} />)}
        </ol>
      )}
    </section>
  );

  // ---------------------------------------------------------------- 참여 과제 GPS + AI 작업함
  const gps = (
    <CardBoundary name="참여 과제 GPS">
    <section className="panel overflow-hidden" data-desk="projects" aria-labelledby="desk-gps-h">
      <div className="sec-h">
        <h2 id="desk-gps-h">참여 과제 GPS</h2>
        {desk.projects_total > desk.projects.length && (
          <span className="sec-n num">{desk.projects_total}개 중 {desk.projects.length}개</span>
        )}
      </div>
      {desk.projects.length === 0 ? (
        <p className="px-5 py-4 text-sm text-fg-muted max-md:px-4">담당 단계나 담당 과제가 아직 없습니다.</p>
      ) : (
        <div className="divide-y divide-line">
          {desk.projects.map((p) => <GpsCard key={p.project_id} p={p} onOpen={() => openPlan(p.project_id)} />)}
        </div>
      )}
    </section>
    </CardBoundary>
  );

  const tray = (
    <div className="relative overflow-hidden rounded-2xl" data-desk="jobs-wrap">
      {/* 4.80.0 (19.4): PC 는 전체 목록을 오른쪽 「내 작업」이 맡고, 홈은 먼저 볼 한 줄과 바로가기만 */}
      <CardBoundary name="AI 작업함"><BackgroundJobTray onOpen={onOpen} brief={!mobile} /></CardBoundary>
      {jobsRunning > 0 && <BorderBeam />}
    </div>
  );

  const collabs = desk.collab_requests ?? [];
  const me = (desk.user?.email || "").toLowerCase();
  const waiting = desk.collab_waiting ?? [];
  const collabBox = collabs.length + waiting.length > 0 ? (
    <section className="panel overflow-hidden" data-desk="collabs" aria-labelledby="desk-collab-h">
      <div className="sec-h">
        <h2 id="desk-collab-h">내 답이 필요한 협조 요청</h2>
        <span className="sec-n num">{collabs.length}건</span>
        <span className="sec-note ml-auto">합의되면 일정 · 할 일에 등록</span>
      </div>
      <div className="px-5 max-md:px-4">
      <ul className="divide-y divide-line">
        {collabs.map((c) => (
          <CollabCard key={c.id} c={c} me={me} showProject onOpenProject={() => openPlan(c.project_id)}
            onChanged={() => load()} toast={toast} />
        ))}
      </ul>
      {waiting.length > 0 && (
        <div className="border-t border-line pb-3 pt-2 text-sm">
          <h3 className="text-t5 font-semibold text-fg-muted">상대 답변 대기 <span className="num">{waiting.length}</span></h3>
          {waiting.map((c) => <p key={c.id} className="break-keep py-1"><span className="text-fg-strong">{c.title}</span> <span className="text-fg-muted">{c.turn_text}</span></p>)}
        </div>
      )}
      </div>
    </section>
  ) : null;

  // 4.69.0 (UX-01): 일정 보기 권한이 있으면 오른쪽 열 맨 위에 「일정」 판
  const schedule = can("view_milestones_meetings") ? <CardBoundary name="일정"><HomeSchedule tick={tick} onOpen={onOpen} /></CardBoundary> : null;

  if (layout === "next") {
    return (
      <DeskNow desk={desk} err={behind} mobile={mobile} me={me} armed={armed} busy={busy} running={jobsRunning}
        onRun={run} onDisarm={() => setArmed("")} onPlan={openPlan} onBrief={respond} reload={load} toast={toast} onProjects={onProjects}
        command={<>{commandBar}{chips}</>} drafts={drafts} gps={desk.projects.length ? gps : null} tray={jobs.length ? tray : null}
        weekly={weeklyCard} schedule={schedule} />
    );
  }

  if (mobile) {
    return (
      <section aria-label="내 업무 데스크" className="space-y-4">
        {collabBox}
        {hero}{focus}{schedule}{gps}{tray}
      </section>
    );
  }
  return (
    <section aria-label="내 업무 데스크" className="space-y-6">
      {hero}
      <div className="grid gap-6 md:grid-cols-[minmax(0,65fr)_minmax(0,35fr)]">
        <div className="min-w-0 space-y-6">{collabBox}{weeklyCard}{briefPanel}{focus}</div>
        <div className="min-w-0 space-y-6">{schedule}{gps}{tray}</div>
      </div>
    </section>
  );
}

function FocusCard({ c, armed, busy, onProject, onRun, onDisarm }: {
  c: DeskFocusCard; armed: boolean; busy: boolean; onProject: () => void; onRun: (a: DeskAction) => void; onDisarm: () => void;
}) {
  const gate = c.ref?.gate_kind, k = deskState(c.kind, c.d_label, c.ref?.alert, gate);
  const ai = c.actions.filter((a) => a.kind !== "handoff");
  const handoff = c.actions.find((a) => a.kind === "handoff");
  // 칩이 이미 말한 것(승인 대기 · 2일 지남 · 병목)은 오른쪽 날짜와 이유 줄에서 되풀이하지 않는다
  const why = deskWhy(c.why);
  return (
    <li data-hl={c.id} className="py-4">
      {/* 1줄: 종류 칩 · 과제 · D-day */}
      <div className="flex items-center gap-2 text-xs">
        <span className="chip shrink-0" data-tone={k.tone}>{k.label}</span>
        {c.project_id ? (
          <button type="button" className="min-w-0 truncate text-fg-muted underline-offset-2 hover:text-fg hover:underline" onClick={onProject}
            title="과제 계획으로 이동" aria-label={`${c.project_name} 과제 계획으로 이동`}>
            <ProjectTagFor id={c.project_id} name={c.project_name} title={c.title} />
          </button>
        ) : c.kind !== "urgent" && <span className="min-w-0 truncate text-fg-muted">{c.project_name}</span>}
        {k.day && <span className={`num ml-auto shrink-0 ${overdueLabel(c.d_label) ? "font-semibold text-danger" : "text-fg-secondary"}`}>{k.day}</span>}
      </div>
      {/* 2줄: 제목 · 3줄: 이유 */}
      <p className="mt-1.5 line-clamp-2 break-keep text-t3 text-fg-strong">{deskTitle(c.title)}</p>
      {why && <p className="mt-0.5 line-clamp-2 break-keep text-t4-sub text-fg-muted">{why}</p>}
      {/* 4줄: 완료 시 → 다음 단계 */}
      {c.handoff && (
        <p className="mt-2 inline-flex max-w-full items-center gap-1.5 rounded-md bg-accent-soft px-2.5 py-1 text-xs text-accent" data-handoff>
          <IconNext className="h-3.5 w-3.5 shrink-0" aria-hidden />
          <span className="line-clamp-2 break-keep">{c.kind === "gate" ? gateLead(gate) : "완료 시"} {handoffTarget(c.handoff.text)}</span>
        </p>
      )}
      {/* 5줄: AI 버튼 + 단계 완료 · 다음 전환(두 번 눌러 확인) */}
      {c.actions.length > 0 && (
        <div className="mt-2.5 flex flex-wrap items-center gap-2">
          {ai.map((a) => {
            const Icon = DESK_ICON[a.kind] ?? taskIcon(a.kind);
            return (
              <button key={a.kind + a.label} type="button" className="btn-ghost" onClick={() => onRun(a)}
                title={a.kind === "open" ? "과제로 이동" : "코파일럿에 맡기기"}>
                <Icon className="h-4 w-4" aria-hidden />{a.label}
              </button>
            );
          })}
          {handoff && (
            <button type="button" disabled={busy} onClick={() => onRun(handoff)} onBlur={() => { if (armed) onDisarm(); }}
              className={`press ml-auto inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border px-3 text-sm font-semibold disabled:opacity-40 ${
                armed ? "border-transparent bg-accent-solid text-fg-on-accent hover:bg-accent-solid-hover" : "border-line-strong bg-surface text-fg hover:bg-surface-hover"}`}>
              {busy ? <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" aria-hidden /> : <Check className="h-4 w-4" aria-hidden />}
              {armed ? "한 번 더 누르면 전환합니다" : handoff.label}
            </button>
          )}
        </div>
      )}
    </li>
  );
}

/** 이 탭에서 참여 과제 GPS 를 한 번이라도 그렸는가(단계 칸 차례 채움은 처음 한 번만, motion-hover.css 7절) */
let gpsEntered = false;

function GpsCard({ p, onOpen }: { p: DeskProjectCard; onOpen: () => void }) {
  const [entering, setEntering] = useState(() => !gpsEntered);
  useEffect(() => { gpsEntered = true; const t = window.setTimeout(() => setEntering(false), 900); return () => window.clearTimeout(t); }, []);
  const stages = p.stages || [];
  const cur = stages.find((s) => s.is_current);
  const mine = stages.filter((s) => s.mine).map((s) => s.seq);
  const pct = p.has_plan && p.total ? Math.round(((p.done || 0) / p.total) * 100) : 0;
  return (
    <SpotlightCard row onClick={onOpen} className="px-5 py-4 max-md:px-4">
      <div className="flex w-full items-start gap-3">
      <ProjectThumb id={p.project_id} size={48} className="mt-0.5" />
      <div data-gps-card={p.project_id} className="flex min-w-0 flex-1 flex-col gap-1.5 text-left">
        <span className="flex w-full items-baseline justify-between gap-2">
          <span className="min-w-0 line-clamp-2 break-keep text-t4 font-semibold text-fg-strong">{p.project_name}</span>
          {p.has_plan && <span className="num shrink-0 text-sm font-semibold text-fg-strong">{pct}%</span>}
        </span>
        {p.has_plan ? (
          <>
            {/* 과제 계기판의 작은 모습(instruments.css 7절): 지나온 길 · 지금 자리의 광점, 진한 점은 내 담당 단계 */}
            <span className="seg-wrap w-full" data-enter={entering || undefined} role="img" aria-label={`단계 ${p.total}개 중 ${p.done}개 완료${cur ? `, 현재 ${cur.seq}단계` : ""}${mine.length ? `, 내 단계 ${mine.join(" · ")}` : ""}`}>
              {stages.map((s) => (
                <span key={s.stage_id} title={`${s.seq}단계 · ${s.title}${s.mine ? " (내 단계)" : ""}`} className="seg-cell"
                  data-status={s.status === "done" ? "done" : s.status === "blocked" ? "blocked" : s.is_current ? "in_progress" : "todo"}
                  data-current={s.is_current || undefined} data-mine={s.mine || undefined} />
              ))}
            </span>
            <span className="flex min-w-0 items-baseline justify-between gap-3 text-t4-sub">
              <span className="min-w-0 break-keep text-fg">
                {cur ? <><span className="num text-fg-muted">{cur.seq}단계</span> {cur.title}</> : "전체 단계 완료"}
                {!p.agreed && <span className="text-fg-muted"> · 계획 협의 중</span>}
              </span>
              {mine.length > 0 && <span className="shrink-0 text-t5 text-fg-muted">{cur?.mine ? <span className="font-semibold text-accent">내 담당</span> : <>내 단계 <span className="num">{mine.join(" · ")}</span></>}</span>}
            </span>
            {p.final_deliverable && (
              <span className="flex min-w-0 items-start gap-1.5 text-t5 text-fg-muted">
                <IconStage className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden /><span className="sr-only">최종 산출물</span>
                <span className="line-clamp-2 min-w-0 break-keep">{p.final_deliverable}</span>
              </span>
            )}
          </>
        ) : (
          <span className="text-sm text-fg-muted">트랙 단계로 진행 중 · {p.lifecycle_stage === "IDEA" ? "아이디어방" : "정식 과제"}</span>
        )}
      </div>
      </div>
    </SpotlightCard>
  );
}

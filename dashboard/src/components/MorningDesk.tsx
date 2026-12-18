// Platform 3.3.0 · RD-AX 3.3: 출근 첫 화면 「내 업무 데스크」 (GET /api/me/morning-desk · 한 번 호출, LLM 없음)
//  ┌ Zone 1. Morning Hero & AI Command Dock — 시간대 인사 · 요약 필 3개(집중 TASK · 진행 과제 · AI 작업) · 한 줄 명령 · 추천 칩 3개
//  ├ Zone 2 (좌 65%). 오늘의 집중 TASK — 왼쪽 3px 강조 바 · 배지 · 과제 · D-day / 제목 / 「완료 시 → …」 / 원클릭 AI 버튼 + 2단계 확인 전환
//  └ Zone 3 (우 35%). 참여 과제 GPS(현재 단계 발광 · 내 단계 점) + 내 백그라운드 AI 작업함(진행 중이면 BorderBeam)
//  모바일(<768px)은 한 줄 순서: 히어로 → 집중 TASK → GPS → 작업함. 제목은 두 줄까지(line-clamp-2 break-keep).
//  메일 버튼은 초안 모달까지만 연다(자동 발송 없음). 「단계 완료 · 다음 전환」은 한 번 더 눌러 확인해야 실행된다.
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ArrowRight, Bot, Check, CheckCircle2, FileText, Flag, FolderKanban, Loader2, Mail, MapPin, Search, Send, Sparkles, Target } from "lucide-react";
import { api, type BriefItem, type DeskAction, type DeskFocusCard, type DeskProjectCard, type MorningDesk as Desk } from "../api/client";
import CollabCard from "./CollabCard";
import { askCopilot, flashHighlight, requestProjectTab } from "../lib/copilotBus";
import { setBgJobs, useBgJobs } from "../lib/bgJobs";
import BackgroundJobTray from "./BackgroundJobTray";
import { BorderBeam, SpotlightCard } from "./fx";

type Tone = "info" | "ok" | "err";

// 왼쪽 3px 강조 바와 배지 색: 지연 · 긴급 · 승인 대기 = rose / 오늘 마감 · 병목 · 막힘 = amber / 내 단계 = Teal
const KIND: Record<string, { label: string; bar: string; badge: string }> = {
  gate: { label: "승인 대기", bar: "bg-rose-400", badge: "bg-rose-400/10 text-rose-300 ring-rose-400/30" },
  urgent: { label: "긴급", bar: "bg-rose-400", badge: "bg-rose-400/10 text-rose-300 ring-rose-400/30" },
  overdue: { label: "지연", bar: "bg-rose-400", badge: "bg-rose-400/10 text-rose-300 ring-rose-400/30" },
  stage_blocked: { label: "막힘", bar: "bg-amber-400", badge: "bg-amber-400/10 text-amber-300 ring-amber-400/30" },
  due_today: { label: "오늘 마감", bar: "bg-amber-400", badge: "bg-amber-400/10 text-amber-300 ring-amber-400/30" },
  bottleneck: { label: "병목", bar: "bg-amber-400", badge: "bg-amber-400/10 text-amber-300 ring-amber-400/30" },
  stage: { label: "내 단계", bar: "bg-[#01B2BA]", badge: "bg-[#01B2BA]/10 text-brand-ink ring-[#01B2BA]/30" },
  collab_ask: { label: "협조 요청", bar: "bg-indigo-300", badge: "bg-indigo-300/10 text-indigo-100 ring-indigo-300/30" },
  collab: { label: "맡은 협업", bar: "bg-[#01B2BA]", badge: "bg-[#01B2BA]/10 text-brand-ink ring-[#01B2BA]/30" },
};

const ICON: Record<string, typeof Search> = { research: Search, report: FileText, mail: Mail, handoff: Check, open: ArrowRight };

/** 시간대 인사: 정오 전 · 18시 전 · 그 뒤 */
export function greetingFor(hour: number): string {
  if (hour < 12) return "좋은 아침입니다";
  if (hour < 18) return "오후 업무 화이팅입니다";
  return "오늘도 수고 많으셨습니다";
}

/** 서버 문구(「완료 시 → …」, 3.2.0 이전 「끝내면 → …」)에서 머리말을 떼고 목적지만 남긴다 */
function handoffTarget(text: string): string {
  return text.replace(/^(완료 시|끝내면|승인하면)\s*→\s*/, "");
}

export default function MorningDesk({ tick, mobile = false, onOpen, onUrgent, toast }: {
  tick: number; mobile?: boolean; onOpen: (projectId: string) => void; onUrgent?: () => void;
  toast: (t: string, tone?: Tone) => void;
}) {
  const [desk, setDesk] = useState<Desk | null>(null);
  const [err, setErr] = useState("");
  const [text, setText] = useState("");
  const [weekly, setWeekly] = useState(false);
  const [armed, setArmed] = useState(""); // 「단계 완료 · 다음 전환」 두 번째 누름 대기 중인 카드
  const [busy, setBusy] = useState("");
  const jobs = useBgJobs();
  const running = jobs.filter((j) => j.status === "running").length;

  const load = useCallback(() => {
    api.morningDesk()
      .then((d) => { setDesk(d); setErr(""); setBgJobs(d.jobs); })
      .catch((e) => setErr(e.message || "내 업무 데스크를 불러오지 못했습니다."));
  }, []);
  useEffect(() => { load(); }, [load, tick]);
  useEffect(() => { const t = window.setInterval(load, 60000); return () => window.clearInterval(t); }, [load]);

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
      else if (card.project_id) onOpen(card.project_id);
      return;
    }
    askCopilot(a.prompt);
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const t = text.trim();
    if (!t) return;
    askCopilot(t);
    setText("");
  };

  if (!desk) {
    return (
      <section aria-label="내 업무 데스크" className="panel px-5 py-6 text-sm text-zinc-400" role="status">
        {err || <span className="inline-flex items-center gap-2"><Loader2 className="h-4 w-4 animate-spin" aria-hidden />내 업무 데스크를 불러오는 중입니다.</span>}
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
  const name = desk.user?.name || "";
  const greeting = greetingFor(new Date().getHours());
  const jobsRunning = Math.max(running, desk.jobs_running || 0);
  const pills = [
    { icon: Target, label: "집중 TASK", value: desk.focus_total },
    { icon: FolderKanban, label: "진행 과제", value: desk.projects_total },
    { icon: Bot, label: "AI 작업", value: jobsRunning },
  ];

  // ---------------------------------------------------------------- Zone 1. Morning Hero & AI Command Dock
  const hero = (
    <div data-desk="hero" className="relative overflow-hidden rounded-2xl border border-[#01B2BA]/25">
      <div aria-hidden className="absolute inset-0 bg-cover bg-center opacity-60"
        style={{ backgroundImage: "url('/brand/hero-mesh-dark.webp'), url('/brand/hero-mesh-dark.png')" }} />
      <div aria-hidden className="absolute inset-0 bg-gradient-to-br from-[#0B1218]/90 via-[#0C1017]/95 to-[#090B10]" />
      <div className={`relative ${mobile ? "px-4 py-5" : "px-6 py-6"}`}>
        <p className="text-xs font-semibold tracking-wide text-brand-ink">{desk.date || "오늘"} · 내 업무 데스크</p>
        <h1 className={`mt-1 break-keep font-bold text-zinc-50 ${mobile ? "text-xl" : "text-2xl"}`}>
          {name ? `${name}님, ` : ""}{greeting}
        </h1>
        <div className="mt-3 flex flex-wrap gap-2" data-desk="pills">
          {pills.map((p) => (
            <span key={p.label} className="inline-flex items-center gap-1.5 rounded-full border border-white/[0.08] bg-white/[0.04] px-3 py-1 text-xs text-zinc-300">
              <p.icon className="h-3.5 w-3.5 text-[#01B2BA]" aria-hidden />
              {p.label}<span className="num font-semibold text-zinc-50">{p.value}</span>
            </span>
          ))}
        </div>
        {brief && <section className="mt-4 rounded-xl border border-line bg-ink-950/60 px-3 py-2" aria-label="오늘의 브리핑">
          <div className="flex items-center justify-between gap-2 py-1">
            <h2 className="text-sm font-semibold text-zinc-100">{desk.is_lead ? "팀 판단과 오늘의 우선순위" : "오늘 먼저 볼 일"}</h2>
            <span className="text-xs text-fg-muted">{brief.total}건</span>
          </div>
          {!brief.total && <p className="py-2 text-sm text-fg-muted">현재 표시할 우선 업무가 없습니다.</p>}
          {brief.items.map(item => <div key={item.key} className="flex items-center gap-2 border-t border-line">
            <button className="group min-w-0 flex-1 py-2 text-left" onClick={() => respond(item, "executed")}>
              <span className="block truncate text-sm font-medium text-zinc-100 group-hover:text-brand-ink">
                <span className={item.level === 0 ? "text-rose-300" : "text-brand-ink"}>{item.project_name || "공통"} · </span>{item.title}
              </span>
              <span className="mt-1 block break-words text-xs leading-relaxed text-zinc-300">{item.reason}</span>
            </button>
            <button className="btn-ghost shrink-0 text-xs" aria-label={item.title + " 오늘 숨기기"} onClick={() => respond(item, "dismissed")}>오늘 숨김</button>
          </div>)}
          <details className="border-t border-line py-2 text-xs text-fg-muted">
            <summary className="cursor-pointer">일일·주간 업무 초안</summary>
            <div className="mt-2 flex gap-2">
              <button className={weekly ? "btn-ghost" : "btn-primary"} aria-pressed={!weekly} onClick={() => setWeekly(false)}>오늘 할 일</button>
              <button className={weekly ? "btn-primary" : "btn-ghost"} aria-pressed={weekly} onClick={() => setWeekly(true)}>최근 7일</button>
            </div>
            <pre className="my-2 whitespace-pre-wrap break-words font-sans text-sm leading-relaxed text-zinc-200">{weekly ? brief.weekly : brief.draft}</pre>
            <button className="btn-ghost" onClick={async () => {
              try { await navigator.clipboard.writeText(weekly ? brief.weekly : brief.draft); toast("초안을 복사했습니다.", "ok"); }
              catch { toast("초안 내용을 선택해 복사해 주세요.", "info"); }
            }}>초안 복사</button>
          </details>
        </section>}
        <form onSubmit={submit} className="mt-4 flex gap-2" data-desk="commands">
          <div className="flex min-w-0 flex-1 items-center gap-2 rounded-xl border border-white/[0.1] bg-[#090B10]/80 px-3 focus-within:border-[#01B2BA]/60">
            <Sparkles className="h-4 w-4 shrink-0 text-[#01B2BA]" aria-hidden />
            <input className="h-11 min-w-0 flex-1 bg-transparent text-sm text-zinc-100 outline-none placeholder:text-zinc-500" value={text}
              onChange={(e) => setText(e.target.value)} aria-label="AI에게 바로 시키기"
              placeholder={mobile ? "AI에게 한 줄로 시키기" : "조사 · 메일 · 보고서 · 긴급업무 등록을 한 줄로 시키기 (Ctrl+K 로도 열립니다)"} />
          </div>
          <button className="btn-primary h-11 shrink-0" disabled={!text.trim()} aria-label="코파일럿에 보내기">
            <Send className="h-4 w-4" aria-hidden />{mobile ? "" : "보내기"}
          </button>
        </form>
        {desk.commands.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-2">
            {desk.commands.slice(0, 3).map((c) => (
              <button key={c.id} type="button" onClick={() => askCopilot(c.prompt)}
                className="inline-flex min-h-[36px] items-center gap-1.5 rounded-full border border-[#01B2BA]/30 bg-[#01B2BA]/[0.06] px-3 text-xs font-semibold text-brand-ink transition-colors hover:bg-[#01B2BA]/15">
                <Sparkles className="h-3.5 w-3.5" aria-hidden />{c.label}
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );

  // ---------------------------------------------------------------- Zone 2. 오늘의 집중 TASK
  const focus = (
    <div className={`panel ${mobile ? "p-4" : "p-5"}`} data-desk="focus">
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-base font-bold text-zinc-50">오늘의 집중 TASK</h2>
        <span className="text-xs text-zinc-400">
          {desk.focus_total > desk.focus.length ? `${desk.focus_total}건 중 먼저 볼 ${desk.focus.length}건` : `${desk.focus.length}건`}
        </span>
      </div>
      {desk.focus.length === 0 ? (
        <div className="rounded-xl border border-[#01B2BA]/25 bg-[#01B2BA]/[0.06] px-4 py-5" data-desk="focus-empty">
          <p className="flex items-center gap-2 font-semibold text-zinc-50">
            <CheckCircle2 className="h-5 w-5 shrink-0 text-[#01B2BA]" aria-hidden />오늘의 집중 TASK를 모두 확인했습니다
          </p>
          <p className="mt-1 text-sm text-zinc-400">지금 내 담당 단계 · 마감 · 병목이 없습니다. 남은 시간은 AI와 함께 다음 일을 준비해 보세요.</p>
          <div className="mt-3 flex flex-wrap gap-2">
            <button type="button" className="btn-ghost" onClick={() => askCopilot("이번 주 내 과제 진행을 점검하고 미리 준비할 일을 정리해줘")}>
              <Sparkles className="h-4 w-4" aria-hidden />이번 주 미리 준비할 일
            </button>
            <button type="button" className="btn-ghost" onClick={() => askCopilot("내 분야 최신 기술 동향을 빠르게 조사해줘")}>
              <Search className="h-4 w-4" aria-hidden />최신 기술 동향 조사
            </button>
          </div>
        </div>
      ) : (
        <ol className="space-y-2.5">
          {desk.focus.map((c) => <FocusCard key={c.id} c={c} armed={armed === c.id} busy={busy === c.id}
            onProject={() => openPlan(c.project_id)} onRun={(a) => run(c, a)} onDisarm={() => setArmed("")} />)}
        </ol>
      )}
    </div>
  );

  // ---------------------------------------------------------------- Zone 3. 참여 과제 GPS + AI 작업함
  const gps = (
    <div className={`panel ${mobile ? "p-4" : "p-5"}`} data-desk="projects">
      <div className="mb-3 flex items-baseline justify-between gap-2">
        <h2 className="text-base font-bold text-zinc-50">참여 과제 GPS</h2>
        {desk.projects_total > desk.projects.length && (
          <span className="text-xs text-zinc-400">{desk.projects_total}개 중 {desk.projects.length}개</span>
        )}
      </div>
      {desk.projects.length === 0 ? (
        <p className="text-sm text-zinc-400">담당 단계나 담당 과제가 아직 없습니다.</p>
      ) : (
        <div className="space-y-2.5">
          {desk.projects.map((p) => <GpsCard key={p.project_id} p={p} onOpen={() => openPlan(p.project_id)} />)}
        </div>
      )}
    </div>
  );

  const tray = (
    <div className="relative overflow-hidden rounded-2xl" data-desk="jobs-wrap">
      <BackgroundJobTray onOpen={onOpen} mobile={mobile} />
      {jobsRunning > 0 && <BorderBeam durationSec={4.5} colorFrom="#01B2BA" colorTo="#38BDF8" />}
    </div>
  );

  const collabs = desk.collab_requests ?? [];
  const me = (desk.user?.email || "").toLowerCase();
  const collabBox = collabs.length > 0 ? (
    <div className={`panel border-brand/35 ${mobile ? "p-4" : "p-5"}`} data-desk="collabs">
      <div className="mb-3 flex items-baseline justify-between gap-2">
        <h2 className="text-base font-bold text-zinc-50">내 답이 필요한 협조 요청</h2>
        <span className="text-xs text-brand-ink">{collabs.length}건 · 합의되면 일정 · 할 일에 등록</span>
      </div>
      <ul className="space-y-2.5">
        {collabs.map((c) => (
          <CollabCard key={c.id} c={c} me={me} showProject onOpenProject={() => openPlan(c.project_id)}
            onChanged={() => load()} toast={toast} />
        ))}
      </ul>
    </div>
  ) : null;

  if (mobile) {
    return (
      <section aria-label="내 업무 데스크" className="space-y-4">
        {collabBox}
        {hero}{focus}{gps}{tray}
      </section>
    );
  }
  return (
    <section aria-label="내 업무 데스크" className="space-y-5">
      {hero}
      {collabBox}
      <div className="grid gap-5 md:grid-cols-[minmax(0,65fr)_minmax(0,35fr)]">
        <div className="min-w-0">{focus}</div>
        <div className="min-w-0 space-y-5">{gps}{tray}</div>
      </div>
    </section>
  );
}

function FocusCard({ c, armed, busy, onProject, onRun, onDisarm }: {
  c: DeskFocusCard; armed: boolean; busy: boolean; onProject: () => void; onRun: (a: DeskAction) => void; onDisarm: () => void;
}) {
  const k = KIND[c.kind] ?? KIND.stage;
  const ai = c.actions.filter((a) => a.kind !== "handoff");
  const handoff = c.actions.find((a) => a.kind === "handoff");
  return (
    <li data-hl={c.id} className="relative overflow-hidden rounded-xl border border-white/[0.07] bg-[#0C1017] py-3 pl-5 pr-4">
      <span aria-hidden className={`absolute inset-y-0 left-0 w-[3px] ${k.bar}`} />
      {/* line 1: 배지 · 과제 · D-day */}
      <div className="flex items-center gap-2 text-xs">
        <span className={`shrink-0 rounded px-1.5 py-0.5 font-semibold ring-1 ${k.badge}`}>{k.label}</span>
        {c.project_id ? (
          <button type="button" className="min-w-0 truncate text-zinc-400 underline-offset-2 hover:text-zinc-200 hover:underline" onClick={onProject}>
            {c.project_name}
          </button>
        ) : <span className="min-w-0 truncate text-zinc-400">{c.project_name}</span>}
        <span className="ml-auto shrink-0 font-mono text-zinc-300">{c.d_label}</span>
      </div>
      {/* line 2: 제목 */}
      <p className="mt-1.5 line-clamp-2 break-keep text-[15.5px] font-bold text-zinc-50">{c.title}</p>
      {c.why && <p className="mt-0.5 line-clamp-2 break-keep text-xs text-zinc-400">{c.why}</p>}
      {/* line 3: 완료 시 → 다음 단계 */}
      {c.handoff && (
        <p className="mt-2 inline-flex max-w-full items-center gap-1.5 rounded-full bg-[#01B2BA]/10 px-2.5 py-1 text-xs text-brand-ink" data-handoff>
          <ArrowRight className="h-3.5 w-3.5 shrink-0" aria-hidden />
          <span className="truncate">{c.kind === "gate" ? "승인 시" : "완료 시"} → {handoffTarget(c.handoff.text)}</span>
        </p>
      )}
      {/* line 4: AI 버튼 + 단계 완료 · 다음 전환 */}
      {c.actions.length > 0 && (
        <div className="mt-2.5 flex flex-wrap items-center gap-2">
          {ai.map((a) => {
            const Icon = ICON[a.kind] ?? Sparkles;
            return (
              <button key={a.kind + a.label} type="button" className="btn-ghost" onClick={() => onRun(a)}>
                <Icon className="h-4 w-4" aria-hidden />{a.label}
              </button>
            );
          })}
          {handoff && (
            <button type="button" disabled={busy} onClick={() => onRun(handoff)} onBlur={() => { if (armed) onDisarm(); }}
              className={`ml-auto inline-flex min-h-[36px] items-center gap-1.5 rounded-lg px-3 text-sm font-semibold transition-colors ${
                armed ? "bg-[#01B2BA] text-[#090B10] hover:bg-[#01B2BA]/90" : "border border-[#01B2BA]/50 text-brand-ink hover:bg-[#01B2BA]/10"}`}>
              {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <Check className="h-4 w-4" aria-hidden />}
              {armed ? "한 번 더 누르면 전환합니다" : handoff.label}
            </button>
          )}
        </div>
      )}
    </li>
  );
}

function GpsCard({ p, onOpen }: { p: DeskProjectCard; onOpen: () => void }) {
  const stages = p.stages || [];
  const cur = stages.find((s) => s.is_current);
  const mine = stages.filter((s) => s.mine).map((s) => s.seq);
  const pct = p.has_plan && p.total ? Math.round(((p.done || 0) / p.total) * 100) : 0;
  return (
    <SpotlightCard onClick={onOpen} className="px-4 py-3">
      <div data-gps-card={p.project_id} className="flex w-full flex-col gap-2 text-left">
        <span className="flex w-full items-baseline justify-between gap-2">
          <span className="min-w-0 line-clamp-2 break-keep font-semibold text-zinc-100">{p.project_name}</span>
          {p.has_plan && <span className="num shrink-0 font-mono text-sm font-semibold text-brand-ink">{pct}%</span>}
        </span>
        {p.has_plan ? (
          <>
            <span className="flex min-w-0 items-center gap-1.5 text-sm text-zinc-300">
              <Flag className="h-3.5 w-3.5 shrink-0 text-[#01B2BA]" aria-hidden />
              <span className="truncate">최종 산출물 · {p.final_deliverable || "미기재"}</span>
            </span>
            <span className="flex w-full gap-1 pt-1.5" aria-label={`단계 ${p.total}개 중 ${p.done}개 완료${cur ? `, 현재 ${cur.seq}단계` : ""}${mine.length ? `, 내 단계 ${mine.join(" · ")}` : ""}`}>
              {stages.map((s) => (
                <span key={s.stage_id} title={`${s.seq}단계 · ${s.title}${s.mine ? " (내 단계)" : ""}`} className="relative h-2 flex-1">
                  {s.mine && <span aria-hidden className="absolute -top-1.5 left-1/2 h-1 w-1 -translate-x-1/2 rounded-full bg-zinc-50" />}
                  <span className={`block h-2 rounded-full ${
                    s.status === "done" ? "bg-[#01B2BA]/60" : s.status === "blocked" ? "bg-rose-400/80"
                      : s.is_current ? "bg-[#01B2BA] shadow-[0_0_8px_rgba(1,178,186,0.6)]" : "bg-white/[0.08]"}`} />
                </span>
              ))}
            </span>
            <span className="flex min-w-0 items-center gap-1.5 text-xs text-zinc-400">
              <MapPin className="h-3.5 w-3.5 shrink-0" aria-hidden />
              <span className="truncate">
                {cur ? `${cur.seq}단계 · ${cur.title}${cur.mine ? " · 내 담당" : ""}` : "전체 단계 완료"}
                {!p.agreed && " · 계획 협의 중"}
              </span>
            </span>
          </>
        ) : (
          <span className="text-sm text-zinc-400">트랙 단계로 진행 중 · {p.lifecycle_stage === "IDEA" ? "아이디어방" : "정식 과제"}</span>
        )}
      </div>
    </SpotlightCard>
  );
}

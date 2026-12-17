// Platform 3.2.0 · RD-AX 3.0 Phase 3: 출근 첫 화면 「내 업무 데스크」 (GET /api/me/morning-desk · 한 번 호출, LLM 없음)
//  ┌ 1. 오늘의 집중 바통 Top 5 — 무엇 · 어느 과제 · 기한 + 「끝내면 → 다음 단계 · 담당」 + 맥락별 원클릭 AI 버튼
//  ├ 2. AI에게 바로 시키기 — 한 줄 입력 · 원탭 칩 (코파일럿으로 넘긴다. 실행은 코파일럿의 권한 검사 · 확인 버튼을 그대로 거친다)
//  ├ 3. 내가 참여 중인 과제 GPS — 최종 산출물 · 단계 진행 바(내 단계 · 현재 위치 표시) · 누르면 그 과제 「과제 계획」 탭
//  └ 4. 내 백그라운드 AI 작업함 (BackgroundJobTray)
//  메일 버튼은 초안 모달까지만 연다(자동 발송 없음). 「완료 & 바통 넘기기」는 한 번 더 눌러 확인해야 실행된다.
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ArrowRight, Check, FileText, Flag, Loader2, Mail, MapPin, Search, Send, Sparkles } from "lucide-react";
import { api, type DeskAction, type DeskFocusCard, type DeskProjectCard, type MorningDesk as Desk } from "../api/client";
import { askCopilot, requestProjectTab } from "../lib/copilotBus";
import { setBgJobs } from "../lib/bgJobs";
import BackgroundJobTray from "./BackgroundJobTray";

type Tone = "info" | "ok" | "err";

const KIND: Record<string, { label: string; cls: string }> = {
  gate: { label: "승인 대기", cls: "bg-danger/15 text-rose-300 ring-danger/40" },
  urgent: { label: "긴급업무", cls: "bg-danger/15 text-rose-300 ring-danger/40" },
  overdue: { label: "지연", cls: "bg-danger/15 text-rose-300 ring-danger/40" },
  stage_blocked: { label: "막힘", cls: "bg-warn/15 text-amber-300 ring-warn/40" },
  stage: { label: "내 단계", cls: "bg-brand/15 text-brand-ink ring-brand/40" },
  due_today: { label: "오늘 마감", cls: "bg-warn/15 text-amber-300 ring-warn/40" },
  bottleneck: { label: "병목", cls: "bg-warn/15 text-amber-300 ring-warn/40" },
};

const ICON: Record<string, typeof Search> = { research: Search, report: FileText, mail: Mail, handoff: Check, open: ArrowRight };

export default function MorningDesk({ tick, mobile = false, onOpen, onUrgent, toast }: {
  tick: number; mobile?: boolean; onOpen: (projectId: string) => void; onUrgent?: () => void;
  toast: (t: string, tone?: Tone) => void;
}) {
  const [desk, setDesk] = useState<Desk | null>(null);
  const [err, setErr] = useState("");
  const [text, setText] = useState("");
  const [armed, setArmed] = useState(""); // 「완료 & 바통 넘기기」 두 번째 누름 대기 중인 카드
  const [busy, setBusy] = useState("");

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
        toast(card.handoff?.final ? "마지막 단계를 마쳤습니다." : `바통을 넘겼습니다. ${card.handoff?.text.replace(/^끝내면 → /, "") ?? ""}`, "ok");
        load();
      } catch (e: any) {
        toast(e.message || "바통을 넘기지 못했습니다.", "err");
      } finally { setBusy(""); }
      return;
    }
    if (a.kind === "open") {
      if (card.kind === "urgent") onUrgent?.();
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

  const name = desk.user?.name || "";
  return (
    <section aria-label="내 업무 데스크" className={mobile ? "space-y-5" : "space-y-5"}>
      {/* 1. 오늘의 집중 바통 */}
      <div className={`panel ${mobile ? "p-4" : "p-5"}`} data-desk="focus">
        <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-base font-bold text-zinc-50">{name ? `${name}님, ` : ""}오늘의 집중 바통</h2>
          <span className="text-xs text-zinc-400">
            {desk.focus_total > desk.focus.length ? `${desk.focus_total}건 중 먼저 볼 ${desk.focus.length}건` : `${desk.focus.length}건`}
          </span>
        </div>
        {desk.focus.length === 0 ? (
          <p className="rounded-lg border border-line px-4 py-5 text-sm text-zinc-400">
            지금 내 바통 · 마감 · 병목이 없습니다. 아래에서 AI에게 바로 시키거나 과제를 열어 보세요.
          </p>
        ) : (
          <ol className="space-y-2.5">
            {desk.focus.map((c) => {
              const k = KIND[c.kind] ?? KIND.stage;
              return (
                <li key={c.id} data-hl={c.id} className="rounded-xl border border-line bg-ink-850 px-4 py-3">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <span className={`rounded px-1.5 py-0.5 text-xs font-semibold ring-1 ${k.cls}`}>{k.label}</span>
                    <span className="min-w-0 flex-1 break-keep font-semibold text-zinc-100">{c.title}</span>
                    <span className="shrink-0 text-xs text-zinc-400"><span className="num">{c.d_label}</span></span>
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-x-2 text-xs text-zinc-400">
                    {c.project_id ? (
                      <button type="button" className="underline-offset-2 hover:text-zinc-200 hover:underline" onClick={() => openPlan(c.project_id)}>
                        {c.project_name}
                      </button>
                    ) : <span>{c.project_name}</span>}
                    {c.why && <span>· {c.why}</span>}
                  </div>
                  {c.handoff && (
                    <p className="mt-1.5 flex items-center gap-1.5 text-sm text-brand-ink" data-handoff>
                      <ArrowRight className="h-3.5 w-3.5 shrink-0" aria-hidden />
                      <span className="break-keep">{c.handoff.text}</span>
                    </p>
                  )}
                  {c.actions.length > 0 && (
                    <div className="mt-2.5 flex flex-wrap gap-2">
                      {c.actions.map((a) => {
                        const Icon = ICON[a.kind] ?? Sparkles;
                        const confirm = a.kind === "handoff" && armed === c.id;
                        return (
                          <button key={a.kind + a.label} type="button" disabled={busy === c.id}
                            className={a.kind === "handoff" ? (confirm ? "btn-primary" : "btn-ghost") : "btn-ghost"}
                            onClick={() => run(c, a)} onBlur={() => { if (confirm) setArmed(""); }}>
                            {busy === c.id && a.kind === "handoff" ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <Icon className="h-4 w-4" aria-hidden />}
                            {confirm ? "한 번 더 누르면 넘깁니다" : a.label}
                          </button>
                        );
                      })}
                    </div>
                  )}
                </li>
              );
            })}
          </ol>
        )}
      </div>

      {/* 2. AI에게 바로 시키기 (코파일럿 직결) */}
      <div className={`panel ${mobile ? "p-4" : "p-5"}`} data-desk="commands">
        <h2 className="mb-2.5 text-base font-bold text-zinc-50">AI에게 바로 시키기</h2>
        <form onSubmit={submit} className="flex gap-2">
          <input className="input h-10 min-w-0 flex-1" value={text} onChange={(e) => setText(e.target.value)}
            placeholder="조사 · 메일 · 보고서 · 긴급업무 등록을 한 줄로 (Ctrl+K 로도 열립니다)" aria-label="AI에게 바로 시키기" />
          <button className="btn-primary h-10 shrink-0" disabled={!text.trim()} aria-label="코파일럿에 보내기">
            <Send className="h-4 w-4" aria-hidden />{mobile ? "" : "보내기"}
          </button>
        </form>
        <div className="mt-2.5 flex flex-wrap gap-2">
          {desk.commands.map((c) => (
            <button key={c.id} type="button" className="btn-ghost" onClick={() => askCopilot(c.prompt)}>
              <Sparkles className="h-4 w-4" aria-hidden />{c.label}
            </button>
          ))}
        </div>
      </div>

      {/* 3. 내가 참여 중인 과제 GPS */}
      <div className={`panel ${mobile ? "p-4" : "p-5"}`} data-desk="projects">
        <div className="mb-3 flex items-baseline justify-between gap-2">
          <h2 className="text-base font-bold text-zinc-50">내가 참여 중인 과제</h2>
          {desk.projects_total > desk.projects.length && (
            <span className="text-xs text-zinc-400">{desk.projects_total}개 중 {desk.projects.length}개</span>
          )}
        </div>
        {desk.projects.length === 0 ? (
          <p className="text-sm text-zinc-400">담당 단계나 담당 과제가 아직 없습니다.</p>
        ) : (
          <div className={`grid gap-3 ${mobile ? "" : "md:grid-cols-2 xl:grid-cols-3"}`}>
            {desk.projects.map((p) => <GpsCard key={p.project_id} p={p} onOpen={() => openPlan(p.project_id)} />)}
          </div>
        )}
      </div>

      {/* 4. 내 백그라운드 AI 작업함 */}
      <BackgroundJobTray onOpen={onOpen} mobile={mobile} />
    </section>
  );
}

function GpsCard({ p, onOpen }: { p: DeskProjectCard; onOpen: () => void }) {
  const stages = p.stages || [];
  const cur = stages.find((s) => s.is_current);
  const mine = stages.filter((s) => s.mine).map((s) => s.seq);
  return (
    <button type="button" onClick={onOpen} data-gps-card={p.project_id}
      className="flex w-full flex-col gap-2 rounded-xl border border-line bg-ink-850 px-4 py-3 text-left transition-colors hover:border-line-strong">
      <span className="flex w-full items-center justify-between gap-2">
        <span className="min-w-0 truncate font-semibold text-zinc-100">{p.project_name}</span>
        {p.has_plan && <span className="num shrink-0 text-xs text-zinc-400">{p.done}/{p.total}</span>}
      </span>
      {p.has_plan ? (
        <>
          <span className="flex min-w-0 items-center gap-1.5 text-sm text-zinc-300">
            <Flag className="h-3.5 w-3.5 shrink-0 text-brand" aria-hidden />
            <span className="truncate">{p.final_deliverable || "최종 산출물 미기재"}</span>
          </span>
          <span className="flex w-full gap-1" aria-label={`단계 ${p.total}개 중 ${p.done}개 완료${cur ? `, 현재 ${cur.seq}단계` : ""}${mine.length ? `, 내 단계 ${mine.join(" · ")}` : ""}`}>
            {stages.map((s) => (
              <span key={s.stage_id} title={`${s.seq}단계 · ${s.title}${s.mine ? " (내 단계)" : ""}`}
                className={`h-2 flex-1 rounded-full ${
                  s.status === "done" ? "bg-brand/70" : s.status === "blocked" ? "bg-rose-400/80" : s.is_current ? "bg-brand" : "bg-white/[0.08]"
                } ${s.mine ? "ring-1 ring-zinc-100/70 ring-offset-1 ring-offset-ink-850" : ""}`} />
            ))}
          </span>
          <span className="flex min-w-0 items-center gap-1.5 text-xs text-zinc-400">
            <MapPin className="h-3.5 w-3.5 shrink-0" aria-hidden />
            <span className="truncate">
              {cur ? `${cur.seq}단계 · ${cur.title}${cur.mine ? " · 내 바통" : ""}` : "전체 단계 완료"}
              {!p.agreed && " · 계획 협의 중"}
            </span>
          </span>
        </>
      ) : (
        <span className="text-sm text-zinc-400">트랙 단계로 진행 중 · {p.lifecycle_stage === "IDEA" ? "아이디어방" : "정식 과제"}</span>
      )}
    </button>
  );
}

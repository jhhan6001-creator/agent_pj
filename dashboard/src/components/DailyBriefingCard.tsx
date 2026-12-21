// Platform 1.16.0 · Engine 2.5 「오늘 할 일 · 일정 비서」 (GET /api/me/daily-briefing · POST /api/me/intent/capture)
//  읽는 순서: 오늘 할 일 수(지연 · 오늘 마감 · 승인 대기 · 병목 · 이번 주) → 최우선 5건(종류 칩 + 무엇 + 어느 과제) → 한 줄 빠른 등록
//  종류는 색만이 아니라 글자로도 쓴다(지연 · 오늘 · 승인 · 병목 · 예정). 등록 결과는 몇 건이 어떤 날짜로 들어갔는지 그대로 알린다.
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ArrowRight, CalendarPlus, Loader2, Sparkles } from "lucide-react";
import { api, type BriefingAction, type DailyBriefing } from "../api/client";
import { StatusMark } from "./Glyphs";

const KIND: Record<string, { label: string; cls: string; shape: "stop" | "warn" | "run" | "idle" }> = {
  P0_OVERDUE: { label: "지연", cls: "bg-danger-led/15 text-danger ring-danger-icon/40", shape: "stop" },
  P1_TODAY: { label: "오늘 마감", cls: "bg-warn-led/15 text-warn ring-warn-icon/40", shape: "warn" },
  P1_GATE: { label: "승인 대기", cls: "bg-danger-led/15 text-danger ring-danger-icon/40", shape: "stop" },
  P2_BOTTLENECK: { label: "병목", cls: "bg-warn-led/15 text-warn ring-warn-icon/40", shape: "warn" },
  P3_UPCOMING: { label: "예정", cls: "bg-overlay/[0.05] text-fg-secondary ring-line", shape: "idle" },
};
const GATE: Record<string, string> = { ppt_approval: "결과 PPT 생성 승인", escalation: "팀장 판단", approval: "승인" };
const strip = (l: string) => l.replace(/^\[[^\]]*\]\s*/, "").replace(/\s*\(([a-z_]+)\)$/, (_, k) => ` · ${GATE[k] ?? "승인"}`);
const tag = (l: string) => (l.match(/^\[([^\]]*)\]/)?.[1] ?? "");

export default function DailyBriefingCard({ tick, onOpen, toast, onCaptured }: {
  tick: number; onOpen: (projectId: string) => void; toast: (t: string, tone?: "info" | "ok" | "err") => void; onCaptured?: () => void;
}) {
  const [b, setB] = useState<DailyBriefing | null>(null);
  const [err, setErr] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState("");
  const load = useCallback(() => {
    api.dailyBriefing().then((r) => { setB(r); setErr(""); }).catch((e) => setErr(e.message || "불러오지 못했습니다."));
  }, []);
  useEffect(() => { load(); }, [load, tick]);

  const projectOf = (a: BriefingAction): string => {
    if (!b) return "";
    if (a.priority === "P1_GATE") return String(a.ref_id);
    const pool = [...b.overdue, ...b.due_today, ...b.upcoming];
    const hit = pool.find((x) => String(x.id) === String(a.ref_id)) ?? b.bottlenecks.find((x) => String(x.id) === String(a.ref_id));
    return hit?.project_id ?? "";
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const t = text.trim();
    if (!t || busy) return;
    setBusy(true); setResult("");
    try {
      const r = await api.captureIntent(t);
      if (r.created_count > 0) {
        const what = r.items.map((i) => `${i.title}${i.due_date ? ` (${i.due_date})` : ""}`).join(", ");
        setResult(`${r.created_count}건 등록: ${what}`);
        toast(`일정 ${r.created_count}건을 내 할 일에 넣었습니다.`, "ok");
        setText("");
        load(); onCaptured?.();
      } else {
        setResult("날짜나 할 일을 찾지 못했습니다. 「금요일까지 방열 시험 결과 정리」처럼 날짜와 할 일을 함께 적어 주세요.");
      }
    } catch (ex: any) {
      setResult(""); toast(ex.message || "등록하지 못했습니다.", "err");
    } finally { setBusy(false); }
  };

  const c = b?.counts;
  const stats: { k: string; label: string; n: number; tone: string }[] = c ? [
    { k: "overdue", label: "지연", n: c.overdue, tone: c.overdue ? "text-danger" : "text-fg-strong" },
    { k: "today", label: "오늘 마감", n: c.due_today, tone: c.due_today ? "text-warn" : "text-fg-strong" },
    { k: "gate", label: "승인 대기", n: c.pending_gates, tone: c.pending_gates ? "text-danger" : "text-fg-strong" },
    { k: "bn", label: "병목", n: c.bottlenecks, tone: c.bottlenecks ? "text-warn" : "text-fg-strong" },
    { k: "week", label: "이번 주", n: c.upcoming_7d, tone: "text-fg-strong" },
  ] : [];
  const actions = (b?.priority_actions ?? []).slice(0, 5);

  return (
    <section className="panel relative flex flex-col overflow-hidden" aria-labelledby="brief-h">
      <span aria-hidden className="pointer-events-none absolute inset-0" style={{ backgroundImage: "var(--grad-surface-hero)" }} />
      <div className="relative flex flex-wrap items-center gap-2 border-b border-line px-5 py-3.5">
        <Sparkles className="h-[18px] w-[18px] text-accent-icon" strokeWidth={1.75} aria-hidden />
        <h2 id="brief-h" className="t-section">오늘 할 일</h2>
        {b && <span className="chip num">{b.date.slice(5).replace("-", "/")} · {b.user.name}님</span>}
        <span className="ml-auto text-xs text-fg-subtle">AX 일정 비서</span>
      </div>
      {err ? (
        <p className="relative px-5 py-5 text-sm text-fg-muted" role="status">오늘 할 일을 불러오지 못했습니다. {err}</p>
      ) : !b ? (
        <p className="relative px-5 py-5 text-sm text-fg-muted" role="status">오늘 할 일을 불러오는 중입니다.</p>
      ) : (
        <>
          <dl className="relative grid grid-cols-5 gap-2 px-5 pt-4 max-sm:grid-cols-3">
            {stats.map((s) => (
              <div key={s.k} className="rounded-lg border border-line bg-overlay/[0.025] px-2.5 py-2">
                <dt className="truncate text-xs text-fg-muted">{s.label}</dt>
                <dd className={`metric text-xl ${s.tone}`}>{s.n}</dd>
              </div>
            ))}
          </dl>
          {actions.length === 0 ? (
            <p className="relative flex items-center gap-2 px-5 py-4 text-sm text-fg-secondary">
              <StatusMark shape="ok" className="text-ok" />오늘 급하게 처리할 마감이나 열린 병목이 없습니다.
            </p>
          ) : (
            <ol className="relative mt-3 space-y-1 px-3 pb-2" aria-label="오늘 최우선 처리 항목">
              {actions.map((a, i) => {
                const k = KIND[a.priority] ?? KIND.P3_UPCOMING;
                const pid = projectOf(a);
                const t = tag(a.label);
                return (
                  <li key={`${a.priority}-${a.ref_id}-${i}`}>
                    <button disabled={!pid} onClick={() => pid && onOpen(pid)}
                      className="group grid w-full grid-cols-[6.2rem_minmax(0,1fr)_auto] items-center gap-3 rounded-lg px-2 py-2 text-left transition-colors hover:bg-overlay/[0.04] disabled:cursor-default disabled:hover:bg-transparent">
                      <span className={`inline-flex w-fit items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-semibold ring-1 ${k.cls}`}>
                        <StatusMark shape={k.shape} />{k.label}
                      </span>
                      <span className="min-w-0">
                        <span className="block truncate text-sm font-medium text-fg-strong">{strip(a.label)}</span>
                        <span className="block truncate text-xs text-fg-muted">{a.project}{t && !/오늘 마감|승인/.test(t) ? ` · ${t}` : ""}</span>
                      </span>
                      {pid && <ArrowRight className="h-4 w-4 text-fg-subtle transition-transform duration-150 group-hover:translate-x-0.5 group-hover:text-fg" aria-hidden />}
                    </button>
                  </li>
                );
              })}
            </ol>
          )}
        </>
      )}
      <form onSubmit={submit} className="relative mt-auto border-t border-line px-5 py-3.5">
        <label htmlFor="intent-in" className="label">빠른 일정 등록 (자연어)</label>
        <div className="flex gap-2">
          <input id="intent-in" className="input" value={text} onChange={(e) => setText(e.target.value)} maxLength={500}
            placeholder="예: 금요일에 기구팀 방열 미팅 잡자" disabled={busy} />
          <button className="btn-primary shrink-0" disabled={!text.trim() || busy}>
            {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <CalendarPlus className="h-4 w-4" aria-hidden />}
            {busy ? "등록 중…" : "등록"}
          </button>
        </div>
        <p className="mt-1.5 min-h-[1.25rem] text-xs text-fg-muted" role="status">{result || "날짜 표현(내일 · 금요일 · 12/20)과 할 일을 찾아 내 일정에 바로 넣습니다."}</p>
      </form>
    </section>
  );
}

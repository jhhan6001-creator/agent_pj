// Platform 3.5.0 · 「과제 대화」 — 개요 탭 오른쪽. 지시(개요서 고치기 · 작업 맡기기) · AI 답 · AI 질문 · 실패가 한 줄기로 쌓인다.
// 이전에는 AI 답이 다른 탭의 실시간 알림으로만 흘러가 어디서 읽고 어떻게 답할지 알 수 없었다.
// - 개요서 고치기: 보내면 AI가 바로 다시 쓰고(백그라운드), 바뀐 항목을 이 대화로 알려 준다. 왼쪽 개요서에 「방금 바뀜」 표시.
// - AI가 질문하거나 단계 입력을 기다리면 입력창이 「AI 질문에 답하기」로 바뀌고, 답은 멈춘 단계로 이어진다.
// - 지금 단계에 맞는 AX 작업을 위에서 권한다(심층 리서치 · 통합 설계 · 시험 시트 · 보고서). 누르면 이 대화에 지시로 남는다.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, ArrowRight, Bot, ChevronDown, FileText, ListChecks, MessagesSquare, Send, ShieldCheck } from "lucide-react";
import { OpticalAperture } from "./fx";
import { api, fmtAgo, type BusEvent, type DialogItem, type PlanGps, type ProjectDialogResponse } from "../api/client";
import { PersonTag } from "./People";
import { Card } from "./ui";
import AiPulseBanner from "./AiPulseBanner";
import { AX_ACTIONS, axById, recommendAx } from "../lib/axSupport";

type Mode = "brief" | "command" | "answer";
type Tab = "plan" | "spec" | "files" | "flow";

const MODE_META: Record<Mode, { label: string; placeholder: string; hint: string }> = {
  brief: {
    label: "개요서 고치기",
    placeholder: "예: 목적에 「배터리로 30일 사용」을 넣고, 최종 산출물을 은사 칫솔 시제품 3대와 항균 시험 성적서로 바꿔줘",
    hint: "보내면 AI가 바로 개요서를 다시 쓰고, 바뀐 항목을 여기서 알려 줍니다. 계획 단계에 영향이 있으면 단계도 함께 맞춥니다.",
  },
  command: {
    label: "작업 맡기기",
    placeholder: "예: 회로 BOM과 전력 구조를 검토해서 위험 요소를 정리해줘",
    hint: "리서치 · 설계 · 검토 · 보고서처럼 산출물이 나오는 일을 맡깁니다. 진행 상황과 결과가 이 대화로 돌아옵니다.",
  },
  answer: {
    label: "AI 질문에 답하기",
    placeholder: "AI가 물은 내용에 답해 주세요",
    hint: "답을 보내면 AI가 멈춘 단계부터 이어서 진행합니다.",
  },
};

const KIND_LABEL: Partial<Record<DialogItem["kind"], string>> = {
  brief: "개요서 수정", command: "작업 지시", result: "AI 답", question: "AI 질문", gate: "승인 대기",
  error: "실패", plan_sync: "계획 단계 맞춤", note: "알림",
};

export default function ProjectDialogPanel({ projectId, tick, progress, busy, canCommand, gps, toast, onBriefChanged, onOpenTab }: {
  projectId: string;
  tick: number;
  progress: BusEvent[];
  busy: boolean;
  canCommand: boolean;
  gps?: PlanGps | null;
  toast: (t: string, tone?: "info" | "ok" | "err") => void;
  /** AI가 개요서를 고쳤을 때 바뀐 항목 key (왼쪽 개요서 표시 · 다시 불러오기) */
  onBriefChanged: (keys: string[]) => void;
  onOpenTab: (tab: Tab) => void;
}) {
  const [data, setData] = useState<ProjectDialogResponse | null>(null);
  const [mode, setMode] = useState<Mode>("brief");
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [sentAt, setSentAt] = useState<number | null>(null);
  const [moreAx, setMoreAx] = useState(false);
  const [openLong, setOpenLong] = useState<Record<string, boolean>>({});
  const scroller = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const seenBrief = useRef<string>("");
  const stick = useRef(true);

  const load = useCallback(() => {
    api.projectDialog(projectId, 40).then(setData).catch(() => undefined);
  }, [projectId]);
  useEffect(() => { load(); }, [load, tick]);
  useEffect(() => { setMode("brief"); setText(""); seenBrief.current = ""; stick.current = true; }, [projectId]);

  const items = data?.items ?? [];
  const awaiting = data?.awaiting ?? null;
  const running = !!(data?.brief_running || busy || sending);
  // 방금 끝난 개요서 수정 → 왼쪽 개요서에 바뀐 항목 표시
  useEffect(() => {
    const last = [...items].reverse().find((m) => m.role === "ai" && m.kind === "brief");
    if (!last) return;
    if (!seenBrief.current) { seenBrief.current = last.msg_id; return; } // 처음 열 때는 표시만 기억
    if (last.msg_id !== seenBrief.current) {
      seenBrief.current = last.msg_id;
      onBriefChanged((last.meta.changes ?? []).map((c) => c.key));
    }
  }, [items, onBriefChanged]);
  // AI가 답을 기다리면 입력창을 「답하기」로, 끝나면 되돌린다
  useEffect(() => {
    if (awaiting?.kind === "answer") setMode("answer");
    else setMode((m) => (m === "answer" ? "brief" : m));
  }, [awaiting?.kind]);
  // 새 말이 오면 아래로 (사용자가 위를 읽는 중이면 그대로)
  useEffect(() => {
    const el = scroller.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [items.length, running]);
  useEffect(() => { if (!running) setSentAt(null); }, [running]);

  const live = useMemo(() => {
    const mine = progress.filter((e) => e.project_id === projectId && (e.type === "progress" || e.type === "result"));
    return (mine[mine.length - 1]?.message ?? "").replace(/^[^\p{L}\p{N}[(]+/u, "").slice(0, 140);
  }, [progress, projectId]);
  const lastUser = [...items].reverse().find((m) => m.role === "user");
  const since = sentAt ?? (lastUser ? Date.parse(lastUser.created_at) : undefined);

  const send = async (msg: string, how: Mode) => {
    const q = msg.trim();
    if (!q || sending) return;
    setSending(true);
    setSentAt(Date.now());
    stick.current = true;
    try {
      if (how === "brief") await api.reviseBriefLive(projectId, q);
      else await api.command(projectId, q);
      setText("");
      load();
    } catch (e: any) {
      toast(e.message, "err");
      setSentAt(null);
    } finally {
      setSending(false);
    }
  };

  const cur = gps?.current ?? null;
  const recIds = recommendAx(cur?.title ?? "", cur?.goal ?? "");
  const rec = recIds.map(axById).filter(Boolean) as typeof AX_ACTIONS;
  const rest = AX_ACTIONS.filter((a) => !recIds.includes(a.id));

  const meta = MODE_META[mode];
  const modes: Mode[] = awaiting?.kind === "answer" ? ["answer", "brief", "command"] : ["brief", "command"];
  const runTitle = data?.brief_running ? "AI가 개요서를 고치는 중" : "AI가 이 과제 일을 하는 중";

  return (
    <Card title="과제 대화" icon={<MessagesSquare className="h-4 w-4 text-accent-icon" />}
      right={<span className="text-xs font-normal text-fg-muted">지시 · AI 답 · 질문이 여기 모입니다</span>}>
      <div className="flex flex-col">
        <div ref={scroller} onScroll={(e) => { const el = e.currentTarget; stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40; }}
          className="max-h-[440px] min-h-[140px] space-y-2.5 overflow-y-auto px-4 py-3" aria-live="polite">
          {items.length === 0 && !running && (
            <div className="rounded-xl border border-dashed border-line px-3.5 py-3 text-xs leading-relaxed text-fg-muted">
              개요서가 마음에 들지 않으면 아래에 <b className="text-fg">「이렇게 고쳐줘」</b>라고 적어 보내세요. AI가 바로 다시 쓰고, 바뀐 항목을 이 대화와 왼쪽 개요서에 표시합니다.
              리서치 · 설계 같은 실제 작업은 「작업 맡기기」나 위의 AX 버튼으로 맡기면 진행과 결과가 여기로 돌아옵니다.
            </div>
          )}
          {items.map((m) => (
            <Bubble key={m.msg_id} m={m} open={!!openLong[m.msg_id]} onToggle={() => setOpenLong((o) => ({ ...o, [m.msg_id]: !o[m.msg_id] }))}
              onAnswer={() => { setMode("answer"); input.current?.focus(); }} onOpenTab={onOpenTab}
              onRetry={m.kind === "error" ? () => {
                const orig = items.find((x) => x.msg_id === m.reply_to) ?? [...items].reverse().find((x) => x.role === "user" && x.created_at <= m.created_at);
                if (orig) send(orig.text, orig.kind === "brief" ? "brief" : "command");
              } : undefined} />
          ))}
          {running && (
            <div className="dialog-in">
              <AiPulseBanner compact title={runTitle} live={live} since={since}
                detail={data?.brief_running ? "다 쓰면 바뀐 항목을 여기 알려 주고 왼쪽 개요서에 바로 반영합니다." : "진행 상황이 여기와 맨 위 진행 표시에 함께 나옵니다."} />
            </div>
          )}
        </div>

        {awaiting && (
          <div className={`flex flex-wrap items-center gap-2 border-t px-4 py-2.5 text-xs ${awaiting.kind === "answer" ? "border-warn-icon/25 bg-warn-led/[0.05] text-warn" : "border-accent-line/25 bg-brand/[0.05] text-fg"}`}>
            {awaiting.kind === "answer" ? <AlertTriangle className="h-4 w-4 shrink-0 text-warn" /> : <ShieldCheck className="h-4 w-4 shrink-0 text-accent" />}
            <span className="min-w-0 flex-1"><b>{awaiting.label}</b> · {awaiting.hint}</span>
            {awaiting.kind === "approve" && (
              <button type="button" className="btn-ghost py-1 text-xs" onClick={() => onOpenTab("flow")}>승인 화면 열기 <ArrowRight className="h-3.5 w-3.5" /></button>
            )}
          </div>
        )}

        {canCommand && (
          <div className="space-y-2.5 border-t border-line px-4 py-3">
            <div className="space-y-1.5">
              <div className="flex items-center justify-between gap-2 text-xs">
                <span className="font-medium text-fg-secondary">
                  <OpticalAperture size={15} state={running ? "thinking" : "idle"} className="mr-1 inline align-text-bottom text-accent-icon" />
                  {cur ? <>지금 {cur.seq}단계 「{cur.title}」에 맞는 AX 작업</> : "AX에게 맡길 수 있는 작업"}
                </span>
                <button type="button" className="inline-flex items-center gap-0.5 text-fg-muted hover:text-fg" aria-expanded={moreAx}
                  onClick={() => setMoreAx((v) => !v)}>
                  다른 작업 <ChevronDown className={`h-3.5 w-3.5 transition-transform ${moreAx ? "rotate-180" : ""}`} />
                </button>
              </div>
              <div className="grid gap-1.5 sm:grid-cols-2">
                {[...rec, ...(moreAx ? rest : [])].map((a, i) => (
                  <button key={a.id} type="button" disabled={running}
                    onClick={() => send(a.prompt, "command")}
                    title={`결과: ${a.where}`}
                    className={`group rounded-lg border px-3 py-2 text-left text-xs transition-colors disabled:opacity-50 ${i < rec.length ? "border-accent-line/40 bg-brand/[0.06] hover:border-accent-line" : "border-line bg-surface hover:border-accent-line/50"}`}>
                    <span className="flex items-center justify-between gap-2 font-semibold text-fg-strong">
                      {a.label}{i < rec.length && <span className="shrink-0 whitespace-nowrap rounded-full bg-brand/15 px-1.5 text-meta font-medium text-accent">추천</span>}
                    </span>
                    <span className="mt-0.5 block text-fg-muted">{a.what}</span>
                    <span className="mt-0.5 block text-meta text-fg-subtle">결과 → {a.where}</span>
                  </button>
                ))}
              </div>
            </div>

            <div className="flex flex-wrap gap-1.5 text-xs" role="tablist" aria-label="보낼 방식">
              {modes.map((k) => (
                <button key={k} type="button" role="tab" aria-selected={mode === k} onClick={() => setMode(k)}
                  className={`rounded-lg border px-2.5 py-1 font-medium ${mode === k
                    ? k === "answer" ? "border-warn-icon/60 bg-warn-led/10 text-warn" : "border-accent-line bg-brand/20 text-accent"
                    : "border-line text-fg-muted hover:text-fg"}`}>
                  {MODE_META[k].label}
                </button>
              ))}
            </div>
            <div className="flex items-end gap-2">
              <textarea ref={input} rows={2} className="input min-h-[44px] flex-1 resize-y py-2 leading-relaxed" value={text} disabled={sending}
                placeholder={meta.placeholder} aria-label={meta.label}
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(text, mode); }
                }} />
              <button type="button" aria-label="보내기" className="btn-primary h-10 shrink-0" disabled={!text.trim() || sending || (running && mode !== "answer")}
                onClick={() => send(text, mode)}>
                <Send className="h-4 w-4" />
              </button>
            </div>
            <p className="text-meta text-fg-subtle">{running && mode !== "answer" ? "AI가 작업을 끝내면 이어서 보낼 수 있습니다. " : ""}{meta.hint} (Enter 보내기 · Shift+Enter 줄바꿈)</p>
          </div>
        )}
      </div>
    </Card>
  );
}

function Bubble({ m, open, onToggle, onAnswer, onOpenTab, onRetry }: {
  m: DialogItem; open: boolean; onToggle: () => void; onAnswer: () => void; onOpenTab: (t: Tab) => void; onRetry?: () => void;
}) {
  const mine = m.role === "user";
  const long = m.text.length > 520;
  const body = long && !open ? `${m.text.slice(0, 520)}…` : m.text;
  if (mine) {
    return (
      <div className="dialog-in ml-8 rounded-xl border border-line bg-overlay/[0.035] px-3 py-2 text-sm">
        <div className="mb-0.5 flex items-center gap-1.5 text-meta text-fg-subtle">
          <PersonTag email={m.author_email} name={m.author_name || (m.author_email ? "" : "나")} className="font-medium text-fg-secondary" />
          <span>· {m.meta.answering ? "AI 질문에 답함" : KIND_LABEL[m.kind]}</span>
          <span className="ml-auto">{fmtAgo(m.created_at)}</span>
        </div>
        <p className="whitespace-pre-wrap break-words text-fg-strong">{m.text}</p>
      </div>
    );
  }
  const tone = m.kind === "error" ? "border-danger-icon/35 bg-danger-led/[0.06]"
    : m.kind === "question" || m.kind === "gate" ? "border-warn-icon/35 bg-warn-led/[0.05]"
      : m.kind === "plan_sync" ? "border-lead-line/30 bg-lead-tint" : "border-accent-line/30 bg-brand/[0.05]";
  const Icon = m.kind === "error" ? AlertTriangle : m.kind === "plan_sync" ? ListChecks : m.kind === "gate" ? ShieldCheck : Bot;
  return (
    <div className={`dialog-in mr-4 rounded-xl border px-3 py-2 text-sm ${tone}`}>
      <div className="mb-0.5 flex items-center gap-1.5 text-meta text-fg-muted">
        <Icon className="h-3.5 w-3.5" aria-hidden />
        <span className="font-medium text-fg">AI · {KIND_LABEL[m.kind]}</span>
        <span className="ml-auto">{fmtAgo(m.created_at)}</span>
      </div>
      <p className="whitespace-pre-wrap break-words text-fg">{body}</p>
      {long && <button type="button" className="mt-1 text-xs text-accent hover:underline" onClick={onToggle}>{open ? "접기" : "전체 보기"}</button>}
      {!!m.meta.changes?.length && (
        <div className="mt-1.5 flex flex-wrap gap-1">
          {m.meta.changes.map((c) => <span key={c.key} className="rounded-full border border-accent-line/35 bg-brand/10 px-2 text-meta text-accent">{c.label}</span>)}
        </div>
      )}
      {!!m.meta.files?.length && (
        <div className="mt-1.5 flex flex-wrap items-center gap-1 text-meta text-fg-muted">
          <FileText className="h-3.5 w-3.5" />{m.meta.files.slice(0, 4).join(", ")}{m.meta.files.length > 4 ? ` 외 ${m.meta.files.length - 4}개` : ""}
        </div>
      )}
      <div className="mt-1.5 flex flex-wrap gap-1.5">
        {m.kind === "question" && <Act onClick={onAnswer}>아래에서 답하기</Act>}
        {m.kind === "gate" && <Act onClick={() => onOpenTab("flow")}>승인 화면 열기</Act>}
        {m.kind === "plan_sync" && <Act onClick={() => onOpenTab("plan")}>과제 계획 보기</Act>}
        {m.kind === "result" && !!m.meta.files?.length && <Act onClick={() => onOpenTab("files")}>세부 산출물 보기</Act>}
        {m.kind === "result" && !m.meta.files?.length && m.meta.engine_kind === "completed" && <Act onClick={() => onOpenTab("spec")}>산출물 보기</Act>}
        {m.kind === "error" && onRetry && <Act onClick={onRetry}>같은 지시 다시 보내기</Act>}
        {m.kind === "error" && <Act onClick={() => onOpenTab("flow")}>어느 단계에서 멈췄는지 보기</Act>}
      </div>
    </div>
  );
}

function Act({ onClick, children }: { onClick: () => void; children: React.ReactNode }) {
  return (
    <button type="button" onClick={onClick}
      className="inline-flex items-center gap-0.5 rounded-md border border-line px-2 py-0.5 text-xs text-fg hover:border-accent-line/50 hover:text-fg-strong">
      {children}<ArrowRight className="h-3 w-3" />
    </button>
  );
}

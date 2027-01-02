// Platform 3.5.0 · 「과제 대화」 — 개요 탭 오른쪽. 지시(개요서 고치기 · 작업 맡기기) · AI 답 · AI 질문 · 실패가 한 줄기로 쌓인다.
// 이전에는 AI 답이 다른 탭의 실시간 알림으로만 흘러가 어디서 읽고 어떻게 답할지 알 수 없었다.
// - 개요서 고치기: 보내면 AI가 바로 다시 쓰고(백그라운드), 바뀐 항목을 이 대화로 알려 준다. 왼쪽 개요서에 「방금 바뀜」 표시.
// - AI가 질문하거나 단계 입력을 기다리면 입력창이 「AI 질문에 답하기」로 바뀌고, 답은 멈춘 단계로 이어진다.
// - 지금 단계에 맞는 AX 작업을 아래에서 권한다(심층 리서치 · 통합 설계 · 시험 시트 · 보고서). 누르면 이 대화에 지시로 남는다.
// 4.30.0 (ADR 050): 색 상자 대신 과제 계획의 의견과 같은 줄(.talk)로 쓴다. 지시 하나와 그 답이 한 묶음이고, 색은 지금 사람을 기다리는 말에만 붙는다.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, Send } from "lucide-react";
import { IconNext } from "./icons/AxIcons";
import { api, fmtAgo, type BusEvent, type DialogItem, type PlanGps, type ProjectDialogResponse } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { useAccount } from "../hooks/useAccount";
import { AiAvatar, PersonAvatar } from "./People";
import { Card, Empty, Word } from "./ui";
import { SegChoice } from "./SegTabs";
import LoadState, { NotFresh } from "./LoadState";
import AiPulseBanner from "./AiPulseBanner";
import TaskRow, { TaskList } from "./TaskRow";
import { AX_ACTIONS, axById, recommendAx } from "../lib/axSupport";
import { resultText, stepText } from "../lib/aiActivity";
import type { StageTab } from "../lib/course";
import { splitBriefAnswer, turnsOf } from "../lib/dialogText";
import { gateAct, gateTab, gateWord } from "../lib/gate";
import { tie } from "../lib/text";

type Mode = "brief" | "command" | "answer";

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
  answer: { label: "AI 질문에 답하기", placeholder: "AI가 물은 내용에 답해 주세요", hint: "" }, // 설명은 바로 위 「답변 대기」 줄에 있다
};

/** 지시 옆에 적는 말 (무엇을 시켰나) */
const asked = (m: DialogItem) => (m.meta.answering ? "AI 질문에 답함" : m.kind === "brief" ? MODE_META.brief.label : MODE_META.command.label);
/** 답 옆에 적는 말. 질문 · 승인 · 실패는 아직 풀리지 않은 마지막 묶음에서만 빨강 ■ 로 알린다 */
const SAID: Partial<Record<DialogItem["kind"], string>> = { brief: "개요서를 고침", plan_sync: "계획 단계를 맞춤", question: "질문", gate: "승인 요청", error: "실패" };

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
  onOpenTab: (tab: StageTab) => void;
}) {
  const { can } = useAuth();
  const [data, setData] = useState<ProjectDialogResponse | null>(null);
  const [lost, setLost] = useState("");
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

  const load = useCallback(() => api.projectDialog(projectId, 40).then((d) => { setData(d); setLost(""); }).catch((e) => setLost(e.message)), [projectId]);
  useEffect(() => { void load(); }, [load, tick]);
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
    return stepText(mine[mine.length - 1]?.message).slice(0, 140);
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
      void load();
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

  const turns = turnsOf(items);
  const answer = () => { setMode("brief"); input.current?.focus(); }; // 개요서를 고치며 되물은 것은 개요서 고치기로 답한다
  const retry = (m: DialogItem) => {
    const orig = items.find((x) => x.msg_id === m.reply_to) ?? [...items].reverse().find((x) => x.role === "user" && x.created_at <= m.created_at);
    if (orig) send(orig.text, orig.kind === "brief" ? "brief" : "command");
  };

  return (
    <Card title="과제 대화" right={data && lost && <NotFresh lost={lost} />}>
      <div ref={scroller} role="log" aria-label="과제 대화" tabIndex={0} className="dlg-log"
        onScroll={(e) => { const el = e.currentTarget; stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40; }}>
        {!data && !running && <LoadState what="과제 대화를" lost={lost} retry={load} rows={2} cols={[2, 16]} />}
        {data && items.length === 0 && !running && (
          canCommand ? <Empty art="ai" compact title="고칠 점이나 맡길 일을 적어 보내세요">AI가 바로 시작합니다. 답과 결과, 되묻는 말이 여기에 차례로 남습니다.</Empty>
            : <Empty art="team" compact title="아직 나눈 대화가 없습니다">과제에 맡긴 일과 AX의 답, 바뀐 개요서 항목이 여기에 차례로 남습니다.</Empty>
        )}
        {turns.map((t, i) => (
          <div key={t[0].msg_id} className="dlg-turn">
            {t.map((m) => (
              <Said key={m.msg_id} m={m} now={i === turns.length - 1 && !running} open={!!openLong[m.msg_id]}
                onToggle={() => setOpenLong((o) => ({ ...o, [m.msg_id]: !o[m.msg_id] }))}
                onAnswer={canCommand ? answer : undefined} onRetry={canCommand ? () => retry(m) : undefined} onOpenTab={onOpenTab} />
            ))}
          </div>
        ))}
        {running && (
          <div className="dialog-in dlg-turn">
            <AiPulseBanner core title={runTitle} live={live} since={since}
              detail={data?.brief_running ? "다 쓰면 바뀐 항목을 여기 알려 주고 왼쪽 개요서에 바로 반영합니다." : "진행 상황이 여기와 맨 위 진행 표시에 함께 나옵니다."} />
          </div>
        )}
      </div>

      {awaiting && (
        <div className="dlg-wait" data-hl="dialog-answer">
          <Word tone="danger" shape="stop">{gateWord(awaiting.kind === "answer" ? "stage_input" : awaiting.gate_kind)}</Word>
          <span>{awaiting.hint}</span>
          {awaiting.kind === "approve" && <button type="button" className="btn-ghost" onClick={() => onOpenTab(gateTab(awaiting.gate_kind, can("view_artifacts")))}>{gateAct(awaiting.gate_kind)}<IconNext className="h-4 w-4" /></button>}
        </div>
      )}

      {canCommand && (
        <>
          <div className="dlg-ask">
            <div className="light-edge ask-box" data-state={running ? "responding" : undefined}>
              <textarea ref={input} rows={2} value={text} disabled={sending}
                placeholder={meta.placeholder} aria-label={meta.label}
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(text, mode); }
                }} />
              <div className="ask-box-end">
                <SegChoice size="sm" label="보낼 방식" value={mode} onChange={setMode} items={modes.map((k) => ({ id: k, label: MODE_META[k].label }))} />
                <button type="button" aria-label="보내기" className="optical-push" disabled={!text.trim() || sending || (running && mode !== "answer")}
                  onClick={() => send(text, mode)}><Send className="h-4 w-4" /></button>
              </div>
            </div>
            <p>{running && mode !== "answer" ? "AI가 작업을 끝내면 이어서 보낼 수 있습니다. " : ""}{meta.hint} Enter로 보내고 Shift+Enter로 줄을 바꿉니다.</p>
          </div>
          <div className="dlg-tasks" data-hl="ax-tasks">
            <div className="flex items-center justify-between gap-2">
              <h3 className="part-h">{cur ? <>지금 {cur.seq}단계 「{cur.title}」에 맞는 AX 작업</> : "AX에게 맡길 수 있는 작업"}</h3>
              <button type="button" className="btn-quiet" aria-expanded={moreAx} onClick={() => setMoreAx((v) => !v)}>
                {moreAx ? "접기" : "다른 작업"}<ChevronDown className={`h-4 w-4 transition-transform ${moreAx ? "rotate-180" : ""}`} aria-hidden />
              </button>
            </div>
            <TaskList label="AX에게 맡길 수 있는 작업">
              {[...rec, ...(moreAx ? rest : [])].map((a) => (
                <TaskRow key={a.id} id={a.id} title={a.label} detail={a.what} meta={`결과는 ${a.where}`} disabled={running} onRun={() => send(a.prompt, "command")} />
              ))}
            </TaskList>
          </div>
        </>
      )}
    </Card>
  );
}

/** 한마디. 과제 계획의 의견과 같은 줄이다. 사람은 동그라미, AX 는 둥근 네모 */
function Said({ m, now, open, onToggle, onAnswer, onRetry, onOpenTab }: {
  m: DialogItem; /** 아직 풀리지 않은 마지막 묶음 */ now: boolean; open: boolean; onToggle: () => void;
  onAnswer?: () => void; onRetry?: () => void; onOpenTab: (t: StageTab) => void;
}) {
  const mine = useAccount()?.email;
  const user = m.role === "user";
  const name = m.author_name || m.author_email.split("@")[0] || "나";
  const text = user ? tie(m.text) : resultText(m.text);
  const long = text.length > 520;
  const brief = m.kind === "brief" && !user ? splitBriefAnswer(tie(m.text), m.meta.changes) : null;
  const files = m.meta.files ?? [];
  const waits = now && ["question", "gate", "error"].includes(m.kind);
  const go = (tab: StageTab, label: string) => <button type="button" className="btn-quiet" onClick={() => onOpenTab(tab)}>{label}<IconNext className="h-4 w-4" /></button>;
  const acts = user ? [] : [
    !!brief?.asks.length && now && onAnswer && <button key="a" type="button" className="btn-quiet" onClick={onAnswer}>아래에서 답하기</button>,
    m.kind === "plan_sync" && go("plan", "과제 계획 보기"),
    m.kind === "result" && files.length > 0 && go("files", "세부 산출물 보기"),
    m.kind === "result" && !files.length && m.meta.engine_kind === "completed" && go("spec", "산출물 보기"),
    m.kind === "error" && now && onRetry && <button key="r" type="button" className="btn-quiet" onClick={onRetry}>같은 지시 다시 보내기</button>,
    m.kind === "error" && go("flow", "멈춘 단계 보기"),
  ].filter(Boolean);
  return (
    <div className="talk-item dialog-in">
      {user ? <PersonAvatar name={name} size={24} me={!!mine && m.author_email === mine} /> : <AiAvatar size={24} />}
      <div className="min-w-0">
        <p className="talk-by">
          <b>{user ? name : "AX"}</b>
          {(user || SAID[m.kind]) && <Word tone={waits ? "danger" : "muted"} shape={waits ? "stop" : undefined}>{user ? asked(m) : m.meta.mode === "first" ? "개요서를 씀" : SAID[m.kind]}</Word>}
          <span>{fmtAgo(m.created_at)}</span>
        </p>
        {brief?.lead && <p className="talk-body">{brief.lead}</p>}
        {brief ? (
          <dl className="dlg-fields">
            {brief.rows.map((r) => <div key={r.label}><dt>{r.label}</dt><dd>{r.value}</dd></div>)}
            {brief.more.length > 0 && <div><dt>그 밖에</dt><dd>{brief.more.join(", ")}</dd></div>}
            {brief.asks.length > 0 && <div><dt>확인할 점</dt><dd>{brief.asks.map((q) => <span key={q}>{q}</span>)}</dd></div>}
          </dl>
        ) : (
          <p className="talk-body">{long && !open ? `${text.slice(0, 520)}…` : text}</p>
        )}
        {long && !brief && <button type="button" className="btn-quiet dlg-more" aria-expanded={open} onClick={onToggle}>{open ? "접기" : "전체 보기"}</button>}
        {files.length > 0 && <p className="dlg-files">{files.slice(0, 4).join(", ")}{files.length > 4 ? ` 외 ${files.length - 4}개` : ""}</p>}
        {acts.length > 0 && <div className="dlg-acts">{acts}</div>}
      </div>
    </div>
  );
}

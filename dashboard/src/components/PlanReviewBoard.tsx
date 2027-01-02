// Platform 3.1.0 · RD-AX 3.0 Phase 2: 합의형 과제 계획 보드 (과제 작업실 「과제 계획」 탭)
//   초안 · 협의 중: 모든 팀원이 단계 제목 · 산출물 · 담당 · 마감을 고치고, 추가 · 삭제 · 순서(↑↓)를 바꾸고, 단계마다 의견을 단다.
//   「AI에게 의견 반영해 계획 재정리」는 해결 안 된 의견 전체를 모아 계획을 다시 짠다.
//   승인 권한자가 「프로세스 확정 (Lock vN)」 → 확정 스냅숏 보관 · 일정 · 달력 동기화. 이후 구조 변경은 v(N+1) 개정 협의로 열린다.
//   확정 뒤에는 단계 진행 상태(대기 · 진행 · 막힘 · 완료)와 「단계 완료 · 다음 전환」으로 진행을 표시한다 (판본은 그대로).
//   순서 바꾸기는 끌어 놓기 대신 ↑↓ 단추로 한다 (터치 · 키보드 · 화면 낭독기에서 같은 동작).
// Platform 4.30.0 (ADR 050): 머리의 과제 계기판을 세로로 펼친 모습이다. 지나온 단계는 빛이 차 있고 지금 단계에 광점이 놓이며 끝에 최종 산출물이 있다.
//   · 계획 내용은 늘 읽을 수 있다. 고치기 · 순서 · 진행 상태 · 의견은 그 줄을 펼쳐서 한다(상자마다 늘어선 단추를 없앴다)
//   · 채운 단추는 하나다: 반영 안 된 의견이 있으면 재정리, 없으면 확정. 확정한 뒤에는 없다
import { useCallback, useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import { ArrowDown, ArrowUp, Check, ChevronDown, Plus, Send, ThumbsUp, Trash2 } from "lucide-react";
import { IconComment, IconEdit, IconLock, IconMeeting, IconStage } from "./icons/AxIcons";
import { OpticalPrism } from "./fx";
import {
  ApiError, api, dday, DISCIPLINE_LABEL, editConflictOf, fmtAgo, fmtDay, type EditConflictDetail, type EditConflictItem, type PlanComment, type PlanResponse, type PlanStage, type PlanStageInput, type PlanStageStatus,
} from "../api/client";
import { ask } from "../lib/ask";
import { useHighlighted } from "../lib/copilotBus";
import { useFlip } from "../lib/flip";
import { tie } from "../lib/text";
import { dateText } from "../lib/when";
import { Card, Empty, Word } from "./ui";
import { Disclosure, Fold, SkeletonRows } from "./motion";
import LoadState, { NotFresh } from "./LoadState";
import { HistoryButton } from "./ChangeHistory";
import { AiAvatar, OwnerSelect, PersonAvatar, PersonTag, useTeamPeople } from "./People";
import { SegChoice } from "./SegTabs";
import { useAuth } from "../context/AuthContext";
import useLoad from "../hooks/useLoad";
import AiPulseBanner from "./AiPulseBanner";
import { EditClash, MyDraftNote } from "./EditClash";
import PlanDiffList from "./PlanDiffList";
import { haptic } from "../lib/haptics";
import CollabCard from "./CollabCard";

const STATUS_LABEL: Record<PlanStageStatus, string> = { todo: "대기", active: "진행", blocked: "막힘", done: "완료" };
const STATUS_ITEMS = (Object.keys(STATUS_LABEL) as PlanStageStatus[]).map((id) => ({ id, label: STATUS_LABEL[id] }));
const DISCIPLINES = ["planner", "hw", "fw", "me", "lead"] as const;
type Person = { email: string; name: string };

const STAGE_KEYS = ["title", "goal", "stage_deliverable", "handoff_criteria", "owner_discipline", "owner_email", "due_date"] as const;
const pickStage = (x: PlanStageInput): PlanStageInput => Object.fromEntries(STAGE_KEYS.map((k) => [k, (x as any)[k] ?? ""])) as PlanStageInput;

/** 4.86.0 (ADR 086): 편집을 시작할 때의 값(start)을 지켜 두고, 내가 바꾼 칸과 그 시작 값만 보낸다.
 *  다른 사람이 다른 칸 · 다른 단계를 고쳤으면 합쳐지고, 같은 칸이면 세 값을 보여 준다(입력은 그대로). */
function StageForm({ init, people, onSave, onCancel, busy, draftTarget }: {
  init: PlanStageInput; people: Person[]; busy: boolean; onCancel: () => void;
  onSave: (v: PlanStageInput, start: PlanStageInput) => Promise<EditConflictDetail | null> | void;
  /** 이미 있는 단계: 남겨 둔 내 초안을 불러올 수 있다 */ draftTarget?: { projectId: string; stageId: string };
}) {
  const [v, setV] = useState<PlanStageInput>(init);
  const [start, setStart] = useState<PlanStageInput>(() => pickStage(init));
  const [clash, setClash] = useState<EditConflictDetail | null>(null);
  const set = (k: keyof PlanStageInput) => (e: { target: { value: string } }) => setV((cur) => ({ ...cur, [k]: e.target.value }));
  const save = async () => {
    const d = await onSave(v, start);
    if (!d) return;
    if (d.code === "edit_conflict" || d.code === "base_required") {
      // 다시 저장하면 내 입력으로 바꾼다: 대조 기준을 지금 팀 값으로 옮긴다
      setStart((s) => ({ ...s, ...Object.fromEntries(d.conflicts.filter((c) => !c.rule).map((c) => [c.field, c.current ?? ""])) }));
    }
    setClash(d);
  };
  const useCurrent = (c: EditConflictItem) => {
    setV((cur) => ({ ...cur, [c.field]: c.current ?? "" }));
    setClash((x) => (x ? { ...x, conflicts: x.conflicts.filter((y) => y.field !== c.field) } : x));
  };
  return (
    <div className="plan-form">
      {draftTarget && <MyDraftNote projectId={draftTarget.projectId} kind="plan_stage" targetId={draftTarget.stageId} onLoad={(d) => {
        setV((cur) => ({ ...cur, ...d.mine }));
        if (d.base && Object.keys(d.base).length) setStart((s) => ({ ...s, ...d.base }));
      }} />}
      {clash && (clash.conflicts.length > 0 || clash.code !== "edit_conflict") && <EditClash detail={clash} onUseCurrent={useCurrent} onClose={onCancel} />}
      <label><span className="label">단계 이름</span>
        <input autoFocus className="input" maxLength={120} value={v.title ?? ""} onChange={set("title")} placeholder="예: GaN 보드 제작 및 발열 측정" /></label>
      <label><span className="label">단계 목표</span>
        <textarea className="input h-16" maxLength={600} value={v.goal ?? ""} onChange={set("goal")} /></label>
      <label><span className="label">단계 산출물</span>
        <input className="input" maxLength={400} value={v.stage_deliverable ?? ""} onChange={set("stage_deliverable")} placeholder="예: 1차 보드 · 회로도" /></label>
      <label><span className="label">완료 기준 (이것이 되면 다음 단계로)</span>
        <input className="input" maxLength={400} value={v.handoff_criteria ?? ""} onChange={set("handoff_criteria")} placeholder="예: 핵심 사양 3종 측정 완료" /></label>
      <div className="plan-form-row">
        <label><span className="label">담당 직군</span>
          <select className="input" value={v.owner_discipline ?? ""} onChange={set("owner_discipline")}>
            <option value="">정하지 않음</option>
            {DISCIPLINES.map((d) => <option key={d} value={d}>{DISCIPLINE_LABEL[d]}</option>)}
          </select></label>
        <label><span className="label">담당 팀원</span>
          <OwnerSelect value={v.owner_email ?? ""} people={people} label="담당 팀원" onChange={(e) => setV((cur) => ({ ...cur, owner_email: e }))} /></label>
        <label><span className="label">마감일</span>
          <input type="date" className="input" value={v.due_date ?? ""} onChange={set("due_date")} /></label>
      </div>
      <div className="plan-form-end">
        <button type="button" className="btn-quiet" onClick={onCancel}>취소</button>
        <button type="button" className="btn-primary" disabled={busy || !(v.title ?? "").trim()} onClick={() => void save()}><Check className="h-4 w-4" />{clash?.conflicts.length ? "내 입력으로 저장" : "저장"}</button>
      </div>
    </div>
  );
}

// 3.5.0: 팀장 의견은 은은한 남색 칸 · 「팀장」 표지로만 구분(눈에 띄되 튀지 않게).
//   읽음 표시는 화면에 의견이 보이면 자동으로 기록하고, 내 의견에는 「읽음 N · 안 읽음 이름」을 보여 준다.
//   답글은 어느 의견에나 달 수 있고, 답글의 답글은 같은 묶음 아래에 「@이름」을 붙여 이어진다.
type ReactEmoji = "✅" | "👍"; // 서버에 저장된 이름이다. 화면에는 아이콘과 글자로 보인다
const REACT: [ReactEmoji, string, typeof Check][] = [["✅", "확인", Check], ["👍", "동의", ThumbsUp]];

function Comments({ items, onAdd, onResolve, onReact, onSeen, canEdit, about, myEmail, unread }: {
  items: PlanComment[];
  onAdd: (t: string, parentId?: string) => Promise<boolean>;
  onResolve: (id: string, r: boolean) => void;
  onReact: (id: string, emoji: ReactEmoji) => void;
  onSeen: (id: string) => void;
  canEdit: boolean; /** 무엇에 대한 의견인지 (3단계 · 계획 전체) */ about: string; myEmail: string; unread: Set<string>;
}) {
  const [text, setText] = useState("");
  const [replyTo, setReplyTo] = useState<{ root: string; name: string } | null>(null);
  const [replyText, setReplyText] = useState("");
  const sending = useRef(false);
  const send = async () => {
    const t = text.trim();
    if (!t || sending.current) return;
    sending.current = true;
    try { if (await onAdd(t, "")) setText(v => v === text ? "" : v); }
    finally { sending.current = false; }
  };
  const sendReply = async () => {
    const t = replyText.trim();
    if (!t || !replyTo || sending.current) return;
    sending.current = true;
    try { if (await onAdd(t, replyTo.root)) setReplyText(v => v === replyText ? "" : v); }
    finally { sending.current = false; }
  };
  const me = myEmail.toLowerCase();
  const roots = items.filter((c) => !c.parent_id || !items.some((x) => x.id === c.parent_id));
  const live = roots.filter((c) => !c.resolved), closed = roots.filter((c) => c.resolved);

  const item = (c: PlanComment, rootId: string, isReply = false) => {
    const isLeadMsg = c.author_role === "lead";
    const isAi = c.author_email === "ai@rd-ax";
    const mineMsg = c.author_email.toLowerCase() === me;
    const isNew = unread.has(c.id);
    const readers = (c.read_by || []).filter((r) => r.email.toLowerCase() !== c.author_email.toLowerCase());
    const waiting = mineMsg ? c.unread_names ?? [] : [];
    const who = c.author_name || c.author_email.split("@")[0];
    return (
      <div key={c.id} data-comment-id={c.id} data-reply={isReply || undefined} ref={isNew ? (el) => { if (el) observeSeen(el, c.id, onSeen); } : undefined}
        /* 4.14.0 10.3(T-20): 팀장 의견만 은은한 남색 칸, AI · 일반 의견은 바탕 없음. 왼쪽 띠는 없다(impeccable side-tab) */
        className={`talk-item ${isLeadMsg ? "bg-lead-tint" : ""}`}>
        {isAi ? <AiAvatar size={24} /> : <PersonAvatar name={who} size={24} me={mineMsg} />}
        <div className="min-w-0">
          <p className="talk-by">
            <b className={isLeadMsg ? "text-lead" : undefined}>{isAi ? "AX" : who}</b>
            {isLeadMsg && <span className="rounded border border-lead-line bg-lead-tint px-1.5 py-px text-meta text-lead">팀장</span>}
            {isNew && <Word tone="accent" shape="ok">새 의견</Word>}
            <span>{fmtAgo(c.created_at)}</span>
          </p>
          <p className="talk-body">{tie(c.body)}</p>
          <div className="talk-acts">
            {REACT.map(([em, label, Icon]) => {
              const list = c.reactions?.[em] || [];
              const names = list.map((x) => x.name || x.email).join(", ");
              return <button key={em} type="button" onClick={() => onReact(c.id, em)} aria-pressed={list.some((x) => x.email?.toLowerCase() === me)}
                title={names ? `${label}: ${names}` : `${label} 표시`}><Icon className="h-3.5 w-3.5" aria-hidden />{label}{list.length > 0 && <span className="num">{list.length}</span>}</button>;
            })}
            {canEdit && <button type="button" onClick={() => {
              const open = replyTo?.root === rootId && replyTo.name === (isReply ? who : "");
              setReplyTo(open ? null : { root: rootId, name: isReply ? who : "" });
              setReplyText(isReply && !open ? `@${who} ` : "");
            }}>답글</button>}
            {canEdit && !isReply && <button type="button" onClick={() => onResolve(c.id, !c.resolved)}>{c.resolved ? "다시 열기" : "반영됨으로 표시"}</button>}
            {!isAi && (mineMsg || readers.length > 0) && <span title={readers.length ? `읽음: ${readers.map((r) => r.name || r.email.split("@")[0]).join(", ")}` : undefined}>
              {readers.length ? `읽음 ${readers.length}` : "아직 아무도 읽지 않음"}{readers.length > 0 && waiting.length > 0 && ` · 안 읽음 ${waiting.slice(0, 3).join(", ")}${waiting.length > 3 ? ` 외 ${waiting.length - 3}명` : ""}`}</span>}
          </div>
        </div>
      </div>
    );
  };
  const thread = (c: PlanComment) => (
    <li key={c.id}>
      {item(c, c.id)}
      {items.filter((x) => x.parent_id === c.id).map((x) => item(x, c.id, true))}
      {replyTo?.root === c.id && (
        <div className="talk-new" data-reply>
          <input autoFocus className="input" value={replyText} maxLength={2000} placeholder="답글 입력 (Enter로 등록)" aria-label="답글"
            onChange={(e) => setReplyText(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) sendReply(); if (e.key === "Escape") setReplyTo(null); }} />
          <button type="button" className="btn-ghost" disabled={!replyText.trim()} onClick={sendReply}>등록</button>
        </div>
      )}
    </li>
  );

  return (
    <div className="talk">
      {live.length > 0 && <ul>{live.map(thread)}</ul>}
      {closed.length > 0 && <Disclosure className="text-t5 text-fg-muted" summary={<span>반영된 의견 <span className="num">{closed.length}</span>건</span>}><ul>{closed.map(thread)}</ul></Disclosure>}
      {canEdit && (
        <div className="talk-new">
          <input className="input" value={text} maxLength={2000} placeholder={`${about}에 대한 의견`} aria-label={`${about}에 대한 의견`}
            onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) send(); }} />
          <button type="button" className="btn-ghost" disabled={!text.trim()} onClick={send}>의견 남기기</button>
        </div>
      )}
    </div>
  );
}

// 화면에 절반 이상 1초 머문 의견만 읽음으로 본다 (스치듯 지나간 것은 제외).
const seenObservers = new WeakMap<Element, IntersectionObserver>();
function observeSeen(el: Element, id: string, onSeen: (id: string) => void) {
  if (seenObservers.has(el) || typeof IntersectionObserver === "undefined") return;
  let timer: number | undefined;
  const io = new IntersectionObserver(([en]) => {
    window.clearTimeout(timer);
    if (en.isIntersecting && en.intersectionRatio >= 0.5) timer = window.setTimeout(() => {
      if (el.isConnected && !document.hidden) { onSeen(id); io.disconnect(); }
    }, 1000);
    else if (timer) { window.clearTimeout(timer); timer = undefined; }
  }, { threshold: 0.5 });
  io.observe(el);
  seenObservers.set(el, io);
}

/** 단계 한 줄. 위는 늘 읽는 내용, 아래(children)는 펼쳤을 때의 도구와 의견이다 */
function Stage({ s, reward, agreed, open, onToggle, talk, fresh, children }: {
  s: PlanStage; reward?: boolean; agreed: boolean; open: boolean; onToggle: () => void; /** 의견 수 · 새 의견 수 */ talk: number; fresh: number; children: ReactNode;
}) {
  const id = useId();
  const done = agreed && s.status === "done", here = agreed && !!s.is_current, blocked = agreed && s.status === "blocked";
  const due = s.due_date ? dday(s.due_date) : null;
  const missing = [!s.stage_deliverable && "산출물", !s.handoff_criteria && "완료 기준"].filter(Boolean).join(" · ");
  return (
    <li data-hl={`plan-stage-${s.stage_id}`} data-flip={`plan:${s.stage_id}`} data-path={done || undefined} data-lead={here || undefined} data-state={blocked ? "blocked" : undefined} data-reward={reward || undefined} className="stop">
      <span className="trail-dot" data-flip={here ? "plan:light" : undefined} data-tone={done ? "on" : blocked ? "danger" : undefined} aria-hidden />
      <div className="trail-row">
        <button type="button" className="plan-head" aria-expanded={open} aria-controls={id} onClick={onToggle}>
          <span className="plan-seq num">{s.seq}</span>
          <span className="plan-name"><span className="trail-title">{s.title}</span>
            {blocked ? <Word tone="danger" shape="stop">막힘</Word> : here ? <Word tone="muted">진행 중</Word> : done && <Word tone="muted">완료</Word>}
            {talk > 0 && <Word tone={fresh ? "accent" : "muted"}><IconComment size={15} />{fresh ? `새 의견 ${fresh}` : `의견 ${talk}`}</Word>}</span>
          <span className="plan-meta">
            <span className="plan-owner">{s.owner_email ? <PersonTag email={s.owner_email} name={s.owner_name} /> : !s.owner_discipline && <span className={here ? "text-warn" : undefined}>담당 미정</span>}
              {s.owner_discipline && <span>{s.discipline_label || DISCIPLINE_LABEL[s.owner_discipline]}</span>}</span>
            <span className="plan-due num">{!s.due_date ? "기한 미정" : done || !due ? fmtDay(s.due_date) : <>{fmtDay(s.due_date)} <span className={due.n < 0 ? "text-danger" : "text-fg-muted"}>{due.label}</span></>}</span>
          </span>
          <ChevronDown className="roster-turn h-4 w-4" aria-hidden />
        </button>
        {(s.goal || s.stage_deliverable || s.handoff_criteria || (missing && !done)) && (
          <div className="plan-read">
            {s.goal && <p>{s.goal}</p>}
            {(s.stage_deliverable || s.handoff_criteria) && (
              <dl>{s.stage_deliverable && <div><dt>산출물</dt><dd>{s.stage_deliverable}</dd></div>}{s.handoff_criteria && <div><dt>완료 기준</dt><dd>{s.handoff_criteria}</dd></div>}</dl>
            )}
            {missing && !done && <p className="text-fg-subtle">{missing} 미정</p>}
          </div>
        )}
        <Fold id={id} open={open} lazy><div className="plan-open">{children}</div></Fold>
      </div>
    </li>
  );
}

export default function PlanReviewBoard({ projectId, data, lost, reload, onData, toast, onConvert, converting = false, pmEmail = "", tick = 0 }: {
  projectId: string; data: PlanResponse | null; onData: (d: PlanResponse) => void;
  /** 계획을 읽지 못한 까닭과 다시 읽는 일은 과제 화면이 맡는다 */ lost?: string; reload: () => unknown;
  toast: (t: string, tone?: "info" | "ok" | "err") => void; onConvert: () => void; converting?: boolean;
  /** 과제 PM (협조 요청 카드에서 요청자 쪽 버튼을 보여 줄지) */
  pmEmail?: string;
  /** 실시간 이벤트가 오면 바뀌는 값 — 협조 요청 목록을 다시 불러온다 */
  tick?: number;
}) {
  const { can, me } = useAuth();
  const myEmail = me?.email || "";
  const plan = data?.plan ?? null;
  const canEdit = !!data?.can_edit;
  const canLock = !!data?.can_lock;
  const people = useTeamPeople(canEdit && can("view_milestones_meetings"));
  const [busy, setBusy] = useState(false);
  const [revisingAi, setRevisingAi] = useState(false);
  const [aiSince, setAiSince] = useState(0);
  // 4.15.0 10.3 audit 「Align old and new per field. Offer original and undo」: 재정리 전 단계를 기억해 두었다가 끝나면 항목별로 비교
  const [beforeAi, setBeforeAi] = useState<{ at: string; stages: PlanStage[] } | null>(null);
  const [editing, setEditing] = useState<string>(""); // stage_id · "new" · "header"
  const [shut, setShut] = useState<Record<string, boolean>>({}); // 사람이 직접 펼치거나 접은 줄만 적는다
  const [instruction, setInstruction] = useState("");
  const [drafting, setDrafting] = useState<PlanStageInput[] | null>(null);
  const [draftStatus, setDraftStatus] = useState("");
  const [draftSince, setDraftSince] = useState(0);
  const [head, setHead] = useState({ final_deliverable: "", definition_of_done: "", deliverable_kind: "intangible" as "tangible" | "intangible" });
  const [onlyDiff, setOnlyDiff] = useState(false); // 4.20.0 확정 판본과 비교
  const flip = useFlip<HTMLOListElement>(); // 순서가 바뀐 줄은 새 자리로 미끄러지고, 단계를 마치면 광점이 다음 단계로 내려간다
  useEffect(() => {
    if (plan) setHead({ final_deliverable: plan.final_deliverable, definition_of_done: plan.definition_of_done, deliverable_kind: plan.deliverable_kind });
  }, [plan?.updated_at]); // eslint-disable-line react-hooks/exhaustive-deps
  useHighlighted((hit) => { if (hit.startsWith("plan-stage-")) setShut((cur) => ({ ...cur, [hit.slice(11)]: false })); });

  // 처음 연 순간의 「새 의견」 목록을 기억한다 — 읽음으로 바뀌어도 이번 화면에서는 표시를 남긴다.
  const [unread, setUnread] = useState<Set<string>>(new Set());
  useEffect(() => { setUnread(new Set()); setShut({}); }, [projectId]); // 아래 효과보다 먼저 와야 방금 받은 새 의견을 지우지 않는다
  useEffect(() => {
    const ids = data?.unread_ids ?? [];
    if (ids.length) setUnread((cur) => { const n = new Set(cur); ids.forEach((i) => n.add(i)); return n; });
  }, [data?.unread_ids?.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps
  const seenQueue = useRef<Set<string>>(new Set());
  const seenTimer = useRef<number | undefined>(undefined);
  const onSeen = useCallback((id: string) => {
    seenQueue.current.add(id);
    if (seenTimer.current) return;
    seenTimer.current = window.setTimeout(() => {
      const ids = [...seenQueue.current]; seenQueue.current.clear(); seenTimer.current = undefined;
      if (ids.length) api.planMarkRead(projectId, ids).catch(() => undefined);
    }, 800);
  }, [projectId]);
  useEffect(() => () => { if (seenTimer.current) window.clearTimeout(seenTimer.current); }, []);
  const aiRunning = revisingAi || !!data?.ai_running;
  useEffect(() => { if (aiRunning && !aiSince) setAiSince(Date.now()); if (!aiRunning) setAiSince(0); }, [aiRunning]); // eslint-disable-line react-hooks/exhaustive-deps
  // 서버가 재정리를 끝내면(ai_running 이 꺼지면) 내 「진행 중」 표시도 끈다.
  useEffect(() => { if (revisingAi && data && !data.ai_running && data.status !== "started") setRevisingAi(false); }, [data?.ai_running, data?.plan?.updated_at]); // eslint-disable-line react-hooks/exhaustive-deps
  /** move: 줄의 자리나 광점이 움직이는 일이면 바뀌기 직전 자리를 적어 둔다 */
  const run = async (fn: () => Promise<PlanResponse>, ok?: string, move = false) => {
    setBusy(true);
    try { const r = await fn(); if (move) flip.capture(); onData(r); if (ok) toast(ok, "ok"); setEditing(""); return true; }
    catch (e: any) {
      toast(e.message, "err");
      if (e instanceof ApiError && e.status === 409) void reload(); // 다른 사람이 먼저 고쳤으면 최신으로
      return false;
    } finally { setBusy(false); }
  };
  // 4.55.0: 방금 끝낸 단계의 점에 한 번 보상(styles/reward.css). 진동은 성공 한 번
  const [rewarded, setRewarded] = useState("");
  const reward = (id: string) => { haptic("success"); setRewarded(id); window.setTimeout(() => setRewarded((cur) => (cur === id ? "" : cur)), 1200); };
  const base = plan?.updated_at ?? "";
  /** 4.86.0: 문단 저장. 동시 수정 충돌이면 양식을 닫지 않고 세 값을 돌려준다(입력은 서버 개인 초안에도 남음) */
  const saveEdit = async (fn: () => Promise<PlanResponse>, ok: string): Promise<EditConflictDetail | null> => {
    setBusy(true);
    try { onData(await fn()); toast(ok, "ok"); setEditing(""); return null; }
    catch (e: any) {
      const d = editConflictOf(e);
      if (d?.code === "target_gone") { toast(d.message, "err"); setEditing(""); }
      else if (!d) toast(e.message, "err");
      if (e instanceof ApiError && e.status === 409) void reload();
      return d;
    } finally { setBusy(false); }
  };
  const changedOnly = <T extends Record<string, any>>(v: T, start: T) => {
    const mine = Object.fromEntries(Object.entries(v).filter(([k, x]) => (x ?? "") !== ((start as any)[k] ?? ""))) as Partial<T>;
    return { mine, base_values: Object.fromEntries(Object.keys(mine).map((k) => [k, (start as any)[k] ?? ""])) };
  };
  const [headStart, setHeadStart] = useState<typeof head | null>(null);
  const [headClash, setHeadClash] = useState<EditConflictDetail | null>(null);
  const saveHead = async () => {
    const from = headStart ?? head;
    const { mine, base_values } = changedOnly(head, from);
    if (!Object.keys(mine).length) { setEditing(""); return; }
    const d = await saveEdit(() => api.planUpdate(projectId, { ...mine, base_values }), "최종 산출물을 고쳤습니다.");
    if (d && d.code !== "target_gone") setHeadStart({ ...from, ...Object.fromEntries(d.conflicts.filter((c) => !c.rule).map((c) => [c.field, c.current ?? ""])) });
    setHeadClash(d);
  };
  const byStage = useMemo(() => {
    const m: Record<string, PlanComment[]> = {};
    for (const c of plan?.comments ?? []) (m[c.stage_id || ""] ??= []).push(c);
    return m;
  }, [plan?.comments]);

  const draft = async () => {
    setDrafting([]); setDraftStatus(""); setDraftSince(Date.now());
    try {
      await api.planDraft(projectId, {}, (e) => {
        if (e.event === "status") setDraftStatus(e.data.message);
        else if (e.event === "stage") setDrafting((cur) => [...(cur ?? []), e.data.stage]);
        else if (e.event === "done") { onData(e.data); toast(e.data.mode === "llm" ? "AI가 맞춤 단계 초안을 만들었습니다." : "AI를 쓸 수 없어 트랙 기준 초안을 만들었습니다.", "ok"); }
        else if (e.event === "error") toast(e.data.message, "err");
      });
    } catch (e: any) { toast(e.message, "err"); } finally { setDrafting(null); }
  };
  /** 이미 단계가 있으면 바뀌는 것을 먼저 알린다 */
  const askDraft = async () => {
    if (plan?.stages.length && !(await ask({ title: "지금 단계를 AI 맞춤 초안으로 바꿀까요?", body: "단계에 달린 의견은 그대로 남습니다.", ok: "초안으로 바꾸기" }))) return;
    void draft();
  };

  if (!data) return <Card title="과제 계획"><LoadState what="과제 계획을" lost={lost} retry={reload} rows={4} cols={[2, 20, 8]} /></Card>;
  if (!plan) {
    return (
      <Card title="과제 계획">
        <Empty art="track" title="아직 맞춤 계획이 없습니다"
          action={canEdit ? <button className="btn-primary" disabled={converting} onClick={onConvert}>{converting ? "옮기는 중" : "맞춤 계획으로 전환"}</button> : undefined}>
          지금은 트랙 단계(개요 · 리서치 · 설계 · 검증 · 보고)로 진행합니다. 전환하면 지금까지의 진행을 이어받은 단계가 만들어지고, 팀이 담당과 완료 기준을 고친 뒤 확정합니다.
          {!canEdit && " 계획을 만들 권한이 없어 전환은 팀장이나 과제 PM에게 부탁해 주세요."}
        </Empty>
      </Card>
    );
  }

  const agreed = plan.agreed;
  const locked = plan.status === "locked";
  const diffBase = plan.revisions.find((r) => !locked || r.version < plan.version); // 확정 상태면 지금 판본의 앞 판본과 비교
  const allDone = agreed && plan.stages.length > 0 && plan.stages.every((s) => s.status === "done");
  const openCount = plan.open_comments;
  const lastMove = plan.stages.length - 1;
  /** 처음 펼쳐 둘 줄: 확정된 계획은 지금 단계, 협의 중이면 첫 단계(여기서 고친다는 것을 알 수 있게), 그리고 새 의견이 달린 줄 */
  const startsOpen = (s: PlanStage, i: number) => (agreed ? !!s.is_current : i === 0) || (byStage[s.stage_id] ?? []).some((c) => unread.has(c.id));
  const talkProps = {
    canEdit, myEmail, unread, onSeen,
    onResolve: (id: string, r: boolean) => void run(() => api.planResolveComment(projectId, id, r)),
    onReact: (id: string, em: ReactEmoji) => void run(() => api.planReactComment(projectId, id, em)),
  };

  const stageRow = (s: PlanStage, i: number) => {
    const open = editing === s.stage_id || !(shut[s.stage_id] ?? !startsOpen(s, i));
    const talk = byStage[s.stage_id] ?? [];
    const name = `${s.seq}단계`;
    return (
      <Stage key={s.stage_id} s={s} reward={rewarded === s.stage_id} agreed={agreed} open={open} talk={talk.filter((c) => !c.resolved).length} fresh={talk.filter((c) => unread.has(c.id)).length}
        onToggle={() => { setShut((cur) => ({ ...cur, [s.stage_id]: open })); if (editing === s.stage_id) setEditing(""); }}>
        {editing === s.stage_id ? (
          <StageForm init={s} people={people} busy={busy} onCancel={() => setEditing("")} draftTarget={{ projectId, stageId: s.stage_id }}
            onSave={(v, start) => {
              const { mine, base_values } = changedOnly(pickStage(v), start);
              if (!Object.keys(mine).length) { setEditing(""); return; }
              return saveEdit(() => api.planUpdateStage(projectId, s.stage_id, { ...mine, base_values }), "단계를 고쳤습니다.");
            }} />
        ) : (
          <>
            <div className="plan-tools">
              {canEdit && agreed && <SegChoice size="sm" label={`${name} 진행 상태`} items={STATUS_ITEMS} value={s.status}
                onChange={(to) => { if (to !== s.status) void run(() => api.planProgress(projectId, s.stage_id, to), undefined, true); }} />}
              {canEdit && agreed && s.is_current && (
                <button type="button" className="btn-ghost" disabled={busy}
                  onClick={async () => { if (await run(() => api.planHandoff(projectId), `${s.seq}단계를 완료로 표시하고 다음 단계로 전환했습니다.`, true)) reward(s.stage_id); }}>
                  <Check className="h-4 w-4" />단계 완료 · 다음 전환</button>
              )}
              <span className="plan-acts">
                {canEdit && <>
                  <button type="button" className="btn-quiet" disabled={busy} aria-label={`${name} 고치기`} onClick={() => setEditing(s.stage_id)}><IconEdit className="h-4 w-4" />고치기</button>
                  {/* 끝에 닿은 쪽은 잠그지 않고 누를 수 없다고만 알린다. 잠그면 맨 위로 올린 순간 누르던 자리를 잃는다 */}
                  {([["up", "위로", i === 0, ArrowUp], ["down", "아래로", i === lastMove, ArrowDown]] as const).map(([to, label, end, Arrow]) => (
                    <button key={to} type="button" className="btn-quiet is-icon" disabled={busy} aria-disabled={end || undefined} aria-label={`${name} ${label}`} title={label}
                      onClick={() => { if (!end) void run(() => api.planMoveStage(projectId, s.stage_id, to, base), undefined, true); }}><Arrow className="h-4 w-4" /></button>
                  ))}
                </>}
                <HistoryButton entity="plan_stage" id={s.stage_id} title={`${name} ${s.title}`} className="btn-quiet is-icon" icon />
                {canEdit && <button type="button" className="btn-quiet is-icon" disabled={busy} aria-label={`${name} 빼기`} title="빼기"
                  onClick={async () => {
                    if (await ask({ title: `${name} 「${s.title}」를 계획에서 뺄까요?`, body: locked ? "확정된 계획이라 다음 판본 개정 협의로 열립니다." : undefined, ok: "단계 빼기", no: "그대로 두기", danger: true }))
                      run(() => api.planDeleteStage(projectId, s.stage_id, base), "단계를 뺐습니다.");
                  }}><Trash2 className="h-4 w-4" /></button>}
              </span>
            </div>
            {(canEdit || talk.length > 0) && <Comments {...talkProps} items={talk} about={name}
              onAdd={(t, pid) => run(() => api.planComment(projectId, t, s.stage_id, pid || ""))} />}
          </>
        )}
      </Stage>
    );
  };

  /* 길의 끝: 최종 산출물 */
  const goalRow = (
    <li key="goal" className="stop" data-goal data-path={allDone || undefined} data-lead={allDone || undefined}>
      <span className="plan-flag" aria-hidden><IconStage size={18} /></span>
      <div className="trail-row">
        <div className="plan-goal">
          <div className="min-w-0">
            <p className="trail-title">{plan.final_deliverable || <span className="text-warn">최종 산출물을 아직 적지 않았습니다</span>}</p>
            <p className="plan-sub">최종 산출물 · {plan.kind_label}{plan.definition_of_done ? <> · 완료 기준 <span className="text-fg-secondary">{plan.definition_of_done}</span></> : " · 완료 기준 미정"}</p>
          </div>
          {canEdit && editing !== "header" && <button type="button" className="btn-quiet" onClick={() => { setHeadStart(head); setHeadClash(null); setEditing("header"); }} aria-label="최종 산출물 · 완료 기준 고치기"><IconEdit className="h-4 w-4" />고치기</button>}
        </div>
        <Fold open={editing === "header"} lazy>
          <div className="plan-form">
            {editing === "header" && <MyDraftNote projectId={projectId} kind="plan" targetId={projectId} onLoad={(d) => {
              setHead((h) => ({ ...h, ...d.mine }));
              if (d.base && Object.keys(d.base).length) setHeadStart((x) => ({ ...(x ?? head), ...d.base }));
            }} />}
            {headClash && editing === "header" && <EditClash detail={headClash} onClose={() => setEditing("")}
              onUseCurrent={(c) => { setHead((h) => ({ ...h, [c.field]: c.current ?? "" })); setHeadClash((x) => (x ? { ...x, conflicts: x.conflicts.filter((y) => y.field !== c.field) } : x)); }} />}
            <SegChoice size="sm" label="최종 산출물 구분" value={head.deliverable_kind} onChange={(k) => setHead((h) => ({ ...h, deliverable_kind: k }))}
              items={[{ id: "tangible", label: "유형 산출물", title: "보드 · 시제품 · 지그" }, { id: "intangible", label: "무형 산출물", title: "보고서 · 특허 · 사양" }]} />
            <label><span className="label">최종 산출물</span>
              <input className="input" maxLength={300} value={head.final_deliverable} onChange={(e) => setHead((h) => ({ ...h, final_deliverable: e.target.value }))} placeholder="예: 검증 보고서와 시제품 1대" /></label>
            <label><span className="label">완료 기준</span>
              <textarea className="input h-16" maxLength={600} value={head.definition_of_done} onChange={(e) => setHead((h) => ({ ...h, definition_of_done: e.target.value }))} /></label>
            <div className="plan-form-end">
              <button type="button" className="btn-quiet" onClick={() => setEditing("")}>취소</button>
              <button type="button" className="btn-primary" disabled={busy} onClick={() => void saveHead()}><Check className="h-4 w-4" />{headClash?.conflicts.length ? "내 입력으로 저장" : "저장"}</button>
            </div>
          </div>
        </Fold>
      </div>
    </li>
  );

  // 4.14.0 10.3(editions 「Flag stale reviews before action」): 확정 뒤에 달린 미반영 의견 수
  const staleReviews = locked && plan.locked_at
    ? plan.comments.filter((c) => !c.resolved && !c.parent_id && c.created_at > plan.locked_at).length : 0;
  const note = plan.origin === "preset" && !agreed ? "지금 단계는 트랙 기본 틀입니다. AI가 개요서와 최종 산출물에 맞춘 초안을 제안하면, 팀이 의견을 달아 고친 뒤 팀장이 확정합니다."
    : plan.origin === "ai" && !agreed ? "AI가 제안한 초안입니다. 단계를 펼쳐 고치거나 의견을 단 뒤 확정하면 일정 · 달력에 올라갑니다."
    : !locked && agreed ? `v${plan.version} 개정 협의 중입니다. 진행 기준은 계속 이 계획이며, 다시 확정하면 판본 기록이 남습니다.` : "";
  const draftBtn = canEdit && !agreed && !drafting;
  const lockable = canLock && !locked && !drafting;

  return (
    <div className="plan-wrap"><div className="plan-board">
      <Card title="과제 계획" right={<span className="plan-tag">
        <span>v{plan.version} {plan.status_label}{locked && plan.locked_at ? ` · ${plan.locked_by_name || plan.locked_by.split("@")[0]} ${fmtAgo(plan.locked_at)}` : plan.origin_label ? ` · ${plan.origin_label}` : ""}</span>
        {staleReviews > 0 && <Word tone="warn" shape="warn">확정 뒤 의견 <span className="num">{staleReviews}</span>건</Word>}
        <HistoryButton entity="plan" id={plan.plan_id} title="과제 계획" className="btn-quiet" /></span>}>
        {note && <p className="plan-note">{note}</p>}
        {drafting && (
          <AiPulseBanner className="plan-ai" title="최종 산출물에 맞춘 단계를 짜고 있습니다" live={draftStatus} since={draftSince || undefined}
            detail={drafting.length ? `${drafting.length}개 단계를 받았습니다. 계속 정리하는 중입니다.` : "개요서 · 최종 산출물 · 올린 자료를 읽는 중입니다. 내 PC AI는 몇 분 걸릴 수 있습니다."} />
        )}
        {diffBase && !drafting && <div className="plan-filter">
          <button type="button" className="chip" aria-pressed={onlyDiff} data-tone={onlyDiff ? "accent" : undefined} onClick={() => setOnlyDiff(!onlyDiff)}>달라진 단계만 (v{diffBase.version} 대비)</button></div>}
        {plan.summary && !onlyDiff && !drafting && <p className="plan-lead">{plan.summary}</p>}

        {onlyDiff && diffBase && !drafting ? (
          <div className="px-5 pb-5 max-md:px-4"><PlanDiffList projectId={projectId} version={diffBase.version} stages={plan.stages} people={people} /></div>
        ) : !drafting && !plan.stages.length && editing !== "new" ? (
          <Empty art="track" title="아직 단계가 없습니다" action={canEdit ? <><button className="btn-primary" disabled={busy} onClick={draft}><OpticalPrism size={16} />AI 초안 만들기</button><button className="btn-ghost" onClick={() => setEditing("new")}><Plus className="h-4 w-4" />단계 추가</button></> : undefined}>
            AI가 개요서와 최종 산출물을 읽고 단계를 제안합니다. 직접 하나씩 적어도 됩니다.</Empty>
        ) : (
          <div className="trail plan-course"><section>
            <ol ref={flip.ref}>
              {drafting ? drafting.map((s, i) => (
                <li key={i} className="stop dialog-in"><span className="trail-dot" aria-hidden /><div className="trail-row"><p className="plan-name"><span className="plan-seq num">{i + 1}</span><span className="trail-title">{s.title}</span></p>
                  {s.stage_deliverable && <p className="plan-sub">산출물 {s.stage_deliverable}</p>}</div></li>
              )) : plan.stages.map(stageRow)}
              {editing === "new" && <li key="new" className="stop"><span className="trail-dot" aria-hidden /><div className="trail-row">
                <StageForm init={{}} people={people} busy={busy} onCancel={() => setEditing("")} onSave={(v) => { void run(() => api.planAddStage(projectId, { ...v, base }), "단계를 더했습니다."); }} /></div></li>}
              {goalRow}
            </ol>
          </section></div>
        )}

        {canEdit && !drafting && !onlyDiff && plan.stages.length > 0 && (
          <div className="plan-foot">
            <button type="button" className="btn-quiet" disabled={busy || editing === "new" || plan.stages.length >= 12} title={plan.stages.length >= 12 ? "단계는 12개까지 둘 수 있습니다" : undefined} onClick={() => setEditing("new")}><Plus className="h-4 w-4" />단계 추가</button>
            {draftBtn && <button type="button" className="btn-quiet" disabled={busy} onClick={askDraft}><OpticalPrism size={16} />{plan.origin === "preset" ? "AI 맞춤 초안 받기" : "AI 초안 다시 만들기"}</button>}
            {lockable && <span className="plan-lock">
              {!plan.final_deliverable.trim() && <small>최종 산출물을 적으면 확정할 수 있습니다</small>}
              <button type="button" className={openCount || editing ? "btn-ghost" : "btn-primary"} disabled={busy || !plan.final_deliverable.trim()}
                onClick={async () => {
                  if (await ask({ title: `이 계획을 v${plan.version}로 확정할까요?`, body: "단계 마감이 일정 · 달력에 올라가고, AX가 이 계획을 기준으로 일합니다.", ok: "확정",
                    facts: openCount ? [["반영 안 된 의견", `${openCount}건`, "warn"]] : undefined })) run(() => api.planLock(projectId, base), `계획 v${plan.version}를 확정했습니다.`);
                }}><IconLock className="h-4 w-4" />프로세스 확정 (Lock v{plan.version})</button></span>}
          </div>
        )}
      </Card>

      <div className="plan-side">
        <Card title="의견">
          <div className="plan-part">
            <Comments {...talkProps} items={byStage[""] ?? []} about="계획 전체" onAdd={(t, pid) => run(() => api.planComment(projectId, t, "", pid || ""))} />
          </div>
          {aiRunning && (
            <AiPulseBanner className="plan-ai" title="의견을 반영해 계획을 다시 정리하고 있습니다" since={aiSince || undefined}
              detail={`반영 안 된 의견 ${openCount}건과 개요서를 읽고 단계 · 담당 · 마감을 맞추는 중입니다. 다른 화면으로 가도 끝나면 알려 드립니다.`} />
          )}
          {!aiRunning && beforeAi && plan.updated_at !== beforeAi.at && (
            <AiReviseCompare before={beforeAi.stages} after={plan.stages} busy={busy} canEdit={canEdit}
              onClose={() => setBeforeAi(null)}
              onRestore={(old) => run(() => api.planUpdateStage(projectId, old.stage_id, {
                title: old.title, goal: old.goal, stage_deliverable: old.stage_deliverable, handoff_criteria: old.handoff_criteria,
                owner_discipline: old.owner_discipline, owner_email: old.owner_email, due_date: old.due_date, base: plan.updated_at,
              }), `「${old.title}」 단계를 재정리 전으로 되돌렸습니다.`)} />
          )}
          {canEdit && !aiRunning && (
            <div className="plan-part plan-ask">
              <p>{openCount ? <>반영 안 된 의견 <b className="num">{openCount}</b>건을 모아 단계 · 담당 · 마감을 다시 맞춥니다.</> : "반영 안 된 의견이 없습니다. 지시를 적으면 그대로 계획을 다시 맞춥니다."}{locked && ` 확정된 계획이라 v${plan.version + 1} 개정 협의로 열립니다.`}</p>
              <input className="input" maxLength={600} value={instruction} onChange={(e) => setInstruction(e.target.value)}
                placeholder="덧붙일 지시 (선택, 예: 기구 목업은 2주 안에)" aria-label="AI에게 덧붙일 지시" />
              <button type="button" className={openCount && !editing ? "btn-primary" : "btn-ghost"} disabled={busy || (!openCount && !instruction.trim())}
                onClick={async () => {
                  setRevisingAi(true); setAiSince(Date.now());
                  setBeforeAi({ at: plan.updated_at, stages: plan.stages.map((x) => ({ ...x })) });
                  try { const r = await api.planAiReviseBg(projectId, instruction.trim()); onData(r); setInstruction(""); toast("AI가 계획을 다시 정리하기 시작했습니다. 끝나면 이 화면이 바뀌고 알림이 옵니다.", "info"); }
                  catch (e: any) { toast(e.message, "err"); setRevisingAi(false); }
                }}><OpticalPrism size={16} />AI에게 의견 반영해 계획 재정리</button>
            </div>
          )}
        </Card>
        <Collabs projectId={projectId} tick={tick} canEdit={canEdit} people={people} me={myEmail} isLead={canLock} isPm={!!pmEmail && pmEmail.toLowerCase() === myEmail.toLowerCase()} toast={toast} />
        {plan.revisions.length > (locked ? 1 : 0) && <Revisions projectId={projectId} items={plan.revisions} toast={toast} />}
      </div>
    </div></div>
  );
}

/** Engine 3.4.0 협조 요청: PM이 팀원에게 할 일과 기한을 보내고, 받은 사람이 수락하거나 조율한다. 합의되면 일정 · 할 일에 올라간다 */
function Collabs({ projectId, tick, canEdit, people, me, isLead, isPm, toast }: {
  projectId: string; tick: number; canEdit: boolean; people: Person[]; me: string; isLead: boolean; isPm: boolean; toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const { data, lost, load, put } = useLoad(() => api.projectCollabs(projectId).then((r) => r.items), [projectId], tick);
  const items = data ?? [];
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [v, setV] = useState({ assignee_email: "", title: "", due_date: "", description: "" });
  // 4.73.0 (COL-01): 응답을 못 받아 다시 눌러도 같은 내용이면 같은 번호 → 서버가 한 건만 만든다
  const attempt = useRef({ key: "", id: "" });
  const send = async () => {
    const key = JSON.stringify(v);
    if (attempt.current.key !== key) attempt.current = { key, id: crypto.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}` };
    setBusy(true);
    try {
      const r = await api.createCollab(projectId, { ...v, title: v.title.trim(), description: v.description.trim(), request_id: attempt.current.id });
      attempt.current = { key: "", id: "" };
      setV({ assignee_email: v.assignee_email, title: "", due_date: "", description: "" }); setOpen(false);
      toast(r.repeated ? "앞서 보낸 협조 요청이 이미 저장되어 있습니다. 새로 만들지 않았습니다." : "협조 요청을 보냈습니다. 받은 사람에게 알림이 갔습니다.", "ok");
      void load();
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };
  return (
    <Card title={<>협조 요청 {items.length > 0 && <span className="sec-n num">{items.length}</span>}</>}
      right={(canEdit || (data && lost)) && <><NotFresh lost={data ? lost : ""} />
        {canEdit && <button type="button" className="btn-quiet" aria-expanded={open} onClick={() => setOpen(!open)}><IconMeeting className="h-4 w-4" />부탁하기</button>}</>}>
      <Fold open={open} lazy>
        <div className="plan-part"><div className="plan-form">
          <label><span className="label">받을 팀원</span><OwnerSelect value={v.assignee_email} people={people} label="협조 받을 팀원" onChange={(e) => setV({ ...v, assignee_email: e })} /></label>
          <label><span className="label">부탁할 일</span><input className="input" value={v.title} onChange={(e) => setV({ ...v, title: e.target.value })} placeholder="예: 브러시 헤드 방수 도면 검토" /></label>
          <label><span className="label">기한</span><input type="date" className="input" value={v.due_date} onChange={(e) => setV({ ...v, due_date: e.target.value })} /></label>
          <label><span className="label">배경 · 참고 <span>선택</span></span><textarea className="input h-16" value={v.description} onChange={(e) => setV({ ...v, description: e.target.value })} /></label>
          <div className="plan-form-end">
            <button type="button" className="btn-quiet" onClick={() => setOpen(false)}>닫기</button>
            <button type="button" className="btn-primary" disabled={busy || !v.title.trim() || !v.assignee_email} onClick={send}><Send className="h-4 w-4" />협조 요청</button>
          </div>
        </div></div>
      </Fold>
      {items.length ? (
        <ul className="divide-y divide-line px-5 max-md:px-4">
          {items.map((c) => <CollabCard key={c.id} quiet c={c} me={me} isLead={isLead} isPm={isPm} toast={toast} onChanged={(n) => put(items.map((x) => x.id === n.id ? n : x))} />)}
        </ul>
      ) : !data ? <LoadState what="협조 요청을" lost={lost} retry={load} rows={2} cols={[2, 16]} />
        : <p className="plan-part text-t4 text-fg-muted">팀원에게 할 일과 기한을 보내면 수락하거나 기한을 조율합니다. 합의되면 그 사람의 일정과 할 일에 올라갑니다.</p>}
    </Card>
  );
}

/** 확정한 판본들. 펼치면 그때의 단계를 읽는다 */
function Revisions({ projectId, items, toast }: {
  projectId: string; items: { version: number; locked_by: string; locked_by_name?: string; locked_at: string }[]; toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const [open, setOpen] = useState(0);
  const [stages, setStages] = useState<Record<number, PlanStageInput[]>>({});
  const show = (n: number) => {
    if (open === n) return setOpen(0);
    setOpen(n);
    if (!stages[n]) api.planRevision(projectId, n).then((x) => setStages((cur) => ({ ...cur, [n]: x.plan.stages }))).catch((e) => { toast(e.message, "err"); setOpen(0); });
  };
  return (
    <Card title="확정 기록">
      <ul className="plan-revs">
        {items.map((r) => (
          <li key={r.version}>
            <button type="button" aria-expanded={open === r.version} onClick={() => show(r.version)}>
              <b className="num">v{r.version}</b><span className="min-w-0"><PersonTag email={r.locked_by} name={r.locked_by_name} /> <small>{fmtAgo(r.locked_at)} 확정</small></span>
              <ChevronDown className="roster-turn h-4 w-4" aria-hidden /></button>
            <Fold open={open === r.version} lazy>
              {stages[r.version] ? <ol>{stages[r.version].map((s, i) => <li key={i}><span className="num">{i + 1}</span><span>{s.title}{s.stage_deliverable && <small>{s.stage_deliverable}</small>}</span><span className="num">{s.due_date ? fmtDay(s.due_date) : "기한 없음"}</span></li>)}</ol>
                : <SkeletonRows rows={3} cols={[2, 18]} />}
            </Fold>
          </li>
        ))}
      </ul>
    </Card>
  );
}

// 4.15.0 10.3 AI 재정리 비교: 항목별 이전 · 이후. 바뀐 글자는 − · + 기호와 accent 밑줄 하나(색 상자 칠하지 않음)
const CMP_FIELDS: [keyof PlanStage, string][] = [["title", "단계"], ["goal", "목표"], ["stage_deliverable", "산출물"], ["handoff_criteria", "완료 기준"], ["owner_name", "담당"], ["due_date", "마감"]];
function AiReviseCompare({ before, after, busy, canEdit, onClose, onRestore }: {
  before: PlanStage[]; after: PlanStage[]; busy: boolean; canEdit: boolean; onClose: () => void; onRestore: (old: PlanStage) => void;
}) {
  const prev = new Map(before.map((x) => [x.stage_id, x]));
  const rows = after.map((cur) => {
    const old = prev.get(cur.stage_id);
    const fields = old ? CMP_FIELDS.filter(([k]) => String(old[k] ?? "") !== String(cur[k] ?? "")) : CMP_FIELDS.filter(([k]) => String(cur[k] ?? ""));
    return { cur, old, fields };
  }).filter((r) => !r.old || r.fields.length);
  const removed = before.filter((x) => !after.some((y) => y.stage_id === x.stage_id));
  const show = (x: PlanStage, k: keyof PlanStage) => (k === "due_date" ? dateText(x.due_date) : String(x[k] ?? "")) || "비어 있음";
  return (
    <section className="plan-cmp" aria-label="AI 재정리 비교">
      <div className="plan-cmp-h">
        <h4>바뀐 단계 <span className="num">{rows.length}</span>{removed.length > 0 && <> · 지운 단계 <span className="num">{removed.length}</span></>}</h4>
        <button type="button" className="btn-quiet" onClick={onClose}>확인했습니다</button>
      </div>
      {!rows.length && !removed.length && <p className="text-t4 text-fg-muted">단계 내용은 바뀌지 않았습니다.</p>}
      <ul>
        {rows.map(({ cur, old, fields }) => (
          <li key={cur.stage_id}>
            <p className="plan-cmp-t"><span className="num">{cur.seq}</span><b>{cur.title}</b>{!old && <Word tone="accent">새 단계</Word>}
              {old && canEdit && <button type="button" className="btn-quiet" disabled={busy} onClick={() => onRestore(old)}>원래대로</button>}</p>
            <dl>
              {fields.map(([k, label]) => (
                <div key={String(k)}><dt>{label}</dt>
                  {old && <dd className="text-fg-muted"><span aria-hidden>− </span><span className="sr-only">이전 </span>{show(old, k)}</dd>}
                  <dd><span aria-hidden className="text-accent">+ </span><span className="sr-only">이후 </span><span className="underline decoration-accent-line decoration-2 underline-offset-2">{show(cur, k)}</span></dd></div>
              ))}
            </dl>
          </li>
        ))}
        {removed.map((x) => <li key={x.stage_id} className="text-t4 text-fg-muted"><span aria-hidden>− </span>지운 단계: {x.title}</li>)}
      </ul>
    </section>
  );
}

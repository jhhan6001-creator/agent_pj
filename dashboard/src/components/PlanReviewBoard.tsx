// Platform 3.1.0 · RD-AX 3.0 Phase 2: 합의형 과제 계획 보드 (과제 작업실 「과제 계획」 탭)
//   초안 · 협의 중: 모든 팀원이 단계 제목 · 산출물 · 담당 · 마감을 고치고, 추가 · 삭제 · 순서(↑↓)를 바꾸고, 단계마다 의견을 단다.
//   「AI에게 의견 반영해 계획 재정리」는 해결 안 된 의견 전체를 모아 계획을 다시 짠다.
//   승인 권한자가 「프로세스 확정 (Lock vN)」 → 확정 스냅숏 보관 · 일정 · 달력 동기화. 이후 구조 변경은 v(N+1) 개정 협의로 열린다.
//   확정 뒤에는 단계 진행 상태(대기 · 진행 · 막힘 · 완료)와 「단계 완료 · 다음 전환」으로 진행을 표시한다 (판본은 그대로).
//   순서 바꾸기는 끌어 놓기 대신 ↑↓ 단추로 한다 (터치 · 키보드 · 화면 낭독기에서 같은 동작).
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowDown, ArrowUp, AtSign, Check, CheckCheck, Plus, Send, Trash2, X } from "lucide-react";
import { IconEdit, IconLock } from "./icons/AxIcons";
import { OpticalPrism } from "./fx";
import {
  ApiError, api, DISCIPLINE_LABEL, fmtAgo, type CollabRequest, type PlanComment, type PlanResponse, type PlanStage, type PlanStageInput, type PlanStageStatus,
} from "../api/client";
import { Card, Empty } from "./ui";
import { HistoryButton } from "./ChangeHistory";
import { PersonAvatar, AiAvatar, PersonTag, useTeamPeople, OwnerSelect } from "./People";
import { useAuth } from "../context/AuthContext";
import AiPulseBanner from "./AiPulseBanner";
import PlanDiffList from "./PlanDiffList";
import CollabCard from "./CollabCard";

const STATUS_TONE: Record<PlanStageStatus, string> = {
  todo: "border-line text-fg-muted", active: "border-accent-line/50 text-accent", blocked: "border-danger-icon/50 text-danger", done: "border-ok-icon/40 text-ok",
};
const STATUS_LABEL: Record<PlanStageStatus, string> = { todo: "대기", active: "진행", blocked: "막힘", done: "완료" };
const DISCIPLINES = ["planner", "hw", "fw", "me", "lead"] as const;

function StageForm({ init, people, onSave, onCancel, busy }: {
  init: PlanStageInput; people: { email: string; name: string }[]; onSave: (v: PlanStageInput) => void; onCancel: () => void; busy: boolean;
}) {
  const [v, setV] = useState<PlanStageInput>(init);
  const set = (k: keyof PlanStageInput) => (e: { target: { value: string } }) => setV((cur) => ({ ...cur, [k]: e.target.value }));
  return (
    <div className="space-y-2.5">
      <label className="block"><span className="label">단계 이름</span>
        <input autoFocus className="input" maxLength={120} value={v.title ?? ""} onChange={set("title")} placeholder="예: GaN 보드 제작 및 발열 측정" /></label>
      <label className="block"><span className="label">단계 목표</span>
        <textarea className="input h-16" maxLength={600} value={v.goal ?? ""} onChange={set("goal")} /></label>
      <div className="grid gap-2.5 sm:grid-cols-2">
        <label className="block"><span className="label">단계 산출물</span>
          <input className="input" maxLength={400} value={v.stage_deliverable ?? ""} onChange={set("stage_deliverable")} placeholder="예: 1차 보드 · 회로도" /></label>
        <label className="block"><span className="label">단계 완료 기준 (다음 단계 전환 조건)</span>
          <input className="input" maxLength={400} value={v.handoff_criteria ?? ""} onChange={set("handoff_criteria")} placeholder="예: 핵심 사양 3종 측정 완료" /></label>
        <label className="block"><span className="label">담당 직군</span>
          <select className="input" value={v.owner_discipline ?? ""} onChange={set("owner_discipline")}>
            <option value="">정하지 않음</option>
            {DISCIPLINES.map((d) => <option key={d} value={d}>{DISCIPLINE_LABEL[d]}</option>)}
          </select></label>
        <label className="block"><span className="label">담당 팀원</span>
          <OwnerSelect value={v.owner_email ?? ""} people={people} label="담당 팀원" onChange={(e) => setV((cur) => ({ ...cur, owner_email: e }))} /></label>
        <label className="block"><span className="label">마감일</span>
          <input type="date" className="input" value={v.due_date ?? ""} onChange={set("due_date")} /></label>
      </div>
      <div className="flex justify-end gap-2">
        <button className="btn-ghost" onClick={onCancel}><X className="h-4 w-4" />취소</button>
        <button className="btn-primary" disabled={busy || !(v.title ?? "").trim()} onClick={() => onSave(v)}><Check className="h-4 w-4" />저장</button>
      </div>
    </div>
  );
}

// 3.5.0: 팀장 의견은 은은한 남색 띠 · 「팀장」 테두리 배지로만 구분(눈에 띄되 튀지 않게).
//   읽음 표시는 화면에 의견이 보이면 자동으로 기록하고, 내 의견에는 「읽음 N · 안 읽음 이름」을 보여 준다.
//   답글은 어느 의견에나 달 수 있고, 답글의 답글은 같은 묶음 아래에 「@이름」을 붙여 이어진다.
type ReactEmoji = "✅" | "👍";
const REACT_LABEL: Record<ReactEmoji, string> = { "✅": "확인", "👍": "동의" };

function Comments({ items, onAdd, onResolve, onReact, onSeen, canEdit, placeholder, myEmail, unread }: {
  items: PlanComment[];
  onAdd: (t: string, parentId?: string) => Promise<boolean>;
  onResolve: (id: string, r: boolean) => void;
  onReact: (id: string, emoji: ReactEmoji) => void;
  onSeen: (id: string) => void;
  canEdit: boolean; placeholder: string; myEmail: string; unread: Set<string>;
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
    const t = replyText.trim(); if (!t || !replyTo) return;
    if (sending.current) return;
    sending.current = true;
    try { if (await onAdd(t, replyTo.root)) setReplyText(v => v === replyText ? "" : v); }
    finally { sending.current = false; }
  };
  const me = myEmail.toLowerCase();
  const roots = items.filter((c) => !c.parent_id || !items.some((x) => x.id === c.parent_id));
  const childrenOf = (pid: string) => items.filter((c) => c.parent_id === pid);

  const renderItem = (c: PlanComment, rootId: string, isReply = false) => {
    const isLeadMsg = c.author_role === "lead";
    const isAi = c.author_email === "ai@rd-ax";
    const mineMsg = c.author_email.toLowerCase() === me;
    const isNew = unread.has(c.id);
    const rx = c.reactions || {};
    const readers = (c.read_by || []).filter((r) => r.email.toLowerCase() !== c.author_email.toLowerCase());
    const who = c.author_name || c.author_email.split("@")[0];
    return (
      <div key={c.id} data-comment-id={c.id} ref={isNew ? (el) => { if (el) observeSeen(el, c.id, onSeen); } : undefined}
        className={`space-y-1 rounded-lg px-2.5 py-2 text-sm transition-colors ${isReply ? "ml-8" : ""} ${
          /* 4.14.0 10.3(T-20): 팀장 의견만 은은한 남색 칸, AI · 일반 의견은 바탕 없음. 왼쪽 띠는 없다(impeccable side-tab) */
          isLeadMsg ? "bg-lead-tint" : ""
        } ${c.resolved ? "opacity-60" : ""}`}>
        <div className="flex items-start gap-2">
          {isAi ? <AiAvatar size={24} /> : <PersonAvatar name={who} size={24} me={mineMsg} />}
          <div className="min-w-0 flex-1 break-keep pt-px">
            <span className={`${isLeadMsg ? "font-semibold text-lead" : isAi ? "font-medium text-accent" : "font-medium text-fg-secondary"}`}>{isAi ? "AI" : who}</span>
            {isLeadMsg && <span className="ml-1.5 rounded border border-lead-line bg-lead-tint px-1.5 py-px text-meta text-lead">팀장</span>}
            {isNew && <span className="ml-1.5 rounded-full bg-accent-soft px-1.5 py-px text-meta font-semibold text-accent">새 의견</span>}
            <span className="ml-1.5 text-fg">{c.body}</span>
            <span className="ml-1.5 text-xs text-fg-subtle">{fmtAgo(c.created_at)}{c.resolved ? " · 반영됨" : ""}</span>
          </div>
          {canEdit && !isReply && (
            <button className="shrink-0 text-xs text-fg-muted hover:text-fg-strong" onClick={() => onResolve(c.id, !c.resolved)}>
              {c.resolved ? "다시 열기" : "반영됨 표시"}
            </button>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-1.5 pl-8 text-meta">
          {(Object.keys(REACT_LABEL) as ReactEmoji[]).map((em) => {
            const list = rx[em] || [];
            const mine = list.some((x) => x.email?.toLowerCase() === me);
            const names = list.map((x) => x.name || x.email).join(", ");
            const label = REACT_LABEL[em];
            return (
              <button key={em} type="button" onClick={() => onReact(c.id, em)} aria-pressed={mine}
                title={names ? `${label}: ${names}` : `${label} 표시`}
                className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 transition-colors ${
                  mine ? "border-accent-line/50 bg-brand/15 text-accent" : "border-line bg-overlay/[0.02] text-fg-muted hover:border-line-strong hover:text-fg"
                }`}>
                <span aria-hidden>{em}</span><span>{list.length > 0 ? `${label} ${list.length}` : label}</span>
              </button>
            );
          })}
          {canEdit && (
            <button type="button" className="ml-1 text-fg-muted hover:text-fg-strong"
              onClick={() => {
                const open = replyTo?.root === rootId && replyTo.name === (isReply ? who : "");
                setReplyTo(open ? null : { root: rootId, name: isReply ? who : "" });
                setReplyText(isReply && !open ? `@${who} ` : "");
              }}>답글</button>
          )}
          {!isAi && (
            <span className="ml-auto inline-flex items-center gap-1 text-fg-subtle"
              title={readers.length ? `읽음: ${readers.map((r) => r.name || r.email.split("@")[0]).join(", ")}` : "아직 아무도 읽지 않았습니다"}>
              {readers.length > 0 ? <><CheckCheck className="h-3.5 w-3.5 text-ok/80" aria-hidden />읽음 {readers.length}</> : <><Check className="h-3.5 w-3.5" aria-hidden />안 읽음</>}
              {mineMsg && (c.unread_names?.length ?? 0) > 0 && <span className="text-fg-subtle">· 아직 {c.unread_names!.slice(0, 3).join(", ")}{c.unread_names!.length > 3 ? ` 외 ${c.unread_names!.length - 3}명` : ""}</span>}
            </span>
          )}
        </div>
      </div>
    );
  };

  return (
    <div className="space-y-2">
      {roots.map((c) => (
        <div key={c.id} className="space-y-1.5">
          {renderItem(c, c.id, false)}
          {childrenOf(c.id).map((child) => renderItem(child, c.id, true))}
          {replyTo?.root === c.id && (
            <div className="ml-8 flex gap-1.5">
              <input autoFocus className="input h-8 flex-1 py-0 text-xs" value={replyText} maxLength={2000}
                onChange={(e) => setReplyText(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) sendReply(); if (e.key === "Escape") setReplyTo(null); }}
                placeholder="답글 입력 (Enter로 등록)" aria-label="답글" />
              <button type="button" className="btn-primary h-8 px-2.5 text-xs" disabled={!replyText.trim()} onClick={sendReply}>등록</button>
            </div>
          )}
        </div>
      ))}
      {canEdit && (
        <div className="flex gap-2 pt-1">
          <input className="input h-9 py-0 text-sm" value={text} maxLength={2000} placeholder={placeholder} aria-label={placeholder}
            onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) send(); }} />
          <button className="btn-ghost shrink-0" disabled={!text.trim()} onClick={send}>의견 남기기</button>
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

export default function PlanReviewBoard({ projectId, data, onData, toast, onConvert, converting = false, pmEmail = "", tick = 0 }: {
  projectId: string; data: PlanResponse | null; onData: (d: PlanResponse) => void;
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
  const [instruction, setInstruction] = useState("");
  const [drafting, setDrafting] = useState<PlanStageInput[] | null>(null);
  const [draftStatus, setDraftStatus] = useState("");
  const [draftSince, setDraftSince] = useState(0);
  const [collabs, setCollabs] = useState<CollabRequest[]>([]);
  const [colWho, setColWho] = useState("");
  const [colTitle, setColTitle] = useState("");
  const [colDue, setColDue] = useState("");
  const [colNote, setColNote] = useState("");
  const [head, setHead] = useState({ final_deliverable: "", definition_of_done: "", deliverable_kind: "intangible" as "tangible" | "intangible" });
  const [onlyDiff, setOnlyDiff] = useState(false); // 4.20.0 확정 판본과 비교
  const [rev, setRev] = useState<{ version: number; stages: PlanStageInput[] } | null>(null);
  useEffect(() => {
    if (plan) setHead({ final_deliverable: plan.final_deliverable, definition_of_done: plan.definition_of_done, deliverable_kind: plan.deliverable_kind });
  }, [plan?.updated_at]); // eslint-disable-line react-hooks/exhaustive-deps
  const loadCollabs = useCallback(() => {
    api.projectCollabs(projectId).then((r) => setCollabs(r.items || [])).catch(() => undefined);
  }, [projectId]);
  useEffect(() => { loadCollabs(); }, [loadCollabs, tick]);

  const reload = useCallback(() => api.plan(projectId).then(onData).catch(() => undefined), [projectId, onData]);
  // 처음 연 순간의 「새 의견」 목록을 기억한다 — 읽음으로 바뀌어도 이번 화면에서는 표시를 남긴다.
  const [unread, setUnread] = useState<Set<string>>(new Set());
  useEffect(() => {
    const ids = data?.unread_ids ?? [];
    if (ids.length) setUnread((cur) => { const n = new Set(cur); ids.forEach((i) => n.add(i)); return n; });
  }, [data?.unread_ids?.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setUnread(new Set()); }, [projectId]);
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
  const run = async (fn: () => Promise<PlanResponse>, ok?: string) => {
    setBusy(true);
    try { onData(await fn()); if (ok) toast(ok, "ok"); setEditing(""); return true; }
    catch (e: any) {
      toast(e.message, "err");
      if (e instanceof ApiError && e.status === 409) reload(); // 다른 사람이 먼저 고쳤으면 최신으로
      return false;
    } finally { setBusy(false); }
  };
  const base = plan?.updated_at ?? "";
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

  if (!data) return <Card><Empty>과제 계획을 불러오는 중입니다.</Empty></Card>;
  if (!plan) {
    return (
      <Card title="과제 계획">
        <div className="space-y-3 px-5 py-6 text-sm text-fg-secondary">
          <p className="break-keep">이 과제는 아직 트랙 단계(개요 → 리서치 → 설계 → 검증 → 보고)로 진행 중입니다. 지금 화면과 진행 기록은 그대로 둡니다.</p>
          <p className="break-keep text-fg-muted">맞춤 계획으로 전환하면 지금 트랙 진행 상태를 이어 받은 단계가 만들어지고, 팀이 단계 · 담당 · 완료 기준을 고친 뒤 확정합니다.</p>
          {canEdit ? <button className="btn-primary" disabled={converting} onClick={onConvert}>맞춤 계획으로 전환</button>
            : <p className="text-fg-muted">계획을 만들 권한이 없습니다.</p>}
        </div>
      </Card>
    );
  }

  const agreed = plan.agreed;
  const locked = plan.status === "locked";
  const diffBase = plan.revisions.find((r) => !locked || r.version < plan.version); // 확정 상태면 지금 판본의 앞 판본과 비교
  const current = plan.stages.find((s) => s.is_current);
  const openCount = plan.open_comments;

  const stageCard = (s: PlanStage, i: number) => (
    <li key={s.stage_id} data-hl={`plan-stage-${s.stage_id}`}
      className={`rounded-xl border px-4 py-3 ${s.is_current && agreed ? "border-accent-line/40 bg-brand/[0.04]" : "border-line bg-surface"}`}>
      {editing === s.stage_id ? (
        <StageForm init={s} people={people} busy={busy} onCancel={() => setEditing("")}
          onSave={(v) => run(() => api.planUpdateStage(projectId, s.stage_id, { ...v, base }), "단계를 고쳤습니다.")} />
      ) : (
        <div className="space-y-2">
          <div className="flex flex-wrap items-start gap-2">
            <span className="num mt-0.5 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-line text-xs text-fg-secondary">{s.seq}</span>
            <div className="min-w-0 flex-1">
              <div className="break-keep font-medium text-fg-strong">{s.title}</div>
              {s.goal && <div className="mt-0.5 break-keep text-sm text-fg-muted">{s.goal}</div>}
            </div>
            <span className={`chip shrink-0 border ${STATUS_TONE[s.status]}`}>{STATUS_LABEL[s.status]}</span>
          </div>
          <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-2">
            <div className="flex gap-1.5"><dt className="shrink-0 text-fg-subtle">산출물</dt><dd className="min-w-0 break-keep text-fg-secondary">{s.stage_deliverable || "-"}</dd></div>
            <div className="flex gap-1.5"><dt className="shrink-0 text-fg-subtle">완료 기준</dt><dd className="min-w-0 break-keep text-fg-secondary">{s.handoff_criteria || "-"}</dd></div>
            <div className="flex gap-1.5"><dt className="shrink-0 text-fg-subtle">담당</dt><dd className="flex min-w-0 items-center gap-1.5 text-fg-secondary">
              {s.owner_email ? <PersonTag email={s.owner_email} name={s.owner_name} /> : !s.owner_discipline && "정하지 않음"}
              {s.owner_discipline && <span className="shrink-0">{s.discipline_label || DISCIPLINE_LABEL[s.owner_discipline]}</span>}</dd></div>
            <div className="flex gap-1.5"><dt className="shrink-0 text-fg-subtle">마감</dt><dd className="mono text-fg-secondary">{s.due_date || "-"}</dd></div>
          </dl>
          <div className="flex flex-wrap items-center gap-1.5">
            {canEdit && <>
              <button className="btn-ghost px-2" disabled={busy} onClick={() => setEditing(s.stage_id)} aria-label={`${s.seq}단계 고치기`}><IconEdit className="h-4 w-4" />고치기</button>
              <button className="btn-ghost px-2" disabled={busy || i === 0} aria-label={`${s.seq}단계 위로`}
                onClick={() => run(() => api.planMoveStage(projectId, s.stage_id, "up", base))}><ArrowUp className="h-4 w-4" /></button>
              <button className="btn-ghost px-2" disabled={busy || i === plan.stages.length - 1} aria-label={`${s.seq}단계 아래로`}
                onClick={() => run(() => api.planMoveStage(projectId, s.stage_id, "down", base))}><ArrowDown className="h-4 w-4" /></button>
              <button className="btn-ghost px-2" disabled={busy} aria-label={`${s.seq}단계 삭제`}
                onClick={() => { if (window.confirm(`${s.seq}단계 「${s.title}」를 계획에서 뺄까요?${locked ? " 확정된 계획이라 다음 판본 개정 협의로 열립니다." : ""}`)) run(() => api.planDeleteStage(projectId, s.stage_id, base), "단계를 뺐습니다."); }}>
                <Trash2 className="h-4 w-4" /></button>
            </>}
            <HistoryButton entity="plan_stage" id={s.stage_id} title={`${s.seq}단계 ${s.title}`} className="btn-ghost px-2" icon />
            {canEdit && agreed && (
              <select className="input ml-auto h-9 w-28 py-0 text-sm" aria-label={`${s.seq}단계 진행 상태`} value={s.status} disabled={busy}
                onChange={(e) => run(() => api.planProgress(projectId, s.stage_id, e.target.value as PlanStageStatus))}>
                {(Object.keys(STATUS_LABEL) as PlanStageStatus[]).map((k) => <option key={k} value={k}>{STATUS_LABEL[k]}</option>)}
              </select>
            )}
          </div>
          {(canEdit || (byStage[s.stage_id]?.length ?? 0) > 0) && (
            <div className="border-t border-line pt-2">
              <Comments items={byStage[s.stage_id] ?? []} canEdit={canEdit} myEmail={myEmail} unread={unread} onSeen={onSeen}
                placeholder={`${s.seq}단계 의견 (예: 이 단계 전에 열해석이 먼저 필요합니다)`}
                onResolve={(id, r) => run(() => api.planResolveComment(projectId, id, r))}
                onReact={(id, em) => run(() => api.planReactComment(projectId, id, em))}
                onAdd={async (t, pid) => { return run(() => api.planComment(projectId, t, s.stage_id, pid || "")); }} />
            </div>
          )}
        </div>
      )}
    </li>
  );

  // 4.14.0 10.3(editions 「Flag stale reviews before action」): 확정 뒤에 달린 미반영 의견 수
  const staleReviews = locked && plan.locked_at
    ? plan.comments.filter((c) => !c.resolved && !c.parent_id && c.created_at > plan.locked_at).length : 0;
  return (
    <div className="space-y-5">
      <Card title="과제 계획" right={<span className="inline-flex flex-wrap items-center gap-2 text-t5 font-normal text-fg-muted">
        <span>v{plan.version} · {plan.status_label}{plan.origin_label ? ` · ${plan.origin_label}` : ""}{locked && plan.locked_at ? ` · ${plan.locked_by_name || plan.locked_by.split("@")[0]} ${fmtAgo(plan.locked_at)} 확정` : ""}</span>
        {staleReviews > 0 && <span className="chip num" data-tone="warn">확정 뒤 의견 {staleReviews}건</span>}
        <HistoryButton entity="plan" id={plan.plan_id} title="과제 계획" className="btn-ghost h-8 px-2.5 py-0 text-sm" /></span>}>
        <div className="space-y-3 px-5 py-4">
          {editing === "header" ? (
            <div className="space-y-2.5">
              <div className="flex gap-4 text-sm" role="radiogroup" aria-label="최종 산출물 구분">
                {(["tangible", "intangible"] as const).map((k) => (
                  <label key={k} className="inline-flex items-center gap-1.5">
                    <input type="radio" name="plan-kind" checked={head.deliverable_kind === k} onChange={() => setHead((h) => ({ ...h, deliverable_kind: k }))} />
                    {k === "tangible" ? "유형 산출물 (보드 · 시제품 · 지그)" : "무형 산출물 (보고서 · 특허 · 사양)"}
                  </label>
                ))}
              </div>
              <label className="block"><span className="label">최종 산출물</span>
                <input className="input" maxLength={300} value={head.final_deliverable} onChange={(e) => setHead((h) => ({ ...h, final_deliverable: e.target.value }))} /></label>
              <label className="block"><span className="label">완료 기준</span>
                <textarea className="input h-16" maxLength={600} value={head.definition_of_done} onChange={(e) => setHead((h) => ({ ...h, definition_of_done: e.target.value }))} /></label>
              <div className="flex justify-end gap-2">
                <button className="btn-ghost" onClick={() => setEditing("")}>취소</button>
                <button className="btn-primary" disabled={busy} onClick={() => run(() => api.planUpdate(projectId, { ...head, base }), "계획 머리를 고쳤습니다.")}>저장</button>
              </div>
            </div>
          ) : (
            <dl className="grid gap-x-6 gap-y-1.5 text-sm sm:grid-cols-[auto_minmax(0,1fr)]">
              <dt className="text-fg-subtle">최종 산출물</dt>
              <dd className="break-keep text-fg-strong">{plan.final_deliverable || <span className="text-warn">아직 적지 않았습니다 (확정 전에 필요)</span>}
                <span className="ml-2 text-xs text-fg-muted">{plan.kind_label}</span></dd>
              <dt className="text-fg-subtle">완료 기준</dt><dd className="break-keep text-fg-secondary">{plan.definition_of_done || "-"}</dd>
              {plan.summary && <><dt className="text-fg-subtle">흐름</dt><dd className="break-keep text-fg-muted">{plan.summary}</dd></>}
            </dl>
          )}
          <div className="flex flex-wrap items-center gap-2">
            {canEdit && editing !== "header" && <button className="btn-ghost" onClick={() => setEditing("header")}><IconEdit className="h-4 w-4" />최종 산출물 · 완료 기준 고치기</button>}
            {agreed && current && canEdit && (
              <button className="btn-ghost" disabled={busy}
                onClick={() => run(() => api.planHandoff(projectId), `${current.seq}단계를 완료로 표시하고 다음 단계로 전환했습니다.`)}>
                단계 완료 · 다음 전환 ({current.seq}단계)</button>
            )}
            {canLock && !locked && (
              <button className="btn-primary ml-auto" disabled={busy || !plan.stages.length || !plan.final_deliverable.trim()}
                title={!plan.final_deliverable.trim() ? "최종 산출물을 먼저 적어 주세요" : undefined}
                onClick={() => { if (window.confirm(`이 계획을 v${plan.version}로 확정할까요? 단계 마감이 일정 · 달력에 올라가고 AI 에이전트가 이 계획을 기준으로 일합니다.`)) run(() => api.planLock(projectId, base), `계획 v${plan.version}를 확정했습니다.`); }}>
                <IconLock className="h-4 w-4" />프로세스 확정 (Lock v{plan.version})</button>
            )}
          </div>
          {plan.origin === "preset" && !agreed && (
            <div className="rounded-lg border border-accent-line/25 bg-brand/[0.04] px-3 py-2 text-sm text-fg-secondary">
              <p className="break-keep">지금 단계는 <b className="text-fg-strong">트랙 기본 틀</b>입니다. 이 과제의 개요서와 최종 산출물에 맞춘 단계가 필요하면 AI가 초안을 먼저 제안하고, 팀이 의견을 달아 고친 뒤 팀장이 확정합니다.</p>
              {canEdit && !drafting && (
                <button className="btn-primary mt-2 py-1 text-xs" disabled={busy}
                  onClick={() => { if (!plan.stages.length || window.confirm("지금 단계를 AI 맞춤 초안으로 바꿀까요? 단계에 달린 의견은 그대로 남습니다.")) draft(); }}>
                  <OpticalPrism size={14} />AI 맞춤 초안 받기</button>
              )}
            </div>
          )}
          {plan.origin === "ai" && !agreed && (
            <p className="break-keep text-xs text-fg-muted">AI가 제안한 초안입니다. 단계마다 의견을 달고 고친 뒤 「프로세스 확정」을 누르면 일정 · 달력에 올라갑니다. 개요서가 바뀌면 AI가 단계 흐름을 다시 맞춥니다.</p>
          )}
          {!locked && agreed && <p className="text-xs text-warn">v{plan.version} 개정 협의 중입니다. 진행 기준은 계속 이 계획이며, 다시 확정하면 판본 기록이 남습니다.</p>}
        </div>
      </Card>

      {drafting && (
        <div className="space-y-3">
          <AiPulseBanner
            title="AI가 최종 산출물 기준으로 맞춤 단계 초안을 설계하고 있습니다"
            detail={drafting.length ? `${drafting.length}개 단계를 받았습니다. 계속 정리하는 중입니다.` : "개요서 · 최종 산출물 · 올린 자료를 읽고 단계를 짜는 중입니다. 내 PC AI는 몇 분 걸릴 수 있어요."}
            live={draftStatus} since={draftSince || undefined}
          />
          {drafting.length > 0 && (
            <Card title="생성 중인 맞춤 단계 미리보기">
              <ol className="space-y-1.5 px-5 py-4 text-sm text-fg-secondary">
                {drafting.map((s, i) => <li key={i} className="dialog-in">{i + 1}. {s.title} <span className="text-fg-subtle">· {s.stage_deliverable}</span></li>)}
              </ol>
            </Card>
          )}
        </div>
      )}

      <Card title={`단계 ${plan.stages.length}개`} right={canEdit && !drafting && !agreed ? (
        <button className="btn-ghost py-1 text-xs" disabled={busy} onClick={() => { if (!plan.stages.length || window.confirm("지금 단계를 AI 초안으로 바꿀까요?")) draft(); }}>
          <OpticalPrism size={16} />{plan.stages.length ? "AI 초안 다시 만들기" : "AI 초안 만들기"}</button>) : undefined}>
        <div className="px-5 py-4">
          {diffBase && (
            <button type="button" className="chip mb-3" aria-pressed={onlyDiff} data-tone={onlyDiff ? "accent" : undefined} onClick={() => setOnlyDiff(!onlyDiff)}>달라진 단계만 (v{diffBase.version} 대비)</button>
          )}
          {onlyDiff && diffBase ? <PlanDiffList projectId={projectId} version={diffBase.version} stages={plan.stages} people={people} /> : plan.stages.length ? <ol className="space-y-3">{plan.stages.map(stageCard)}</ol>
            : <Empty>아직 단계가 없습니다. 「AI 초안 만들기」나 「단계 추가」로 시작하세요.</Empty>}
          {canEdit && (editing === "new" ? (
            <div className="mt-3 rounded-xl border border-line px-4 py-3">
              <StageForm init={{}} people={people} busy={busy} onCancel={() => setEditing("")}
                onSave={(v) => run(() => api.planAddStage(projectId, { ...v, base }), "단계를 더했습니다.")} />
            </div>
          ) : <button className="btn-ghost mt-3" disabled={busy || plan.stages.length >= 12} onClick={() => setEditing("new")}><Plus className="h-4 w-4" />단계 추가</button>)}
        </div>
      </Card>

      <Card title="전체 의견 · AI 재정리" right={<span className="text-xs font-normal text-fg-muted">반영 안 된 의견 {openCount}건</span>}>
        <div className="space-y-3 px-5 py-4">
          <Comments items={byStage[""] ?? []} canEdit={canEdit} myEmail={myEmail} unread={unread} onSeen={onSeen} placeholder="계획 전체에 대한 의견"
            onResolve={(id, r) => run(() => api.planResolveComment(projectId, id, r))}
            onReact={(id, em) => run(() => api.planReactComment(projectId, id, em))}
            onAdd={async (t, pid) => { return run(() => api.planComment(projectId, t, "", pid || "")); }} />
          {aiRunning && (
            <AiPulseBanner
              title="AI가 팀원 의견을 반영해 과제 계획을 다시 정리하고 있습니다"
              detail={`열린 의견 ${openCount}건과 개요서를 함께 읽고 단계 · 담당 · 마감을 고치는 중입니다. 내 PC AI는 몇 분 걸릴 수 있어요. 다른 화면으로 가도 끝나면 알려 드립니다.`}
              since={aiSince || undefined}
            />
          )}
          {!aiRunning && beforeAi && plan && plan.updated_at !== beforeAi.at && (
            <AiReviseCompare before={beforeAi.stages} after={plan.stages} busy={busy} canEdit={canEdit}
              onClose={() => setBeforeAi(null)}
              onRestore={(old) => run(() => api.planUpdateStage(projectId, old.stage_id, {
                title: old.title, goal: old.goal, stage_deliverable: old.stage_deliverable, handoff_criteria: old.handoff_criteria,
                owner_discipline: old.owner_discipline, owner_email: old.owner_email, due_date: old.due_date, base: plan.updated_at,
              }), `「${old.title}」 단계를 재정리 전으로 되돌렸습니다.`)} />
          )}
          {canEdit && (
            <div className="flex flex-wrap gap-2 border-t border-line pt-3">
              <input className="input min-w-[16rem] flex-1" maxLength={600} value={instruction} onChange={(e) => setInstruction(e.target.value)}
                placeholder="AI에게 덧붙일 지시 (선택, 예: 기구 목업은 2주 안에)" aria-label="AI에게 덧붙일 지시" />
              <button className="btn-primary" disabled={busy || aiRunning || (!openCount && !instruction.trim())}
                onClick={async () => {
                  setRevisingAi(true); setAiSince(Date.now());
                  if (plan) setBeforeAi({ at: plan.updated_at, stages: plan.stages.map((x) => ({ ...x })) });
                  try { const r = await api.planAiReviseBg(projectId, instruction.trim()); onData(r); setInstruction(""); toast("AI가 계획을 다시 정리하기 시작했습니다. 끝나면 이 화면이 바뀌고 알림이 옵니다.", "info"); }
                  catch (e: any) { toast(e.message, "err"); setRevisingAi(false); }
                }}><OpticalPrism size={16} state={aiRunning ? "thinking" : "idle"} />{aiRunning ? "AI가 다시 정리하는 중…" : "AI에게 의견 반영해 계획 재정리"}</button>
              {locked && <p className="w-full text-xs text-fg-muted">확정된 계획이라 반영하면 v{plan.version + 1} 개정 협의로 열립니다.</p>}
            </div>
          )}
        </div>
      </Card>

      {/* Engine 3.4.0: PM → 팀원 @멘션 협업 요청 & 수락/조율 루프 */}
      <Card title="@멘션 협조 요청" icon={<AtSign className="h-4 w-4 text-accent-icon" />}
        right={<span className="text-xs font-normal text-fg-muted">{collabs.length}건 · 합의되면 받은 사람 일정 · 할 일에 등록</span>}>
        <div className="space-y-3 px-5 py-4 text-sm">
          {canEdit && (
            <div className="grid gap-2 rounded-xl border border-line bg-surface/60 p-3 md:grid-cols-[160px_1fr_140px_auto]">
              <OwnerSelect value={colWho} people={people} label="협조 받을 팀원" onChange={setColWho} />
              <input className="input h-9 text-sm" value={colTitle} onChange={(e) => setColTitle(e.target.value)}
                placeholder="부탁할 일 (예: 브러시 헤드 방수 도면 검토)" aria-label="부탁할 일" />
              <input type="date" className="input h-9 text-xs" value={colDue} onChange={(e) => setColDue(e.target.value)} aria-label="협조 기한" />
              <button className="btn-primary h-9 text-xs" disabled={!colTitle.trim() || !colWho} title={!colWho ? "협조 받을 팀원을 먼저 고르세요" : undefined} onClick={async () => {
                try {
                  await api.createCollab(projectId, { assignee_email: colWho, title: colTitle.trim(), description: colNote.trim(), due_date: colDue });
                  setColTitle(""); setColNote(""); setColDue("");
                  toast("협조 요청을 보냈습니다. 받은 사람에게 알림이 갔습니다.", "ok");
                  loadCollabs();
                } catch (e: any) { toast(e.message, "err"); }
              }}><Send className="h-3.5 w-3.5" />협조 요청</button>
              <input className="input h-8 text-xs md:col-span-4" value={colNote} onChange={(e) => setColNote(e.target.value)}
                placeholder="세부 요청 배경·참고 사항 (선택)" />
            </div>
          )}
          {collabs.length === 0 ? (
            <p className="break-keep text-xs text-fg-muted">아직 협조 요청이 없습니다. PM이 팀원을 골라 할 일과 기한을 보내면, 받은 사람이 수락하거나 기한 · 방식을 조율합니다. 합의되면 받은 사람의 일정과 할 일에 자동으로 올라갑니다.</p>
          ) : (
            <ul className="space-y-2">
              {collabs.map((c) => (
                <CollabCard key={c.id} c={c} me={myEmail} isLead={canLock}
                  isPm={!!pmEmail && pmEmail.toLowerCase() === myEmail.toLowerCase()}
                  onChanged={(n) => setCollabs((cur) => cur.map((x) => x.id === n.id ? n : x))} toast={toast} />
              ))}
            </ul>
          )}
        </div>
      </Card>

      {plan.revisions.length > 0 && (
        <Card title="확정 기록">
          <ul className="divide-y divide-line px-5 text-sm">
            {plan.revisions.map((r) => (
              <li key={r.version} className="flex items-center gap-3 py-2.5">
                <span className="num text-fg">v{r.version}</span>
                <span className="inline-flex min-w-0 items-center gap-1.5 text-fg-muted"><PersonTag email={r.locked_by} name={r.locked_by_name} className="text-fg-secondary" /><span className="shrink-0">{fmtAgo(r.locked_at)} 확정</span></span>
                <button className="btn-ghost ml-auto py-1 text-xs"
                  onClick={() => rev?.version === r.version ? setRev(null)
                    : api.planRevision(projectId, r.version).then((x) => setRev({ version: x.version, stages: x.plan.stages })).catch((e) => toast(e.message, "err"))}>
                  {rev?.version === r.version ? "닫기" : "단계 보기"}</button>
              </li>
            ))}
          </ul>
          {rev && (
            <ol className="space-y-1 border-t border-line px-5 py-3 text-sm text-fg-secondary">
              {rev.stages.map((s, i) => <li key={i}>{i + 1}. {s.title} <span className="text-fg-subtle">· {s.stage_deliverable || "-"} · {s.due_date || "마감 없음"}</span></li>)}
            </ol>
          )}
        </Card>
      )}
    </div>
  );
}

// 4.15.0 10.3 AI 재정리 비교: 항목별 이전 · 이후 두 열. 바뀐 글자는 − · + 기호와 accent 밑줄 하나(색 상자 칠하지 않음)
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
  return (
    <section className="space-y-2 rounded-lg bg-surface-subtle p-3" aria-label="AI 재정리 비교">
      <div className="flex items-center gap-2">
        <h4 className="text-t4 font-semibold text-fg-strong">AI 재정리 결과 · 바뀐 단계 <span className="num">{rows.length}</span>{removed.length ? ` · 지운 단계 ${removed.length}` : ""}</h4>
        <button type="button" className="btn-ghost ml-auto h-8 px-3 text-sm" onClick={onClose}>확인</button>
      </div>
      {!rows.length && !removed.length && <p className="text-sm text-fg-muted">단계 내용은 바뀌지 않았습니다.</p>}
      {rows.map(({ cur, old, fields }) => (
        <div key={cur.stage_id} className="rounded-lg bg-surface p-3 shadow-e1">
          <div className="mb-1.5 flex items-center gap-2 text-sm">
            <span className="num text-fg-subtle">{cur.seq}</span><span className="font-semibold text-fg-strong">{cur.title}</span>
            {!old && <span className="chip" data-tone="accent">새 단계</span>}
            {old && canEdit && <button type="button" className="btn-ghost ml-auto h-8 px-3 text-sm" disabled={busy} onClick={() => onRestore(old)}>원래대로</button>}
          </div>
          <dl className="grid grid-cols-[5rem_minmax(0,1fr)_minmax(0,1fr)] gap-x-3 gap-y-1 text-sm">
            <dt className="sr-only">항목</dt><dd className="text-t5 text-fg-subtle">항목</dd><dd className="text-t5 text-fg-subtle">이전</dd><dd className="text-t5 text-fg-subtle">이후</dd>
            {fields.map(([k, label]) => (
              <div key={String(k)} className="contents">
                <dt className="text-fg-muted">{label}</dt>
                <dd className="break-words text-fg-muted">{old ? <><span aria-hidden>− </span>{String(old[k] ?? "") || "(비어 있음)"}</> : "—"}</dd>
                <dd className="break-words text-fg"><span aria-hidden className="text-accent">+ </span><span className="underline decoration-accent-line decoration-2 underline-offset-2">{String(cur[k] ?? "") || "(비어 있음)"}</span></dd>
              </div>
            ))}
          </dl>
        </div>
      ))}
      {removed.map((x) => <p key={x.stage_id} className="text-sm text-fg-muted"><span aria-hidden>− </span>지운 단계: {x.title}</p>)}
    </section>
  );
}

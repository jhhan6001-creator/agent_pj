// Platform 3.1.0 · RD-AX 3.0 Phase 2: 합의형 과제 계획 보드 (과제 작업실 「과제 계획」 탭)
//   초안 · 협의 중: 모든 팀원이 단계 제목 · 산출물 · 담당 · 마감을 고치고, 추가 · 삭제 · 순서(↑↓)를 바꾸고, 단계마다 의견을 단다.
//   「AI에게 의견 반영해 계획 재정리」는 해결 안 된 의견 전체를 모아 계획을 다시 짠다.
//   승인 권한자가 「프로세스 확정 (Lock vN)」 → 확정 스냅숏 보관 · 일정 · 달력 동기화. 이후 구조 변경은 v(N+1) 개정 협의로 열린다.
//   확정 뒤에는 단계 진행 상태(대기 · 진행 · 막힘 · 완료)와 「단계 완료 · 다음 전환」으로 진행을 표시한다 (판본은 그대로).
//   순서 바꾸기는 끌어 놓기 대신 ↑↓ 단추로 한다 (터치 · 키보드 · 화면 낭독기에서 같은 동작).
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowDown, ArrowUp, AtSign, Check, CornerDownRight, Lock, MessageSquare, Pencil, Plus, Send, Sparkles, Trash2, X } from "lucide-react";
import {
  ApiError, api, DISCIPLINE_LABEL, fmtAgo, type CollabRequest, type PlanComment, type PlanResponse, type PlanStage, type PlanStageInput, type PlanStageStatus,
} from "../api/client";
import { Card, Empty } from "./ui";
import { OwnerSelect, useTeamPeople } from "./People";
import { useAuth } from "../context/AuthContext";
import AiPulseBanner from "./AiPulseBanner";

const STATUS_TONE: Record<PlanStageStatus, string> = {
  todo: "border-line text-zinc-400", active: "border-brand/50 text-brand", blocked: "border-rose-400/50 text-rose-300", done: "border-emerald-400/40 text-emerald-300",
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

function Comments({ items, onAdd, onResolve, onReact, canEdit, placeholder, myEmail }: {
  items: PlanComment[];
  onAdd: (t: string, parentId?: string) => Promise<void>;
  onResolve: (id: string, r: boolean) => void;
  onReact: (id: string, emoji: "👀" | "✅" | "👍") => void;
  canEdit: boolean; placeholder: string; myEmail: string;
}) {
  const [text, setText] = useState("");
  const [replyTo, setReplyTo] = useState("");
  const [replyText, setReplyText] = useState("");
  const send = async () => { const t = text.trim(); if (!t) return; await onAdd(t, ""); setText(""); };
  const sendReply = async (pid: string) => { const t = replyText.trim(); if (!t) return; await onAdd(t, pid); setReplyText(""); setReplyTo(""); };

  const roots = items.filter((c) => !c.parent_id);
  const childrenOf = (pid: string) => items.filter((c) => c.parent_id === pid);

  const renderItem = (c: PlanComment, isReply = false) => {
    const isLeadMsg = c.author_role === "lead";
    const rx = c.reactions || {};
    return (
      <div
        key={c.id}
        className={`space-y-1 rounded-lg px-2.5 py-2 text-sm transition-colors ${isReply ? "ml-6 border-l border-white/[0.1]" : ""} ${
          isLeadMsg
            ? "border-l-2 border-amber-400/60 bg-amber-400/[0.045]"
            : "bg-white/[0.015]"
        } ${c.resolved ? "opacity-60" : ""}`}
      >
        <div className="flex items-start gap-2">
          {isReply ? <CornerDownRight className="mt-0.5 h-3.5 w-3.5 shrink-0 text-zinc-500" aria-hidden />
            : <MessageSquare className={`mt-0.5 h-3.5 w-3.5 shrink-0 ${isLeadMsg ? "text-amber-300/80" : "text-zinc-500"}`} aria-hidden />}
          <div className="min-w-0 flex-1 break-keep">
            <span className={`font-medium ${isLeadMsg ? "text-amber-200/95" : "text-zinc-300"}`}>
              {c.author_name || c.author_email.split("@")[0]}
            </span>
            {isLeadMsg && (
              <span className="ml-1.5 rounded bg-amber-400/15 px-1.5 py-0.5 text-[10px] font-semibold text-amber-200">팀장</span>
            )}
            <span className="ml-1.5 text-zinc-200">{c.body}</span>
            <span className="ml-1.5 text-xs text-zinc-500">{fmtAgo(c.created_at)}{c.resolved ? " · 반영됨" : ""}</span>
          </div>
          {canEdit && !isReply && (
            <button className="shrink-0 text-xs text-zinc-400 hover:text-zinc-100" onClick={() => onResolve(c.id, !c.resolved)}>
              {c.resolved ? "다시 열기" : "반영됨 표시"}
            </button>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-1.5 pl-5 text-[11px]">
          {(["👀", "✅", "👍"] as const).map((em) => {
            const list = rx[em] || [];
            const mine = list.some((x) => x.email?.toLowerCase() === myEmail.toLowerCase());
            const names = list.map((x) => x.name || x.email).join(", ");
            const label = em === "👀" ? "읽음" : em === "✅" ? "확인" : "동의";
            return (
              <button
                key={em}
                type="button"
                onClick={() => onReact(c.id, em)}
                title={names ? `${label}: ${names}` : `${label} 표시`}
                className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 transition-colors ${
                  mine ? "border-brand/50 bg-brand/15 text-[#7CEAEF]" : "border-white/[0.08] bg-white/[0.02] text-zinc-400 hover:border-white/20 hover:text-zinc-200"
                }`}
              >
                <span>{em}</span>
                <span>{list.length > 0 ? `${label} ${list.length}` : label}</span>
              </button>
            );
          })}
          {canEdit && !isReply && (
            <button
              type="button"
              onClick={() => setReplyTo(replyTo === c.id ? "" : c.id)}
              className="ml-1 text-zinc-400 hover:text-zinc-100"
            >
              답글
            </button>
          )}
        </div>
        {replyTo === c.id && (
          <div className="mt-1.5 flex gap-1.5 pl-5">
            <input
              autoFocus
              className="input h-8 flex-1 py-0 text-xs"
              value={replyText}
              onChange={(e) => setReplyText(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) sendReply(c.id); }}
              placeholder="답글 입력 (Enter로 등록)"
            />
            <button type="button" className="btn-primary h-8 px-2.5 text-xs" disabled={!replyText.trim()} onClick={() => sendReply(c.id)}>등록</button>
          </div>
        )}
      </div>
    );
  };

  return (
    <div className="space-y-2">
      {roots.map((c) => (
        <div key={c.id} className="space-y-1.5">
          {renderItem(c, false)}
          {childrenOf(c.id).map((child) => renderItem(child, true))}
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

export default function PlanReviewBoard({ projectId, data, onData, toast, onConvert, converting = false }: {
  projectId: string; data: PlanResponse | null; onData: (d: PlanResponse) => void;
  toast: (t: string, tone?: "info" | "ok" | "err") => void; onConvert: () => void; converting?: boolean;
}) {
  const { can, me } = useAuth();
  const myEmail = me?.email || "";
  const plan = data?.plan ?? null;
  const canEdit = !!data?.can_edit;
  const canLock = !!data?.can_lock;
  const people = useTeamPeople(canEdit && can("view_milestones_meetings"));
  const [busy, setBusy] = useState(false);
  const [revisingAi, setRevisingAi] = useState(false);
  const [editing, setEditing] = useState<string>(""); // stage_id · "new" · "header"
  const [instruction, setInstruction] = useState("");
  const [drafting, setDrafting] = useState<PlanStageInput[] | null>(null);
  const [collabs, setCollabs] = useState<CollabRequest[]>([]);
  const [colWho, setColWho] = useState("");
  const [colTitle, setColTitle] = useState("");
  const [colDue, setColDue] = useState("");
  const [colNote, setColNote] = useState("");
  const [head, setHead] = useState({ final_deliverable: "", definition_of_done: "", deliverable_kind: "intangible" as "tangible" | "intangible" });
  const [rev, setRev] = useState<{ version: number; stages: PlanStageInput[] } | null>(null);
  useEffect(() => {
    if (plan) setHead({ final_deliverable: plan.final_deliverable, definition_of_done: plan.definition_of_done, deliverable_kind: plan.deliverable_kind });
  }, [plan?.updated_at]); // eslint-disable-line react-hooks/exhaustive-deps
  const loadCollabs = useCallback(() => {
    api.projectCollabs(projectId).then((r) => setCollabs(r.items || [])).catch(() => undefined);
  }, [projectId]);
  useEffect(() => { loadCollabs(); }, [loadCollabs]);

  const reload = useCallback(() => api.plan(projectId).then(onData).catch(() => undefined), [projectId, onData]);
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
    setDrafting([]);
    try {
      await api.planDraft(projectId, {}, (e) => {
        if (e.event === "stage") setDrafting((cur) => [...(cur ?? []), e.data.stage]);
        else if (e.event === "done") { onData(e.data); toast(e.data.mode === "llm" ? "AI가 맞춤 단계 초안을 만들었습니다." : "AI를 쓸 수 없어 트랙 기준 초안을 만들었습니다.", "ok"); }
        else if (e.event === "error") toast(e.data.message, "err");
      });
    } catch (e: any) { toast(e.message, "err"); } finally { setDrafting(null); }
  };

  if (!data) return <Card><Empty>과제 계획을 불러오는 중입니다.</Empty></Card>;
  if (!plan) {
    return (
      <Card title="과제 계획">
        <div className="space-y-3 px-5 py-6 text-sm text-zinc-300">
          <p className="break-keep">이 과제는 아직 트랙 단계(개요 → 리서치 → 설계 → 검증 → 보고)로 진행 중입니다. 지금 화면과 진행 기록은 그대로 둡니다.</p>
          <p className="break-keep text-zinc-400">맞춤 계획으로 전환하면 지금 트랙 진행 상태를 이어 받은 단계가 만들어지고, 팀이 단계 · 담당 · 완료 기준을 고친 뒤 확정합니다.</p>
          {canEdit ? <button className="btn-primary" disabled={converting} onClick={onConvert}>맞춤 계획으로 전환</button>
            : <p className="text-zinc-400">계획을 만들 권한이 없습니다.</p>}
        </div>
      </Card>
    );
  }

  const agreed = plan.agreed;
  const locked = plan.status === "locked";
  const current = plan.stages.find((s) => s.is_current);
  const openCount = plan.open_comments;

  const stageCard = (s: PlanStage, i: number) => (
    <li key={s.stage_id} data-hl={`plan-stage-${s.stage_id}`}
      className={`rounded-xl border px-4 py-3 ${s.is_current && agreed ? "border-brand/40 bg-brand/[0.04]" : "border-line bg-ink-850"}`}>
      {editing === s.stage_id ? (
        <StageForm init={s} people={people} busy={busy} onCancel={() => setEditing("")}
          onSave={(v) => run(() => api.planUpdateStage(projectId, s.stage_id, { ...v, base }), "단계를 고쳤습니다.")} />
      ) : (
        <div className="space-y-2">
          <div className="flex flex-wrap items-start gap-2">
            <span className="num mt-0.5 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-line text-xs text-zinc-300">{s.seq}</span>
            <div className="min-w-0 flex-1">
              <div className="break-keep font-medium text-zinc-100">{s.title}</div>
              {s.goal && <div className="mt-0.5 break-keep text-sm text-zinc-400">{s.goal}</div>}
            </div>
            <span className={`chip shrink-0 border ${STATUS_TONE[s.status]}`}>{STATUS_LABEL[s.status]}</span>
          </div>
          <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-2">
            <div className="flex gap-1.5"><dt className="shrink-0 text-zinc-500">산출물</dt><dd className="min-w-0 break-keep text-zinc-300">{s.stage_deliverable || "-"}</dd></div>
            <div className="flex gap-1.5"><dt className="shrink-0 text-zinc-500">완료 기준</dt><dd className="min-w-0 break-keep text-zinc-300">{s.handoff_criteria || "-"}</dd></div>
            <div className="flex gap-1.5"><dt className="shrink-0 text-zinc-500">담당</dt><dd className="min-w-0 text-zinc-300">
              {[s.discipline_label || DISCIPLINE_LABEL[s.owner_discipline], s.owner_name || (s.owner_email ? s.owner_email.split("@")[0] : "")].filter(Boolean).join(" · ") || "정하지 않음"}</dd></div>
            <div className="flex gap-1.5"><dt className="shrink-0 text-zinc-500">마감</dt><dd className="mono text-zinc-300">{s.due_date || "-"}</dd></div>
          </dl>
          {canEdit && (
            <div className="flex flex-wrap items-center gap-1.5">
              <button className="btn-ghost px-2" disabled={busy} onClick={() => setEditing(s.stage_id)} aria-label={`${s.seq}단계 고치기`}><Pencil className="h-4 w-4" />고치기</button>
              <button className="btn-ghost px-2" disabled={busy || i === 0} aria-label={`${s.seq}단계 위로`}
                onClick={() => run(() => api.planMoveStage(projectId, s.stage_id, "up", base))}><ArrowUp className="h-4 w-4" /></button>
              <button className="btn-ghost px-2" disabled={busy || i === plan.stages.length - 1} aria-label={`${s.seq}단계 아래로`}
                onClick={() => run(() => api.planMoveStage(projectId, s.stage_id, "down", base))}><ArrowDown className="h-4 w-4" /></button>
              <button className="btn-ghost px-2" disabled={busy} aria-label={`${s.seq}단계 삭제`}
                onClick={() => { if (window.confirm(`${s.seq}단계 「${s.title}」를 계획에서 뺄까요?${locked ? " 확정된 계획이라 다음 판본 개정 협의로 열립니다." : ""}`)) run(() => api.planDeleteStage(projectId, s.stage_id, base), "단계를 뺐습니다."); }}>
                <Trash2 className="h-4 w-4" /></button>
              {agreed && (
                <select className="input ml-auto h-9 w-28 py-0 text-sm" aria-label={`${s.seq}단계 진행 상태`} value={s.status} disabled={busy}
                  onChange={(e) => run(() => api.planProgress(projectId, s.stage_id, e.target.value as PlanStageStatus))}>
                  {(Object.keys(STATUS_LABEL) as PlanStageStatus[]).map((k) => <option key={k} value={k}>{STATUS_LABEL[k]}</option>)}
                </select>
              )}
            </div>
          )}
          {(canEdit || (byStage[s.stage_id]?.length ?? 0) > 0) && (
            <div className="border-t border-line pt-2">
              <Comments items={byStage[s.stage_id] ?? []} canEdit={canEdit} myEmail={myEmail}
                placeholder={`${s.seq}단계 의견 (예: 이 단계 전에 열해석이 먼저 필요합니다)`}
                onResolve={(id, r) => run(() => api.planResolveComment(projectId, id, r))}
                onReact={(id, em) => run(() => api.planReactComment(projectId, id, em))}
                onAdd={async (t, pid) => { await run(() => api.planComment(projectId, t, s.stage_id, pid || "")); }} />
            </div>
          )}
        </div>
      )}
    </li>
  );

  return (
    <div className="space-y-5">
      <Card title="과제 계획" right={<span className="text-xs font-normal text-zinc-400">
        v{plan.version} · {plan.status_label}{locked && plan.locked_at ? ` · ${plan.locked_by_name || plan.locked_by.split("@")[0]} ${fmtAgo(plan.locked_at)} 확정` : ""}</span>}>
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
              <dt className="text-zinc-500">최종 산출물</dt>
              <dd className="break-keep text-zinc-100">{plan.final_deliverable || <span className="text-amber-300">아직 적지 않았습니다 (확정 전에 필요)</span>}
                <span className="ml-2 text-xs text-zinc-400">{plan.kind_label}</span></dd>
              <dt className="text-zinc-500">완료 기준</dt><dd className="break-keep text-zinc-300">{plan.definition_of_done || "-"}</dd>
              {plan.summary && <><dt className="text-zinc-500">흐름</dt><dd className="break-keep text-zinc-400">{plan.summary}</dd></>}
            </dl>
          )}
          <div className="flex flex-wrap items-center gap-2">
            {canEdit && editing !== "header" && <button className="btn-ghost" onClick={() => setEditing("header")}><Pencil className="h-4 w-4" />최종 산출물 · 완료 기준 고치기</button>}
            {agreed && current && canEdit && (
              <button className="btn-ghost" disabled={busy}
                onClick={() => run(() => api.planHandoff(projectId), `${current.seq}단계를 완료로 표시하고 다음 단계로 전환했습니다.`)}>
                단계 완료 · 다음 전환 ({current.seq}단계)</button>
            )}
            {canLock && !locked && (
              <button className="btn-primary ml-auto" disabled={busy || !plan.stages.length || !plan.final_deliverable.trim()}
                title={!plan.final_deliverable.trim() ? "최종 산출물을 먼저 적어 주세요" : undefined}
                onClick={() => { if (window.confirm(`이 계획을 v${plan.version}로 확정할까요? 단계 마감이 일정 · 달력에 올라가고 AI 에이전트가 이 계획을 기준으로 일합니다.`)) run(() => api.planLock(projectId, base), `계획 v${plan.version}를 확정했습니다.`); }}>
                <Lock className="h-4 w-4" />프로세스 확정 (Lock v{plan.version})</button>
            )}
          </div>
          {!locked && agreed && <p className="text-xs text-amber-300">v{plan.version} 개정 협의 중입니다. 진행 기준은 계속 이 계획이며, 다시 확정하면 판본 기록이 남습니다.</p>}
        </div>
      </Card>

      {drafting && (
        <div className="space-y-3">
          <AiPulseBanner
            title="AI가 최종 산출물 기준으로 맞춤 단계 초안을 설계하고 있습니다"
            detail={drafting.length ? `${drafting.length}개 단계 생성 완료 — 계속 정리 중…` : "과제 목표와 참고 자료를 분석하는 중입니다…"}
          />
          {drafting.length > 0 && (
            <Card title="생성 중인 맞춤 단계 미리보기">
              <ol className="space-y-1.5 px-5 py-4 text-sm text-zinc-300">
                {drafting.map((s, i) => <li key={i} className="modal-in">{i + 1}. {s.title} <span className="text-zinc-500">· {s.stage_deliverable}</span></li>)}
              </ol>
            </Card>
          )}
        </div>
      )}

      <Card title={`단계 ${plan.stages.length}개`} right={canEdit && !drafting && !agreed ? (
        <button className="btn-ghost py-1 text-xs" disabled={busy} onClick={() => { if (!plan.stages.length || window.confirm("지금 단계를 AI 초안으로 바꿀까요?")) draft(); }}>
          <Sparkles className="h-4 w-4" />{plan.stages.length ? "AI 초안 다시 만들기" : "AI 초안 만들기"}</button>) : undefined}>
        <div className="px-5 py-4">
          {plan.stages.length ? <ol className="space-y-3">{plan.stages.map(stageCard)}</ol>
            : <Empty>아직 단계가 없습니다. 「AI 초안 만들기」나 「단계 추가」로 시작하세요.</Empty>}
          {canEdit && (editing === "new" ? (
            <div className="mt-3 rounded-xl border border-line px-4 py-3">
              <StageForm init={{}} people={people} busy={busy} onCancel={() => setEditing("")}
                onSave={(v) => run(() => api.planAddStage(projectId, { ...v, base }), "단계를 더했습니다.")} />
            </div>
          ) : <button className="btn-ghost mt-3" disabled={busy || plan.stages.length >= 12} onClick={() => setEditing("new")}><Plus className="h-4 w-4" />단계 추가</button>)}
        </div>
      </Card>

      <Card title="전체 의견 · AI 재정리" right={<span className="text-xs font-normal text-zinc-400">반영 안 된 의견 {openCount}건</span>}>
        <div className="space-y-3 px-5 py-4">
          <Comments items={byStage[""] ?? []} canEdit={canEdit} myEmail={myEmail} placeholder="계획 전체에 대한 의견"
            onResolve={(id, r) => run(() => api.planResolveComment(projectId, id, r))}
            onReact={(id, em) => run(() => api.planReactComment(projectId, id, em))}
            onAdd={async (t, pid) => { await run(() => api.planComment(projectId, t, "", pid || "")); }} />
          {revisingAi && (
            <AiPulseBanner
              title="AI가 팀원 의견을 반영해 과제 계획을 재정리하고 있습니다"
              detail={instruction.trim() ? `지시 반영 중: "${instruction.trim()}"` : `열린 의견 ${openCount}건을 종합해 합리적인 단계 흐름으로 조정 중…`}
            />
          )}
          {canEdit && (
            <div className="flex flex-wrap gap-2 border-t border-line pt-3">
              <input className="input min-w-[16rem] flex-1" maxLength={600} value={instruction} onChange={(e) => setInstruction(e.target.value)}
                placeholder="AI에게 덧붙일 지시 (선택, 예: 기구 목업은 2주 안에)" aria-label="AI에게 덧붙일 지시" />
              <button className="btn-primary" disabled={busy || revisingAi || (!openCount && !instruction.trim())}
                onClick={async () => {
                  setBusy(true); setRevisingAi(true);
                  try { const r = await api.planAiRevise(projectId, instruction.trim()); onData(r); setInstruction(""); toast(r.summary, "ok"); }
                  catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); setRevisingAi(false); }
                }}><Sparkles className="h-4 w-4" />{revisingAi ? "AI 재정리 중…" : "AI에게 의견 반영해 계획 재정리"}</button>
              {locked && <p className="w-full text-xs text-zinc-400">확정된 계획이라 반영하면 v{plan.version + 1} 개정 협의로 열립니다.</p>}
            </div>
          )}
        </div>
      </Card>

      {/* Engine 3.4.0: PM → 팀원 @멘션 협업 요청 & 수락/조율 루프 */}
      <Card title="@멘션 협업 요청 · 수락 현황" icon={<AtSign className="h-4 w-4 text-brand" />}
        right={<span className="text-xs font-normal text-zinc-400">총 {collabs.length}건 · 수락 시 달력·집중 TASK 자동 등록</span>}>
        <div className="space-y-3 px-5 py-4 text-sm">
          {canEdit && (
            <div className="grid gap-2 rounded-xl border border-line bg-ink-900/60 p-3 md:grid-cols-[160px_1fr_140px_auto]">
              <OwnerSelect value={colWho} people={people} label="협조 받을 팀원" onChange={setColWho} />
              <input className="input h-9 text-sm" value={colTitle} onChange={(e) => setColTitle(e.target.value)}
                placeholder="협조 요청 내용 (예: @김민수 은사 브러시 헤드 방수 도면 검토)" />
              <input type="date" className="input h-9 text-xs" value={colDue} onChange={(e) => setColDue(e.target.value)} aria-label="협조 기한" />
              <button className="btn-primary h-9 text-xs" disabled={!colTitle.trim()} onClick={async () => {
                try {
                  await api.createCollab(projectId, { assignee_email: colWho, title: colTitle.trim(), description: colNote.trim(), due_date: colDue });
                  setColTitle(""); setColNote(""); setColDue("");
                  toast("팀원에게 @멘션 협조 요청을 보냈습니다 (수락 시 일정 자동 등록).", "ok");
                  loadCollabs();
                } catch (e: any) { toast(e.message, "err"); }
              }}><Send className="h-3.5 w-3.5" />협조 요청</button>
              <input className="input h-8 text-xs md:col-span-4" value={colNote} onChange={(e) => setColNote(e.target.value)}
                placeholder="세부 요청 배경·참고 사항 (선택)" />
            </div>
          )}
          {collabs.length === 0 ? (
            <p className="text-xs text-zinc-400">아직 등록된 @멘션 협조 요청이 없습니다. PM이 다른 팀원에게 업무 협조와 기한을 요청하면, 상대 팀원이 수락/조율 후 일정에 자동 등록됩니다.</p>
          ) : (
            <ul className="space-y-2">
              {collabs.map((c) => {
                const isAssignee = c.assignee_email.toLowerCase() === myEmail.toLowerCase();
                return (
                  <li key={c.id} className="rounded-xl border border-line bg-ink-850 px-3.5 py-2.5 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className={`rounded-full border px-2 py-0.5 text-[11px] font-semibold ${
                        c.status === "accepted" ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
                          : c.status === "discussing" ? "border-amber-500/40 bg-amber-500/15 text-amber-200"
                            : c.status === "declined" ? "border-rose-500/40 bg-rose-500/15 text-rose-300"
                              : "border-brand/40 bg-brand/15 text-[#7CEAEF]"
                      }`}>{c.status_label}</span>
                      <span className="font-semibold text-zinc-100">@{c.assignee_name}</span>
                      <span className="min-w-0 flex-1 break-keep text-zinc-200">{c.title}</span>
                      {c.due_date && <span className="mono text-xs text-zinc-400">기한 {c.due_date}</span>}
                    </div>
                    {c.description && <p className="text-xs text-zinc-400">{c.description}</p>}
                    {c.responses.length > 0 && (
                      <div className="space-y-1 border-t border-white/[0.06] pt-1.5 text-xs text-zinc-300">
                        {c.responses.map((r) => (
                          <div key={r.id}>
                            <span className="text-zinc-400">{r.actor_name}</span> ({r.action}): {r.note || "응답"}{r.proposed_due_date ? ` · 제안 기한 ${r.proposed_due_date}` : ""}
                          </div>
                        ))}
                      </div>
                    )}
                    {(isAssignee || canEdit) && (c.status === "pending" || c.status === "discussing") && (
                      <div className="flex flex-wrap gap-1.5 pt-1">
                        <button className="btn-primary py-1 text-xs" onClick={async () => {
                          try { await api.respondCollab(c.id, { action: "accept", note: "수락합니다." }); toast("협조 요청을 수락해 달력·집중 TASK에 등록했습니다.", "ok"); loadCollabs(); }
                          catch (e: any) { toast(e.message, "err"); }
                        }}><Check className="h-3.5 w-3.5" />수락 (일정 자동 등록)</button>
                        <button className="btn-ghost py-1 text-xs" onClick={async () => {
                          const note = window.prompt("조율 의견이나 희망 기한 사유를 입력하세요:", "");
                          if (!note?.trim()) return;
                          try { await api.respondCollab(c.id, { action: "discuss", note: note.trim() }); toast("조율 의견을 전달했습니다.", "ok"); loadCollabs(); }
                          catch (e: any) { toast(e.message, "err"); }
                        }}>의견·기한 조율</button>
                        <button className="btn-ghost py-1 text-xs text-rose-300" onClick={async () => {
                          const note = window.prompt("어려운 사유를 간단히 적어 주세요:", "");
                          if (note === null) return;
                          try { await api.respondCollab(c.id, { action: "decline", note: note.trim() }); toast("거절 의사를 전달했습니다.", "info"); loadCollabs(); }
                          catch (e: any) { toast(e.message, "err"); }
                        }}>어려움(거절)</button>
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </Card>

      {plan.revisions.length > 0 && (
        <Card title="확정 기록">
          <ul className="divide-y divide-line px-5 text-sm">
            {plan.revisions.map((r) => (
              <li key={r.version} className="flex items-center gap-3 py-2.5">
                <span className="num text-zinc-200">v{r.version}</span>
                <span className="text-zinc-400">{r.locked_by.split("@")[0]} · {fmtAgo(r.locked_at)}</span>
                <button className="btn-ghost ml-auto py-1 text-xs"
                  onClick={() => rev?.version === r.version ? setRev(null)
                    : api.planRevision(projectId, r.version).then((x) => setRev({ version: x.version, stages: x.plan.stages })).catch((e) => toast(e.message, "err"))}>
                  {rev?.version === r.version ? "닫기" : "단계 보기"}</button>
              </li>
            ))}
          </ul>
          {rev && (
            <ol className="space-y-1 border-t border-line px-5 py-3 text-sm text-zinc-300">
              {rev.stages.map((s, i) => <li key={i}>{i + 1}. {s.title} <span className="text-zinc-500">· {s.stage_deliverable || "-"} · {s.due_date || "마감 없음"}</span></li>)}
            </ol>
          )}
        </Card>
      )}
    </div>
  );
}

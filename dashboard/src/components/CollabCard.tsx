// Platform 3.5.0 · @멘션 협조 요청 카드 (내 업무 데스크 · 과제 계획 탭 공용)
// 흐름: PM(요청자)이 요청 → 받는 사람이 수락 · 기한/방식 조율 제안 · 어려움 → 요청자가 조율안에 동의하거나 다시 제안 → 합의되면
// 받는 사람의 일정(달력)과 할 일(내 업무 데스크)에 자동으로 올라간다. 누가 무엇을 할 수 있는지는 서버가 다시 판정한다.
// 브라우저 입력 창 대신 카드 안에서 기한 · 의견을 적는다.
import { useState } from "react";
import { Check, MessageSquare, X } from "lucide-react";
import { api, fmtAgo, type CollabAction, type CollabRequest } from "../api/client";

type Tone = "info" | "ok" | "err";

const STATUS_TONE: Record<string, string> = {
  pending: "border-brand/40 bg-brand/15 text-brand-ink",
  discussing: "border-amber-500/40 bg-amber-500/15 text-amber-200",
  accepted: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
  declined: "border-rose-500/40 bg-rose-500/15 text-rose-300",
  cancelled: "border-white/15 bg-white/[0.04] text-zinc-400",
  done: "border-emerald-500/30 bg-emerald-500/10 text-emerald-200",
};
export const COLLAB_ACTION_LABEL: Record<string, string> = {
  request: "요청", accept: "수락", propose: "조율 제안", discuss: "조율 제안", decline: "어려움", agree: "조율안 동의",
  counter: "다시 제안", cancel: "요청 취소", done: "완료", comment: "의견",
};

type Form = "" | "propose" | "counter" | "decline" | "comment";
const FORM_META: Record<Exclude<Form, "">, { title: string; date: boolean; placeholder: string; submit: string; needNote: boolean }> = {
  propose: { title: "기한 · 방식 조율 제안", date: true, placeholder: "예: 시제품 도착이 12/22라 그 뒤 3일이면 가능합니다", submit: "조율 제안 보내기", needNote: false },
  counter: { title: "다시 제안", date: true, placeholder: "예: 보고가 12/24라 12/23까지는 꼭 필요합니다", submit: "다시 제안 보내기", needNote: false },
  decline: { title: "어려운 사유", date: false, placeholder: "예: 이번 주는 양산 이슈 대응으로 시간이 없습니다", submit: "어렵다고 알리기", needNote: false },
  comment: { title: "의견 남기기", date: false, placeholder: "진행 상황 · 질문 · 참고 사항", submit: "의견 남기기", needNote: true },
};

export default function CollabCard({ c, me, isLead = false, isPm = false, showProject = false, onChanged, onOpenProject, toast }: {
  c: CollabRequest;
  /** 내 이메일 (소문자) */
  me: string;
  isLead?: boolean;
  isPm?: boolean;
  showProject?: boolean;
  onChanged: (c: CollabRequest) => void;
  onOpenProject?: () => void;
  toast: (t: string, tone?: Tone) => void;
}) {
  const [form, setForm] = useState<Form>("");
  const [date, setDate] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const my = (me || "").toLowerCase();
  const isAssignee = c.assignee_email.toLowerCase() === my;
  const isRequesterSide = c.requester_email.toLowerCase() === my || isLead || isPm;
  const participant = isAssignee || isRequesterSide;
  const waitingName = c.waiting_on
    ? (c.waiting_on.toLowerCase() === c.assignee_email.toLowerCase() ? c.assignee_name : c.requester_name) : "";
  const myTurn = (!!c.waiting_on && c.waiting_on.toLowerCase() === my)
    || (c.waiting_role === "requester" && isRequesterSide && !isAssignee);
  const lastProposal = [...c.responses].reverse().find((r) => (r.action === "propose" || r.action === "discuss") && r.proposed_due_date);

  const respond = async (action: CollabAction, extra: { note?: string; proposed_due_date?: string } = {}, ok = "") => {
    setBusy(true);
    try {
      const r = await api.respondCollab(c.id, { action, ...extra });
      onChanged(r);
      setForm(""); setNote(""); setDate("");
      toast(ok || `${COLLAB_ACTION_LABEL[action]}: ${r.status_label}`, "ok");
    } catch (e: any) {
      toast(e.message, "err");
    } finally {
      setBusy(false);
    }
  };

  const submitForm = () => {
    if (!form) return;
    const m = FORM_META[form];
    if (m.needNote && !note.trim()) return;
    if (form === "propose" || form === "counter") {
      if (!date && !note.trim()) { toast("바꾸고 싶은 기한이나 의견을 적어 주세요.", "err"); return; }
      respond(form, { note: note.trim(), proposed_due_date: date }, form === "propose" ? "조율 제안을 보냈습니다. 요청자가 동의하면 일정에 올라갑니다." : "다시 제안했습니다. 받는 사람이 수락하면 일정에 올라갑니다.");
    } else if (form === "decline") {
      respond("decline", { note: note.trim() }, "어렵다고 알렸습니다.");
    } else {
      respond("comment", { note: note.trim() }, "의견을 남겼습니다.");
    }
  };

  return (
    <li data-hl={`collab-${c.id}`} className={`space-y-1.5 rounded-xl border px-3.5 py-2.5 text-sm ${myTurn ? "border-brand/45 bg-brand/[0.04]" : "border-line bg-ink-850"}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className={`rounded-full border px-2 py-0.5 text-meta font-semibold ${STATUS_TONE[c.status] ?? STATUS_TONE.pending}`}>{c.status_label}</span>
        {showProject && (onOpenProject
          ? <button type="button" className="text-xs text-zinc-400 hover:text-zinc-100 hover:underline" onClick={onOpenProject}>{c.project_name}</button>
          : <span className="text-xs text-zinc-400">{c.project_name}</span>)}
        <span className="text-xs text-zinc-400">{c.requester_name} → <b className="font-semibold text-zinc-200">@{c.assignee_name}</b></span>
        {c.due_date && <span className="ml-auto font-mono text-xs text-zinc-300">기한 {c.due_date}</span>}
      </div>
      <p className="break-keep font-semibold text-zinc-100">{c.title}</p>
      {c.description && <p className="break-keep text-xs text-zinc-400">{c.description}</p>}
      {waitingName && ["pending", "discussing"].includes(c.status) && (
        <p className={`text-xs ${myTurn ? "font-semibold text-brand-ink" : "text-zinc-400"}`}>
          {myTurn ? "내 차례입니다 — 아래에서 답해 주세요." : `${waitingName}님의 답을 기다리는 중`}
          {c.status === "discussing" && lastProposal ? ` · 조율 제안 기한 ${lastProposal.proposed_due_date}` : ""}
        </p>
      )}
      {c.responses.length > 1 && (
        <ol className="space-y-0.5 border-t border-white/[0.06] pt-1.5 text-xs text-zinc-400">
          {c.responses.slice(-4).map((r) => (
            <li key={r.id} className="break-keep">
              <span className="text-zinc-300">{r.actor_name}</span> · {COLLAB_ACTION_LABEL[r.action] ?? r.action}
              {r.proposed_due_date ? ` · 기한 ${r.proposed_due_date}` : ""}{r.note ? ` — ${r.note}` : ""}
              <span className="ml-1 text-zinc-500">{fmtAgo(r.created_at)}</span>
            </li>
          ))}
        </ol>
      )}

      {form ? (
        <div className="space-y-1.5 rounded-lg border border-white/[0.08] bg-ink-900/60 p-2.5">
          <div className="text-xs font-medium text-zinc-300">{FORM_META[form].title}</div>
          <div className="flex flex-wrap gap-1.5">
            {FORM_META[form].date && (
              <input type="date" className="input h-9 w-40 text-xs" value={date} onChange={(e) => setDate(e.target.value)} aria-label="제안 기한" />
            )}
            <input className="input h-9 min-w-[12rem] flex-1 text-xs" value={note} autoFocus maxLength={800}
              placeholder={FORM_META[form].placeholder} aria-label={FORM_META[form].title}
              onChange={(e) => setNote(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) submitForm(); if (e.key === "Escape") setForm(""); }} />
          </div>
          <div className="flex gap-1.5">
            <button type="button" className="btn-primary py-1 text-xs" disabled={busy} onClick={submitForm}>{FORM_META[form].submit}</button>
            <button type="button" className="btn-ghost py-1 text-xs" onClick={() => setForm("")}><X className="h-3.5 w-3.5" />닫기</button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap gap-1.5 pt-0.5">
          {isAssignee && (c.status === "pending" || c.status === "discussing") && (
            <>
              <button type="button" className="btn-primary py-1 text-xs" disabled={busy}
                onClick={() => respond("accept", { note: "수락합니다." }, "수락했습니다. 내 일정과 할 일에 올렸습니다.")}>
                <Check className="h-3.5 w-3.5" />수락 (일정 · 할 일 등록)</button>
              <button type="button" className="btn-ghost py-1 text-xs" onClick={() => { setForm("propose"); setDate(c.due_date || ""); }}>기한 · 방식 조율</button>
              <button type="button" className="btn-ghost py-1 text-xs text-rose-300" onClick={() => setForm("decline")}>어려움</button>
            </>
          )}
          {isAssignee && c.status === "accepted" && (
            <>
              <button type="button" className="btn-primary py-1 text-xs" disabled={busy}
                onClick={() => respond("done", { note: "완료했습니다." }, "완료로 표시했습니다. 요청자에게 알렸습니다.")}>
                <Check className="h-3.5 w-3.5" />완료</button>
              <button type="button" className="btn-ghost py-1 text-xs" onClick={() => { setForm("propose"); setDate(c.due_date || ""); }}>기한 다시 조율</button>
            </>
          )}
          {isRequesterSide && !isAssignee && c.status === "discussing" && (
            <>
              <button type="button" className="btn-primary py-1 text-xs" disabled={busy}
                onClick={() => respond("agree", { note: "조율안에 동의합니다." }, "조율안에 동의했습니다. 받는 사람 일정에 올렸습니다.")}>
                <Check className="h-3.5 w-3.5" />조율안 동의{lastProposal ? ` (${lastProposal.proposed_due_date})` : ""}</button>
              <button type="button" className="btn-ghost py-1 text-xs" onClick={() => { setForm("counter"); setDate(c.due_date || ""); }}>다시 제안</button>
            </>
          )}
          {isRequesterSide && !isAssignee && ["pending", "discussing", "accepted"].includes(c.status) && (
            <button type="button" className="btn-ghost py-1 text-xs text-zinc-400" disabled={busy}
              onClick={() => { if (window.confirm(`「${c.title}」 협조 요청을 취소할까요? 일정에 올라간 항목도 내려갑니다.`)) respond("cancel", {}, "협조 요청을 취소했습니다."); }}>
              요청 취소</button>
          )}
          {participant && (
            <button type="button" className="btn-ghost py-1 text-xs" onClick={() => setForm("comment")}><MessageSquare className="h-3.5 w-3.5" />의견</button>
          )}
        </div>
      )}
    </li>
  );
}

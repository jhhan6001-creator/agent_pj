// Platform 3.5.0 · @멘션 협조 요청 카드 (내 업무 데스크 · 과제 계획 탭 공용)
// 흐름: PM(요청자)이 요청 → 받는 사람이 수락 · 기한/방식 조율 제안 · 어려움 → 요청자가 조율안에 동의하거나 다시 제안 → 합의되면
// 받는 사람의 일정(달력)과 할 일(내 업무 데스크)에 자동으로 올라간다. 누가 무엇을 할 수 있는지는 서버가 다시 판정한다.
// 4.20.0: 합의한 기한 · 제안 중인 기한 · 지금 답할 사람 · 일정 반영 상태는 서버 값을 그대로 보여 준다. 일정에 못 올렸으면
//  「일정 반영 대기」로 두고 다시 등록할 수 있다. 같은 조작은 한 번만 저장되고, 보는 사이 내용이 바뀌었으면 덮어쓰지 않는다.
// 브라우저 입력 창 대신 카드 안에서 기한 · 의견을 적는다.
import { useRef, useState } from "react";
import { Check, X } from "lucide-react";
import { IconMeeting, IconNext } from "./icons/AxIcons";
import { api, fmtDay, fmtAgo, type CollabAction, type CollabRequest } from "../api/client";
import type { MarkShape } from "./Glyphs";
import { PersonTag } from "./People";
import { Word, type WordTone } from "./ui";
import { ask } from "../lib/ask";

type Tone = "info" | "ok" | "err";

const STATUS_TONE: Record<string, [WordTone, MarkShape]> = {
  pending: ["accent", "idle"], discussing: ["warn", "warn"], accepted: ["accent", "ok"], declined: ["danger", "stop"],
  cancelled: ["muted", "idle"], done: ["muted", "ok"],
};
export const COLLAB_ACTION_LABEL: Record<string, string> = {
  request: "요청", accept: "수락", propose: "조율 제안", discuss: "조율 제안", decline: "어려움", agree: "조율안 동의",
  counter: "다시 제안", cancel: "요청 취소", done: "완료", comment: "의견",
};

const newId = () => (typeof crypto.randomUUID === "function" ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`);

type Form = "" | "propose" | "counter" | "decline" | "comment";
const FORM_META: Record<Exclude<Form, "">, { title: string; date: boolean; placeholder: string; submit: string; needNote: boolean }> = {
  propose: { title: "기한 · 방식 조율 제안", date: true, placeholder: "예: 시제품 도착이 12/22라 그 뒤 3일이면 가능합니다", submit: "조율 제안 보내기", needNote: false },
  counter: { title: "다시 제안", date: true, placeholder: "예: 보고가 12/24라 12/23까지는 꼭 필요합니다", submit: "다시 제안 보내기", needNote: false },
  decline: { title: "어려운 사유", date: false, placeholder: "예: 이번 주는 양산 이슈 대응으로 시간이 없습니다", submit: "어렵다고 알리기", needNote: false },
  comment: { title: "의견 남기기", date: false, placeholder: "진행 상황 · 질문 · 참고 사항", submit: "의견 남기기", needNote: true },
};

export default function CollabCard({ c, me, isLead = false, isPm = false, showProject = false, row = false, trail = false, quiet = false, onChanged, onOpenProject, toast }: {
  c: CollabRequest;
  /** 4.14.0: 패널 안 행(테두리 상자 없음, 데스크 10.1) */
  row?: boolean;
  /** 4.30.0: 「지금 할 일」의 길 위에 놓인 줄(광점 · 점은 instruments.css 8절) */
  trail?: boolean;
  /** 4.19.0: 「지금 할 일」의 첫 행이 아니면 채운 단추를 쓰지 않는다 */
  quiet?: boolean;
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
  const main = quiet ? "btn-ghost" : "btn-primary";
  const my = (me || "").toLowerCase();
  const isAssignee = c.assignee_email.toLowerCase() === my;
  const isRequesterSide = c.requester_email.toLowerCase() === my || isLead || isPm;
  const participant = isAssignee || isRequesterSide;
  const waitingName = c.waiting_name || "";
  const attempt = useRef({ key: "", id: "" }); // 전송이 끊겨 다시 눌러도 같은 조작이면 같은 번호를 쓴다
  const myTurn = (!!c.waiting_on && c.waiting_on.toLowerCase() === my)
    || (c.waiting_role === "requester" && isRequesterSide && !isAssignee);
  const confirmed = c.confirmed_due || "";
  const proposed = c.proposed_due_date || "";
  const unscheduled = c.schedule_state === "pending" && c.status !== "pending" && c.status !== "discussing";

  const respond = async (action: CollabAction, extra: { note?: string; proposed_due_date?: string } = {}, ok = "") => {
    const key = JSON.stringify([c.id, c.version, action, extra]);
    if (attempt.current.key !== key) attempt.current = { key, id: newId() };
    setBusy(true);
    try {
      const r = await api.respondCollab(c.id, { action, ...extra, request_id: attempt.current.id, expected_version: c.version });
      attempt.current = { key: "", id: "" };
      onChanged(r);
      setForm(""); setNote(""); setDate("");
      // 일정 등록까지 확인된 때만 「올렸습니다」라고 알린다
      if (r.schedule_state === "pending") toast(`${ok || r.status_label} 일정에는 아직 올리지 못했습니다. 「일정 다시 등록」을 눌러 주세요.`, "info");
      else toast(`${ok || `${COLLAB_ACTION_LABEL[action]}: ${r.status_label}`}${["accept", "agree"].includes(action) && r.schedule_state === "synced" ? " 받는 사람 일정에 올렸습니다." : ""}`, "ok");
    } catch (e: any) {
      toast(e.message, "err");
      if (e.status === 409) {
        const latest = (await api.projectCollabs(c.project_id).catch(() => null))?.items.find((x) => x.id === c.id);
        if (latest) onChanged(latest); // 적던 글은 그대로 두고 카드만 새 내용으로 바꾼다
      }
    } finally {
      setBusy(false);
    }
  };

  const reschedule = async () => {
    setBusy(true);
    try { onChanged(await api.retryCollabSchedule(c.id)); toast("합의한 기한을 일정에 올렸습니다.", "ok"); }
    catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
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

  const [tone, shape] = STATUS_TONE[c.status] ?? STATUS_TONE.pending;
  const body = (
    <>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
        <Word tone={tone} shape={trail ? undefined : shape}>{c.status_label}</Word>
        {showProject && (onOpenProject
          ? <button type="button" className="text-xs text-fg-muted hover:text-fg-strong hover:underline" onClick={onOpenProject}>{c.project_name}</button>
          : <span className="text-xs text-fg-muted">{c.project_name}</span>)}
        <span className="inline-flex min-w-0 items-center gap-1.5 text-xs text-fg-secondary">
          <PersonTag email={c.requester_email} name={c.requester_name} /><IconNext className="h-3.5 w-3.5 shrink-0 text-fg-subtle" title="받는 사람" />
          <PersonTag email={c.assignee_email} name={c.assignee_name} className="font-semibold text-fg" /></span>
        {(confirmed || c.due_date) && <span className="num ml-auto text-xs text-fg-secondary">{confirmed ? `확정 기한 ${fmtDay(confirmed)}` : `요청 기한 ${fmtDay(c.due_date)}`}</span>}
      </div>
      <p className={`break-keep ${trail ? "trail-title" : "font-semibold text-fg-strong"}`}>{c.title}</p>
      {c.description && <p className="break-keep text-xs text-fg-muted">{c.description}</p>}
      {waitingName && (
        <p className={`break-keep text-xs ${myTurn ? "font-semibold text-accent" : "text-fg-secondary"}`} data-collab-turn>
          {c.waiting_on && c.waiting_on.toLowerCase() === me.toLowerCase() ? "내가 답할 차례입니다" : `${c.turn_text}${myTurn ? " · 내가 대신 답할 수 있습니다" : ""}`}
        </p>
      )}
      {c.calendar_due && <p className="break-keep text-xs text-warn">달력에는 {fmtDay(c.calendar_due)}로 옮겨져 있습니다. 합의한 기한은 {confirmed ? fmtDay(confirmed) : "없음"} 그대로입니다.</p>}
      {unscheduled && (
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="chip" data-tone="warn">일정 반영 대기</span>
          <span className="break-keep text-fg-secondary">합의한 내용은 저장했고 일정에는 아직 올리지 못했습니다.</span>
          {participant && <button type="button" className="btn-ghost py-1 text-xs" disabled={busy} onClick={reschedule}>일정 다시 등록</button>}
        </div>
      )}
      {c.status === "done" && <p className="text-xs text-fg-muted">맡은 일을 마쳤다는 표시입니다. 산출물 승인은 따로 진행합니다.</p>}
      {c.responses.length > 1 && (
        <ol className="space-y-0.5 border-t border-line pt-1.5 text-xs text-fg-muted">
          {c.responses.slice(-4).map((r) => (
            <li key={r.id} className="break-keep">
              <PersonTag email={r.actor_email} name={r.actor_name} className="text-fg-secondary" /> · {COLLAB_ACTION_LABEL[r.action] ?? r.action}
              {r.proposed_due_date ? ` · 기한 ${fmtDay(r.proposed_due_date)}` : ""}{r.note ? ` · ${r.note}` : ""}
              <span className="ml-1 text-fg-subtle">{fmtAgo(r.created_at)}</span>
            </li>
          ))}
        </ol>
      )}

      {form ? (
        <div className="space-y-1.5 rounded-lg border border-line bg-surface/60 p-2.5">
          <div className="text-xs font-medium text-fg-secondary">{FORM_META[form].title}</div>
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
              <button type="button" className={`${main} py-1 text-xs`} disabled={busy}
                onClick={() => respond("accept", { note: "수락합니다." }, "수락했습니다.")}>
                <Check className="h-3.5 w-3.5" />수락 (일정 · 할 일 등록)</button>
              <button type="button" className="btn-ghost py-1 text-xs" onClick={() => { setForm("propose"); setDate(c.due_date || ""); }}>기한 · 방식 조율</button>
              <button type="button" className="btn-ghost py-1 text-xs text-danger" onClick={() => setForm("decline")}>어려움</button>
            </>
          )}
          {isAssignee && c.status === "accepted" && (
            <>
              <button type="button" className={`${main} py-1 text-xs`} disabled={busy}
                onClick={() => respond("done", { note: "완료했습니다." }, "완료로 표시했습니다. 요청자에게 알렸습니다.")}>
                <Check className="h-3.5 w-3.5" />완료</button>
              <button type="button" className="btn-ghost py-1 text-xs" onClick={() => { setForm("propose"); setDate(c.due_date || ""); }}>기한 다시 조율</button>
            </>
          )}
          {isRequesterSide && !isAssignee && c.status === "discussing" && (
            <>
              <button type="button" className={`${main} py-1 text-xs`} disabled={busy}
                onClick={() => respond("agree", { note: "조율안에 동의합니다." }, "조율안에 동의했습니다.")}>
                <Check className="h-3.5 w-3.5" />조율안 동의{proposed ? ` (${proposed})` : ""}</button>
              <button type="button" className="btn-ghost py-1 text-xs" onClick={() => { setForm("counter"); setDate(c.due_date || ""); }}>다시 제안</button>
            </>
          )}
          {isRequesterSide && !isAssignee && ["pending", "discussing", "accepted"].includes(c.status) && (
            <button type="button" className="btn-ghost py-1 text-xs text-fg-muted" disabled={busy}
              onClick={async () => { if (await ask({ title: `「${c.title}」 협조 요청을 취소할까요?`, body: "받는 사람 일정에 올라간 항목도 함께 내려갑니다.", ok: "요청 취소", no: "그대로 두기", danger: true })) respond("cancel", {}, "협조 요청을 취소했습니다."); }}>
              요청 취소</button>
          )}
          {participant && (
            <button type="button" className="btn-ghost py-1 text-xs" onClick={() => setForm("comment")}><IconMeeting className="h-3.5 w-3.5" />의견</button>
          )}
        </div>
      )}
    </>
  );
  if (trail) {
    return (
      <li data-hl={`collab-${c.id}`} data-flip={`collab:${c.id}`} data-lead={!quiet || undefined} className="stop text-sm">
        <span className="trail-dot" data-tone={tone} aria-hidden />
        <div className="trail-row space-y-1.5">{body}</div>
      </li>
    );
  }
  return (
    <li data-hl={`collab-${c.id}`} className={row ? "space-y-1.5 py-3 text-sm" : `space-y-1.5 rounded-xl border px-3.5 py-2.5 text-sm ${myTurn ? "border-accent-line/45 bg-accent-softer" : "border-line bg-surface"}`}>
      {body}
    </li>
  );
}

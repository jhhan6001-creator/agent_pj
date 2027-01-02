// Platform 3.5.0 · @멘션 협조 요청 카드 (내 업무 데스크 · 과제 계획 탭 공용)
// 흐름: PM(요청자)이 요청 → 받는 사람이 수락 · 기한/방식 조율 제안 · 어려움 → 요청자가 조율안에 동의하거나 다시 제안 → 합의되면
// 받는 사람의 일정(달력)과 할 일(내 업무 데스크)에 자동으로 올라간다. 누가 무엇을 할 수 있는지는 서버가 다시 판정한다.
// 4.20.0: 합의한 기한 · 제안 중인 기한 · 지금 답할 사람 · 일정 반영 상태는 서버 값을 그대로 보여 준다. 일정에 못 올렸으면
//  「일정 반영 대기」로 두고 다시 등록할 수 있다. 같은 조작은 한 번만 저장되고, 보는 사이 내용이 바뀌었으면 덮어쓰지 않는다.
// 브라우저 입력 창 대신 카드 안에서 기한 · 의견을 적는다.
// 4.73.0 (COL-01): 늦게 보낸 조작이 막히면 먼저 확정된 상태와 내가 고른 조작을 나란히 보이고 다시 고르게 한다.
//  설계함에서 만든 요청은 대상 두 판본 · 자리를 보이고, 완료는 그 조합에 한정한다(새 판본은 따로 요청).
import { useRef, useState } from "react";
import { Check } from "lucide-react";
import { IconComment, IconNext } from "./icons/AxIcons";
import { api, ApiError, fmtDay, fmtAgo, type CollabAction, type CollabConflictDetail, type CollabRequest } from "../api/client";
import type { MarkShape } from "./Glyphs";
import { PersonTag } from "./People";
import { Disclosure } from "./motion";
import { Word, type WordTone } from "./ui";
import { ask } from "../lib/ask";
import { tie } from "../lib/text";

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

export default function CollabCard({ c, me, isLead = false, isPm = false, showProject = false, trail = false, quiet = false, onChanged, onOpenProject, toast }: {
  c: CollabRequest;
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
  /** 4.73.0: 먼저 확정된 상태에 막힌 내 조작 (저장되지 않음) */
  const [late, setLate] = useState<{ before: string; attempted: CollabConflictDetail["attempted"] } | null>(null);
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
      setLate(null);
      onChanged(r);
      setForm(""); setNote(""); setDate("");
      // 일정 등록까지 확인된 때만 「올렸습니다」라고 알린다
      if (r.schedule_state === "pending") toast(`${ok || r.status_label} 일정에는 아직 올리지 못했습니다. 「일정 다시 등록」을 눌러 주세요.`, "info");
      else toast(`${ok || `${COLLAB_ACTION_LABEL[action]}: ${r.status_label}`}${["accept", "agree"].includes(action) && r.schedule_state === "synced" ? " 받는 사람 일정에 올렸습니다." : ""}`, "ok");
    } catch (e: any) {
      toast(e.message, "err");
      if (e.status === 409) {
        const d = e instanceof ApiError && e.detail && typeof e.detail === "object" && e.detail.code === "collab_conflict" ? e.detail as CollabConflictDetail : null;
        const before = `${c.status_label}${confirmed ? ` · 확정 기한 ${fmtDay(confirmed)}` : ""}`;
        if (d?.attempted) setLate({ before, attempted: d.attempted });
        const latest = d?.current ?? (await api.projectCollabs(c.project_id).catch(() => null))?.items.find((x) => x.id === c.id);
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
  const due = confirmed ? `확정 기한 ${fmtDay(confirmed)}` : proposed && c.status === "discussing" ? `요청 ${fmtDay(c.due_date)} · 제안 ${fmtDay(proposed)}` : c.due_date ? `요청 기한 ${fmtDay(c.due_date)}` : "";
  const open = (f: Form) => { setForm(f); if (f === "propose" || f === "counter") setDate(proposed || c.due_date || ""); };
  const last = c.responses[c.responses.length - 1], older = c.responses.slice(0, -1);
  const answer = (r: CollabRequest["responses"][number]) => (
    <li key={r.id}>
      <b>{r.actor_name || r.actor_email.split("@")[0]}</b> {COLLAB_ACTION_LABEL[r.action] ?? r.action}{r.proposed_due_date ? ` ${fmtDay(r.proposed_due_date)}` : ""} <span>{fmtAgo(r.created_at)}</span>
      {r.note && <p>{r.note}</p>}
    </li>
  );
  const body = (
    <>
      <div className="collab-top">
        <Word tone={tone} shape={trail ? undefined : shape}>{c.status_label}</Word>
        {showProject && (onOpenProject
          ? <button type="button" className="min-h-6 hover:text-fg-strong hover:underline" onClick={onOpenProject}>{c.project_name}</button>
          : <span>{c.project_name}</span>)}
        {due && <span className="num ml-auto">{due}</span>}
      </div>
      <p className="trail-title break-keep">{c.title}</p>
      <div className="collab-who">
        <span><PersonTag email={c.requester_email} name={c.requester_name} /><IconNext className="h-3.5 w-3.5 shrink-0 text-fg-subtle" title="받는 사람" /><PersonTag email={c.assignee_email} name={c.assignee_name} /></span>
        {waitingName && <b data-mine={myTurn || undefined}>
          {c.waiting_on && c.waiting_on.toLowerCase() === me.toLowerCase() ? "내가 답할 차례입니다" : `${c.turn_text}${myTurn ? " · 내가 대신 답할 수 있습니다" : ""}`}</b>}
      </div>
      {c.description && <p className="collab-note">{tie(c.description)}</p>}
      {c.target && (
        <p className="collab-note collab-target">
          <span>대상 {c.target.text}</span>
          {c.target.path && <a className="hover:text-fg-strong hover:underline" href={c.target.path}>공유한 시점 열기</a>}
          {c.target.newer.length > 0 && c.status !== "done" && <Word tone="warn" shape="warn">{c.target.newer.map((n) => `${n.kind_label} ${n.revision}`).join(" · ")} 새 판본 있음</Word>}
        </p>
      )}
      {late && (
        <p className="collab-note collab-late" role="status">
          <Word tone="warn" shape="warn">저장하지 않음</Word>
          내가 고른 「{late.attempted.action_label}{late.attempted.proposed_due_date ? ` ${fmtDay(late.attempted.proposed_due_date)}` : ""}」보다 다른 사람의 답이 먼저 확정됐습니다.
          {" "}이전 {late.before} → 지금 {c.status_label}{confirmed ? ` · 확정 기한 ${fmtDay(confirmed)}` : ""}. 바뀐 상태에서 다시 골라 주세요.
          <button type="button" className="btn-quiet" onClick={() => setLate(null)}>확인</button>
        </p>
      )}
      {c.calendar_due && <p className="collab-note text-warn">달력에는 {fmtDay(c.calendar_due)}로 옮겨져 있습니다. 합의한 기한은 {confirmed ? fmtDay(confirmed) : "없음"} 그대로입니다.</p>}
      {unscheduled && <p className="collab-note"><Word tone="warn" shape="warn">일정 반영 대기</Word> 합의한 내용은 저장했고 일정에는 아직 올리지 못했습니다.</p>}
      {c.status === "done" && <p className="collab-note">맡은 일을 마쳤다는 표시입니다. 산출물 승인은 따로 진행합니다.{c.target?.scope_text ? ` ${c.target.scope_text}` : ""}</p>}
      {older.length > 0 && last && <ul className="collab-log">{answer(last)}</ul>}
      {older.length > 1 && <Disclosure className="text-t5 text-fg-muted" summary={<span>지난 답 <span className="num">{older.length}</span>건</span>}><ul className="collab-log">{[...older].reverse().map(answer)}</ul></Disclosure>}

      {form ? (
        <div className="collab-form">
          <span className="label">{FORM_META[form].title}</span>
          {FORM_META[form].date && <input type="date" className="input" value={date} onChange={(e) => setDate(e.target.value)} aria-label="제안 기한" />}
          <input className="input" value={note} autoFocus maxLength={800} placeholder={FORM_META[form].placeholder} aria-label={FORM_META[form].title}
            onChange={(e) => setNote(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) submitForm(); if (e.key === "Escape") setForm(""); }} />
          <div className="plan-form-end">
            <button type="button" className="btn-quiet" onClick={() => setForm("")}>닫기</button>
            <button type="button" className={main} disabled={busy} onClick={submitForm}>{FORM_META[form].submit}</button>
          </div>
        </div>
      ) : (
        <div className="collab-acts">
          {unscheduled && participant && <button type="button" className={main} disabled={busy} onClick={reschedule}>일정 다시 등록</button>}
          {isAssignee && (c.status === "pending" || c.status === "discussing") && (
            <>
              <button type="button" className={main} disabled={busy} title="수락하면 내 일정과 할 일에 올라갑니다"
                onClick={() => respond("accept", { note: "수락합니다." }, "수락했습니다.")}><Check className="h-4 w-4" />수락</button>
              <button type="button" className="btn-ghost" onClick={() => open("propose")}>기한 · 방식 조율</button>
              <button type="button" className="btn-quiet" onClick={() => open("decline")}>어려움</button>
            </>
          )}
          {isAssignee && c.status === "accepted" && (
            <>
              <button type="button" className={unscheduled ? "btn-ghost" : main} disabled={busy}
                title={c.target ? `${c.target.text} 기준으로만 완료됩니다` : undefined}
                onClick={() => respond("done", { note: "완료했습니다." }, c.target ? `${c.target.text} 기준으로 완료했습니다. 요청자에게 알렸습니다.` : "완료로 표시했습니다. 요청자에게 알렸습니다.")}><Check className="h-4 w-4" />{c.target ? `${c.target.text} 기준 완료` : "완료"}</button>
              <button type="button" className="btn-quiet" onClick={() => open("propose")}>기한 다시 조율</button>
            </>
          )}
          {isRequesterSide && !isAssignee && c.status === "discussing" && (
            <>
              <button type="button" className={main} disabled={busy}
                onClick={() => respond("agree", { note: "조율안에 동의합니다." }, "조율안에 동의했습니다.")}><Check className="h-4 w-4" />조율안 동의{proposed ? ` (${fmtDay(proposed)})` : ""}</button>
              <button type="button" className="btn-ghost" onClick={() => open("counter")}>다시 제안</button>
            </>
          )}
          {participant && <button type="button" className="btn-quiet" onClick={() => open("comment")}><IconComment className="h-4 w-4" />의견</button>}
          {isRequesterSide && !isAssignee && ["pending", "discussing", "accepted"].includes(c.status) && (
            <button type="button" className="btn-quiet" disabled={busy}
              onClick={async () => { if (await ask({ title: `「${c.title}」 협조 요청을 취소할까요?`, body: "받는 사람 일정에 올라간 항목도 함께 내려갑니다.", ok: "요청 취소", no: "그대로 두기", danger: true })) respond("cancel", {}, "협조 요청을 취소했습니다."); }}>
              요청 취소</button>
          )}
        </div>
      )}
    </>
  );
  if (trail) {
    return (
      <li data-hl={`collab-${c.id}`} data-flip={`collab:${c.id}`} data-lead={!quiet || undefined} className="stop">
        <span className="trail-dot" data-tone={tone} aria-hidden />
        <div className="trail-row collab">{body}</div>
      </li>
    );
  }
  return <li data-hl={`collab-${c.id}`} className="collab py-3">{body}</li>;
}

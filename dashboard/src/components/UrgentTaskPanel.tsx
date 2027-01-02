// Engine 2.7 / Platform 1.18 · `#긴급업무` 업무 분배 · 취합 · Slack ↔ 대시보드 양방향 실시간 패널
//  - Slack `#긴급업무` 채널(또는 `@봇 긴급업무:`)에 올린 지시와 대시보드 · 모바일에서 등록한 업무를 한곳에서 관리한다
//  - 할 일을 체크하면 Slack 스레드 카드(`chat.update`)와 이 화면이 함께 바뀐다. 스레드에 올라온 파일은 자동으로 모인다
// 4.30.0 (ADR 050): 산출물 보관함과 같은 「색인 + 읽는 칸」. 왼쪽은 기한 순서로 늘어선 일, 오른쪽은 고른 일 하나(기한 · 남은 일 → 할 일 → 자료 → 요약).
//  - 눈금 하나 = 할 일 하나. 체크하면 누른 자리에서 바로 바뀌고, 서버가 거절하면 되돌아간다
//  - 다 끝난 일은 다른 일을 고를 때까지 그 자리에 남는다(요약 · 메일까지 이어서 하도록)
//  - 4.47.0 (모바일 UI/UX 검토 1단계): 휴대폰에서 내게 맡겨진 할 일이 남은 줄은 오른쪽으로 밀어 그 할 일 하나를 끝낸다.
//    시트를 열지 않고 눈금만 바로 찬다. 되돌리려면 줄을 열어 같은 할 일을 다시 누른다
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { Check, Paperclip, Plus, Trash2 } from "lucide-react";
import { api, dayWord, fmtDay, fmtTime, type UrgentAiRec, type UrgentParsed, type UrgentTask, type UrgentTaskItem } from "../api/client";
import { useIsMobile, useMedia } from "../hooks/useIsMobile";
import { copyText } from "../lib/clipboard";
import { askCopilot, flashHighlight, useHighlighted } from "../lib/copilotBus";
import { useFlip } from "../lib/flip";
import { revealElement } from "../lib/motion";
import { bands, digestText, waitingText, withItem } from "../lib/urgent";
import ActionButton from "./ActionButton";
import { useArmed } from "../hooks/useArmed";
import AdaptiveInspector from "./AdaptiveInspector";
import { IconCopy, IconDigest, IconMail, IconOpen } from "./icons/AxIcons";
import LoadState, { NotFresh } from "./LoadState";
import Markdown from "./Markdown";
import MailDraftModal, { type MailDraftInit } from "./MailDraftModal";
import { SkeletonRows } from "./motion";
import { HistoryButton } from "./ChangeHistory";
import { PersonTag, useTeamPeople } from "./People";
import TaskRow, { TaskList } from "./TaskRow";
import SwipeableRow from "./SwipeableRow";
import { useAuth } from "../context/AuthContext";
import { haptic } from "../lib/haptics";
import { Empty, Meter, PageHeader, Word } from "./ui";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
interface Actions {
  /** stay: 줄을 고르지 않는다(휴대폰에서 밀어 끝낼 때 시트가 열리지 않게) */ toggle: (t: UrgentTask, i: UrgentTaskItem, stay?: boolean) => void;
  add: (t: UrgentTask, title: string, who: { name?: string; email?: string }) => Promise<boolean>;
  digest: (t: UrgentTask) => Promise<boolean>;
  finish: (t: UrgentTask) => void;
  remove: (t: UrgentTask) => void;
  mail: (init: MailDraftInit) => void;
}

export default function UrgentTaskPanel({ tick, toast, onChanged }: { tick: number; toast: Toast; onChanged?: () => void }) {
  const [tasks, setTasks] = useState<UrgentTask[] | null>(null);
  const [err, setErr] = useState("");
  const [channel, setChannel] = useState("#긴급업무");
  const [showDone, setShowDone] = useState(false);
  const [creating, setCreating] = useState(false);
  const [openId, setOpenId] = useState("");
  const [fresh, setFresh] = useState("");
  const [mailInit, setMailInit] = useState<MailDraftInit | null>(null);
  const split = useMedia("(min-width: 1280px)");
  const mobile = useIsMobile();
  const { me } = useAuth();
  /** 휴대폰에서 밀어 끝낼 내 할 일(남은 것 중 첫째) */
  const mineNext = (t: UrgentTask) => {
    const mail = me?.email?.toLowerCase();
    if (!mobile || !mail || t.status === "done") return undefined;
    return t.items.find((i) => i.status !== "done" && i.assignee_email?.toLowerCase() === mail);
  };
  const flip = useFlip<HTMLDivElement>();
  const groups = useMemo(() => bands(tasks ?? []), [tasks]);
  const open = tasks?.find((t) => t.id === openId) ?? (split ? groups[0]?.items[0] : undefined) ?? null;
  const seen = useRef("");
  seen.current = open?.id ?? "";

  const load = useCallback(() => api.urgentTasks(showDone).then((res) => {
      // 보고 있던 일이 방금 끝났으면 목록에서 사라져도 잠깐 남겨 둔다
      setTasks((prev) => {
        const held = prev?.find((t) => t.id === seen.current && t.status === "done");
        return held && !res.items.some((t) => t.id === held.id) ? [...res.items, held] : res.items;
      });
      if (res.channel_name) setChannel(res.channel_name);
      setErr("");
    }).catch((e) => setErr(e.message)), [showDone]);
  useEffect(() => { void load(); }, [load, tick]);

  const pick = (id: string) => {
    if (tasks?.some((t) => t.status === "done" && t.id !== id) && !showDone) { flip.capture(); setTasks((prev) => prev?.filter((t) => t.status !== "done" || t.id === id) ?? prev); }
    setOpenId(id);
  };
  useHighlighted((id) => { if (split && tasks?.some((t) => t.id === id)) pick(id); });
  // 4.52.0: Slack 알림의 항목 링크(#urgent?task=<id>)로 들어오면 그 일을 열고 강조한다
  useEffect(() => {
    const read = () => {
      const [page, qs] = location.hash.replace(/^#/, "").split("?");
      const id = page === "urgent" ? new URLSearchParams(qs || "").get("task") || "" : "";
      if (!/^[a-zA-Z0-9_-]+$/.test(id)) return;
      setOpenId(id);
      flashHighlight(id);
    };
    read();
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, []);

  // 서버 답에는 AX 추천이 없다. 다음 목록을 받을 때까지 있던 것을 쓴다
  const put = (t: UrgentTask) => setTasks((prev) => prev?.map((x) => (x.id === t.id ? { ...t, ax_recs: t.ax_recs ?? x.ax_recs } : x)) ?? prev);
  const act: Actions = {
    toggle: async (t, i, stay = false) => {
      const next = i.status === "done" ? "open" : "done"; // 목표 상태를 적어 보내 두 번 눌러도 한 번만 반영된다
      if (!stay) setOpenId(t.id);
      if (next === "done") { freshItem = i.id; haptic("confirm"); window.setTimeout(() => { if (freshItem === i.id) freshItem = ""; }, 1200); } // 4.55.0: 끝낸 점이 한 번 커진다
      put(withItem(t, i.id, next));
      try { put(await api.toggleUrgentItem(t.id, i.id, next)); onChanged?.(); if (stay) toast(`「${i.title}」을 끝냈습니다.`, "ok"); }
      catch (e: any) { put(t); toast(e.message, "err"); }
    },
    add: async (t, title, who) => {
      try { put(await api.addUrgentItem(t.id, { title, assignee_name: who.name, assignee_email: who.email })); onChanged?.(); return true; }
      catch (e: any) { toast(e.message, "err"); return false; }
    },
    digest: async (t) => {
      try { put(await api.synthesizeUrgentTask(t.id)); return true; }
      catch (e: any) { toast(e.message, "err"); return false; }
    },
    finish: async (t) => {
      try { const done = await api.updateUrgentTask(t.id, { status: "done", complete_all_items: true }); setOpenId(t.id); flip.capture(); put(done); haptic("confirm"); onChanged?.(); }
      catch (e: any) { toast(e.message, "err"); }
    },
    remove: async (t) => {
      try { await api.deleteUrgentTask(t.id); setOpenId(""); flip.capture(); setTasks((prev) => prev?.filter((x) => x.id !== t.id) ?? prev); toast(`「${t.title}」을 삭제했습니다.`, "ok"); onChanged?.(); }
      catch (e: any) { toast(e.message, "err"); }
    },
    mail: setMailInit,
  };
  const made = (t: UrgentTask) => {
    setCreating(false); flip.capture(); setTasks((prev) => [t, ...(prev ?? []).filter((x) => x.id !== t.id)]); setFresh(t.id); load(); onChanged?.();
    if (split) setOpenId(t.id);
  };

  const body = open && <TaskBody key={open.id} task={open} act={act} toast={toast} />;
  const foot = open && <TaskFoot key={open.id} task={open} act={act} />;
  return (
    <section aria-labelledby="urgent-h">
      <PageHeader padded title={<span id="urgent-h">긴급 · 단기업무</span>}
        desc={<>급한 일을 나눠 맡기고, 끝난 일과 자료를 모아 1페이지로 정리합니다. Slack <span className="whitespace-nowrap">{channel}</span> 채널과 함께 바뀝니다.</>}
        right={<>
          {tasks && <NotFresh lost={err} />}
          <label className="mr-2 inline-flex min-h-[2.4rem] max-md:min-h-[44px] cursor-pointer items-center gap-2 text-sm text-fg-secondary">
            <input type="checkbox" checked={showDone} onChange={(e) => { flip.capture(); setShowDone(e.target.checked); }} />완료 포함</label>
          {creating ? <button type="button" className="btn-ghost" onClick={() => setCreating(false)}>등록 닫기</button>
            : <button type="button" className="btn-primary" onClick={() => setCreating(true)}><Plus className="h-4 w-4" />긴급업무 등록</button>}
        </>} />
      <div className="page-wrap !space-y-5 !pt-0">
        {creating && <Composer channel={channel} toast={toast} onMade={made} />}
        {err && !tasks ? (
          <LoadState whole what="긴급업무를" lost={err} retry={load} />
        ) : tasks?.length === 0 ? (!creating && (
          <div className="card"><Empty art="done" title="진행 중인 #긴급업무가 없습니다">Slack {channel} 채널에 적거나 여기에서 등록하면 기한과 담당자별 할 일로 나뉩니다.</Empty></div>
        )) : (
          <div className="card archive" data-kind="urgent">
            <div className="archive-body">
              <div ref={flip.ref} className="shelf-wrap min-w-0">
                {!tasks ? <SkeletonRows rows={4} cols={[3, 14, 3]} className="shelf-skel" /> : groups.map((g) => (
                  <section key={g.id} aria-label={`${g.label} ${g.items.length}건`}>
                    <h2 className="shelf-h" data-flip={`band:${g.id}`}>{g.label}<span className="num">{g.items.length}</span></h2>
                    <ul className="shelf">
                      {g.items.map((t) => {
                        const mine = mineNext(t);
                        return <Row key={t.id} task={t} on={open?.id === t.id} fresh={fresh === t.id} onOpen={() => pick(t.id)}
                          onMine={mine ? () => act.toggle(t, mine, true) : undefined} />;
                      })}
                    </ul>
                  </section>
                ))}
              </div>
              {split && (
                <div className="archive-read">
                  {open && (
                    <article className="reader" aria-label="고른 긴급업무">
                      <header className="reader-head"><div className="min-w-0"><h3>{open.title}</h3><Meta task={open} /></div></header>
                      <div className="reader-body" tabIndex={0} role="region" aria-label={`${open.title} 내용`}>{body}</div>
                      <footer className="reader-foot">{foot}</footer>
                    </article>
                  )}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
      {!split && (
        <AdaptiveInspector open={!!open} onClose={() => setOpenId("")} label="긴급업무" title={open?.title ?? ""} kicker={open ? <Meta task={open} /> : undefined} bodyClass="" footer={foot}>
          {body}
        </AdaptiveInspector>
      )}
      <MailDraftModal open={mailInit !== null} init={mailInit} onClose={() => setMailInit(null)} toast={toast} />
    </section>
  );
}

let freshItem = ""; // 방금 끝낸 할 일(눈금 보상 한 번)

/** 눈금 하나 = 할 일 하나. 너무 많으면 막대로 바꾼다 */
function ItemTicks({ task: t }: { task: UrgentTask }) {
  if (t.total_count > 16) return <Meter value={t.progress_pct} label={`${t.title} 진행률`} className="w-16" />;
  return <span className="item-ticks" aria-hidden>{t.items.map((i) => <i key={i.id} data-on={i.status === "done" || undefined} data-fresh={(i.status === "done" && freshItem === i.id) || undefined} />)}</span>;
}

/** 색인 한 줄: 언제까지 → 무엇을 누가 → 얼마나. 붉은 글자는 지난 기한에만 쓴다 */
function Row({ task: t, on, fresh, onOpen, onMine }: { task: UrgentTask; on: boolean; fresh: boolean; onOpen: () => void; /** 휴대폰: 내 할 일 하나 끝내기 */ onMine?: () => void }) {
  const done = t.status === "done";
  const open = (
      <button type="button" className="shelf-open" onClick={onOpen}>
        <span className="when" data-late={(t.overdue && !done) || undefined}>
          {t.due_date ? <><b className="num">{fmtDay(t.due_date)}</b><span>{done ? "완료" : dayWord(t.d_label)}</span></> : <span>{done ? "완료" : "기한 없음"}</span>}
        </span>
        <span className="min-w-0">
          <span className="shelf-title" data-done={done || undefined}>{t.title}{on && <span className="sr-only"> (선택됨)</span>}</span>
          <span className="shelf-meta"><span>{waitingText(t.items)}</span>{t.files.length > 0 && <span className="num">자료 {t.files.length}</span>}</span>
        </span>
        {t.total_count > 0 && <span className="tally"><span className="num" aria-hidden><b>{t.done_count}</b>/{t.total_count}</span><span className="sr-only">{t.total_count}건 중 {t.done_count}건 끝남</span><ItemTicks task={t} /></span>}
      </button>
  );
  return (
    <li data-hl={t.id} data-flip={t.id} aria-current={on ? "true" : undefined} className={`${on ? "bg-accent-softer" : ""} ${fresh ? "is-changed" : ""}`}>
      {/* 같은 일은 줄을 열면 나오는 할 일 칸으로도 한다. 그래서 ⋯ 는 두지 않는다 */}
      {onMine ? <SwipeableRow menu={false} onRight={{ label: "내 할 일 완료", run: onMine }}>{open}</SwipeableRow> : open}
    </li>
  );
}

function Meta({ task: t }: { task: UrgentTask }) {
  const slack = t.source === "slack" || !!t.slack_url;
  return (
    <span className="shelf-meta">
      {t.requester_name && <span className="inline-flex items-center gap-1.5"><PersonTag email={t.requester_email} name={t.requester_name} className="text-fg-secondary" />요청</span>}
      <span className="num">{fmtTime(t.created_at)}</span>
      {t.slack_url ? <a className="ev-link" href={t.slack_url} target="_blank" rel="noreferrer">Slack에서 보기<IconOpen className="h-3.5 w-3.5" /></a>
        : <span>{slack ? "Slack에서 등록" : t.source === "mobile" ? "휴대폰에서 등록" : "웹에서 등록"}</span>}
    </span>
  );
}

function TaskBody({ task: t, act, toast }: { task: UrgentTask; act: Actions; toast: Toast }) {
  const done = t.status === "done";
  const left = t.total_count - t.done_count;
  const [allFiles, setAllFiles] = useState(false); // 1.21: 메일 첨부와 견줄 수 있게 받은 자료를 모두 펼친다
  const recs = done ? [] : (t.ax_recs ?? []).filter((r) => r.kind !== "synthesize"); // 요약은 아래 단추가 맡는다
  const run = (r: UrgentAiRec) => {
    if (r.kind === "mail") act.mail({ context_type: r.context_type || "urgent_task", context_id: r.context_id || "", instruction: r.instruction || r.title });
    else if (r.prompt) askCopilot(r.prompt);
  };
  return (
    <>
      <dl className="figs">
        <div><dt>{t.due_date ? (t.overdue && !done ? <Word tone="danger" shape="stop">{fmtDay(t.due_date)}까지</Word> : `${fmtDay(t.due_date)}까지`) : "기한"}</dt><dd>{done ? "완료" : t.due_date ? dayWord(t.d_label) : "없음"}</dd></div>
        <div><dt>{t.total_count > 0 ? `${t.total_count}건 중` : "할 일"}</dt><dd data-zero={left === 0 || undefined}>{t.total_count > 0 ? `${left}건 남음` : "없음"}</dd></div>
        <div><dt>받은 자료</dt><dd data-zero={t.files.length === 0 || undefined}>{t.files.length}개</dd></div>
      </dl>

      <section className="part" aria-label="할 일">
        {done && t.total_count > 0 && <p className="part-note">모두 끝났습니다. 취합 요약을 만들면 보고나 메일에 바로 쓸 수 있습니다.</p>}
        <ul className="todo">
          {t.items.map((i) => {
            const on = i.status === "done";
            return (
              <li key={i.id}>
                <label className="todo-row">
                  <input type="checkbox" checked={on} onChange={() => act.toggle(t, i)} />
                  <span className="todo-text" data-done={on || undefined}>{i.title}</span>
                  <span className="todo-who">{on ? <><PersonTag email={i.done_by ? "" : i.assignee_email} name={i.done_by || i.assignee_name} />{i.done_at && <span className="num"> {fmtTime(i.done_at)}</span>}</> : i.assignee_name ? <PersonTag email={i.assignee_email} name={i.assignee_name} /> : "담당 없음"}</span>
                </label>
              </li>
            );
          })}
          {!done && <AddItem first={t.items.length === 0} onAdd={(title, who) => act.add(t, title, who)} />}
        </ul>
      </section>

      <section className="part" aria-label="받은 자료">
        <h4 className="part-h">받은 자료</h4>
        {t.files.length === 0 ? <p className="part-note">Slack 스레드에 올린 파일이 여기에 모입니다.</p> : (
          <ul className="todo">
            {(allFiles ? t.files : t.files.slice(0, 5)).map((f) => (
              <li key={f.id}><a className="todo-row" href={f.url_path} target="_blank" rel="noreferrer">
                <Paperclip className="h-4 w-4 shrink-0 text-fg-subtle" strokeWidth={1.75} aria-hidden />
                <span className="todo-text">{f.original_name}</span>
                <span className="todo-who">{f.uploaded_by && !f.uploaded_by.includes("@") ? `${f.uploaded_by} ` : ""}<span className="num">{fmtTime(f.created_at)}</span></span>
              </a></li>
            ))}
            {t.files.length > 5 && <li><button type="button" className="btn-quiet -ml-2.5" aria-expanded={allFiles} onClick={() => setAllFiles((v) => !v)}>{allFiles ? "접기" : `${t.files.length - 5}개 더 보기`}</button></li>}
          </ul>
        )}
      </section>

      {recs.length > 0 && (
        <section className="part" aria-label="AX에게 맡기기">
          <h4 className="part-h">AX에게 맡기기</h4>
          <TaskList label="AX 추천">{recs.map((r) => <TaskRow key={r.id} id={r.id} title={r.title} detail={r.reason} cta={r.cta_label} onRun={() => run(r)} />)}</TaskList>
        </section>
      )}

      {t.summary_md && (
        <section className="part" aria-label="취합 요약" data-digest={t.id}>
          <div className="part-h flex flex-wrap items-center gap-x-3">
            <h4>취합 요약</h4>
            <span className="num font-normal text-fg-muted">{fmtTime(t.summary_at)}</span>
            {t.summary_stale && <Word tone="warn" shape="warn">그 뒤 바뀐 것이 있습니다</Word>}
            <span className="-mr-2.5 ml-auto flex">
              <ActionButton className="btn-quiet" icon={<IconCopy className="h-4 w-4" />} done="복사됨" onAction={async () => {
                const ok = await copyText(digestText(t.summary_md));
                if (!ok) toast("브라우저가 복사를 막았습니다. 요약 글을 직접 골라 복사해 주세요.", "err");
                return ok;
              }}>복사</ActionButton>
              <button type="button" className="btn-quiet" onClick={() => act.mail({ context_type: "urgent_task", context_id: t.id, instruction: `긴급업무 '${t.title}' 결과를 간결하게 전달하는 메일 초안 작성` })}><IconMail className="h-4 w-4" />메일 초안</button>
            </span>
          </div>
          <div className="markdown digest text-sm"><Markdown>{digestText(t.summary_md)}</Markdown></div>
        </section>
      )}
    </>
  );
}

/** 할 일 한 줄 더하기. 이름을 고르면 그 팀원에게, 직접 적으면 적은 이름 그대로 맡긴다 */
function AddItem({ first, onAdd }: { first: boolean; onAdd: (title: string, who: { name?: string; email?: string }) => Promise<boolean> }) {
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [who, setWho] = useState("");
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const listId = useId();
  const people = useTeamPeople(open);
  const add = async () => {
    if (!title.trim() || busy) return;
    const hit = people.find((p) => p.name === who.trim());
    setBusy(true);
    const ok = await onAdd(title.trim(), hit ? { email: hit.email } : { name: who.trim() });
    setBusy(false);
    if (ok) { setTitle(""); input.current?.focus(); } // 담당은 남겨 두어 같은 사람에게 이어서 맡길 수 있다
  };
  if (!open) return <li><button type="button" className="todo-row todo-add" onClick={() => setOpen(true)}><Plus className="h-4 w-4" strokeWidth={1.75} aria-hidden />{first ? "할 일을 나눠 맡기기" : "할 일 추가"}</button></li>;
  return (
    <li>
      <form className="todo-new" onSubmit={(e) => { e.preventDefault(); void add(); }}
        onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); setOpen(false); } }}>
        <input ref={input} autoFocus className="input" aria-label="할 일" placeholder="할 일" value={title} onChange={(e) => setTitle(e.target.value)} />
        <input className="input" aria-label="담당자" placeholder="담당자" list={listId} value={who} onChange={(e) => setWho(e.target.value)} />
        <datalist id={listId}>{people.map((p) => <option key={p.email} value={p.name} />)}</datalist>
        <button type="submit" className="btn-ghost" disabled={!title.trim() || busy}>추가</button>
      </form>
    </li>
  );
}

/** 늘 보이는 도구. 되돌리기 어려운 것은 한 번 더 눌러야 한다 */
function TaskFoot({ task: t, act }: { task: UrgentTask; act: Actions }) {
  const mobile = useIsMobile();
  const { armed, twice } = useArmed<"finish" | "remove">();
  const left = t.total_count - t.done_count;
  const show = () => window.setTimeout(() => { const el = document.querySelector<HTMLElement>(`[data-digest="${t.id}"]`); if (el) revealElement(el, "start"); }, 60);
  return (
    <div className="flex w-full flex-wrap items-center gap-x-1 gap-y-2">
      {t.summary_md && !t.summary_stale
        ? <button type="button" className="btn-ghost" onClick={show}><IconDigest className="h-4 w-4" />취합 요약 보기</button>
        : <ActionButton className="btn-ghost" icon={<IconDigest className="h-4 w-4" />} done="요약했습니다" onAction={async () => { const ok = await act.digest(t); if (ok) show(); return ok; }}>{t.summary_md ? "취합 요약 다시 만들기" : "취합 요약 만들기"}</ActionButton>}
      {t.status !== "done" && armed !== "remove" && (
        <button type="button" className={`btn-quiet ${armed === "finish" ? "is-sure" : ""}`} onClick={left > 0 ? twice("finish", () => act.finish(t)) : () => act.finish(t)}>
          <Check className="h-4 w-4" strokeWidth={1.75} />{armed === "finish" ? <span role="status">한 번 더 누르면 남은 {left}건도 완료</span> : "전체 완료"}</button>
      )}
      <span className="ml-auto"><HistoryButton entity="urgent" id={t.id} title={t.title} className="btn-quiet" icon /></span>
      <button type="button" className={`btn-quiet ${mobile ? "" : "-mr-2"} ${armed === "remove" ? "is-armed" : ""}`} title="삭제" aria-label={armed === "remove" ? `${t.title} 삭제 확인` : `${t.title} 삭제`} onClick={twice("remove", () => act.remove(t))}>
        <Trash2 className="h-4 w-4" strokeWidth={1.75} />{armed === "remove" && <span role="status">한 번 더 누르면 삭제</span>}</button>
    </div>
  );
}

/** 한 줄로 적으면 오른쪽에서 바로 제목 · 기한 · 담당자별 할 일로 나뉜다(서버의 규칙 기반 나누기라 모델 비용이 없다) */
function Composer({ channel, toast, onMade }: { channel: string; toast: Toast; onMade: (t: UrgentTask) => void }) {
  const [text, setText] = useState("");
  const [plan, setPlan] = useState<UrgentParsed | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const q = text.trim();
    if (!q) { setPlan(null); return; }
    let live = true;
    const id = window.setTimeout(() => { api.parseUrgentTask(q).then((p) => { if (live) setPlan(p); }).catch(() => undefined); }, 350);
    return () => { live = false; window.clearTimeout(id); };
  }, [text]);
  const submit = async () => {
    if (!text.trim() || busy) return;
    setBusy(true);
    try { onMade(await api.createUrgentTask({ raw_text: text.trim() })); }
    catch (e: any) { toast(e.message, "err"); setBusy(false); }
  };
  return (
    <form className="card compose" aria-label="긴급업무 등록" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
      <div className="compose-in">
        <label className="compose-h" htmlFor="urgent-text">한 줄로 적어 주세요</label>
        <textarea id="urgent-text" autoFocus rows={4} className="input" value={text} onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && !e.nativeEvent.isComposing) { e.preventDefault(); void submit(); } }}
          placeholder="예: 이번 주 금요일까지 보고회 발표 준비 - @민수 시장자료 정리, @지영 시제품 사진 촬영, @현우 발표 장표 초안" />
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <button type="submit" className="btn-primary" disabled={!text.trim() || busy}>{busy ? "등록 중" : "등록"}</button>
          <span className="text-sm text-fg-muted">Slack {channel} 채널에도 함께 올라갑니다.</span>
        </div>
      </div>
      <div className="compose-out" aria-live="polite">
        <p className="compose-h">이렇게 나뉩니다</p>
        {plan?.title ? (
          <>
            <p className="compose-t">{plan.title}</p>
            <p className="text-sm text-fg-muted">{plan.due_date ? <><span className="num">{fmtDay(plan.due_date)}</span>까지</> : "기한 없음"}</p>
            <ul className="mt-2">
              {(plan.items ?? []).map((i, n) => <li key={n} className="todo-row"><span className="todo-blank" aria-hidden /><span className="todo-text">{i.title}</span><span className="todo-who">{i.assignee_name || "담당 없음"}</span></li>)}
            </ul>
            {(plan.items ?? []).length === 0 && <p className="mt-2 text-sm text-fg-muted">담당자를 적지 않으면 한 건으로 등록되고, 할 일은 나중에 나눌 수 있습니다.</p>}
          </>
        ) : <p className="text-sm text-fg-muted">적는 대로 제목, 기한, 담당자별 할 일이 여기에 나타납니다.</p>}
      </div>
    </form>
  );
}

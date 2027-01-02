// Engine 4.13.0 · Platform 4.56.0 · 주간보고 개인 초안 카드 (계획안 7절 1 ~ 4)
//  현황 홈 「지금 확인할 항목」에 카드 하나: 「2개 중 1개 작성됨 · 확인 1건 · 목 17:00 목표」와 가장 필요한 단추 하나.
//  펼치면 과제별로 지난 계획 · 이번 실적 · 다음 계획을 한 줄에 비교한다(휴대폰은 과제별 세로 카드).
//  질문 선택지 · 수정안(변경 전후) · 제출. 저장 · 대기 · 작성 · 실패 상태는 누른 자리에서 바로 보인다.
//  본인 초안은 제출 전에는 팀장에게 가지 않는다. 자동 제출은 없다.
//  Platform 4.94.0(5.0 단위 15): 「이대로 진행해도 돼?」는 본인 기여 · 시험 기록 · 제출 상태로 답하고, 완료 기록이 없는 줄만
//  다음 주 계획으로 옮기는 변경 전후를 보인다(누를 때 그 줄만 바뀐다). 열린 보낸 협조 요청과 이미 끝난 요청이 남은 줄을 알린다.
import { useCallback, useEffect, useState } from "react";
import { api, type WeeklyCheck, type WeeklyDraftItem, type WeeklyDraftView } from "../api/client";
import { historyApi, type HistoryCandidate } from "../api/historyLearning";
import ActionButton from "./ActionButton";
import HistoryAsk from "./HistoryAsk";
import { Disclosure } from "./motion";
import { Led, type LedTone } from "./ui";

type Tone = "info" | "ok" | "err";
const TONE: Record<string, LedTone> = {
  preparing: "off", queued: "run", writing: "run", manual: "warn", needs_check: "warn", ready: "ok",
  submitted: "ok", confirmed: "ok",
};

function Field({ label, value, onSave, disabled }: {
  label: string; value: string; onSave: (text: string) => Promise<boolean>; disabled: boolean;
}) {
  const [text, setText] = useState(value);
  const [state, setState] = useState<"" | "saving" | "saved" | "failed">("");
  useEffect(() => { setText(value); }, [value]);
  const save = async () => {
    if (text === value) return;
    setState("saving");
    setState((await onSave(text)) ? "saved" : "failed");
  };
  return (
    <label className="flex min-w-0 flex-col gap-1">
      <span className="text-t5 text-fg-muted">
        {label}{state === "saving" ? " · 저장 중" : state === "saved" ? " · 저장됨" : state === "failed" ? " · 저장 못 함" : ""}
      </span>
      <textarea className="input h-24" value={text} disabled={disabled} aria-label={label}
        onChange={(e) => { setText(e.target.value); setState(""); }} onBlur={() => { void save(); }} />
    </label>
  );
}

function GoCheck({ view, item, reload, toast }: {
  view: WeeklyDraftView; item: WeeklyDraftItem; reload: (v?: WeeklyDraftView) => void;
  toast: (t: string, tone?: Tone) => void;
}) {
  const [got, setGot] = useState<WeeklyCheck | null>(null);
  const [open, setOpen] = useState(false);
  const pv = got?.preview;
  return (
    <div className="mt-2" aria-label={`${item.title} 제출 전 점검`}>
      <ActionButton className="btn-ghost touch" done="확인함" onAction={async () => {
        try { setGot(await api.weeklyCheck(view.week, item.id)); setOpen(false); return true; }
        catch (e: any) { toast(e.message || "점검하지 못했습니다.", "err"); return false; }
      }}>이대로 진행해도 돼?</ActionButton>
      {got && (
        <div className="mt-2 rounded-md border border-line p-3">
          <p className="break-keep text-t4 text-fg-strong">{got.answer}</p>
          <p className="mt-1 text-t4-sub text-fg-muted">근거: {got.evidence.join(" · ")}</p>
          {pv && !open && (
            <button type="button" className="btn-ghost touch mt-2" onClick={() => setOpen(true)}>{pv.button}</button>
          )}
          {pv && open && (
            <>
              <div className="mt-2 grid gap-2 md:grid-cols-2">
                <p className="whitespace-pre-line break-words text-t4-sub text-fg-muted">실적 · 바꾸기 전{"\n"}{pv.result_before}</p>
                <p className="whitespace-pre-line break-words text-t4-sub text-fg-strong">실적 · 바꾼 뒤{"\n"}{pv.result_after || "(비움)"}</p>
                <p className="whitespace-pre-line break-words text-t4-sub text-fg-muted">계획 · 바꾸기 전{"\n"}{pv.plan_before}</p>
                <p className="whitespace-pre-line break-words text-t4-sub text-fg-strong">계획 · 바꾼 뒤{"\n"}{pv.plan_after}</p>
              </div>
              <div className="mt-2 flex gap-2">
                <ActionButton className="btn-primary" done="옮김" onAction={async () => {
                  try { reload(await api.weeklySplit(view.week, item.id, pv.lines, pv.version)); setGot(null); return true; }
                  catch (e: any) {
                    toast(e?.status === 409 ? "초안이 바뀌었습니다. 다시 점검해 주세요." : e.message || "옮기지 못했습니다.", "err");
                    reload(); setGot(null); return false;
                  }
                }}>이 줄만 계획으로 옮기기</ActionButton>
                <button type="button" className="btn-quiet" onClick={() => setGot(null)}>그대로 두기</button>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}

function ItemRow({ view, item, reload, toast }: {
  view: WeeklyDraftView; item: WeeklyDraftItem; reload: (v?: WeeklyDraftView) => void;
  toast: (t: string, tone?: Tone) => void;
}) {
  const [ask, setAsk] = useState("");
  const d = item.draft;
  const locked = view.locked;
  const save = (field: "result" | "plan") => async (text: string) => {
    try {
      reload(await api.weeklyDraftEdit(view.week, item.id, field, text, d?.version));
      return true;
    } catch (e: any) {
      toast(e?.status === 409 ? "다른 곳에서 먼저 고친 초안입니다. 바뀐 줄을 확인한 뒤 다시 적어 주세요." : e.message || "저장하지 못했습니다.", "err");
      reload();
      return false;
    }
  };
  const q = item.question && !item.question.answer ? item.question : null;
  const p = item.proposal;
  return (
    <li className="py-3" data-weekly-item={item.id}>
      <h3 className="break-keep text-t4 font-semibold text-fg-strong">{item.title}</h3>
      <div className="mt-2 grid gap-3 md:grid-cols-3">
        <div className="min-w-0">
          <span className="block text-t5 text-fg-muted">지난 계획</span>
          <p className="mt-1 whitespace-pre-line break-words text-t4-sub text-fg-secondary">{item.this_week_plan || "지난 보고 없음"}</p>
        </div>
        <Field label="이번 주 실적" value={d?.result ?? ""} onSave={save("result")} disabled={locked} />
        <Field label="다음 주 계획" value={d?.plan ?? ""} onSave={save("plan")} disabled={locked} />
      </div>
      {!!d?.warnings.length && (
        <ul className="mt-2 text-t5 text-fg-muted">{d.warnings.map((w) => <li key={w}>· {w}</li>)}</ul>
      )}
      {q && (
        <div className="mt-2 rounded-md border border-line p-3" role="group" aria-label="확인 질문">
          <p className="text-t4 text-fg-strong">{q.text}</p>
          <div className="mt-2 flex flex-wrap gap-2">
            {q.choices.map((c) => (
              <ActionButton key={c.label} className="btn-ghost touch" done="반영됨" disabled={locked} onAction={async () => {
                try { reload(await api.weeklyAnswer(view.week, item.id, c.label)); return true; }
                catch (e: any) { toast(e.message || "답을 저장하지 못했습니다.", "err"); return false; }
              }}>{c.label}</ActionButton>
            ))}
          </div>
        </div>
      )}
      {p && (
        <div className="mt-2 rounded-md border border-line p-3" aria-label="수정안">
          {p.error ? <p className="text-t4-sub text-fg-secondary">{p.error}</p> : (
            <>
              <span className="block text-t5 text-fg-muted">수정안</span>
              <p className="text-t4-sub text-fg-secondary">{p.instruction}</p>
              <div className="mt-1 grid gap-2 md:grid-cols-2">
                <p className="whitespace-pre-line break-words text-t4-sub text-fg-muted">바꾸기 전{"\n"}{p.before}</p>
                <p className="whitespace-pre-line break-words text-t4-sub text-fg-strong">바꾼 뒤{"\n"}{p.after}</p>
              </div>
              {p.schedule_note && <p className="mt-1 text-t4-sub text-fg-secondary">{p.schedule_note}</p>}
              {p.warnings?.map((w) => <p key={w} className="mt-1 text-t4-sub text-fg-secondary">{w}</p>)}
            </>
          )}
          <div className="mt-2 flex gap-2">
            {!p.error && <ActionButton className="btn-primary" done="반영됨" onAction={async () => {
              try { reload(await api.weeklyProposal(view.week, item.id, true)); return true; }
              catch (e: any) { toast(e.message || "반영하지 못했습니다.", "err"); return false; }
            }}>반영</ActionButton>}
            <ActionButton className="btn-quiet" done="버림" onAction={async () => {
              reload(await api.weeklyProposal(view.week, item.id, false)); return true;
            }}>버리기</ActionButton>
          </div>
        </div>
      )}
      {!!item.support?.length && (
        <p className="mt-2 break-keep text-t4-sub text-fg-secondary">
          열린 지원 요청 {item.support.length}건: {item.support.map((x) => `${x.title}${x.state ? ` (${x.state})` : ""}`).join(" · ")}. 필요하면 다음 주 계획에 직접 적습니다.
        </p>
      )}
      {item.stale_support?.map((x) => <p key={x.id} className="mt-1 break-keep text-t4-sub text-fg-secondary">{x.text}</p>)}
      {d && !locked && <GoCheck view={view} item={item} reload={reload} toast={toast} />}
      {!!item.new_since_submit?.length && (
        <p className="mt-2 text-t4-sub text-fg-secondary">제출 뒤 새 기록 {item.new_since_submit.length}건: {item.new_since_submit.map((e) => e.text).join(" · ")}. 다시 낼지는 직접 정합니다.</p>
      )}
      {d && !locked && (
        <form className="mt-2 flex flex-wrap gap-2" onSubmit={async (e) => {
          e.preventDefault();
          if (!ask.trim()) return;
          try { await api.weeklyRevise(view.week, item.id, "plan", ask.trim()); setAsk(""); toast("수정안을 만드는 중입니다. 다 되면 이 자리에 변경 전후가 보입니다.", "info"); }
          catch (err: any) { toast(err.message || "수정안을 요청하지 못했습니다.", "err"); }
        }}>
          <input className="input min-w-0 flex-1 basis-56" value={ask} onChange={(e) => setAsk(e.target.value)}
            placeholder="다음 주 계획을 말로 고치기 (예: 재측정 대신 부품 변경부터)" aria-label={`${item.title} 다음 주 계획 고치기`} />
          <button className="btn-ghost touch" type="submit">수정안 받기</button>
        </form>
      )}
    </li>
  );
}

export default function WeeklyDraftCard({ tick, toast }: { tick: number; toast: (t: string, tone?: Tone) => void }) {
  const [view, setView] = useState<WeeklyDraftView | null>(null);
  const [hlAsk, setHlAsk] = useState<HistoryCandidate | null>(null);
  const load = useCallback((v?: WeeklyDraftView) => {
    if (v) { setView((cur) => ({ ...(cur ?? {}), ...v })); return; }
    api.weeklyDraft().then(setView).catch(() => setView(null));
  }, []);
  useEffect(() => { load(); }, [load, tick]);
  useEffect(() => {
    if (view?.ai?.state !== "running" && view?.ai?.state !== "queued") return;
    const t = window.setTimeout(() => load(), 5000);
    return () => window.clearTimeout(t);
  }, [view, load]);
  if (!view || !view.items.length) return null;
  const versions = Object.fromEntries(view.items.filter((i) => i.draft).map((i) => [i.id, i.draft!.version]));
  const canSubmit = view.state === "ready" && !view.locked;
  const ai = view.ai;
  return (
    <section className="panel overflow-hidden" aria-labelledby="weekly-draft-h" data-desk="weekly">
      <div className="sec-h">
        <h2 id="weekly-draft-h" className="flex items-center gap-2">
          <Led tone={TONE[view.state] ?? "off"} label={view.state_label} />주간보고 초안
        </h2>
        <span className="sec-n">{view.state_label}</span>
      </div>
      <div className="px-5 pb-3 max-md:px-4">
        <p className="break-keep text-t4 text-fg-secondary">{view.summary} · {view.due} 마감</p>
        {ai?.message && <p className="mt-1 text-t4-sub text-fg-muted">{ai.message}</p>}
        <div className="mt-2 flex flex-wrap gap-2">
          {canSubmit && (
            <ActionButton className="btn-primary" done="제출됨" onAction={async () => {
              try {
                await api.weeklySubmitDraft(view.week, versions); load(); toast("주간보고를 제출했습니다.", "ok");
                historyApi.ask().then((r) => setHlAsk(r.ask)).catch(() => undefined); // 5.0 단위 24: 동의한 시범 참여자에게만 한 번
                return true;
              }
              catch (e: any) { toast(e.message || "제출하지 못했습니다.", "err"); load(); return false; }
            }}>제출</ActionButton>
          )}
          {!view.locked && view.state !== "submitted" && (ai?.action === "내 AI로 작성" || view.state === "manual" || view.state === "preparing") && (
            <ActionButton className={canSubmit ? "btn-ghost" : "btn-primary"} done="요청됨" onAction={async () => {
              try { await api.weeklyGenerate(view.week); load(); return true; }
              catch (e: any) { toast(e.message || "내 AI 작성을 시작하지 못했습니다.", "err"); return false; }
            }}>내 AI로 작성</ActionButton>
          )}
        </div>
        {hlAsk && <HistoryAsk ask={hlAsk} toast={toast} onDone={() => setHlAsk(null)} />}
        <Disclosure className="mt-2 border-t border-line pt-2 text-xs text-fg-muted" summary="보고서 미리보기 · 수정"
          defaultOpen={view.state === "needs_check"}>
          <ul className="divide-y divide-line">
            {view.items.map((item) => <ItemRow key={item.id} view={view} item={item} reload={load} toast={toast} />)}
          </ul>
        </Disclosure>
      </div>
    </section>
  );
}

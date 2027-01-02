// Platform 4.100.0 · 내 설정 › 이력으로 배우기 (5.0 단위 24, ADR 102 · 통합설계안 v1.2 29.4)
//  시범 참여자만 켠다. 두 동의는 따로 고르고, 끄면 그 동의로 모은 것을 바로 지운다. 본인에게만 보인다.
//  추천 순서 비교는 비교 기록만 남긴다 — 실제 추천 순서는 바뀌지 않는다
import { useState } from "react";
import { Trash2 } from "lucide-react";
import { historyApi, type Answer, type ConsentKind, type HistoryCandidate } from "../api/historyLearning";
import { useArmed } from "../hooks/useArmed";
import useLoad from "../hooks/useLoad";
import useSettingsChange from "../hooks/useSettingsChange";
import LoadState, { LoadFail, STALE } from "./LoadState";
import { Card, Empty } from "./ui";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
const STATE_WORD: Record<HistoryCandidate["state"], string> = {
  pending: "아직 묻지 않음", asked: "답 기다림", later: "나중에 다시", once: "이번만", confirmed: "내 기억에 넣음", declined: "버림",
  stale: "30일 동안 고르지 않음 · 버릴까요?",
};
const OPEN = new Set(["pending", "asked", "later", "stale"]);

export default function HistoryLearningSettings({ toast }: { toast: Toast }) {
  const { data, lost, load } = useLoad(() => historyApi.status());
  const { armed, twice } = useArmed<string>();
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({ kind: "review", text: "", work_kind: "report", source_ref: "", verified: false });
  useSettingsChange("history_learning", load);

  const run = async (fn: () => Promise<unknown>, say: string) => {
    if (busy) return;
    setBusy(true);
    try { await fn(); toast(say, "ok"); await load(); }
    catch (e: any) { toast(e.message || "처리하지 못했습니다.", "err"); }
    finally { setBusy(false); }
  };
  const consent = (k: ConsentKind, on: boolean) => run(() => historyApi.consent(k, on),
    on ? "켰습니다. 지금부터 모읍니다." : "껐습니다. 이 동의로 모은 기록을 지웠습니다.");
  const answer = (id: string, a: Answer) => run(() => historyApi.answer(id, a), a === "apply" ? "내 기억에 넣었습니다." : "반영했습니다.");
  const latest = data?.comparisons[0];

  return (
    <Card title="이력으로 배우기 (시범)">
      {!data ? <LoadState what="이력 학습 설정을" lost={lost} retry={load} rows={2} /> : (
        <div className="mem-book" data-history-learning>
          {lost && <LoadFail flush word={STALE} retry={load}>{lost}</LoadFail>}
          {!data.available && <p className="sec-note">{data.why} 켜지 않은 동안에는 아무것도 기록하지 않습니다.</p>}
          <ul className="mem-list" aria-label="동의">
            {(["behavior", "ranking"] as ConsentKind[]).map((k) => {
              const c = data.consent[k];
              return (
                <li key={k}>
                  <div><b>{c.label}</b><small>{c.on ? "켜짐 · 켠 뒤의 기록만 씁니다" : "꺼짐"}</small></div>
                  <div className="mem-acts">
                    {c.on ? (
                      <button type="button" className={`btn-quiet ${armed === k ? "is-armed" : ""}`} disabled={busy}
                        aria-label={armed === k ? "한 번 더 누르면 끄고 모은 기록을 지웁니다" : `${c.label} 끄기`}
                        onClick={twice(k, () => consent(k, false))}>{armed === k ? "한 번 더 · 지움" : "끄기"}</button>
                    ) : (
                      <button type="button" className="btn-ghost" disabled={busy || !data.available} onClick={() => void consent(k, true)}>켜기</button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
          {data.candidates.length > 0 && (
            <section aria-label="찾은 선호 후보">
              <h3>반복한 수정에서 찾은 것</h3>
              <ul className="mem-list">{data.candidates.map((c) => (
                <li key={c.id}>
                  <div><b>{c.rule}</b><small>{STATE_WORD[c.state]} · {c.because}</small></div>
                  {OPEN.has(c.state) && (
                    <div className="mem-acts">
                      <button type="button" className="btn-ghost" disabled={busy || !data.available} onClick={() => void answer(c.id, "apply")}>다음에도</button>
                      <button type="button" className="btn-quiet" disabled={busy || !data.available} onClick={() => void answer(c.id, "discard")}>버리기</button>
                    </div>
                  )}
                </li>))}</ul>
            </section>
          )}
          {data.consent.behavior.on && (
            <section aria-label="내 이력 사례">
              <h3>다음 과제에서 다시 볼 사례</h3>
              {data.cases.length ? (
                <ul className="mem-list">{data.cases.map((c) => (
                  <li key={c.id}>
                    <div><b>{c.text}</b><small>{c.kind_label}{c.work_label && ` · ${c.work_label}`}{c.verified && " · 검증됨"}{c.source_ref && ` · 원본 ${c.source_ref}`}</small></div>
                    <div className="mem-acts">
                      <button type="button" className={`btn-quiet ${armed === c.id ? "is-armed" : "is-icon"}`} disabled={busy} title="지우기"
                        aria-label={armed === c.id ? "한 번 더 누르면 지웁니다" : "사례 지우기"}
                        onClick={twice(c.id, () => run(() => historyApi.deleteCase(c.id), "지웠습니다."))}>
                        {armed === c.id ? "한 번 더" : <Trash2 className="h-4 w-4" aria-hidden />}</button>
                    </div>
                  </li>))}</ul>
              ) : <Empty compact title="남긴 사례가 없습니다">놓친 조건과 확인 방법을 한 문장으로 남기면 비슷한 검토에서 먼저 대조합니다.</Empty>}
              {data.available && (
                <form className="mem-edit" onSubmit={(e) => { e.preventDefault(); void run(() => historyApi.addCase(form), "남겼습니다.").then(() => setForm({ ...form, text: "", source_ref: "" })); }}>
                  <label><span className="label">종류</span>
                    <select className="input" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
                      {Object.entries(data.case_kinds).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                    </select></label>
                  <label><span className="label">업무</span>
                    <select className="input" value={form.work_kind} onChange={(e) => setForm({ ...form, work_kind: e.target.value })}>
                      {Object.entries(data.work_kinds).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                    </select></label>
                  <label><span className="label">사례(측정값 · 설계값은 적지 않습니다)</span>
                    <textarea className="input" rows={2} maxLength={400} value={form.text} onChange={(e) => setForm({ ...form, text: e.target.value })} /></label>
                  <label><span className="label">원본 번호(선택)</span>
                    <input className="input" maxLength={120} value={form.source_ref} onChange={(e) => setForm({ ...form, source_ref: e.target.value })} /></label>
                  <label className="flex items-center gap-2"><input type="checkbox" checked={form.verified} onChange={(e) => setForm({ ...form, verified: e.target.checked })} />
                    <span>시험 · 검토로 확인한 방법</span></label>
                  <div className="mem-acts"><button className="btn-ghost" disabled={busy || form.text.trim().length < 4}>{busy ? "저장 중" : "남기기"}</button></div>
                </form>
              )}
            </section>
          )}
          {data.consent.ranking.on && (
            <section aria-label="추천 순서 비교">
              <h3>추천 순서 비교</h3>
              <p className="sec-note">{latest ? `${latest.verdict_label} · 앞 기간 ${latest.prep_n}건 · 뒤 기간 ${latest.eval_n}건. ${latest.note}` : "아직 비교하지 않았습니다."}</p>
              <div className="mem-acts">
                <button type="button" className="btn-ghost" disabled={busy || !data.available} onClick={() => void run(() => historyApi.compare(), "비교했습니다. 실제 추천 순서는 그대로입니다.")}>지금 비교</button>
              </div>
            </section>
          )}
          <p className="sec-note">나에게만 보입니다. 글 본문 · 화면 녹화 · 키 입력은 모으지 않고 수정의 종류만 남깁니다. 비교 결과는 기록일 뿐 추천 순서를 바꾸지 않습니다.
            「다음에도」로 고른 것은 내 기억으로 옮겨져, 여기서 전부 지워도 내 기억에 남습니다.</p>
          {(data.consent.behavior.on || data.consent.ranking.on || data.candidates.length > 0) && (
            <div className="mem-acts">
              <button type="button" className={`btn-quiet ${armed === "all" ? "is-armed" : ""}`} disabled={busy}
                onClick={twice("all", () => run(() => historyApi.forget(), "모두 끄고 지웠습니다."))}>{armed === "all" ? "한 번 더 · 전부 지움" : "전부 끄고 지우기"}</button>
            </div>
          )}
        </div>
      )}
    </Card>
  );
}

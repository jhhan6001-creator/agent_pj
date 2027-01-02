// Platform 4.85.0 · 내 설정 › 내 기억 (ADR 085)
//  코파일럿에게 가르친 것의 전부: 무엇을 · 어디에 쓰는지 · 언제 어떤 말로 배웠는지. 고치고 지울 수 있다. 본인에게만 보인다
import { useState } from "react";
import { Trash2 } from "lucide-react";
import { api, type CopilotMemory } from "../api/client";
import { useArmed } from "../hooks/useArmed";
import useLoad from "../hooks/useLoad";
import useSettingsChange from "../hooks/useSettingsChange";
import { learnedAt, scopeWord } from "../lib/memory";
import { IconEdit } from "./icons/AxIcons";
import LoadState, { LoadFail, STALE } from "./LoadState";
import { Card, Empty } from "./ui";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

export default function MemorySettings({ toast }: { toast: Toast }) {
  const { data, lost, load } = useLoad(() => api.memories());
  const { armed, twice } = useArmed<string>();
  const [edit, setEdit] = useState<{ id: string; text: string; scope: string } | null>(null);
  const [busy, setBusy] = useState(false);
  useSettingsChange("memory", load);

  const run = async (fn: () => Promise<unknown>, say: string) => {
    if (busy) return;
    setBusy(true);
    try { await fn(); setEdit(null); toast(say, "ok"); await load(); }
    catch (e: any) { toast(e.message || "처리하지 못했습니다.", "err"); }
    finally { setBusy(false); }
  };
  const row = (m: CopilotMemory) => edit?.id === m.id ? (
    <li key={m.id} className="mem-edit">
      <form onSubmit={(e) => { e.preventDefault(); void run(() => api.editMemory(m.id, { text: edit.text, scope_project_id: edit.scope }), "고쳤습니다. 다음 답부터 적용합니다."); }}>
        <label><span className="label">기억할 내용</span>
          <textarea className="input" rows={2} autoFocus maxLength={data?.max_text ?? 200} value={edit.text} onChange={(e) => setEdit({ ...edit, text: e.target.value })} /></label>
        <label><span className="label">쓰는 곳</span>
          <select className="input" value={edit.scope} onChange={(e) => setEdit({ ...edit, scope: e.target.value })}>
            <option value="">모든 곳</option>
            {edit.scope && !data?.projects.some((p) => p.id === edit.scope) && <option value={edit.scope}>{m.scope_name}</option>}
            {data?.projects.map((p) => <option key={p.id} value={p.id}>{p.name}에서만</option>)}
          </select></label>
        <div className="mem-acts">
          <button className="btn-ghost" disabled={busy || edit.text.trim().length < 2}>{busy ? "저장 중" : "저장"}</button>
          <button type="button" className="btn-quiet" onClick={() => setEdit(null)}>취소</button>
        </div>
      </form>
    </li>
  ) : (
    <li key={m.id}>
      <div><b>{m.text}</b>
        <small>{m.status === "off" && "꺼 둠 · "}{scopeWord(m)} · {learnedAt(m)}</small>
        {m.said && m.origin !== "legacy" && m.said.replace(/[.!~\s]+$/, "") !== m.text && <small>한 말 「{m.said}」</small>}</div>
      <div className="mem-acts">
        {m.status === "off" && <button type="button" className="btn-quiet" disabled={busy} onClick={() => void run(() => api.editMemory(m.id, { active: true }), "켰습니다. 다음 답부터 적용합니다.")}>켜기</button>}
        <button type="button" className="btn-quiet is-icon" aria-label={`「${m.text}」 고치기`} title="고치기" onClick={() => setEdit({ id: m.id, text: m.text, scope: m.scope_project_id })}><IconEdit className="h-4 w-4" /></button>
        <button type="button" className={`btn-quiet ${armed === m.id ? "is-armed" : "is-icon"}`} disabled={busy} title="지우기"
          aria-label={armed === m.id ? "한 번 더 누르면 지웁니다" : `「${m.text}」 지우기`}
          onClick={twice(m.id, () => run(() => api.deleteMemory(m.id), "지웠습니다. 다음 답부터 쓰지 않습니다."))}>
          {armed === m.id ? "한 번 더" : <Trash2 className="h-4 w-4" aria-hidden />}</button>
      </div>
    </li>
  );

  return (
    <Card title={<>내 기억{!!data?.items.length && <span className="sec-n num ml-2">{data.items.length}</span>}</>}>
      {!data ? <LoadState what="기억을" lost={lost} retry={load} rows={2} /> : (
        <div className="mem-book" data-memory-book>
          {lost && <LoadFail flush word={STALE} retry={load}>{lost}</LoadFail>}
          {data.proposed.length > 0 && (
            <section aria-label="물어본 것">
              <h3>다음에도 이렇게 할까요?</h3>
              <ul className="mem-list">{data.proposed.map((m) => (
                <li key={m.id}>
                  <div><b>{m.text}</b><small>{scopeWord(m)} · {learnedAt(m)}</small></div>
                  <div className="mem-acts">
                    <button type="button" className="btn-ghost" disabled={busy} onClick={() => void run(() => api.acceptMemory(m.id), "기억했습니다.")}>기억하기</button>
                    <button type="button" className="btn-quiet" disabled={busy} onClick={() => void run(() => api.declineMemory(m.id), "기억하지 않습니다.")}>아니요</button>
                  </div>
                </li>))}</ul>
            </section>
          )}
          {data.items.length ? <ul className="mem-list" aria-label="기억한 것">{data.items.map(row)}</ul>
            : <Empty compact title="아직 기억한 것이 없습니다">코파일럿에게 「앞으로 결론부터 말해줘」나 「기억해줘: 보고서는 한 장으로 쓰는 것」처럼 말하면 여기에 쌓입니다.</Empty>}
          <p className="sec-note">나에게만 보이고 내 코파일럿과 나의 워크스페이스의 답에만 씁니다. 과제 기준 · 팀 규칙 · 권한보다 앞서지 않습니다. 비밀번호와 설계값은 기억하지 않습니다.
            「올라오면 알려줘」로 맡긴 일은 코파일럿 위쪽 「내 관심·지시사항」에 있습니다.</p>
        </div>
      )}
    </Card>
  );
}

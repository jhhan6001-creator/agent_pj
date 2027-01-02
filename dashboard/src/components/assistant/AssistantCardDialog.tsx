// Platform 4.71.0 · 비서 설정 (09장 2 · 3 · 5절, ADR 072)
//  개인 카드(근무 시간 · 요일 · 먼저 볼 시간대 · 집중 시간 · 개인화), 습관 제안(받아들인 뒤에만 저장), 숨긴 제안과 해제,
//  「무엇을 기억했는지 / 어디에 쓰는지 / 언제 지워지는지」. 개인화를 끄면 빈 시간 후보는 이른 순으로만 보인다.
import { useState } from "react";
import { api, type AssistantHome, type AssistantPrefs, type Span } from "../../api/client";
import { SheetDialog, useSheet } from "../SheetDialog";

const DAYS = ["월", "화", "수", "목", "금", "토", "일"];
type Draft = Pick<AssistantPrefs, "work" | "workdays" | "prefer" | "focus" | "personal">;

function SpanRows({ label, rows, onChange, max = 4 }: { label: string; rows: Span[]; onChange: (r: Span[]) => void; max?: number }) {
  return (
    <fieldset className="wide pa-spans"><legend className="label">{label}</legend>
      {rows.map(([a, b], i) => <span key={i} className="pa-row">
        <input className="input" type="time" step={600} value={a} aria-label={`${label} ${i + 1} 시작`} onChange={(e) => onChange(rows.map((r, j) => j === i ? [e.target.value, r[1]] : r))} />
        <span aria-hidden>~</span>
        <input className="input" type="time" step={600} value={b} aria-label={`${label} ${i + 1} 끝`} onChange={(e) => onChange(rows.map((r, j) => j === i ? [r[0], e.target.value] : r))} />
        <button type="button" className="btn-quiet" onClick={() => onChange(rows.filter((_, j) => j !== i))}>빼기</button></span>)}
      {rows.length < max && <button type="button" className="btn-quiet" onClick={() => onChange([...rows, ["14:00", "15:00"]])}>시간대 더하기</button>}
    </fieldset>
  );
}

export default function AssistantCardDialog({ home, onClose, onChanged, toast }: {
  home: AssistantHome; onClose: () => void; onChanged: () => void; toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const sheet = useSheet(onClose);
  const [d, setD] = useState<Draft>({ work: home.prefs.work, workdays: home.prefs.workdays, prefer: home.prefs.prefer, focus: home.prefs.focus, personal: home.prefs.personal });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const run = async (fn: () => Promise<unknown>, say: string) => {
    if (busy) return;
    setBusy(true); setErr("");
    try { await fn(); toast(say, "ok"); onChanged(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const save = () => run(async () => { await api.assistantPrefs(d); sheet.close(); }, "개인 카드를 저장했습니다. 다음 시간 찾기부터 적용합니다.");
  return (
    <SheetDialog sheet={sheet} title="비서 설정" kicker="정한 것만 기억하고, 언제든 지울 수 있습니다" width={720} locked={busy}
      footer={<button type="button" className="btn-primary" onClick={save} disabled={busy}>{busy ? "저장 중" : "저장"}</button>}>
      {err && <p role="alert" className="rig-err">{err}</p>}
      {home.offer && <div className="pa-note" role="status"><p>{home.offer.text} <small>({home.offer.seen})</small></p>
        <span className="pa-row"><button type="button" className="btn-primary" disabled={busy} onClick={() => run(() => api.assistantOffer(home.offer!.key, true), "이 시간대를 먼저 보겠습니다.")}>이 시간대 먼저 보기</button>
          <button type="button" className="btn-ghost" disabled={busy} onClick={() => run(() => api.assistantOffer(home.offer!.key, false), "다시 묻지 않겠습니다.")}>아니요</button></span></div>}
      <div className="rig-form" role="group" aria-label="개인 카드">
        <label className="wide pa-switch"><input type="checkbox" checked={d.personal} onChange={(e) => setD({ ...d, personal: e.target.checked })} />
          <span><b>개인화</b> <small>끄면 먼저 볼 시간대 · 집중 시간을 쓰지 않고 이른 순으로 보입니다. 숨긴 제안은 그대로 숨깁니다.</small></span></label>
        <SpanRows label="근무 시간" rows={d.work} onChange={(work) => setD({ ...d, work })} />
        <fieldset className="wide pa-days"><legend className="label">근무 요일</legend>
          {DAYS.map((name, i) => <label key={name}><input type="checkbox" checked={d.workdays.includes(i)} onChange={(e) => setD({ ...d, workdays: e.target.checked ? [...d.workdays, i].sort() : d.workdays.filter((x) => x !== i) })} />{name}</label>)}</fieldset>
        <SpanRows label="먼저 볼 시간대" rows={d.prefer} onChange={(prefer) => setD({ ...d, prefer })} />
        <fieldset className="wide pa-spans"><legend className="label">집중 시간 (후보에서 뒤로 보냄)</legend>
          {d.focus.map(([wd, a, b], i) => <span key={i} className="pa-row">
            <select className="input" value={wd} aria-label={`집중 시간 ${i + 1} 요일`} onChange={(e) => setD({ ...d, focus: d.focus.map((f, j) => j === i ? [Number(e.target.value), f[1], f[2]] : f) })}>
              <option value={-1}>매일</option>{DAYS.map((n, k) => <option key={n} value={k}>{n}</option>)}</select>
            <input className="input" type="time" step={600} value={a} aria-label={`집중 시간 ${i + 1} 시작`} onChange={(e) => setD({ ...d, focus: d.focus.map((f, j) => j === i ? [f[0], e.target.value, f[2]] : f) })} />
            <span aria-hidden>~</span>
            <input className="input" type="time" step={600} value={b} aria-label={`집중 시간 ${i + 1} 끝`} onChange={(e) => setD({ ...d, focus: d.focus.map((f, j) => j === i ? [f[0], f[1], e.target.value] : f) })} />
            <button type="button" className="btn-quiet" onClick={() => setD({ ...d, focus: d.focus.filter((_, j) => j !== i) })}>빼기</button></span>)}
          {d.focus.length < 6 && <button type="button" className="btn-quiet" onClick={() => setD({ ...d, focus: [...d.focus, [-1, "09:00", "10:00"]] })}>집중 시간 더하기</button>}
        </fieldset>
      </div>
      <section className="pa-list" aria-label="숨긴 제안">
        <h3>숨긴 제안 <span className="sec-n num">{home.hides.length}</span></h3>
        {home.hides.length === 0 ? <p className="pa-empty">숨긴 제안이 없습니다.</p> : <ul>{home.hides.map((h) => <li key={h.id}>
          <span><b>{h.label || h.suggestion_type || "제안"}</b><small>{h.mode_label} · {h.expires}{h.via === "slack" ? " · Slack 에서 숨김" : ""}</small></span>
          <button type="button" className="btn-quiet" disabled={busy} onClick={() => run(() => api.assistantUnhide(h.id), "다시 보이게 했습니다.")}>해제</button></li>)}</ul>}
      </section>
      <section className="pa-list" aria-label="기억한 것">
        <h3>기억한 것 <span className="sec-n num">{home.memory.length}</span></h3>
        {home.memory.length === 0 ? <p className="pa-empty">아직 기억한 것이 없습니다. 기본값으로 계산합니다.</p> : <ul>{home.memory.map((m) => <li key={`${m.kind}:${m.id}`}>
          <span><b>{m.what}</b><small>{m.source} · 쓰는 곳: {m.used_for} · {m.expires}</small></span>
          <button type="button" className="btn-quiet" disabled={busy} onClick={() => run(() => api.assistantForget(m.kind, m.id), "지웠습니다.")}>지우기</button></li>)}</ul>}
        <p className="sec-note">저장한 일정은 공식 기록이라 여기서 지우지 않습니다. 일정은 달력에서 취소합니다.</p>
      </section>
    </SheetDialog>
  );
}

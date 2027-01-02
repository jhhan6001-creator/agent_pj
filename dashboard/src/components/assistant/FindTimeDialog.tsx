// Platform 4.71.0 · 시간 찾기 (09장 4절, ADR 072). 장비 예약은 이번 범위에서 뺐다
//  1) 요청 문장이나 날짜 · 시간대 · 길이 · 준비 시간 · 참석자를 정한다. 「다음 목요일」처럼 두 주로 읽히면 한 번 고르게 한다.
//  2) 모두가 비어 있는 후보와 그 이유, 빠진 시간의 까닭을 보인다. 다른 사람은 「비어 있지 않음」만 보인다.
//  3) 후보를 고르면 참석자 · 장소 · 과제 · 안건 · 알림 · 회차를 미리 본다. 저장 직전 서버가 빈 시간을 다시 본다.
//     그 사이 바뀌었으면 저장하지 않고 같은 날의 다른 후보를 보인다. 같은 확인을 두 번 눌러도 일정은 하나다.
import { useMemo, useState } from "react";
import { api, ApiError, pickLabel, type AssistantHome, type PaConflict, type PaEventBody, type PaPreview, type Project, type SlotCandidate, type SlotResult } from "../../api/client";
import { SheetDialog, useSheet } from "../SheetDialog";
import { SegChoice } from "../SegTabs";

const PARTS = [{ id: "오전", label: "오전" }, { id: "오후", label: "오후" }, { id: "종일", label: "종일" }] as const;
type Part = (typeof PARTS)[number]["id"];
const newKey = () => `c${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`;

export default function FindTimeDialog({ home, projects, initialDate, onClose, onSaved }: {
  home: AssistantHome; projects: Project[]; initialDate: string; onClose: () => void; onSaved: (say: string, date: string) => void;
}) {
  const sheet = useSheet(onClose);
  const [text, setText] = useState("");
  const [choices, setChoices] = useState<{ date: string; label: string }[]>([]);
  const [day, setDay] = useState(initialDate);
  const [part, setPart] = useState<Part>("오후");
  const [duration, setDuration] = useState(30);
  const [prep, setPrep] = useState(0);
  const [who, setWho] = useState<string[]>([]);
  const [res, setRes] = useState<SlotResult | null>(null);
  const [pick, setPick] = useState<SlotCandidate | null>(null);
  const [form, setForm] = useState({ title: "", place: "", agenda: "", project_id: "", alarm_min: 10, count: 1 });
  const [preview, setPreview] = useState<PaPreview | null>(null);
  const [idem, setIdem] = useState(newKey);
  const [conflict, setConflict] = useState<PaConflict | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const names = useMemo(() => new Map(home.team.map((t) => [t.email, t.name])), [home.team]);

  const guard = async (fn: () => Promise<void>) => {
    if (busy) return;
    setBusy(true); setErr("");
    try { await fn(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const readText = () => guard(async () => {
    const r = await api.scheduleRead(text);
    setChoices(r.choices);
    if (r.date) setDay(r.date);
    if (r.part === "오전" || r.part === "오후") setPart(r.part);
    if (r.duration_min) setDuration(r.duration_min);
    if (!r.date && !r.choices.length) setErr("날짜를 읽지 못했습니다. 아래에서 날짜를 골라 주세요.");
  });
  const body = (): PaEventBody => ({
    title: form.title.trim(), date: pick!.date, start: pick!.start, end: pick!.end, attendees: who, project_id: form.project_id,
    place: form.place, agenda: form.agenda, alarm_min: form.alarm_min, repeat: form.count > 1 ? { count: form.count } : undefined,
    idem_key: idem, prep_min: prep,
  });
  const find = () => guard(async () => {
    setPick(null); setPreview(null); setConflict(null);
    // 종일은 서버가 09:00~18:00 안에서 각자의 근무 시간으로 좁힌다
    setRes(await api.scheduleFind({ date: day, part: part === "종일" ? "" : part, duration_min: duration, prep_min: prep, attendees: who }));
  });
  const choose = (c: SlotCandidate) => { setPick(c); setPreview(null); setConflict(null); setIdem(newKey()); };
  const showPreview = () => guard(async () => setPreview(await api.schedulePreview(body())));
  const save = () => guard(async () => {
    try {
      const r = await api.scheduleCreate(body());
      onSaved(r.created ? `${r.events[0].label}에 「${r.events[0].title}」을 저장했습니다${r.events.length > 1 ? ` (${r.events.length}회)` : ""}.`
        : `${r.duplicate} 새로 만들지 않았습니다.`, r.events[0].date);
      sheet.close();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) { setConflict(e.detail as PaConflict); setPreview(null); return; }
      throw e;
    }
  });

  const step = preview ? "확인" : pick ? "내용" : "후보";
  return (
    <SheetDialog sheet={sheet} title="시간 찾기" kicker={res ? `${res.day_label} · 한국시간` : "모두가 비어 있는 시간을 찾습니다"} width={760} locked={busy}
      note="장비 예약과 메일 · Slack 초대는 이번 기능에 없습니다"
      footer={preview ? <><button type="button" className="btn-ghost" onClick={() => setPreview(null)} disabled={busy}>고치기</button>
          <button type="button" className="btn-primary" onClick={save} disabled={busy}>{busy ? "다시 확인하는 중" : "빈 시간 다시 확인하고 저장"}</button></>
        : pick ? <button type="button" className="btn-primary" onClick={showPreview} disabled={busy || !form.title.trim()}>미리 보기</button>
        : <button type="button" className="btn-primary" onClick={find} disabled={busy || !day}>{busy ? "찾는 중" : "빈 시간 찾기"}</button>}>
      {err && <p role="alert" className="rig-err">{err}</p>}
      <p className="sr-only" aria-live="polite">{step} 단계</p>
      {!pick && <div className="rig-form" role="group" aria-label="조건">
        <label className="wide"><span className="label">요청 문장(선택)</span>
          <span className="pa-row"><input className="input" value={text} maxLength={200} placeholder="예: 다음 목요일 오후 30분" onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); void readText(); } }} />
            <button type="button" className="btn-ghost" onClick={readText} disabled={busy || !text.trim()}>읽기</button></span></label>
        {choices.length > 1 && <fieldset className="wide pa-choices"><legend className="label">어느 날인가요?</legend>
          {choices.map((c) => <label key={c.date}><input type="radio" name="pa-day" checked={day === c.date} onChange={() => setDay(c.date)} /> {c.label}</label>)}</fieldset>}
        <label><span className="label">날짜</span><input className="input" type="date" value={day} onChange={(e) => { setDay(e.target.value); setChoices([]); }} /></label>
        <div><span className="label">시간대</span><SegChoice label="시간대" value={part} onChange={setPart} items={PARTS.map((p) => ({ id: p.id, label: p.label }))} /></div>
        <label><span className="label">길이(분)</span><input className="input" type="number" min={10} max={480} step={10} value={duration} onChange={(e) => setDuration(Number(e.target.value) || 30)} /></label>
        <label><span className="label">준비 시간(분)</span><input className="input" type="number" min={0} max={120} step={5} value={prep} onChange={(e) => setPrep(Number(e.target.value) || 0)} /></label>
        <fieldset className="wide pa-people"><legend className="label">참석자 · 고른 {who.length}명</legend>
          {home.team.length === 0 ? <small>함께 볼 팀원이 아직 없습니다.</small> : home.team.map((t) => (
            <label key={t.email}><input type="checkbox" checked={who.includes(t.email)} onChange={(e) => setWho((w) => e.target.checked ? [...w, t.email] : w.filter((x) => x !== t.email))} />
              {t.name}{t.discipline && <small> · {t.discipline}</small>}</label>))}</fieldset>
      </div>}

      {conflict && <div className="pa-note" role="alert"><b>{conflict.message}</b>
        <ul>{conflict.conflicts.map((c, i) => <li key={i}>{c.date} · {names.get(c.email) || "나"} {c.why}</li>)}</ul>
        {conflict.alternatives.length ? <p>같은 날 다른 후보를 골라 주세요.</p> : <p>다른 날로 다시 찾아 주세요.</p>}</div>}

      {res && !preview && <section className="pa-result" aria-label="후보">
        {res.choose.map((c) => <p key={c.role} className="pa-warn">{c.role}: {c.why}</p>)}
        {res.unknown.length > 0 && <p className="pa-warn">확인 전: {res.unknown.join(", ")} (일정을 읽을 수 없어 빼고 계산했습니다)</p>}
        {res.off.map((o) => <p key={o.name} className="pa-warn">{o.name}: {o.why}</p>)}
        {(conflict?.alternatives.length ? conflict.alternatives : res.candidates).length === 0 ? <p className="pa-empty">이 조건으로는 모두가 비어 있는 시간이 없습니다.</p>
          : <ul className="pa-slots">{(conflict?.alternatives.length ? conflict.alternatives : res.candidates).map((c) => (
            <li key={c.start}><button type="button" aria-pressed={pick?.start === c.start && pick?.date === c.date} onClick={() => choose(c)}>
              <b className="num">{c.start}~{c.end}</b><span>{c.why}</span></button></li>))}</ul>}
        {res.gaps.length > 0 && <details className="pa-gaps"><summary>빠진 시간 {res.gaps.length}곳</summary>
          <ul>{res.gaps.map((g) => <li key={g.start}><span className="num">{g.start}~{g.end}</span> {g.why}</li>)}
            {res.short.map((g) => <li key={`s${g.start}`}><span className="num">{g.start}~{g.end}</span> {g.why}</li>)}</ul></details>}
      </section>}

      {pick && !preview && <div className="rig-form" role="group" aria-label="일정 내용">
        <p className="wide pa-picked">{pick.label} <button type="button" className="btn-quiet" onClick={() => setPick(null)}>다른 후보</button></p>
        <label className="wide"><span className="label">제목</span><input className="input" autoFocus value={form.title} maxLength={120} placeholder="예: 조립 검토" onChange={(e) => setForm({ ...form, title: e.target.value })} /></label>
        <label><span className="label">장소(선택)</span><input className="input" value={form.place} maxLength={120} onChange={(e) => setForm({ ...form, place: e.target.value })} /></label>
        <label><span className="label">과제(선택)</span><select className="input" value={form.project_id} onChange={(e) => setForm({ ...form, project_id: e.target.value })}>
          <option value="">과제 없음</option>{projects.map((p) => <option key={p.project_id} value={p.project_id}>{pickLabel(p, projects)}</option>)}</select></label>
        <label><span className="label">알림(분 전)</span><input className="input" type="number" min={0} max={1440} step={5} value={form.alarm_min} onChange={(e) => setForm({ ...form, alarm_min: Number(e.target.value) || 0 })} /></label>
        <label><span className="label">매주 반복(회)</span><input className="input" type="number" min={1} max={12} value={form.count} onChange={(e) => setForm({ ...form, count: Math.min(12, Math.max(1, Number(e.target.value) || 1)) })} /></label>
        <label className="wide"><span className="label">안건(선택)</span><textarea className="input min-h-[5rem]" value={form.agenda} maxLength={2000} onChange={(e) => setForm({ ...form, agenda: e.target.value })} /></label>
      </div>}

      {preview && <dl className="facts pa-preview" aria-label="저장할 내용">
        <div><dt>제목</dt><dd>{preview.title}</dd></div>
        <div><dt>시각</dt><dd>{preview.dates.map((d) => d.label).join(" · ")} {preview.time}</dd></div>
        <div><dt>참석</dt><dd>{[preview.owner.name, ...preview.attendees.map((a) => a.name)].join(", ")}</dd></div>
        {preview.place && <div><dt>장소</dt><dd>{preview.place}</dd></div>}
        {preview.project_id && <div><dt>과제</dt><dd>{preview.project_name || preview.project_id}</dd></div>}
        {preview.agenda && <div><dt>안건</dt><dd>{preview.agenda}</dd></div>}
        <div><dt>알림</dt><dd>{preview.alarm_min ? `${preview.alarm_min}분 전` : "없음"}</dd></div>
        <div><dt>보내는 것</dt><dd>{preview.sends} {preview.equipment}</dd></div>
      </dl>}
    </SheetDialog>
  );
}

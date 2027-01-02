// Platform 4.71.0 · 비서로 잡은 일정의 상세와 취소 (09장 4절 7, ADR 072)
//  취소는 원래 일정 번호로 한다. 반복 일정은 이번만 · 이후 회차 · 전체를 고르고, 따로 바꾼 회차는 그대로 둔다.
//  만든 사람만 취소한다. 참석자는 볼 수만 있다.
import { useState } from "react";
import { api, type CalEvent, type RepeatScope } from "../../api/client";
import { ask } from "../../lib/ask";
import { PersonTag, personName } from "../People";

const SCOPES: { id: RepeatScope; label: string }[] = [{ id: "this", label: "이번만" }, { id: "following", label: "이후 회차" }, { id: "all", label: "전체" }];

export function PaEventFacts({ e, people }: { e: CalEvent; people: Record<string, string> }) {
  const p = e.extendedProps;
  return (
    <div className="cal-detail">
      <dl className="facts">
        <div><dt>시각</dt><dd>{p.time_label}</dd></div>
        <div><dt>만든 사람</dt><dd><PersonTag email={p.owner_email} name={personName(people, p.owner_email)} /></dd></div>
        <div><dt>참석</dt><dd>{(p.attendees as string[]).length ? (p.attendees as string[]).join(", ") : "없음"}</dd></div>
        {p.place && <div><dt>장소</dt><dd>{p.place}</dd></div>}
        {p.series_id && <div><dt>반복</dt><dd>매주 · {p.seq}회차{p.exception ? " · 이 회차만 바꿈" : ""}</dd></div>}
        {p.notes && <div><dt>안건</dt><dd>{p.notes}</dd></div>}
      </dl>
      <p className="sec-note">비서로 잡은 일정입니다. 참석자에게 메일 · Slack 초대는 보내지 않았고, 장비 예약은 없습니다.</p>
    </div>
  );
}

export function PaEventActions({ e, onDone, toast }: { e: CalEvent; onDone: () => void; toast: (t: string, tone?: "info" | "ok" | "err") => void }) {
  const p = e.extendedProps;
  const [scope, setScope] = useState<RepeatScope>("this");
  const [busy, setBusy] = useState(false);
  if (!p.mine) return null;
  const cancel = async () => {
    const word = p.series_id ? SCOPES.find((s) => s.id === scope)!.label : "";
    if (!(await ask({ title: `「${e.title}」${word ? ` ${word}` : ""} 일정을 취소할까요?`, body: "취소 기록은 남습니다. 참석자의 달력에서도 빠집니다.", ok: "일정 취소", danger: true }))) return;
    setBusy(true);
    try {
      const r = await api.scheduleCancel(p.ref_id, p.series_id ? scope : "this");
      const kept = r.kept_exceptions.length ? ` 따로 바꾼 회차 ${r.kept_exceptions.length}건은 그대로 두었습니다.` : "";
      toast(r.already ? "이미 취소한 일정입니다." : `${r.cancelled.length}건을 취소했습니다.${kept}`, "ok");
      onDone();
    } catch (x) { toast((x as Error).message, "err"); } finally { setBusy(false); }
  };
  return <>
    {p.series_id && <select className="input mr-auto" value={scope} aria-label="취소할 범위" onChange={(x) => setScope(x.target.value as RepeatScope)}>
      {SCOPES.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}</select>}
    <button type="button" className="btn-danger" onClick={cancel} disabled={busy}>{busy ? "취소 중" : "일정 취소"}</button>
  </>;
}

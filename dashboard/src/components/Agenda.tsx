// Platform 4.30.0 · 일정 한 건을 그리는 한 곳 (ADR 050)
//  월간 · 주간 칸, 목록, 휴대폰에서 고른 날, 기간 요약이 모두 같은 표시와 같은 글자를 쓴다.
//  ◆ 마일스톤 · ● 미팅 · ▲■ 병목 · ✓ 끝난 일. 색은 살펴야 할 때(기한 지남 · 오늘 마감 · 병목)에만 붙는다
import { useMemo, type ReactNode } from "react";
import { Check } from "lucide-react";
import type { CalEvent } from "../api/client";
import { addDays, agenda, calTitle, eventClock, eventEndDay, eventState, ownerOf, weekdayOf, type EventState, type Period } from "../lib/calendar";
import { fmtDay } from "../lib/dates";
import { glue } from "../lib/text";
import { dateText } from "../lib/when";
import { StatusMark } from "./Glyphs";
import { PersonAvatar, personName } from "./People";
import { ProjectThumb } from "./ProjectThumb";
import { Word } from "./ui";

type Names = Record<string, string>;
export const KIND_LABEL: Record<CalEvent["extendedProps"]["kind"], string> = { milestone: "마일스톤", meeting: "미팅 · 리뷰", bottleneck: "병목 · 지연" };

export function EventMark({ state }: { state: Pick<EventState, "shape" | "tone"> }) {
  return <span className="ev-mark" data-tone={state.tone} aria-hidden>{state.shape === "check" ? <Check size={11} strokeWidth={2.75} /> : <StatusMark shape={state.shape} />}</span>;
}

/** 달력 칸 안의 일정. 상세와 목록에서는 전체 제목을 읽을 수 있다. 화면에서 이미 거른 과제 · 담당은 되풀이하지 않는다 */
export function EventFace({ e, today, people, time, rich = false, hide = {} }: {
  e: CalEvent; today: string; people: Names; time?: string; /** 한 주 보기: 얼굴과 과제 그림까지 */ rich?: boolean; hide?: { project?: boolean; owner?: boolean };
}) {
  const p = e.extendedProps, s = eventState(e, today);
  const who = hide.owner ? "" : personName(people, ownerOf(e)), project = hide.project ? "" : glue(p.project_name || "");
  const word = s.shape === "check" ? "" : s.word;
  return (
    <span className="cal-ev" data-done={s.shape === "check" || undefined}>
      <EventMark state={s} />
      <span className="min-w-0">
        <span className="fc-event-title"><span className="sr-only">{KIND_LABEL[p.kind]} </span>{calTitle(e.title)}</span>
        {(time || word || (!rich && (who || project))) && (
          <span className="cal-ev-meta">
            {time && <span className="cal-ev-time num">{time}</span>}
            {word && <b data-tone={s.tone}>{word}</b>}
            {!rich && who && <span className="cal-ev-context">{who}</span>}
            {!rich && project && <span className="cal-ev-context">{project}</span>}
          </span>
        )}
        {rich && project && <span className="cal-ev-tag">{p.project_id && <ProjectThumb id={p.project_id} size={20} />}<span>{project}</span></span>}
        {rich && who && <span className="cal-ev-tag"><PersonAvatar name={who} size={20} /><span>{who}</span></span>}
      </span>
    </span>
  );
}

/** 목록의 한 줄. 줄 전체가 상세를 여는 단추다 */
export function AgendaRow({ e, today, people, onOpen, hide = {} }: {
  e: CalEvent; today: string; people: Names; onOpen: (e: CalEvent) => void; hide?: { project?: boolean; owner?: boolean };
}) {
  const p = e.extendedProps, s = eventState(e, today);
  const who = hide.owner ? "" : personName(people, ownerOf(e));
  const last = e.end ? addDays(eventEndDay(e), -1) : "";
  const time = eventClock(e);
  return (
    <button type="button" className="agenda-row" data-done={s.shape === "check" || undefined} onClick={() => onOpen(e)}>
      <EventMark state={s} />
      <span className="agenda-title"><span className="sr-only">{KIND_LABEL[p.kind]} </span>{calTitle(e.title)}</span>
      <span className="agenda-meta">
        <span className="agenda-tag">{!hide.project && p.project_id && <ProjectThumb id={p.project_id} size={20} />}<span>{hide.project ? "" : glue(p.project_name || "")}</span></span>
        <span className="agenda-tag">{who && <PersonAvatar name={who} size={20} />}<span>{who}</span></span>
      </span>
      <span className="agenda-end">
        {time && <small className="num">{time}</small>}
        {s.word && <Word tone={s.tone}>{s.word}</Word>}
        {p.kind === "bottleneck" && last > e.start.slice(0, 10) && <small className="num">{fmtDay(e.start.slice(0, 10))} ~ {fmtDay(last)}</small>}
      </span>
    </button>
  );
}

/** 날짜가 왼쪽 눈금, 일정이 오른쪽 줄. 오늘에만 불이 켜진다 */
export function Agenda({ events, period, today, people, onOpen, hide, empty }: {
  events: CalEvent[]; period: Period; today: string; people: Names; onOpen: (e: CalEvent) => void; hide?: { project?: boolean; owner?: boolean }; empty: ReactNode;
}) {
  const { ongoing, days } = useMemo(() => agenda(events, period, today), [events, period.start, period.end, today]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!ongoing.length && !days.some((d) => d.items.length)) return <>{empty}</>;
  const rows = (items: CalEvent[]) => <ul>{items.map((e) => <li key={e.id}><AgendaRow e={e} today={today} people={people} onOpen={onOpen} hide={hide} /></li>)}</ul>;
  return (
    <div className="agenda">
      {ongoing.length > 0 && <section aria-label="앞서 시작해 이어지는 병목"><h3 className="agenda-lead">이어지는 병목</h3>{rows(ongoing)}</section>}
      {days.map(({ day, items }) => (
        <section key={day} data-today={day === today || undefined} aria-label={`${dateText(day)}${day === today ? " 오늘" : ""} 일정 ${items.length}건`}>
          <h3 aria-hidden><b className="num">{day.slice(5, 7) === period.start.slice(5, 7) ? Number(day.slice(8)) : `${Number(day.slice(5, 7))}/${Number(day.slice(8))}`}</b><span>{weekdayOf(day)}</span></h3>
          {items.length ? rows(items) : <p>오늘은 일정이 없습니다.</p>}
        </section>
      ))}
    </div>
  );
}

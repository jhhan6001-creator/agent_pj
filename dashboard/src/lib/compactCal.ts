// Platform 4.69.0 · 축약 달력의 계산 (UX-01, ADR 070). 순수 함수만 둔다
//  · 모양은 화면 폭이 아니라 달력이 놓인 상자의 폭으로 정한다. 넓은 모니터의 좁은 판에도 같은 규칙이 든다
//  · 7칸이 들어가지 않으면 칸을 억지로 줄이지 않고 한 주 목록으로 바꾼다
//  · 하루의 건수는 일정 번호로 센다. 여러 날에 걸친 일정은 시작한 날에 「시작」, 그 뒤 날에 「계속」으로 적는다
import type { CalEvent } from "../api/client";
import { addDays, calTitle, eventClock, eventEndDay, eventState, gridOf, inDay, isDay, periodOf, sortDay, weekdayOf, type EventState } from "./calendar";

export type CompactMode = "rich" | "dots" | "list";
/** 7칸 × 84px: 칸 안에 시각과 두 줄 제목이 들어간다 */
export const RICH_MIN = 588;
/** 7칸 × 38px: 날짜 · 표시 점 · 건수만. 이보다 좁으면(확대 · 좁은 판) 한 주 목록 */
export const DOTS_MIN = 266;

export function compactMode(width: number): CompactMode {
  if (!(width > 0)) return "dots"; // 아직 재지 못했다: 가장 흔한 모양으로 그려 두고 잰 뒤 바꾼다
  return width >= RICH_MIN ? "rich" : width >= DOTS_MIN ? "dots" : "list";
}

/** 칸 안의 첫 줄. 시각(또는 시작 · 계속), 제목, 같은 날 남은 건수를 한 묶음으로 */
export interface CellLead { id: string; when: string; title: string; span: "" | "start" | "cont"; state: EventState }
export interface DayCell {
  day: string; inMonth: boolean; today: boolean;
  /** 보이는 숫자. 이달이 아닌 날과 달의 첫날은 「12/1」처럼 달을 붙여 모양과 글자로도 가른다 */
  label: string;
  ids: string[]; count: number; lead: CellLead | null; rest: number; marks: EventState[];
}

const SPAN_WORD = { start: "시작", cont: "계속" } as const;

function uniq(events: CalEvent[]): CalEvent[] {
  const seen = new Set<string>();
  return events.filter((e) => (seen.has(e.id) ? false : (seen.add(e.id), true)));
}

/** 그날 일정 한 건의 자리: 하루짜리 · 여러 날의 시작 · 여러 날의 계속 */
export function spanOf(e: CalEvent, day: string): "" | "start" | "cont" {
  const s = e.start.slice(0, 10);
  if (eventEndDay(e) <= addDays(s, 1)) return "";
  return day === s ? "start" : "cont";
}

export function leadOf(e: CalEvent, day: string, today: string): CellLead {
  const span = spanOf(e, day);
  return { id: e.id, when: span === "cont" ? SPAN_WORD.cont : eventClock(e) || (span === "start" ? SPAN_WORD.start : ""), title: calTitle(e.title), span, state: eventState(e, today) };
}

export function dayItems(events: CalEvent[], day: string): CalEvent[] {
  // 이어지는 일정은 그날 새로 시작한 일 뒤로 보낸다(시작한 날에 이미 읽었다)
  const list = sortDay(uniq(events).filter((e) => inDay(e, day)));
  return [...list.filter((e) => spanOf(e, day) !== "cont"), ...list.filter((e) => spanOf(e, day) === "cont")];
}

export function cellOf(events: CalEvent[], day: string, month: string, today: string): DayCell {
  const items = dayItems(events, day);
  const inMonth = day.slice(0, 7) === month;
  return {
    day, inMonth, today: day === today,
    label: !inMonth || day.endsWith("-01") ? `${Number(day.slice(5, 7))}/${Number(day.slice(8))}` : String(Number(day.slice(8))),
    ids: items.map((e) => e.id), count: items.length,
    lead: items[0] ? leadOf(items[0], day, today) : null, rest: Math.max(0, items.length - 1),
    marks: items.slice(0, 3).map((e) => eventState(e, today)),
  };
}

/** 월간 표: 월요일부터 한 주씩. total 은 이달에 걸친 일정의 번호 수(날마다 더한 값이 아니다) */
export function monthCells(events: CalEvent[], cursor: string, today: string): { weeks: DayCell[][]; total: number } {
  const { start, end } = gridOf("month", cursor);
  const month = cursor.slice(0, 7), p = periodOf("month", cursor);
  const weeks: DayCell[][] = [];
  for (let d = start; d < end; d = addDays(d, 1)) {
    if (!weeks.length || weeks[weeks.length - 1].length === 7) weeks.push([]);
    weeks[weeks.length - 1].push(cellOf(events, d, month, today));
  }
  const total = uniq(events).filter((e) => e.start.slice(0, 10) < p.end && eventEndDay(e) > p.start).length;
  return { weeks, total };
}

/** 한 주 목록(좁을 때). 고른 날이 든 주 */
export function weekCells(events: CalEvent[], cursor: string, today: string): DayCell[] {
  const { start } = periodOf("week", cursor);
  return Array.from({ length: 7 }, (_, i) => cellOf(events, addDays(start, i), cursor.slice(0, 7), today));
}

/** 한 줄 요약: 「14:00 합동 검토 +1」. 화면 낭독기와 목록이 같은 말을 쓴다 */
export function leadText(c: Pick<DayCell, "lead" | "rest">): string {
  if (!c.lead) return "";
  return [c.lead.when, c.lead.title].filter(Boolean).join(" ") + (c.rest ? ` +${c.rest}` : "");
}

/** 날짜 칸을 읽는 말: 「12월 29일 월요일, 오늘, 일정 2건, 14:00 합동 검토 +1, 다른 달」 */
export function cellSpeech(c: DayCell, selected: boolean, ready: boolean): string {
  const [, m, d] = c.day.split("-").map(Number);
  return [
    `${m}월 ${d}일 ${weekdayOf(c.day)}요일`,
    c.today && "오늘", selected && "선택됨",
    ready ? (c.count ? `일정 ${c.count}건, ${leadText(c)}` : "일정 없음") : "일정을 읽는 중",
    !c.inMonth && "다른 달",
  ].filter(Boolean).join(", ");
}

/** 다른 달의 같은 날. 31일에서 한 달 옮기면 그 달의 마지막 날 */
export function addMonths(day: string, n: number): string {
  const [y, m, d] = day.split("-").map(Number);
  const t = new Date(Date.UTC(y, m - 1 + n, 1));
  const last = new Date(Date.UTC(t.getUTCFullYear(), t.getUTCMonth() + 1, 0)).getUTCDate();
  return new Date(Date.UTC(t.getUTCFullYear(), t.getUTCMonth(), Math.min(d, last))).toISOString().slice(0, 10);
}

/** 달력 칸에서 누른 키가 옮겨 갈 날. 해당 없는 키는 null.
 *  월간: ← → 하루, ↑ ↓ 한 주, Home · End 주의 처음 · 끝, PageUp · PageDown 한 달(Shift 는 한 해)
 *  한 주 목록: 줄이 세로라 ↑ ↓ 가 하루, PageUp · PageDown 이 한 주 */
export function keyMove(day: string, key: string, shift: boolean, mode: CompactMode): string | null {
  if (!isDay(day)) return null;
  const list = mode === "list";
  const wk = periodOf("week", day).start;
  switch (key) {
    case "ArrowLeft": return addDays(day, -1);
    case "ArrowRight": return addDays(day, 1);
    case "ArrowUp": return addDays(day, list ? -1 : -7);
    case "ArrowDown": return addDays(day, list ? 1 : 7);
    case "Home": return wk;
    case "End": return addDays(wk, 6);
    case "PageUp": return list ? addDays(day, -7) : addMonths(day, shift ? -12 : -1);
    case "PageDown": return list ? addDays(day, 7) : addMonths(day, shift ? 12 : 1);
    default: return null;
  }
}

/** 일정 상세의 「언제」: 「14:00 ~ 15:30」 · 「12월 29일 ~ 31일」 · 「종일」 */
export function whenLine(e: CalEvent): string {
  const s = e.start.slice(0, 10), last = addDays(eventEndDay(e), -1);
  const md = (d: string) => `${Number(d.slice(5, 7))}월 ${Number(d.slice(8))}일`;
  const clock = eventClock(e), endClock = !e.allDay && e.end ? e.end.slice(11, 16) : "";
  if (last > s) return `${md(s)}${clock ? ` ${clock}` : ""} ~ ${last.slice(5, 7) === s.slice(5, 7) ? `${Number(last.slice(8))}일` : md(last)}${endClock && endClock !== "00:00" ? ` ${endClock}` : ""}`;
  if (!clock) return "종일";
  return endClock && endClock !== clock ? `${clock} ~ ${endClock}` : clock;
}

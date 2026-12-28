// Platform 4.30.0 · 달력의 날짜 계산과 일정 표시 (순수 함수, ADR 050)
//  월간 · 주간 · 목록 · 연간이 같은 「기간」과 같은 「표시」를 쓴다. 화면마다 따로 세던 날짜를 여기로 모았다
import type { AnnualRow, CalEvent } from "../api/client";
import type { MarkShape } from "../components/Glyphs";
import type { WordTone } from "../components/ui";
import { dayWord } from "./dates";
import { knit } from "./text";

export type CalView = "month" | "week" | "list" | "annual";
export type Unit = "week" | "month" | "year";
/** end 는 다음 기간의 첫날(그날은 들지 않는다) */
export interface Period { start: string; end: string }

const DAY = 86_400_000;
const utc = (d: string) => Date.parse(`${d.slice(0, 10)}T00:00:00Z`);
const iso = (t: number) => new Date(t).toISOString().slice(0, 10);
export const isDay = (d: string) => /^\d{4}-\d{2}-\d{2}$/.test(d);
export const addDays = (d: string, n: number) => iso(utc(d) + n * DAY);
export const dayGap = (from: string, to: string) => Math.round((utc(to) - utc(from)) / DAY);
export const within = (p: Period, d: string) => d >= p.start && d < p.end;

export function periodOf(unit: Unit, d: string): Period {
  const [y, m] = d.split("-").map(Number);
  if (unit === "year") return { start: `${y}-01-01`, end: `${y + 1}-01-01` };
  if (unit === "month") return { start: iso(Date.UTC(y, m - 1, 1)), end: iso(Date.UTC(y, m, 1)) };
  const start = addDays(d, -((new Date(utc(d)).getUTCDay() + 6) % 7)); // 한 주는 월요일부터
  return { start, end: addDays(start, 7) };
}

/** 월간 표에 보이는 날까지 넓힌 기간(앞뒤 달의 남는 칸) */
export function gridOf(unit: Unit, d: string): Period {
  const p = periodOf(unit, d);
  return unit === "month" ? { start: periodOf("week", p.start).start, end: periodOf("week", addDays(p.end, -1)).end } : p;
}

/** 앞뒤 기간으로 옮긴 기준일. 오늘이 든 기간이면 오늘, 아니면 그 기간의 첫날 */
export function shiftPeriod(unit: Unit, d: string, step: 1 | -1, today: string): string {
  const cur = periodOf(unit, d);
  const next = periodOf(unit, step > 0 ? cur.end : addDays(cur.start, -1));
  return within(next, today) ? today : next.start;
}

/** 「2026년」 · 「2026년 12월」 · 「12월 21일 ~ 27일」 */
export function periodText(unit: Unit, d: string, today: string): string {
  const { start, end } = periodOf(unit, d);
  const [y, m, a] = start.split("-").map(Number);
  if (unit === "year") return `${y}년`;
  if (unit === "month") return `${y}년 ${m}월`;
  const [, lm, la] = addDays(end, -1).split("-").map(Number);
  return `${start.slice(0, 4) === today.slice(0, 4) ? "" : `${y}년 `}${m}월 ${a}일 ~ ${lm === m ? "" : `${lm}월 `}${la}일`;
}

export const WEEKDAYS = ["일", "월", "화", "수", "목", "금", "토"];
export const weekdayOf = (d: string) => WEEKDAYS[new Date(utc(d)).getUTCDay()];

/* ── 일정 하나 ─────────────────────────────────────────────────────────────── */

/** 병목 제목 끝의 「D+7」, 긴급업무 제목 앞의 머리표는 같은 줄에 따로 적으므로 뺀다 */
export const calTitle = (t: string) => knit(t.replace(/^\[#긴급업무\]\s*/, "").replace(/ D\+\d+$/, ""));
export const isUrgent = (e: CalEvent) => e.id.startsWith("urg:");
export const ownerOf = (e: CalEvent): string => {
  const p = e.extendedProps;
  return (p.kind === "bottleneck" ? p.owner_email : p.owner_email || p.project_owner) || "";
};
/** 종일 일정은 종료일을 포함하지 않는다. 자정 이후에 끝난 시각 일정은 종료일에도 표시한다. */
export function eventEndDay(e: CalEvent): string {
  const start = e.start.slice(0, 10), end = (e.end ?? "").slice(0, 10);
  if (end <= start) return addDays(start, 1);
  const time = e.end?.slice(11, 16);
  return e.allDay || !time || time === "00:00" ? end : addDays(end, 1);
}

export const inDay = (e: CalEvent, d: string) => e.start.slice(0, 10) <= d && d < eventEndDay(e);
export const eventClock = (e: CalEvent) => e.allDay ? "" : e.start.slice(11, 16);

export interface EventState { shape: MarkShape | "check"; tone: WordTone; word: string }
/** 종류는 모양(◆ 마일스톤 · ● 미팅 · ▲■ 병목)이 말하고, 살펴야 할 때만 색과 글자가 붙는다.
 *  빨강 = 기한이 지남 · 팀장 개입, 호박 = 오늘 마감 · 3일 이상 이어진 병목 (homeSignals.PROJ_STATUS 와 같은 뜻) */
export function eventState(e: CalEvent, today: string): EventState {
  const p = e.extendedProps;
  if (p.kind === "bottleneck") {
    if (p.status === "resolved") return { shape: "check", tone: "muted", word: "해소" };
    const word = dayWord(p.d_label ?? "", true);
    return p.alert === "red" ? { shape: "stop", tone: "danger", word } : p.alert ? { shape: "warn", tone: "warn", word } : { shape: "idle", tone: "neutral", word };
  }
  if (p.status === "done") return { shape: "check", tone: "muted", word: "완료" };
  if (p.kind === "meeting") return { shape: "ok", tone: "neutral", word: "" };
  const left = dayGap(today, e.start);
  return left < 0 ? { shape: "run", tone: "danger", word: `${-left}일 지남` } : left === 0 ? { shape: "run", tone: "warn", word: "오늘 마감" } : { shape: "run", tone: "accent", word: "" };
}

const rank = (e: CalEvent) => (e.extendedProps.alert === "red" ? 0 : e.extendedProps.alert ? 1 : 2);
/** 열린 병목을 급한 순서로: 팀장 개입 · 예정일 초과 → 3일 이상 → 나머지, 같으면 오래된 것 먼저 */
export const openBottlenecks = (events: CalEvent[]) => events
  .filter((e) => e.extendedProps.kind === "bottleneck" && e.extendedProps.status !== "resolved")
  .sort((a, b) => rank(a) - rank(b) || a.start.localeCompare(b.start));

/** 같은 날 안의 차례: 병목(급한 순) → 마일스톤 → 미팅 → 끝난 일 */
export const eventRank = (e: CalEvent) => (e.extendedProps.kind === "bottleneck" ? rank(e) : e.extendedProps.status === "done" ? 9 : e.extendedProps.kind === "meeting" ? 5 : 4);
export const sortDay = (list: CalEvent[]) => [...list].sort((a, b) => a.start.slice(10).localeCompare(b.start.slice(10)) || eventRank(a) - eventRank(b));

/* ── 목록 ──────────────────────────────────────────────────────────────────── */

export interface AgendaDay { day: string; items: CalEvent[] }
/** 날짜마다 한 묶음. 여러 날에 걸친 병목은 시작한 날에 한 번만 적고, 기간 앞에서 시작해 이어지는 것은 맨 위에 따로 모은다.
 *  오늘이 든 기간이면 일정이 없어도 오늘 자리를 남긴다(어디까지 왔는지 보이게) */
export function agenda(events: CalEvent[], p: Period, today: string): { ongoing: CalEvent[]; days: AgendaDay[] } {
  const by = new Map<string, CalEvent[]>();
  if (within(p, today)) by.set(today, []);
  const ongoing: CalEvent[] = [];
  for (const e of events) {
    const s = e.start.slice(0, 10), x = eventEndDay(e);
    if (s >= p.end || x <= p.start) continue;
    if (s < p.start) ongoing.push(e);
    else by.set(s, [...(by.get(s) ?? []), e]);
  }
  return {
    ongoing: ongoing.sort((a, b) => rank(a) - rank(b) || a.start.localeCompare(b.start)),
    days: [...by].sort(([a], [b]) => a.localeCompare(b)).map(([day, items]) => ({ day, items: sortDay(items) })),
  };
}

/* ── 연간 ──────────────────────────────────────────────────────────────────── */

const daysIn = (y: number) => ((y % 4 === 0 && y % 100 !== 0) || y % 400 === 0 ? 366 : 365);
/** 'YYYY-MM-DD' → 그 해 안의 자리(0~1). 해 밖이면 0 또는 1로 자른다 */
export function yearFrac(d: string, year: number): number {
  return Math.min(1, Math.max(0, (utc(d) - Date.UTC(year, 0, 1)) / DAY / daysIn(year)));
}
/** 그 해 안의 자리(0~1) → 'YYYY-MM-DD' */
export function fracDate(frac: number, year: number): string {
  const n = Math.min(daysIn(year) - 1, Math.max(0, Math.floor(frac * daysIn(year))));
  return iso(Date.UTC(year, 0, 1 + n));
}
/** 구간의 왼쪽 끝과 폭(%). 끝 날짜는 그날 하루를 포함한다 */
export function barSpan(start: string, end: string, year: number): { left: number; width: number } {
  const a = yearFrac(start, year), b = Math.min(1, yearFrac(end, year) + 1 / daysIn(year));
  return { left: a * 100, width: Math.max(0.6, (b - a) * 100) };
}
/** 진행률만큼 채운 끝의 날짜. 과제 전체 길이로 셈하므로 해를 넘기는 과제도 같은 자로 읽힌다 */
export const fillEnd = (start: string, end: string, pct: number) => addDays(start, Math.round((dayGap(start, end) + 1) * Math.min(100, Math.max(0, pct)) / 100));
/** 열린 병목을 급한 순서로 */
export const openOf = (r: AnnualRow) => r.bottlenecks.filter((b) => b.open).sort((a, b) => Number(b.alert === "red") - Number(a.alert === "red") || a.start.localeCompare(b.start));
export interface RowState { tone: WordTone; shape?: MarkShape; word: string }
/** 과제 한 줄의 상태. 막힌 과제에만 표시와 색이 붙는다 */
export function rowState(r: AnnualRow): RowState {
  const worst = r.status === "done" ? undefined : openOf(r)[0];
  if (worst) return worst.alert === "red" ? { tone: "danger", shape: "stop", word: "병목 · 지연" } : { tone: "warn", shape: "warn", word: "병목 · 지연" };
  return { tone: "muted", word: r.status === "done" ? "완료" : "진행 중" };
}
/** 마일스톤까지 남은 날 */
export function dueState(date: string, today: string): RowState {
  const n = dayGap(today, date);
  return n < 0 ? { tone: "danger", word: `${-n}일 지남` } : n === 0 ? { tone: "warn", word: "오늘 마감" } : { tone: "muted", word: `D-${n}` };
}
/** 다음에 닿을 마일스톤: 끝나지 않은 것 가운데 가장 이른 것(지난 것도 끝나기 전까지는 다음이다) */
export const nextStop = (r: AnnualRow) => (r.status === "done" ? undefined : [...r.milestones].sort((a, b) => a.date.localeCompare(b.date)).find((m) => !m.done));

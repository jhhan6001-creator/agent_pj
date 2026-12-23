// 4.29.0 기록 시각을 서울 시각으로 읽기 쉽게 쓴다. 이력 · 썸네일 · 사람 표시가 모두 이 말을 쓴다 (순수 함수, node 로 바로 시험)
const SEOUL = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Asia/Seoul", hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
});
const WEEK = ["일", "월", "화", "수", "목", "금", "토"];
const DAY_MS = 86_400_000;

function seoul(at: string | number): { day: string; time: string } | null {
  const t = typeof at === "number" ? at : Date.parse(at);
  if (!Number.isFinite(t)) return null;
  const p: Record<string, string> = {};
  for (const x of SEOUL.formatToParts(t)) p[x.type] = x.value;
  return { day: `${p.year}-${p.month}-${p.day}`, time: `${p.hour}:${p.minute}` };
}

/** 서울 날짜 "2026-12-22". 읽을 수 없는 시각이면 빈 값 */
export const dayOf = (at: string | number): string => seoul(at)?.day ?? "";
/** 서울 시각 "14:20" */
export const clockOf = (at: string | number): string => seoul(at)?.time ?? "";

/** "2026-12-20" → 12월 20일 (일) · 2025년 12월 20일 (토). 바뀐 값처럼 나중에 읽어도 같은 말이어야 하는 자리에 쓴다 */
export function dateText(day: string, now = Date.now()): string {
  const [y, m, d] = day.split("-").map(Number);
  if (!y || !m || !d) return day;
  const text = `${m}월 ${d}일 (${WEEK[new Date(Date.UTC(y, m - 1, d)).getUTCDay()]})`;
  return day.slice(0, 4) === dayOf(now).slice(0, 4) ? text : `${y}년 ${text}`;
}

/** "2026-12-22" → 오늘 · 어제 · 그 밖은 dateText */
export function dayText(day: string, now = Date.now()): string {
  return day === dayOf(now) ? "오늘" : day === dayOf(now - DAY_MS) ? "어제" : dateText(day, now);
}

/** 오늘 14:20 · 어제 09:05 · 12월 20일 (일) 14:20 */
export function whenText(at?: string | null, now = Date.now()): string {
  const t = at ? seoul(at) : null;
  return t ? `${dayText(t.day, now)} ${t.time}` : at || "";
}

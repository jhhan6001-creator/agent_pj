// Platform 4.47.0 「내 업무 데스크」 휴대폰 줄을 왼쪽으로 밀어 「내일 다시」
//  · 이 기기의 내 화면에서만 다음 날까지 내려 둔다. 서버의 일 · 기한 · 담당은 바뀌지 않는다
//  · 날짜는 이 기기의 날짜(YYYY-MM-DD)로 센다. 지난 표시는 읽을 때 지운다
const KEY = "rdax.deskSnooze";
type Map = Record<string, string>; // 줄 id → 다시 보일 날

const read = (): Map => {
  try { const v = JSON.parse(localStorage.getItem(KEY) || "{}"); return v && typeof v === "object" && !Array.isArray(v) ? v : {}; } catch { return {}; }
};
const write = (m: Map) => { try { localStorage.setItem(KEY, JSON.stringify(m)); } catch { /* 저장 못 하면 이번 화면에서만 내려 간다 */ } };

/** 이 기기의 오늘 날짜 — en-CA 는 YYYY-MM-DD */
export const localDay = (d: Date = new Date()) => d.toLocaleDateString("en-CA");
export const nextDay = (d: Date = new Date()) => localDay(new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1));

/** 오늘 내려 둔 줄만 남긴다 — 순수 함수 */
export function liveSnoozes(m: Map, today: string): Map {
  return Object.fromEntries(Object.entries(m).filter(([, until]) => typeof until === "string" && until > today));
}

/** 지금 내려 둔 줄 id */
export function snoozedIds(today: string = localDay()): Set<string> {
  const all = read();
  const live = liveSnoozes(all, today);
  if (Object.keys(live).length !== Object.keys(all).length) write(live);
  return new Set(Object.keys(live));
}

export function snoozeRow(id: string, until: string = nextDay()): void {
  write({ ...liveSnoozes(read(), localDay()), [id]: until });
}

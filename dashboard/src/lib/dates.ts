// Platform 4.30.0 · 날짜 · 시각을 적는 한 곳 (ADR 050). 화면마다 다르던 8가지 표기를 하나로 맞춘다
//  서울 시각 · 24시간제: 「12/22」 「10:20」 「12/22 10:20」, 해가 다르면 「2025/12/22」. 다른 파일에서 잘라 붙이거나 toLocaleString 으로 만들지 않는다
const KST = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Asia/Seoul", hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit",
});
type When = string | number | Date | null | undefined;
const kst = (w: When) => {
  const d = new Date(w ?? "");
  return isNaN(d.getTime()) ? null : (Object.fromEntries(KST.formatToParts(d).map((p) => [p.type, p.value])) as Record<string, string>);
};
/** 「12/22」. 해가 다르면 해도 적는다 */
export const fmtDay = (w: When) => {
  const k = w ? kst(w) : null;
  return k ? `${k.year === kst(Date.now())!.year ? "" : `${k.year}/`}${k.month}/${k.day}` : String(w ?? "");
};
/** 「10:20」. 차례를 따져야 하는 실행 기록에서만 초까지 */
export const fmtClock = (w: When, seconds = false) => {
  const k = w ? kst(w) : null;
  return k ? `${k.hour}:${k.minute}${seconds ? `:${k.second}` : ""}` : "";
};
/** 「12/22 10:20」 */
export const fmtTime = (w: When, seconds = false) => (w && kst(w) ? `${fmtDay(w)} ${fmtClock(w, seconds)}` : String(w ?? ""));

/** 가까운 시각: 오늘이면 「10:40」, 다른 날이면 「12/24 09:00」. 곧 바뀌는 값(한도 초기화)처럼 오늘인지가 중요한 자리에서만 쓴다 */
export const fmtNear = (w: When, now: When = Date.now()) => (w && fmtDay(w) === fmtDay(now) ? fmtClock(w) : fmtTime(w));

/** 4.30.0: 서버가 곳마다 달리 적어 보내는 날짜 이름표(「D+5」 「지연 D+5」 「D-Day」 「오늘(D-day)」)를 화면의 한 가지 말로 바꾼다.
 *  「D+5」는 마감에서는 5일 지났다, 병목(held)에서는 생긴 지 5일이라는 뜻이라 글로 나눠 적는다. 앞으로 남은 날은 D-3 그대로 */
export const dayWord = (label: string, held = false) =>
  (label || "").replace(/오늘\(D-day\)|D-Day/gi, "오늘 마감").replace(/^일정 미정$/, "기한 미정").replace(/^지연\s+(?=D\+)/, "")
    .replace(/D\+(\d+)/g, (_, n: string) => (!held ? `${n}일 지남` : n === "0" ? "오늘 생김" : `${n}일째`));

/** 걸린 시간: 「42초」 「1분 12초」 「1시간 3분」 「2일」. 1시간까지는 초를 함께 보여 움직이고 있음을 알 수 있다 */
export const spanText = (sec: number) => {
  const s = Math.max(0, Math.floor(sec));
  return s < 60 ? `${s}초` : s < 3600 ? `${Math.floor(s / 60)}분 ${s % 60}초` : s < 86400 ? `${Math.floor(s / 3600)}시간 ${Math.floor((s % 3600) / 60)}분` : `${Math.floor(s / 86400)}일`;
};

/** 끝난 일에 걸린 시간: 멈춘 수라서 0초 · 0분은 적지 않는다(「2분 0초」 → 「2분」) */
export const tookText = (sec: number) => spanText(sec).replace(/ 0[초분]$/, "");

/** 마감일까지 남은 날: 「3일 지남」 · 「오늘 마감」 · 「D-2」. raw 는 서버가 쓰는 이름표(「D+3」) */
export const dday = (due: string) => {
  if (!due) return null;
  const d = new Date(due + "T00:00:00");
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const n = Math.round((d.getTime() - today.getTime()) / 86400000);
  const raw = n === 0 ? "D-Day" : n > 0 ? `D-${n}` : `D+${-n}`;
  return { n, raw, label: dayWord(raw) };
};

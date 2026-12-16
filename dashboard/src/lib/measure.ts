// Platform 1.23.0: 정량 값 표시 규칙 (순수 함수)
//  · 비어 있으면 「미측정」 — 0으로 바꾸지 않는다. 「0」 「0 %」는 측정값 0으로 그대로 둔다.
//  · 서버가 준 문자열의 유효숫자·단위를 그대로 둔다(반올림·단위 변환 없음).
//  · 변화량은 두 값이 각각 숫자 하나이고 단위가 같을 때만 계산한다. 범위(40-45 °C)·서로 다른 단위는 계산하지 않는다.
export const UNMEASURED = "미측정";

export interface Quant { raw: string; value: number; unit: string; decimals: number }

/** 「45 °C」 「-1.25mΩ」 「12%」 「1,200 ppm」 같은 숫자 하나 + 단위만 해석한다. 그 밖은 null */
export function parseQuant(raw: string | null | undefined): Quant | null {
  const s = (raw ?? "").trim();
  const m = /^([+\-−]?)(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?\s*([^\d\s][^\d]*)?$/.exec(s);
  if (!m) return null;
  const sign = m[1] === "-" || m[1] === "−" ? -1 : 1;
  const int = m[2].replace(/,/g, "");
  const frac = m[3] ?? "";
  const unit = (m[4] ?? "").trim();
  if (/[-~–]/.test(unit)) return null;
  return { raw: s, value: sign * Number(`${int}${frac ? `.${frac}` : ""}`), unit, decimals: frac.length };
}

/** 표에 쓰는 값: 빈칸은 「미측정」, 나머지는 받은 그대로 */
export function quantText(raw: string | null | undefined): string {
  const s = (raw ?? "").trim();
  return s ? s : UNMEASURED;
}

/** 같은 단위의 두 값 차이. 계산할 수 없으면 null. 소수 자릿수는 두 값 중 큰 쪽에 맞춘다. */
export function quantDelta(prev: string | null | undefined, next: string | null | undefined): string | null {
  const a = parseQuant(prev), b = parseQuant(next);
  if (!a || !b || a.unit !== b.unit) return null;
  const d = Math.max(a.decimals, b.decimals);
  const diff = b.value - a.value;
  const txt = Math.abs(diff).toFixed(d);
  if (Number(txt) === 0) return `변화 없음`;
  return `${diff > 0 ? "+" : "−"}${txt}${b.unit ? (/^[%‰]/.test(b.unit) ? "" : " ") + b.unit : ""}`;
}

/** 날짜(YYYY-MM-DD) 사이 일수. 해석할 수 없으면 null */
export function daysBetween(from: string, to: string): number | null {
  const a = Date.parse(`${from.slice(0, 10)}T00:00:00Z`), b = Date.parse(`${to.slice(0, 10)}T00:00:00Z`);
  if (!Number.isFinite(a) || !Number.isFinite(b) || b < a) return null;
  return Math.round((b - a) / 86_400_000);
}

/** 병목 기간 표시 — 열린 병목은 보고일부터 오늘까지 경과 일수, 닫힌 병목은 표시 구간의 길이 */
export function bottleneckSpan(b: { start: string; end: string; open: boolean }, today: string): string {
  if (b.open) { const d = daysBetween(b.start, today); return d === null ? "" : d === 0 ? "오늘 보고" : `보고 후 ${d}일 경과`; }
  const d = daysBetween(b.start, b.end);
  return d === null ? "" : `${d + 1}일간`;
}

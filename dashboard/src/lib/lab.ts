// Engine 4.16.0 · 시험 결과 대조 화면의 낱말과 셈 (순수 함수, LAB-01, ADR 068). 판정은 서버가 하고 여기서는 읽는 말로만 바꾼다
//  · 결과는 평균으로 줄이지 않는다. 시료마다 한 줄, 제목은 서버가 쓴 「3건 중 통과 1·실패 1·미판정 1」을 그대로 쓴다.
//  · 계산상 결과는 판정이 아니다. 미판정 옆에 「계산상 실패」처럼 따로 적는다.
import type { LabInspect, LabPlan, LabPlanBody, LabResult, LabVerdict, LabWave } from "../api/client";
import { say, type State } from "./bench";
import { tie } from "./text";

/** 통과는 표시 없이, 실패 ■ · 미판정 ▲ 에만 색을 쓴다 */
export function verdictState(v: LabVerdict | string): State {
  if (v === "PASS") return say.plain("통과");
  if (v === "FAIL") return say.stop("실패");
  return say.care("미판정");
}

/** 「3,012 ms」. 소수는 여섯 자리에서 끊고 뒤의 0을 지운다 */
export function num(x: number | null | undefined): string {
  if (x === null || x === undefined || !Number.isFinite(x)) return "";
  return Number(x.toFixed(6)).toLocaleString("ko-KR", { maximumFractionDigits: 6 });
}
export const valueText = (x: number | null | undefined, unit: string) => (num(x) ? tie(`${num(x)} ${unit}`) : "");

/** 목표 대비 차이: 「+12 ms, +0.4%」. 목표가 0 이면 %를 쓰지 않는다. 값이 없으면 「계산 불가」 */
export function diffText(r: Pick<LabResult, "value" | "diff" | "diff_pct" | "unit">): string {
  if (r.value === null) return "계산 불가";
  if (r.diff === null) return "목표 없음";
  const sign = (x: number) => (x > 0 ? "+" : x < 0 ? "−" : "±");
  const abs = `${sign(r.diff)}${num(Math.abs(r.diff))} ${r.unit}`;
  return tie(r.diff_pct === null ? abs : `${abs}, ${sign(r.diff_pct)}${num(Math.abs(Number(r.diff_pct.toFixed(2))))}%`);
}

/** 「허용 2,950~3,050 ms · 목표 3,000 ms」. 양 끝을 포함한다 */
export function criteriaText(b: Pick<LabPlanBody, "lower" | "upper" | "target" | "unit">): string {
  const n = (v: string) => num(Number(v));
  const band = b.lower && b.upper ? `${n(b.lower)}~${n(b.upper)}` : b.lower ? `${n(b.lower)} 이상` : `${n(b.upper)} 이하`;
  return tie(`허용 ${band} ${b.unit}${b.target ? ` · 목표 ${n(b.target)} ${b.unit}` : ""}`);
}

/** 설계 하나의 상태. 승인 뒤 과제 기준의 요구가 바뀌었으면 그 사실이 먼저다 */
export function planState(p: Pick<LabPlan, "status" | "stale">): State {
  if (p.stale) return say.care("요구 변경됨");
  return p.status === "draft" ? say.care("기준 승인 전") : say.plain("기준 승인");
}

/** 미판정 옆에 붙이는 계산상 결과. 판정을 대신하지 않는다 */
export function computedText(r: Pick<LabResult, "verdict" | "verdict_computed">): string {
  if (r.verdict !== "INDETERMINATE" || !r.verdict_computed || r.verdict_computed === "INDETERMINATE") return "";
  return r.verdict_computed === "PASS" ? "계산상 통과" : "계산상 실패";
}

/** 시간축 한 줄: 「Time (ms) · ms · 표본 간격 1 ms」 */
export function axisText(i: Pick<LabInspect, "time_column" | "time_unit" | "step" | "step_unit">): string {
  if (!i.time_column) return "시간 열 없음";
  const unit = i.time_unit || "단위 모름";
  return [i.time_column, unit, i.step !== null ? `표본 간격 ${num(i.step)} ${i.step_unit}` : ""].filter(Boolean).join(" · ");
}

/** 시료가 어느 판본 · HEX 의 것인지, 누가 적은 값인지 */
export function sampleText(s: Record<string, string>): string {
  const hex = s.hex_sha256 ? `HEX ${s.hex_sha256.slice(0, 8)}` : "";
  return [[s.board, s.board_rev].filter(Boolean).join(" "), s.build && `빌드 ${s.build}`, hex, s.source].filter(Boolean).join(" · ") || "판본 미기재";
}

export interface WaveDraw { line: string; edges: { x: number; edge: string }[]; vih: number | null; vil: number | null; t0: number; t1: number; y0: number; y1: number }

/** 축약 파형을 SVG 좌표로. 서버가 찾은 끊긴 구간(gaps, s)을 가로지르는 곳은 선을 잇지 않는다 */
export function waveDraw(w: LabWave, gaps: { from: number; to: number }[], width: number, height: number, pad = 4): WaveDraw | null {
  if (!w.t.length) return null;
  const t0 = w.t[0], t1 = w.t[w.t.length - 1] || t0 + 1;
  const ys = [...w.y, ...(w.vih !== undefined ? [w.vih] : []), ...(w.vil !== undefined ? [w.vil] : [])];
  let y0 = Math.min(...ys), y1 = Math.max(...ys);
  if (y1 === y0) { y0 -= 1; y1 += 1; }
  const X = (t: number) => pad + ((t - t0) / (t1 - t0 || 1)) * (width - 2 * pad);
  const Y = (y: number) => height - pad - ((y - y0) / (y1 - y0)) * (height - 2 * pad);
  let line = "";
  w.t.forEach((t, i) => {
    const jump = i === 0 || gaps.some((g) => w.t[i - 1] <= g.from && t >= g.to);
    line += `${jump ? "M" : "L"}${X(t).toFixed(1)} ${Y(w.y[i]).toFixed(1)} `;
  });
  return { line: line.trim(), edges: (w.edges ?? []).map((e) => ({ x: Number(X(e.t).toFixed(1)), edge: e.edge })),
    vih: w.vih !== undefined ? Number(Y(w.vih).toFixed(1)) : null, vil: w.vil !== undefined ? Number(Y(w.vil).toFixed(1)) : null, t0, t1, y0, y1 };
}

/** 측정 설계 칸의 처음 값. 과제 기준의 요구를 고르면 이름과 번호만 옮기고 숫자는 사람이 적는다 */
export const blankPlan = (): LabPlanBody => ({
  test_no: "", req_key: "", title: "", board: "", board_rev: "", channel: "", time_column: "", time_unit: "", quantity: "pulse", unit: "ms",
  target: "", lower: "", upper: "", vih: "", vil: "", level_unit: "V", max_step: "", rail_lo: "", rail_hi: "", min_repeats: 1, hex_sha256: "",
});

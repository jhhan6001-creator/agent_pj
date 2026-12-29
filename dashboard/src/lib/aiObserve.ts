// Engine 4.17.0 · AI 관측 화면의 낱말과 셈 (순수 함수, AI-01, ADR 069). 셈은 서버가 하고 여기서는 읽는 말로만 바꾼다
//  · 시간은 개별 값과 중앙값을 보인다. 95 백분위는 서버가 낸 경우에만(같은 입력이 충분히 쌓였을 때) 쓴다.
//  · 토큰은 실제값 · 추정값을 나눠 적고, 사용량을 받지 못한 호출은 횟수로 따로 적는다. 현금으로 바꾸지 않는다.
//  · 결과당 토큰은 맞음으로 판정한 건이 없으면 「산출 불가」다.
import type { AiCase, AiPerResult, AiRequest, AiScope, AiTimes, AiTokens } from "../api/client";
import { say, type State } from "./bench";
import { tie } from "./text";

const n0 = (x: number) => x.toLocaleString("ko-KR");

/** 「850 ms」 · 「1.2초」 · 「1분 5초」. 값이 없으면 빈 글 */
export function msText(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || !Number.isFinite(ms)) return "";
  if (ms < 1000) return tie(`${Math.round(ms)} ms`);
  if (ms < 60_000) return tie(`${Number((ms / 1000).toFixed(1)).toLocaleString("ko-KR")}초`);
  const m = Math.floor(ms / 60_000), s = Math.round((ms % 60_000) / 1000);
  return tie(s ? `${m}분 ${s}초` : `${m}분`);
}

/** 「중앙값 1.2초 · 개별 0.9초, 1.2초, 3.0초」. 95 백분위는 서버가 준 경우에만 붙인다 */
export function timesText(t: AiTimes): string {
  if (!t.n) return "기록 없음";
  const each = t.values.length <= 6 ? t.values.map(msText).join(", ") : `${t.values.length}건`;
  return [`중앙값 ${msText(t.median)}`, t.n > 1 ? `개별 ${each}` : "", t.p95 !== null ? `95 백분위 ${msText(t.p95)}` : ""].filter(Boolean).join(" · ");
}

/** 「모델 2회 · 실제 1,240 · 추정 300 토큰 · 미제공 1회 · 재사용 1회」. 토큰 권한이 없으면 호출 수만 */
export function tokenText(t: AiTokens): string {
  const calls = t.model_calls ? `모델 ${t.model_calls}회` : "모델 호출 없음";
  const parts = [calls];
  if (t.actual !== undefined) {
    if (t.actual) parts.push(`실제 ${n0(t.actual)}`);
    if (t.estimated) parts.push(`추정 ${n0(t.estimated)}`);
    if (t.actual || t.estimated) parts[parts.length - 1] += " 토큰";
    if (t.unavailable_calls) parts.push(`사용량 미제공 ${t.unavailable_calls}회`);
  }
  if (t.cache_hits) parts.push(`재사용 ${t.cache_hits}회`);
  if (t.failed_calls) parts.push(`실패 · 대체 ${t.failed_calls}회`);
  return parts.join(" · ");
}

/** 결과당 토큰 한 줄. 맞음이 없으면 「산출 불가」, 판정 전 실행은 따로 센다 */
export function perResultText(s: AiPerResult): string {
  const judged = s.judged ? `판정 ${s.judged}건 중 맞음 ${s.passed}건` : "판정한 실행 없음";
  const unjudged = s.unjudged ? ` · 판정 전 ${s.unjudged}건` : "";
  if (s.per_result === undefined) return `${judged}${unjudged}${s.calls_per_result !== null ? ` · 결과당 모델 ${s.calls_per_result}회` : ""}`;
  const value = s.per_result === null ? "결과당 토큰 산출 불가" : `결과당 ${n0(Math.round(s.per_result))} 토큰`;
  const miss = s.missing_rate ? ` · 사용량 미제공 ${Math.round(s.missing_rate * 100)}%` : "";
  return `${judged}${unjudged} · ${value}${miss}`;
}

/** 근거 범위: 「공통 2 · 필수 1 · 관련 3 · 선택 1」과 뺀 것 */
export function scopeText(sc: AiScope): string {
  const order = ["common", "required", "related", "optional"];
  const kept = order.map((b) => sc.buckets[b]).filter((b) => b && b.parts.length)
    .map((b) => `${b.label} ${b.parts.length}${b.tokens !== undefined && b.tokens ? ` (${n0(b.tokens)})` : ""}`);
  if (!kept.length) return "모델에 보낸 근거 없음";
  const dropped = sc.dropped.filter((d) => d.reason !== "cut");
  const cut = sc.dropped.filter((d) => d.reason === "cut");
  return [kept.join(" · "), dropped.length ? `뺀 것 ${dropped.map((d) => `${d.label} ${d.count}건(${d.reason_label})`).join(", ")}` : "",
    cut.length ? `일부만 보냄 ${cut.map((d) => d.label).join(", ")}` : ""].filter(Boolean).join(" · ");
}

/** 「변경 · 전달 · 회로 · 기구 설계」. 분류되지 않은 요청은 그대로 말한다 */
export const kindText = (r: Pick<AiRequest, "kind_labels" | "route_label">) =>
  `${r.kind_labels.length ? r.kind_labels.join(" · ") : "분류 안 됨"} · ${r.route_label}`;

/** 요청 상태. 답한 것은 표시 없이, 실패 ■ · 역질문 · 규칙 처리 ▲ */
export function statusState(r: Pick<AiRequest, "status" | "status_label" | "error_label">): State {
  if (r.status === "ok") return say.plain(r.status_label);
  if (r.status === "failed" || r.status === "blocked") return say.stop(r.error_label ? `${r.status_label} · ${r.error_label}` : r.status_label);
  if (r.status === "running") return say.live("진행 중");
  return say.care(r.status_label);
}

/** 기본 예산을 넘었는지 한 줄. 예산이 없는 경로(일반 요청)는 비교하지 않는다 */
export function overText(r: Pick<AiRequest, "over" | "budget">): string {
  if (r.budget.calls === null) return "";
  const out: string[] = [];
  if (r.over.includes("calls")) out.push(r.budget.calls === 0 ? "저장값 조회인데 모델을 부름" : `기본 호출 ${r.budget.calls}회 + 보정 ${r.budget.extra ?? 0}회 초과`);
  if (r.over.includes("evidence")) out.push(`근거 목표 ${n0(r.budget.hi ?? 0)} 토큰 초과`);
  return out.join(" · ");
}

/** 묶음의 제목: 사람이 붙인 이름, 없으면 질문 앞부분 */
export function caseTitle(c: Pick<AiCase, "label" | "input_text">): string {
  if (c.label) return c.label;
  const t = c.input_text.replace(/\s+/g, " ").trim();
  return t.length > 40 ? `${t.slice(0, 39)}…` : t || "제목 없는 질문";
}

/** 실행 순번: 첫 실행과 반복 실행을 구분한다 */
export const attemptText = (n: number | undefined) => (n === 1 ? "첫 실행" : `${n ?? "?"}번째`);

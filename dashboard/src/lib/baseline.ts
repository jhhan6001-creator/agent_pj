// Engine 4.14.0 · 과제 기준 화면의 낱말과 셈 (순수 함수, ADR 064). 무엇이 영향을 받는지는 서버가 정하고 여기서는 읽는 말로만 바꾼다
import type { BaselineBrief, BaselineCard, BaselineDep, BaselineItem, BaselineKind, BaselineLinkPreview, BaselinePartCheck, BaselineRecheck } from "../api/client";
import { say, type State } from "./bench";
import { tie } from "./text";

/** 기준판 하나를 띠에서 고를 때 붙는 표시. 승인본에는 붙이지 않는다 */
export const briefState = (b: BaselineBrief): State | null => (b.status === "draft" ? say.care("승인 전") : null);

/** 검증은 승인과 다른 값이다. 다른 판본에서 한 검증은 이 판본의 검증으로 치지 않는다 */
export function verifiedState(v: BaselineItem["verified"]): State {
  switch (v.state) {
    case "ok": return say.plain("검증함");
    case "recheck": return say.care("다시 확인 필요");
    case "unknown": return say.care("영향 미확인");
    case "other_rev": return say.care(`${v.board_rev}에서만 검증`);
    default: return say.rest("검증 전");
  }
}

const list = (names: string[], max = 3) => (names.length > max ? `${names.slice(0, max).join(", ")} 외 ${names.length - max}개` : names.join(", "));
export { list as nameList };

/** 값과 단위 한 덩어리. 돈은 세 자리마다 끊는다 */
export const amount = (value: string, unit = "") =>
  value && tie(`${unit === "원" && /^-?\d+(\.\d+)?$/.test(value) ? Number(value).toLocaleString("ko-KR") : value} ${unit}`.trim());

/** 왜 다시 봐야 하는지: 「J2 커넥터의 위치 변경」. 다른 항목을 거쳐 온 것은 그 항목의 확인이 먼저라고 말한다 */
export function causeText(r: BaselineRecheck, aspects: Record<string, string>): string {
  const near = r.causes.filter((c) => c.hop === r.causes[0].hop);
  if (near[0].hop > 1) return `${list(near.map((c) => c.title))}의 확인 결과에 따라 바뀔 수 있음`;
  return near.slice(0, 3).map((c) => `${c.title}의 ${c.aspects.map((a) => aspects[a] ?? a).join(", ")} 변경`).join(" / ") + (near.length > 3 ? ` 외 ${near.length - 3}건` : "");
}

/** 카드 맨 위 한 문장: 무엇에서 무엇이 바뀌었나 */
export function headline(c: BaselineCard): string {
  if (!c.parent) return c.baseline.status === "draft" ? "이 보드의 첫 기준입니다" : `기준 항목 ${c.items.length}개를 확정했습니다`;
  const from = c.parent.board_rev === c.baseline.board_rev ? c.parent.name : `${c.parent.board_rev} ${c.parent.name}`;
  if (!c.changes.length) return `${from} 이후 달라진 내용이 없습니다`;
  const [first, ...rest] = c.changes;
  return `${from} 이후 ${first.title}${rest.length ? ` 외 ${rest.length}개` : ""} 항목이 바뀌었습니다`;
}

/** 승인하지 못하는 까닭. 빈 글이면 승인할 수 있다 */
export function blocked(c: BaselineCard): string {
  if (!c.items.length) return "기준 항목을 먼저 넣어 주세요";
  const left = c.impact.recheck.filter((r) => !r.done).length;
  if (left) return `다시 확인할 항목이 ${left}개 남았습니다`;
  return "";
}

/** 관계 고치기: 종류마다 「무엇이 바뀌면」을 켜고 끈다. 아무것도 켜지 않은 종류는 목록에서 빠진다 */
export function toggleDep(deps: BaselineDep[], kind: string, aspect: string): BaselineDep[] {
  const old = deps.find((d) => d.kind === kind) ?? { kind, keys: [], aspects: [] };
  const aspects = old.aspects.includes(aspect) ? old.aspects.filter((a) => a !== aspect) : [...old.aspects, aspect];
  const rest = deps.filter((d) => d.kind !== kind);
  return aspects.length ? [...rest, { ...old, aspects }] : rest;
}
/** 서버가 준 규칙 후보와 같은 모양으로 한 종류에 한 줄만 두고 고친다 */
export const pickDepItem = (deps: BaselineDep[], kind: string, key: string): BaselineDep[] => deps.map((d) => (d.kind === kind ? { ...d, keys: key ? [key] : [] } : d));

/** 값이 바뀔 수 있는 종류만, 이 기준에 있는 것부터 */
export const depKinds = (kinds: Record<string, BaselineKind>, items: BaselineItem[], self: string): string[] =>
  Object.keys(kinds).filter((k) => k !== "record" && items.some((i) => i.kind === k && i.key !== self));

// ================================================================ Engine 4.15.0 · 회로 자료 읽기와 부품 교체 검토 (ADR 067)

/** 미리보기 한 줄: 「부품 6개 · 네트 7개 · MCU 신호 4개 · 높이 자료 없음 1개」. 0인 것은 뺀다 */
export function linkSummary(p: BaselineLinkPreview): string {
  const c = p.counts;
  if (!c) return "읽은 값이 없습니다";
  return [`부품 ${c.parts}개`, c.nets && `네트 ${c.nets}개`, c.signals && `MCU 신호 ${c.signals}개`, c.no_height && `높이 자료 없음 ${c.no_height}개`,
    c.dnp && `미실장 ${c.dnp}개`].filter(Boolean).join(" · ");
}

/** 바뀐 칸: 「높이 2.4 → 3.1, 풋프린트 없음 → R_0603」. 긴 값은 줄인다 */
export const rowText = (rows: { label: string; before: string; after: string }[]): string =>
  rows.map((r) => `${r.label} ${clip(r.before) || "없음"} → ${clip(r.after) || "없음"}`).join(", ");

/** 핀 연결처럼 긴 값은 앞부분만 보이고 몇 개를 줄였는지 적는다 */
export function clip(value: string, max = 48): string {
  if (value.length <= max) return value;
  const parts = value.split(" · ");
  if (parts.length < 2) return `${value.slice(0, max)}…`;
  let shown = 0, len = 0;
  while (shown < parts.length && len + parts[shown].length <= max) len += parts[shown++].length + 3;
  return `${parts.slice(0, Math.max(shown, 1)).join(" · ")} 외 ${parts.length - Math.max(shown, 1)}개`;
}

/** 부품 교체 검토의 한 칸. 자료가 없는 칸은 「같음」으로 치지 않는다 */
export function checkState(r: BaselinePartCheck["rows"][number]): State {
  if (r.state === "missing") return say.care("자료 없음");
  if (r.state === "changed") return say.care("바뀜");
  return say.plain("같음");
}

/** 높이 한도와의 비교. 넘으면 빨강, 비교하지 못하면 주의 */
export function heightState(h: BaselinePartCheck["height"]): State {
  if (h.state === "over") return say.stop("한도 초과");
  if (h.state === "ok") return say.plain("한도 안");
  return say.care(h.state === "missing" ? "높이 자료 없음" : "한도 미등록");
}

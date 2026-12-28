// Platform 4.30.0 · 근거의 묶음과 차례 (순수 함수, ADR 050). 눈금 수 · 거르기 숫자 · 목록 줄 수를 모두 여기서 센다
import type { Evidence } from "../api/client";

/** A · B · C = 출처를 확인한 근거의 등급, decide = 같은 이름의 자료가 다시 들어와 사람이 정해야 하는 근거, open = 출처 미확인 */
export type EvidenceGroup = "decide" | "A" | "B" | "C" | "open";
type Row = Pick<Evidence, "evidence_grade" | "verified_by_sub_verifier" | "superseded_by" | "revision">;

export const EVIDENCE_GROUPS: { id: EvidenceGroup; name: string; what: string }[] = [
  { id: "A", name: "A등급", what: "논문 · 데이터시트 · 규제 문서" },
  { id: "B", name: "B등급", what: "특허 · App Note · 사내 리포트" },
  { id: "C", name: "C등급", what: "일반 웹 · 추정치" },
  { id: "decide", name: "정정 확인", what: "같은 이름의 자료가 다시 들어옴" },
  { id: "open", name: "출처 미확인", what: "목록에서 빼 두었습니다" },
];

/** 정정본이 나와 더는 쓰지 않는 값. 어느 묶음에도 세지 않고 목록 맨 아래에 기록으로 남긴다 */
export const replaced = (e: Row) => !!e.superseded_by;
export const needsDecision = (e: Row) => !replaced(e) && e.revision?.status === "pending" && e.revision.is_new;
/** 짝이 되는 이전 자료는 정할 때까지 미확인으로 몰지 않는다 */
export const unverified = (e: Row) => !replaced(e) && !e.verified_by_sub_verifier && e.revision?.status !== "pending";

export function evidenceGroup(e: Row): EvidenceGroup | null {
  return replaced(e) ? null : needsDecision(e) ? "decide" : unverified(e) ? "open" : e.evidence_grade;
}

/** 묶음마다 받은 순서 그대로(최신 먼저) */
export function groupEvidence<T extends Row>(items: T[]): Record<EvidenceGroup, T[]> {
  const out: Record<EvidenceGroup, T[]> = { decide: [], A: [], B: [], C: [], open: [] };
  for (const e of items) { const g = evidenceGroup(e); if (g) out[g].push(e); }
  return out;
}

/** 고른 묶음의 줄. 고르지 않으면 모두 보이되, 출처 미확인은 그 묶음을 골랐을 때만 나온다 */
export function evidenceRows<T extends Row>(items: T[], group: EvidenceGroup | ""): T[] {
  return items.filter((e) => { const g = evidenceGroup(e); return group ? g === group : g && g !== "open"; });
}
/** 목록 순서: 사람이 정할 것 먼저, 나머지는 받은 순서. 정정되어 쓰지 않는 값은 따로 뺀다 */
export function evidenceOrder<T extends Row>(items: T[]): { live: T[]; old: T[] } {
  return { live: [...items.filter(needsDecision), ...items.filter((e) => !replaced(e) && !needsDecision(e))], old: items.filter(replaced) };
}

/** 눈금 하나가 나타내는 건수. 백 개를 넘으면 묶어서 세운다: 좁은 창에서도 눈금이 뭉개지지 않고, 하나씩 짚을 수 있을 때만 하나가 한 건이다 */
export const tickUnit = (total: number, max = 100) => Math.max(1, Math.ceil(total / max));

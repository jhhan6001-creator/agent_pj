// Platform 4.91.0 · 검토할 제안 · 결과 회신의 말과 색 (5.0 단위 08, ADR 093). 판정은 서버가 한다. 여기서는 보이는 말만 정한다
import type { WordTone } from "../components/ui";
import type { Proposal, ProposalAction, ProposalConflict, ProposalReturn, ProposalStatus } from "../api/proposals";

export const STATUS_TONE: Record<ProposalStatus, WordTone> = {
  received: "neutral", reviewing: "run", needs_info: "warn", adopted: "accent", applied: "accent", verified: "run",
  held: "muted", rejected: "danger", withdrawn: "muted", merged: "muted",
};

/** 결과 회수 단계: 접수 · 생성(채택) · 사용(반영) · 검증 · 정정. 결정(보완 · 보류 · 반려 · 합침)은 단계가 아니다 */
export function stageWord(r: Pick<ProposalReturn, "stage" | "status_label">): string {
  return r.stage === "decision" ? r.status_label : r.stage === "created" ? "생성 · 채택" : r.stage === "used" ? "사용 · 반영" : r.stage === "corrected" ? "정정" : r.stage === "verified" ? "검증" : "접수";
}

/** 한 줄 값: 단위는 숫자 뒤에 붙인다. 빈 값은 「빈 값」 */
export const valueText = (v: string, unit = "") => (v ? `${v}${unit ? ` ${unit}` : ""}` : "빈 값");

export function conflictsOf(detail: unknown): ProposalConflict[] {
  const d = detail as { code?: string; conflicts?: ProposalConflict[] } | null;
  return d && d.code === "edit_conflict" && Array.isArray(d.conflicts) ? d.conflicts : [];
}

/** 늦게 누른 단추: 누가 언제 무엇을 했고 지금 상태가 무엇인지 */
export function staleText(detail: unknown): string {
  const d = detail as { code?: string; by?: string; last_action?: string; status_label?: string } | null;
  if (!d || d.code !== "stale_decision") return "";
  return [d.by && `${d.by}님이 먼저 ${d.last_action || "처리"}`, d.status_label && `지금 상태: ${d.status_label}`].filter(Boolean).join(" · ");
}

/** 기준판 항목 제안이면 「바로 반영」(서버가 반영 직전에 그 칸을 다시 읽는다). 아니면 원래 도구에서 고친 변경 번호를 붙인다 */
export const writesDirectly = (p: Proposal) => p.target.kind === "baseline_item" && p.changes.length > 0;

export const ACTION_ORDER: ProposalAction[] = ["take", "adopt", "apply", "verify", "ask", "resubmit", "correct", "reopen", "hold", "merge", "reject", "withdraw"];
export const PRIMARY: ProposalAction[] = ["take", "adopt", "apply", "verify", "resubmit", "reopen"];

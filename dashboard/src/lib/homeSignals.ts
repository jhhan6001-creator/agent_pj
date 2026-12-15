// Platform 1.14.0 현황 홈 — "지금 확인할 항목"과 "상태별 과제 수"를 한 기준으로 계산한다 (순수 함수 · 테스트용)
//  표 · 막대 · 필터가 모두 projectStatus() 하나를 쓰므로 막대의 숫자와 필터한 표의 행 수가 항상 같다.
import type { Bottleneck, PendingAction, Project } from "../api/client";
import type { MarkShape } from "../components/Glyphs";

export type ProjStatus = "gate" | "review" | "stopped" | "running" | "ok";

/** 화면 표시 순서 = 주의가 필요한 순서 */
export const PROJ_STATUS: { key: ProjStatus; label: string; shape: MarkShape; text: string; mark: string; color: string }[] = [
  { key: "gate", label: "팀장 승인 대기", shape: "stop", text: "text-rose-300/90", mark: "text-danger", color: "var(--chart-danger)" },
  { key: "stopped", label: "실행 멈춤", shape: "stop", text: "text-rose-300/90", mark: "text-danger", color: "var(--chart-danger)" },
  { key: "review", label: "보완 필요", shape: "warn", text: "text-amber-300/90", mark: "text-warn", color: "var(--chart-warn)" },
  { key: "running", label: "엔진 실행 중", shape: "run", text: "text-[#5FD4DA]", mark: "text-run", color: "var(--chart-run)" },
  { key: "ok", label: "정상", shape: "ok", text: "text-zinc-300", mark: "text-ok", color: "var(--chart-ok)" },
];
export const statusMeta = (k: ProjStatus) => PROJ_STATUS.find((s) => s.key === k)!;

const STOPPED = ["error", "failed", "blocked", "cancelled", "interrupted"];
export const STOP_REASON: Record<string, string> = {
  error: "실행 중 오류가 났습니다", failed: "일부 단계가 실패했습니다", blocked: "일일 비용 한도로 멈췄습니다",
  cancelled: "사용자가 작업을 중단했습니다", interrupted: "프로그램 재시작으로 실행이 끊겼습니다",
};

export function projectStatus(p: Pick<Project, "busy" | "signal" | "latest_run_status">): ProjStatus {
  if (p.busy) return "running";
  if (p.signal === "gate_waiting") return "gate";
  if (STOPPED.includes(p.latest_run_status)) return "stopped";
  if (p.signal === "review_rejected") return "review";
  return "ok";
}

/** 상태별 과제 수. 항목이 없는 상태도 0으로 남긴다(누락이 아니라 실제 0) */
export function countByStatus(projects: Pick<Project, "busy" | "signal" | "latest_run_status">[]) {
  return PROJ_STATUS.map((s) => ({ ...s, count: projects.filter((p) => projectStatus(p) === s.key).length }));
}

export interface AttentionItem {
  key: string;
  severity: "danger" | "warn";
  kind: string;
  shape: MarkShape;
  project_id: string;
  project_name: string;
  reason: string;
  at: string;
  target: "project" | "bottlenecks";
}

/** 지금 확인할 항목: 팀장 승인 → 빨간 병목 → 실행 멈춤 → 보완 필요 → 기한이 지났거나 주의 표시된 병목.
 *  모바일 판단함(deckCards)과 같은 우선순위이고, 실행 멈춤만 데스크톱에서 더한다. */
export function attentionItems(pending: PendingAction[], bottlenecks: Bottleneck[], projects: Project[], canBn: boolean): AttentionItem[] {
  const gates: AttentionItem[] = pending.filter((a) => a.kind === "gate").map((a) => ({
    key: `gate:${a.project_id}`, severity: "danger", kind: "팀장 승인", shape: "stop", project_id: a.project_id, project_name: a.project_name,
    reason: `${/승인$/.test(a.label) ? `${a.label}을` : `${a.label || "다음 단계"} 승인을`} 기다립니다${a.can_approve ? "" : " · 승인 권한이 있는 팀장이 처리합니다"}`, at: a.updated_at, target: "project",
  }));
  const reviews: AttentionItem[] = pending.filter((a) => a.kind !== "gate").map((a) => ({
    key: `review:${a.project_id}`, severity: "warn", kind: "보완 필요", shape: "warn", project_id: a.project_id, project_name: a.project_name,
    reason: a.issue || "기술 검토에서 보완 요청이 나왔습니다", at: a.updated_at, target: "project",
  }));
  const bnOf = (b: Bottleneck): AttentionItem => ({
    key: `bn:${b.id}`, severity: b.alert === "red" ? "danger" : "warn", kind: `병목 ${b.d_label}`, shape: b.alert === "red" ? "stop" : "warn",
    project_id: b.project_id, project_name: b.project_name || "", at: b.reported_at, target: "bottlenecks",
    reason: `${b.title}${b.counterparty ? ` · ${b.counterparty}` : ""}${b.overdue ? " · 해소 예정일 지남" : ""}`,
  });
  const open = canBn ? bottlenecks.filter((b) => b.status !== "resolved" && (b.alert || b.overdue)) : [];
  const stopped: AttentionItem[] = projects
    .filter((p) => (p.lifecycle_stage ?? "ACTIVE") === "ACTIVE" && projectStatus(p) === "stopped")
    .map((p) => ({
      key: `stop:${p.project_id}`, severity: "danger", kind: "실행 멈춤", shape: "stop", project_id: p.project_id, project_name: p.project_name,
      reason: `${STOP_REASON[p.latest_run_status] ?? "실행이 멈췄습니다"} · 흐름도에서 멈춘 단계를 확인하세요`,
      at: p.latest_run_updated_at || p.updated_at, target: "project",
    }));
  const seen = new Set(gates.map((g) => g.project_id));
  return [
    ...gates,
    ...open.filter((b) => b.alert === "red").map(bnOf),
    ...stopped.filter((s) => !seen.has(s.project_id)),
    ...reviews,
    ...open.filter((b) => b.alert !== "red").map(bnOf),
  ];
}

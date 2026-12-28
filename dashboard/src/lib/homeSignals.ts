// Platform 1.14.0 현황 홈 — "지금 확인할 항목"과 "상태별 과제 수"를 한 기준으로 계산한다 (순수 함수 · 테스트용)
//  표 · 막대 · 필터가 모두 projectStatus() 하나를 쓰므로 막대의 숫자와 필터한 표의 행 수가 항상 같다.
import type { Bottleneck, PendingAction, Project } from "../api/client";
import type { MarkShape } from "../components/Glyphs";
import type { WordTone } from "../components/ui";
import { dayWord } from "./dates";
import { gateAct, gateTab, gateText, gateWord } from "./gate";

export type ProjStatus = "gate" | "review" | "stopped" | "running" | "ok";

/** 화면 표시 순서 = 주의가 필요한 순서. 색의 뜻은 어디서나 같다(4.30.0, ADR 050):
 *  빨강 ■ = 사람이 풀 때까지 멈춰 있다(승인 대기 · 실행 멈춤 · 막힘) / 호박 ▲ = 고치면서 갈 수 있다(보완 필요 · 오늘 마감) / 초록 ◆ = AI가 일하는 중.
 *  정상은 색을 쓰지 않는다 */
export const PROJ_STATUS: { key: ProjStatus; label: string; shape: MarkShape; tone: WordTone }[] = [
  { key: "gate", label: "승인 대기", shape: "stop", tone: "danger" },
  { key: "stopped", label: "실행 멈춤", shape: "stop", tone: "danger" },
  { key: "review", label: "보완 필요", shape: "warn", tone: "warn" },
  { key: "running", label: "엔진 실행 중", shape: "run", tone: "run" },
  { key: "ok", label: "정상", shape: "ok", tone: "muted" },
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
  /** 과제를 열 때 바로 보여 줄 탭 */
  tab?: string;
  /** 줄 끝 단추의 말 */
  act: string;
}

/** 승인 · 보완 줄의 상태 글자. 어느 목록에서나 같다 */
export function pendingState(a: Pick<PendingAction, "kind" | "gate_kind">): { label: string; tone: "danger" | "warn"; shape: MarkShape } {
  return a.kind === "gate" ? { label: gateWord(a.gate_kind), tone: "danger", shape: "stop" } : { label: "보완 필요", tone: "warn", shape: "warn" };
}
/** 그 아래 한 줄. 승인이면 왜 멈췄고 무엇이 이어지는지, 보완이면 지적 원문이 따로 있으므로 비운다(상태 글자를 되풀이하지 않는다) */
export const pendingWhy = (a: Pick<PendingAction, "kind" | "gate_kind" | "issue">) =>
  a.kind === "gate" ? gateText(a.gate_kind) : a.issue ? "" : "기술 검토에서 보완 요청이 나왔습니다";
/** 그 줄에서 과제를 열 때 보여 줄 탭: 승인할 것은 목표와 견주는 탭, 보완은 멈춘 단계가 보이는 흐름도 */
export const pendingTab = (a: Pick<PendingAction, "kind" | "gate_kind">) => (a.kind === "gate" ? gateTab(a.gate_kind) : "flow");

/** 지금 확인할 항목: 승인 대기 → 빨간 병목 → 실행 멈춤 → 보완 필요 → 기한이 지났거나 주의 표시된 병목.
 *  모바일 판단함(deckCards)과 같은 우선순위이고, 실행 멈춤만 데스크톱에서 더한다. */
export function attentionItems(pending: PendingAction[], bottlenecks: Bottleneck[], projects: Project[], canBn: boolean): AttentionItem[] {
  const gates: AttentionItem[] = pending.filter((a) => a.kind === "gate").map((a) => ({
    key: `gate:${a.project_id}`, severity: "danger", kind: pendingState(a).label, shape: "stop", act: a.can_approve ? gateAct(a.gate_kind, true) : "과제 열기", tab: pendingTab(a),
    project_id: a.project_id, project_name: a.project_name,
    reason: `${pendingWhy(a)}${a.can_approve ? "" : " 승인 권한이 있는 팀장이 처리합니다."}`, at: a.updated_at, target: "project",
  }));
  const reviews: AttentionItem[] = pending.filter((a) => a.kind !== "gate").map((a) => ({
    key: `review:${a.project_id}`, severity: "warn", kind: "보완 필요", shape: "warn", act: "과제 열기", tab: pendingTab(a), project_id: a.project_id, project_name: a.project_name,
    reason: a.issue || pendingWhy(a), at: a.updated_at, target: "project",
  }));
  const bnOf = (b: Bottleneck): AttentionItem => ({
    key: `bn:${b.id}`, severity: b.alert === "red" ? "danger" : "warn", kind: `병목 ${dayWord(b.d_label, true)}`, shape: b.alert === "red" ? "stop" : "warn", act: "병목 보기",
    project_id: b.project_id, project_name: b.project_name || "", at: b.reported_at, target: "bottlenecks",
    reason: `${b.title}${b.counterparty ? ` · ${b.counterparty}` : ""}${b.overdue ? " · 해소 예정일 지남" : ""}`,
  });
  const open = canBn ? bottlenecks.filter((b) => b.status !== "resolved" && (b.alert || b.overdue)) : [];
  const issue = new Map(pending.filter((a) => a.kind !== "gate").map((a) => [a.project_id, a.issue]));
  const stopped: AttentionItem[] = projects
    .filter((p) => (p.lifecycle_stage ?? "ACTIVE") === "ACTIVE" && projectStatus(p) === "stopped")
    .map((p) => ({
      key: `stop:${p.project_id}`, severity: "danger", kind: "실행 멈춤", shape: "stop", act: "과제 열기", tab: "flow", project_id: p.project_id, project_name: p.project_name,
      reason: `${STOP_REASON[p.latest_run_status] ?? "실행이 멈췄습니다"} · ${issue.get(p.project_id) || "흐름도에서 멈춘 단계를 확인하세요"}`,
      at: p.latest_run_updated_at || p.updated_at, target: "project",
    }));
  const seen = new Set(gates.map((g) => g.project_id));
  const halted = new Set(stopped.map((s) => s.project_id)); // 오류로 멈춘 과제는 서버의 「보완」 목록에도 온다: 한 줄로 합치고 지적은 멈춘 까닭에 붙인다
  return [
    ...gates,
    ...open.filter((b) => b.alert === "red").map(bnOf),
    ...stopped.filter((s) => !seen.has(s.project_id)),
    ...reviews.filter((r) => !halted.has(r.project_id)),
    ...open.filter((b) => b.alert !== "red").map(bnOf),
  ];
}

/** 4.30.0 첫 화면이 따로 받는 자료. 못 받은 것을 「0건」 · 「없습니다」로 보이지 않게 이름과 이유를 들고 있는다.
 *  값이 없으면 아직 읽는 중, 빈 글이면 받았음, 글이 있으면 못 받은 이유다 */
export type HomePart = "segments" | "runs" | "pending" | "pulse" | "bn" | "brief" | "ms";
export type HomeLost = Partial<Record<HomePart, string>>;
const PART: Record<HomePart, string> = { segments: "진행 단계", runs: "AI 작업", pending: "승인 대기", pulse: "팀원 활동", bn: "병목", brief: "오늘 할 일", ms: "마일스톤" };
/** 고른 자료 가운데 못 받은 것의 이름과 첫 이유. 모두 받았으면 빈 글 */
export function missing(lost: HomeLost, parts: HomePart[]): string {
  const gone = parts.filter((p) => lost[p]);
  return gone.length ? `${gone.map((p) => PART[p]).join(", ")}: ${lost[gone[0]]}` : "";
}

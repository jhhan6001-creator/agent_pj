// Platform 1.24.0: 모바일 「오늘」 · 「과제」 화면과 체감 속도용 순수 함수
//  - 최근 AI 결과: 서버 목록(재접속 시)과 실시간 결과 이벤트를 합치고, 같은 결과는 한 번만 남긴다
//  - 진행 단계 문구: 접수 → PC 대기 · 승인 대기 → 실행 중을 사람이 읽는 말로
//  - 이벤트별 새로고침 방식: 진행 메시지마다 전체 목록을 다시 받지 않는다
//  - 오늘 화면에 먼저 보일 과제 순서
//  순수 함수만 둔다(node --experimental-strip-types 로 바로 시험할 수 있게 type import 만 사용).
import type { RecentResult } from "../api/client";

export const RECENT_RESULTS_MAX = 20;

/** 결과 하나를 구분하는 키. run_id 가 있으면 그것을, 없으면 과제 · 시각 · 메시지로 만든다 */
export function resultKey(r: Pick<RecentResult, "project_id" | "run_id" | "created_at" | "message">): string {
  return r.run_id ? `run:${r.run_id}` : `${r.project_id}|${(r.created_at || "").slice(0, 19)}|${(r.message || "").slice(0, 60)}`;
}

/** 서버 목록과 실시간 결과를 합친다 (새것 먼저 · 같은 키는 한 번 · 최대 max 건) */
export function mergeResults(a: RecentResult[], b: RecentResult[], max = RECENT_RESULTS_MAX): RecentResult[] {
  const seen = new Map<string, RecentResult>();
  for (const r of [...a, ...b]) {
    const k = resultKey(r);
    const prev = seen.get(k);
    // 같은 결과면 본문이 더 긴 쪽(서버 기록)을 남긴다
    // 4.79.0: 어느 쪽이 남든 작업 번호(job_id)는 잃지 않는다
    const keep = !prev || (r.text || "").length > (prev.text || "").length ? r : prev;
    const job = r.job_id || prev?.job_id;
    seen.set(k, job && !keep.job_id ? { ...keep, job_id: job } : keep);
  }
  return [...seen.values()]
    .sort((x, y) => (Date.parse(y.created_at) || 0) - (Date.parse(x.created_at) || 0))
    .slice(0, max);
}

export type ResultTone = "ok" | "wait" | "err";

/** 결과 종류 → 표시 (완료 · 확인 필요 · 실패) */
export function resultTone(kind: string): { tone: ResultTone; label: string } {
  if (["error", "blocked", "cancelled", "failed"].includes(kind)) return { tone: "err", label: kind === "cancelled" ? "취소" : "실패" };
  if (["clarify", "gate", "needs_input", "escalation", "approval"].includes(kind)) return { tone: "wait", label: "확인 필요" };
  return { tone: "ok", label: "완료" };
}

/** 앞의 이모지 · [꼬리표] · 꾸밈 기호를 걷어 낸 첫 줄 (카드 제목용). 상태는 옆의 말이 알린다 */
export function resultHeadline(r: Pick<RecentResult, "message" | "text">): string {
  const src = (r.message || r.text || "").split("\n").map((l) => l.trim()).find(Boolean) ?? "";
  return src.replace(/^[^\p{L}\p{N}[]+/u, "").replace(/^\[[^\]]{1,24}\]/, "").replace(/^[^\p{L}\p{N}]+/u, "").replace(/\*/g, "").trim() || "AI 작업이 끝났습니다";
}

export type PersonalStage = "queued" | "approval" | "running" | "done" | "failed" | "team";

/** 지금 단계 → 문구. 접수 직후(accepted)부터 결과가 올 때까지 빈칸 없이 보인다 */
export function stageLabel(s: { accepted?: boolean; personal?: PersonalStage | ""; agent?: string; busy?: boolean }): string {
  switch (s.personal) {
    case "queued": return "켜진 내 기기를 기다리는 중";
    case "approval": return "내 PC에서 실행 승인 대기";
    case "running": return "내 PC의 AI가 처리 중";
    case "team": return "팀 엔진으로 넘김";
    default: break;
  }
  if (s.agent) return `${s.agent} 작업 중`;
  if (s.busy) return "AI가 단계별로 처리 중";
  if (s.accepted) return "지시 접수 · 시작 준비 중";
  return "";
}

/** 이벤트 종류별 새로고침: now = 바로(400ms 묶음), soft = 최소 간격을 두고, none = 다시 받지 않음 */
export function refreshKind(type: string): "now" | "soft" | "none" {
  if (type === "hello" || type === "personal_ai" || type === "bg_job") return "none";
  if (type === "progress" || type === "execution" || type === "team_activity" || type === "plan_read") return "soft";
  return "now";
}

export const SOFT_REFRESH_MS = 5000;
/** 실시간 연결이 살아 있으면 과제 목록은 알림이 갱신한다. 정기 조회는 놓친 것을 줍는 용도라 드물게 한다 */
export const LIST_POLL_MS = { live: 60000, lost: 15000 };

/** 4.84.0: AI 진행 알림이 지금 화면의 자료를 바꾸는가 — 순수 함수.
 *  page = 화면 전체를 다시 읽는다, list = 과제 목록만 읽는다(다른 과제의 진행 · 과제 밖 화면).
 *  사람이 한 일(team_activity · plan_read)과 과제를 알 수 없는 알림은 지금처럼 화면을 다시 읽는다 */
export function refreshScope(type: string, projectId: string | undefined, openId: string): "page" | "list" {
  if (type !== "progress" && type !== "execution") return "page";
  return openId && (!projectId || projectId === openId) ? "page" : "list";
}

/** 목록에서 화면을 다시 읽을 만한 변화(시작 · 끝 · 승인 대기 · 병목)를 한 줄로 — 순수 함수 */
export const listMark = (list: { project_id: string; busy?: boolean; signal?: string; bottleneck_alert?: string }[]): string =>
  list.map((p) => `${p.project_id}:${p.busy ? 1 : 0}:${p.signal ?? ""}:${p.bottleneck_alert ?? ""}`).join("|");

interface TodayProject {
  project_id: string; busy?: boolean; signal?: string; bottleneck_alert?: string; updated_at?: string;
}

/** 오늘 화면에 먼저 볼 과제: 실행 중 → 승인 대기 → 병목(빨강) → 보완 필요 → 최근 변경 순 */
export function todayOrder<T extends TodayProject>(list: T[], max = 3): T[] {
  const rank = (p: T) => (p.busy ? 0 : p.signal === "gate_waiting" ? 1 : p.bottleneck_alert === "red" ? 2 : p.signal === "review_rejected" ? 3 : 4);
  return [...list].sort((a, b) => rank(a) - rank(b) || (b.updated_at || "").localeCompare(a.updated_at || "")).slice(0, max);
}

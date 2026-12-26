// Platform 4.30.0 · 과제 진행 경로 (ADR 050): 단계 · 광점의 자리 · 다음 행동을 한 곳에서 정한다 (순수 함수, node 로 시험)
//  확정된 맞춤 계획이 있으면 그 단계가 경로이고, 없으면 트랙 단계가 경로다. 화면은 components/ProjectGpsBanner.tsx.
import type { Flow, PlanResponse, Project } from "../api/client";
import { gateAct, gateTab, needsAnswer } from "./gate";

export type StageTab = "brief" | "plan" | "spec" | "files" | "flow";
/** 끝남 · 지금 · 승인 대기 · 보완 필요 · 막힘 · 남음 */
export type StationState = "done" | "now" | "wait" | "fix" | "bad" | "todo";
export interface Station { key: string; seq: number; label: string; state: StationState; owner: string; ownerEmail?: string; due: string; out: string; count: number }
export interface Course {
  kind: "plan" | "track";
  stations: Station[];
  /** 광점이 놓인 단계(0부터). 모두 끝났으면 단계 수와 같다 */
  at: number;
  /** 경로의 끝: 최종 산출물 */
  final: string;
}

export const STATION_LABEL: Record<StationState, string> = { done: "완료", now: "진행 중", wait: "승인 대기", fix: "보완 필요", bad: "막힘", todo: "남음" };

const TRACK_STATE: Record<string, StationState> = { done: "done", in_progress: "now", waiting: "wait", conflict: "fix", todo: "todo" };

export function buildCourse(flow: Flow | null, plan: PlanResponse | null, waiting = false): Course | null {
  const gps = plan?.gps?.agreed ? plan.gps : null;
  if (gps && plan?.plan?.stages.length) {
    const list = [...plan.plan.stages].sort((a, b) => a.seq - b.seq);
    const found = list.findIndex((s) => s.stage_id === gps.current?.stage_id);
    const at = gps.all_done ? list.length : found >= 0 ? found : Math.min(gps.done, list.length - 1);
    return {
      kind: "plan", at, final: gps.final_deliverable,
      stations: list.map((s, i) => ({
        key: s.stage_id, seq: i + 1, label: s.title,
        state: s.status === "done" ? "done" : s.status === "blocked" ? "bad" : i === at ? (waiting ? "wait" : "now") : "todo",
        owner: s.owner_name || s.discipline_label || "", ownerEmail: s.owner_name ? s.owner_email : "", due: s.due_date, out: s.stage_deliverable, count: 0,
      })),
    };
  }
  if (!flow?.stages.length) return null;
  const all = flow.stages.every((s) => s.status === "done");
  const at = all ? flow.stages.length : Math.max(0, Math.min(flow.current_index, flow.stages.length - 1));
  return {
    kind: "track", at, final: plan?.plan?.final_deliverable ?? "",
    stations: flow.stages.map((s, i) => {
      const st = TRACK_STATE[s.status] ?? "todo";
      return {
        key: s.key, seq: i + 1, label: s.label, state: i === at && waiting ? "wait" : i === at && st === "todo" ? "now" : st, owner: "", due: "", count: s.artifact_count,
        out: s.artifact_count ? [s.artifacts[0]?.title, `산출물 ${s.artifact_count}건`].filter(Boolean).join(" · ") : "",
      };
    }),
  };
}

export interface NextStep { label: string; tab: StageTab; urgent: boolean }
/** 사람이 정하거나 답할 때까지 멈춘 과제 */
export const isWaiting = (p?: Pick<Project, "signal" | "gate_kind">) => p?.signal === "gate_waiting" || needsAnswer(p?.gate_kind);

/** 지금 단계에서 사람이 할 일 하나. 내가 풀 수 있는 일일 때만 눈에 띄게(urgent) 한다 */
export function nextStep({ flow, plan, project, busy, canApprove, canAnswer, canArtifacts }: {
  flow: Flow | null; plan: PlanResponse | null; project?: Project; busy: boolean; canApprove: boolean; canAnswer: boolean; canArtifacts: boolean;
}): NextStep | null {
  if (!flow) return null;
  const g = plan?.gps?.agreed ? plan.gps : null;
  const cur = g?.current ?? null;
  const done = !!g?.all_done || (!g && flow.stages.length > 0 && flow.stages.every((s) => s.status === "done"));
  const gate = project?.gate_kind, asked = needsAnswer(gate), waiting = isWaiting(project), mine = asked ? canAnswer : canApprove;
  const review: StageTab = canArtifacts ? "files" : "flow";
  const urgent = waiting ? mine : cur?.status === "blocked";
  const [label, tab]: [string, StageTab] = waiting ? [mine ? gateAct(gate) : asked ? "답변을 기다리는 중" : "팀장 승인을 기다리는 중", gateTab(gate, canArtifacts)]
    : busy ? ["AI 결과를 기다리는 중", "flow"]
    : cur?.status === "blocked" ? ["막힌 이유 확인", "plan"]
    : done ? ["완료한 결과 보기", review]
    : plan?.plan && !g ? ["과제 계획 합의", "plan"]
    : cur ? [cur.stage_deliverable ? "이번 산출물 준비" : "완료 기준 확인", "plan"]
    : canArtifacts ? ["조건과 입력자료 확인", "spec"] : ["실행 과정 확인", "flow"];
  return { label, tab, urgent };
}

/** 손가락이 레일의 어디를 짚었는지 → 몇 번째 칸인지(0부터). 끝의 최종 산출물도 한 칸이다 */
export function stationAt(x: number, width: number, cols: number, count: number): number {
  if (width <= 0 || count <= 0) return 0;
  return Math.max(0, Math.min(count - 1, Math.floor((x / width) * cols)));
}

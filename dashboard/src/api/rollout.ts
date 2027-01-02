// Platform 4.91.0 · 운영 전환 · 사용자 복구 · 측정 주소 (5.0 단위 14, ADR 091). 공용 client.ts 와 파일을 나눠 병렬 작업과 겹치지 않게 한다
import { checkSession, onFetchFailure } from "../lib/apiClient";
import { API_BASE_URL, ApiError, SESSION_EXPIRED, devRole } from "./client";

async function call<T>(method: string, url: string, body?: unknown, requestId?: string): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (devRole()) headers["X-Dev-Role"] = devRole();
  if (requestId) headers["X-Request-Id"] = requestId;
  let res: Response;
  try {
    res = await fetch(API_BASE_URL + url, { method, credentials: "same-origin", headers, body: body !== undefined ? JSON.stringify(body) : undefined });
  } catch {
    onFetchFailure();
    throw new Error(SESSION_EXPIRED);
  }
  if (checkSession(res, url)) throw new Error(SESSION_EXPIRED);
  if (!res.ok) {
    let detail: any = res.statusText;
    try { detail = (await res.json()).detail ?? detail; } catch { /* 글 그대로 */ }
    const msg = typeof detail === "string" ? detail : typeof detail?.message === "string" ? detail.message : "처리하지 못했습니다.";
    throw new ApiError(msg, res.status, detail);
  }
  return res.json() as Promise<T>;
}

export type RolloutState = "on" | "pilot" | "off";
export interface PausedFeature { key: string; label: string; stops: string; keeps: string; pilot_only: boolean }
export interface MyRollout {
  classic: boolean; forced: boolean; why: string; choice: boolean | null; paused: PausedFeature[]; in_pilot: boolean;
}
export interface MyRecovery extends MyRollout {
  projects: number; rooms: number; rooms_in_trash: number; edit_drafts: number; jobs: { running: number; unseen_results: number };
}
export interface RolloutSwitch {
  key: string; label: string; unit: string; kind: "write" | "flow" | "ui"; stops: string; keeps: string; state: RolloutState;
  state_label: string; forced_by_env: boolean; reason: string; changed_by: string; changed_at: string; source: string;
}
export interface RolloutSignal { key: string; label: string; switches: string[]; first: string; resume: string }
export interface RolloutEvent { seq: number; at: string; key: string; before: string; after: string; by: string; source: string; signal: string; reason: string }
export interface RolloutOverview {
  switches: RolloutSwitch[]; states: RolloutState[]; state_labels: Record<RolloutState, string>; pilot: string[]; pilot_max: number;
  env_off: string[]; signals: RolloutSignal[]; events: RolloutEvent[];
  recent_signals: { seq: number; at: string; signal: string; label: string; by: string; note: string; switches: string[] }[];
}
export interface Ratio { num: number; den: number; rate: number | null; small: boolean }
export interface RolloutMetric {
  key: string; label: string; status: "measured" | "not_connected" | "not_computable" | "error"; value: any; note: string;
  basis: string; target: string; unit: string;
}
export interface RolloutMetrics {
  days: number; since: string; metrics: RolloutMetric[]; rules: string[];
  policy: { fixed: { swap: number; explore: number }; actual: { swap: number; explore: number }; same: boolean; warning?: string };
  eval: { status: "none" | "unreadable" | "linked"; note: string; folder?: string; created_at?: string; set_version?: string; model?: string;
    policy_fixed?: boolean; changes?: number;
    stages?: Record<string, { conditions: { pass: number; total: number }; scenes: { pass: number; total: number }; false_alarms: number;
      guard: number; unsupported: number; per_result: number | null; judged: number }> };
}
export interface RolloutAudit {
  at: string; summary: { projects?: number; open?: number; not_open?: number; gates_open?: number; approved?: number; slack_linked?: number };
  counts: Record<string, number>; not_open: { project_id: string; error: string }[]; error: string;
}
export interface PausedDetail { message: string; code: "paused"; switch: string; label: string; keeps: string; saved: false; draft?: unknown }

/** 423 로 돌아온 「잠시 멈춤」이면 그 설명(보낸 내용 포함), 아니면 null */
export function pausedOf(e: unknown): PausedDetail | null {
  const d = e instanceof ApiError && e.status === 423 ? e.detail : null;
  return d && typeof d === "object" && d.code === "paused" ? (d as PausedDetail) : null;
}

const enc = encodeURIComponent;
export const rolloutApi = {
  mine: () => call<MyRollout>("GET", "/api/me/rollout"),
  setClassic: (classic: boolean) => call<MyRollout>("PUT", "/api/me/rollout/ui", { classic }),
  recovery: () => call<MyRecovery>("GET", "/api/me/recovery"),
  keep: (turns: { role: "user" | "assistant"; text: string }[], requestId: string, title = "") =>
    call<{ room: { room_id: string; title: string }; turns: number; repeated: boolean }>("POST", "/api/me/rooms/keep", { turns, title }, requestId),
  overview: () => call<RolloutOverview>("GET", "/api/admin/rollout"),
  setState: (key: string, state: RolloutState, reason: string) => call<RolloutSwitch>("PUT", `/api/admin/rollout/switches/${enc(key)}`, { state, reason }),
  setPilot: (emails: string[]) => call<{ pilot: string[] }>("PUT", "/api/admin/rollout/pilot", { emails }),
  signal: (signal: string, note: string) =>
    call<{ signal: string; label: string; turned_off: string[]; already_off: string[]; first: string; resume: string }>("POST", "/api/admin/rollout/signals", { signal, note }),
  metrics: (days = 14) => call<RolloutMetrics>("GET", `/api/admin/rollout/metrics?days=${days}`),
  audit: () => call<RolloutAudit>("GET", "/api/admin/rollout/audit"),
};

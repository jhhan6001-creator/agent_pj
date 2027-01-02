// Platform 4.92.0 · 평면 검토 주소 (5.0 단위 13, ADR 094). 공용 client.ts 와 파일을 나눠 병렬 작업과 겹치지 않게 한다
import { checkSession, onFetchFailure } from "../lib/apiClient";
import { requestIdFor } from "../lib/requestNumber";
import { API_BASE_URL, ApiError, SESSION_EXPIRED, devRole } from "./client";

export type PlanarStatus = "pass" | "fail" | "undetermined";
export type PlanarState = "keep" | "recheck" | "confirm" | "hidden";
export interface PlanarRules { tolerance_mm: number | null; tolerance_source: string; min_clear_mm: number | null; min_source: string; frame_ok: boolean }
export interface PlanarValues { part_center: number | null; part_width: number | null; open_center: number | null; open_width: number | null }
export interface PlanarColumn {
  values: PlanarValues; missing?: string[]; status: PlanarStatus; status_label: string; detail: string;
  residual_mm?: number; nominal_mm?: number; worst_mm?: number; limit_mm?: number | null; tolerance_mm?: number | null;
  shortfall_mm?: number; margin_mm?: number; overlap_mm?: number;
}
export interface PlanarAligned extends PlanarColumn { move_mm: number; from_mm: number; to_mm: number; note?: string; needed_open_width_mm?: number }
export interface PlanarCompare { before: PlanarColumn | null; current: PlanarColumn; aligned: PlanarAligned | null; summary: string; unchecked: string[] }
export interface PlanarRect { x0: number; y0: number; x1: number; y1: number; partial: boolean }
export interface PlanarLocation {
  axis: "x" | "y"; view: { x: number; y: number; w: number; h: number } | null;
  shapes: { part_before: PlanarRect | null; part_after: PlanarRect | null; open_before: PlanarRect | null; open_after: PlanarRect | null };
}
export interface PlanarBrief { id: string; board: string; board_rev: string; seq: number; status: string; version: number; name: string }
export interface PlanarStateInfo { state: PlanarState; label: string; evidence: { item: string; field: string; kind: string; before?: string; after?: string }[]; untouched: string[] }
export interface PlanarCandidate { key: string; title: string; ready: boolean; missing: string[]; related: boolean }
export interface PlanarRow { id: string; label: string; mech_key: string; axis: string; status: PlanarStatus; board_rev: string; created_by: string; created_at: string; superseded_by: string; state: PlanarStateInfo }
export interface PlanarView {
  baseline: PlanarBrief; parent: PlanarBrief | null; part: string; mech: string; axis: "x" | "y"; axis_label: string; candidates: PlanarCandidate[];
  rules: PlanarRules; depends_on: string[]; titles: Record<string, string>; compare?: PlanarCompare; location?: PlanarLocation; reviews: PlanarRow[];
}
export interface PlanarReview {
  id: string; no: number; label: string; board: string; board_rev: string; baseline_id: string; part_key: string; mech_key: string; axis: "x" | "y";
  status: PlanarStatus; supersedes: string; superseded_by: string; created_by: string; created_at: string; rules: PlanarRules;
  snapshot: { baseline_name: string; parent_name: string; compare: PlanarCompare; location: PlanarLocation; titles: Record<string, string> };
}
export interface PlanarDecision {
  id: string; no: number; label: string; review_id: string; option: string; state: "adopted" | "rejected" | "held"; state_label: string;
  reason: string; reopen_on: string[]; created_by: string; created_at: string; basis: { board_rev: string; name: string; review: string };
}
export interface PlanarFull {
  review: PlanarReview; decisions: PlanarDecision[];
  now: { latest: PlanarBrief | null; state: PlanarStateInfo; same_version?: boolean; compare?: PlanarCompare; location?: PlanarLocation };
  withdrawn?: string[]; previous?: { id: string; label: string }; repeated?: boolean;
}
export interface PlanarReapply {
  inherited: false; status: "same" | "needs_recheck" | "recomputed"; basis_rev: string; reason: string; note: string;
  differ: { field: string; label: string; before: number | null; after: number | null }[]; result?: PlanarColumn;
}
export interface RulesBody { tolerance_mm: string; tolerance_source: string; min_clear_mm: string; min_source: string; frame_ok: boolean }

async function call<T>(method: string, url: string, body?: unknown, requestId?: string): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (devRole()) headers["X-Dev-Role"] = devRole();
  if (requestId) headers["X-Request-Id"] = requestId; // ADR 079: 같은 조작은 같은 번호 → 기록은 한 번만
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
    throw new ApiError(typeof detail === "string" ? detail : detail?.message || "처리하지 못했습니다.", res.status, detail);
  }
  return res.json() as Promise<T>;
}

const enc = encodeURIComponent;
const base = (projectId: string) => `/api/projects/${enc(projectId)}/planar`;

export const planarApi = {
  view: (projectId: string, b: { baseline_id: string; part: string; mech?: string; axis?: string; rules?: RulesBody }) =>
    call<PlanarView>("POST", `${base(projectId)}/view`, b),
  record: (projectId: string, b: { baseline_id: string; part: string; mech: string; axis: string; rules: RulesBody }) =>
    call<PlanarFull>("POST", `${base(projectId)}/reviews`, b, requestIdFor("planar.record", projectId, JSON.stringify(b))),
  list: (projectId: string, board = "", key = "") =>
    call<{ reviews: (PlanarRow & { part_key: string; summary: string })[] }>("GET", `${base(projectId)}/reviews?board=${enc(board)}&key=${enc(key)}`),
  one: (projectId: string, id: string) => call<PlanarFull>("GET", `${base(projectId)}/reviews/${enc(id)}`),
  recheck: (projectId: string, id: string) =>
    call<PlanarFull>("POST", `${base(projectId)}/reviews/${enc(id)}/recheck`, {}, requestIdFor("planar.recheck", projectId, id)),
  decide: (projectId: string, id: string, b: { option: string; state: string; reason: string; reopen_on: string[] }) =>
    call<{ decision: PlanarDecision; decisions: PlanarDecision[] }>("POST", `${base(projectId)}/reviews/${enc(id)}/decisions`, b),
  reapply: (projectId: string, id: string, b: { values: Partial<PlanarValues>; label: string }) =>
    call<PlanarReapply>("POST", `${base(projectId)}/decisions/${enc(id)}/reapply`, b),
};

/** 공유 주소: 같은 기록(당시 보기)과 최신과 비교를 다시 연다 */
export const planarLink = (projectId: string, id: string) => `${location.origin}${location.pathname}#p/${enc(projectId)}?planar=${enc(id)}`;

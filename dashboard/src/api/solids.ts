// Platform 4.97.0 · 정밀 검사 주소 (5.0 단위 17, ADR 099). 공용 client.ts 와 파일을 나눠 병렬 작업과 겹치지 않게 한다
import { checkSession, onFetchFailure } from "../lib/apiClient";
import { requestIdFor } from "../lib/requestNumber";
import { API_BASE_URL, ApiError, SESSION_EXPIRED, devRole } from "./client";

export type SolidKind = "box" | "cylinder" | "prism" | "step";
export type SolidStatus = "interfere" | "contact" | "clear" | "ok" | "short" | "undetermined" | "invalid" | "unsupported" | "far";
export type CheckState = "valid" | "recheck" | "gone" | "superseded";
export interface SolidSpec {
  kind: SolidKind; name: string; unit: string; source: string; ref: string;
  x: number; y: number; z: number; rz_deg: number; rx_deg: number; ry_deg: number;
  size_x?: number | null; size_y?: number | null; height?: number | null; diameter?: number | null; points?: number[][]; file?: string;
}
export interface Solid {
  id: string; no: number; label: string; version: number; spec: SolidSpec; print: string; deleted: boolean;
  check: { status: "ready" | "invalid" | "unsupported"; why: string }; updated_by: string; updated_at: string;
}
export interface SolidRules { tolerance_mm: number | null; tolerance_source: string; min_clear_mm: number | null; min_source: string; frame_ok: boolean }
export interface RulesBody { tolerance_mm: string; tolerance_source: string; min_clear_mm: string; min_source: string; frame_ok: boolean }
export interface PairRow {
  a: string; b: string; pair: string; status: SolidStatus; status_label: string; detail: string; reference?: SolidStatus;
  volume_mm3?: number; overlap_area_mm2?: number; z_overlap_mm?: number; plane_mm?: number; z_gap_mm?: number; distance_mm?: number; depth_mm?: number;
  worst_mm?: number; shortfall_mm?: number; margin_mm?: number; aabb_gap_mm?: number; failed?: string;
  where?: { x: [number, number]; y: [number, number]; z: [number, number]; exact: boolean };
}
export interface CheckReport {
  tool: string; rule_version: string; eps_mm: number; far_margin_mm: number; unchecked: string[]; rules: SolidRules;
  excluded: { id: string; label: string; name: string; status: string; status_label: string; why: string }[];
  failed: { pair: string; status_label: string; why: string }[];
}
export interface CheckResult { rows: PairRow[]; summary: string; report: CheckReport; counts: Record<SolidStatus, number> }
export interface SolidView { id: string; label: string; shape: ["poly", number[][]] | ["circle", [number, number, number]] | null; z?: [number, number] }
export interface StateInfo { state: CheckState; label: string; changed: { label: string; was: number; now: number; by: string; at: string }[]; gone: string[] }
export interface SolidCheck {
  id: string; no: number; label: string; rules: SolidRules; summary: string; supersedes: string; superseded_by: string; note: string;
  created_by: string; created_at: string;
  snapshot: { rule_version: string; pairs: [string, string][]; solids: Record<string, { label: string; version: number; print: string; spec: SolidSpec }>; result: CheckResult; views: SolidView[] };
}
export interface CheckRow { id: string; label: string; summary: string; supersedes: string; superseded_by: string; created_by: string; created_at: string; state: StateInfo; counts: Record<SolidStatus, number> }
export interface CheckFull { check: SolidCheck; now: { state: StateInfo; result?: CheckResult }; withdrawn?: string[]; previous?: { id: string; label: string }; repeated?: boolean }

export async function call<T>(method: string, url: string, body?: unknown, requestId?: string): Promise<T> {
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
const base = (projectId: string) => `/api/projects/${enc(projectId)}`;

export const solidApi = {
  list: (projectId: string) => call<{ solids: Solid[]; checks: CheckRow[]; access: { edit: boolean } }>("GET", `${base(projectId)}/solids`),
  add: (projectId: string, spec: Record<string, unknown>) => call<{ solid: Solid }>("POST", `${base(projectId)}/solids`, spec),
  put: (projectId: string, id: string, spec: Record<string, unknown>, baseVersion: number) =>
    call<{ solid: Solid }>("PUT", `${base(projectId)}/solids/${enc(id)}`, { spec, base_version: baseVersion }),
  remove: (projectId: string, id: string) => call<{ ok: boolean }>("DELETE", `${base(projectId)}/solids/${enc(id)}`),
  preview: (projectId: string, solids: string[], rules: RulesBody) =>
    call<{ rules: SolidRules; result: CheckResult; views: SolidView[] }>("POST", `${base(projectId)}/solids/preview`, { solids, rules }),
  record: (projectId: string, solids: string[], rules: RulesBody) =>
    call<CheckFull>("POST", `${base(projectId)}/solid-checks`, { solids, rules }, requestIdFor("solid.record", projectId, JSON.stringify({ solids, rules }))),
  one: (projectId: string, id: string) => call<CheckFull>("GET", `${base(projectId)}/solid-checks/${enc(id)}`),
  recheck: (projectId: string, id: string) =>
    call<CheckFull>("POST", `${base(projectId)}/solid-checks/${enc(id)}/recheck`, {}, requestIdFor("solid.recheck", projectId, id)),
};

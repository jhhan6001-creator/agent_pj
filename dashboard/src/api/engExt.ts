// Platform 4.99.0 · 조립 경로 · 제조 파일 · 시뮬레이션 범위 실행 주소 (5.0 단위 20, ADR 101). 요청 함수는 solids.ts 의 것을 같이 쓴다
import { requestIdFor } from "../lib/requestNumber";
import { call, type RulesBody, type SolidRules, type StateInfo } from "./solids";

export type PathStatus = "interfere" | "contact" | "clear" | "ok" | "short" | "undetermined" | "invalid" | "unsupported" | "not_reviewed" | "seated";
export interface StepBody { solid: string; direction: string; travel_mm: string; tool?: string; deform?: boolean }
export interface ObstacleRow {
  obstacle: string; label: string; status: PathStatus; status_label: string; detail: string; reference?: PathStatus; where?: string;
  start_mm?: number; end_mm?: number; min_mm?: number; at_mm?: number; first_contact_mm?: number | null; depth_mm?: number; worst_mm?: number; shortfall_mm?: number;
}
export interface StepResult {
  no: number; solid: string; label: string; name: string; travel_mm: number | null; direction: string | number[]; deform: boolean;
  status: PathStatus; status_label: string; detail: string; obstacles: ObstacleRow[];
  tool: null | { label: string; status: PathStatus; status_label: string; detail: string; rows: { pair: string; status_label: string; detail: string }[] };
}
export interface PathResult {
  steps: StepResult[]; summary: string; counts: Record<PathStatus, number>;
  report: { tool: string; rule_version: string; eps_mm: number; samples: number; refine: number; fixed: string[]; unchecked: string[]; rules: SolidRules };
}
export interface PathRec { id: string; label: string; summary: string; created_by: string; created_at: string; snapshot: { result: PathResult; steps: unknown[]; fixed: string[] } }
export interface PathRow { id: string; label: string; summary: string; created_by: string; created_at: string; state: StateInfo }
export interface PathFull { path: PathRec; now: { state: StateInfo; result?: PathResult }; repeated?: boolean }

export interface FabLimit { kind: string; label: string; reads: string[]; not_read: string[]; checked_with: string }
export interface FabFile {
  name: string; kind: string; kind_label: string; bytes: number; asks: string[]; unsupported: Record<string, number>;
  unit?: string; function?: { role: string; raw: string; layer?: number; side?: string; span?: number[] };
  counts?: Record<string, number>; extent?: { x: number[]; y: number[]; z?: number[]; w_mm?: number; h_mm?: number } | null; extent_reliable?: boolean;
  tools?: { tool: string; diameter_mm: number | null; holes: number; slots: number }[]; closed?: boolean; oriented?: boolean; volume?: number | null;
  ap?: string; schema?: string; geometry?: string; note?: string; coords_ok?: boolean; format?: unknown; zeros?: string;
}
export interface FabCheck { check: string; status: string; detail: string; layer?: string }
export interface FabResult {
  files: FabFile[]; checks: FabCheck[]; limits: FabLimit[]; summary: string;
  stackup: null | { sum_mm: number; copper_layers: number; status: string; detail: string };
  report: { tool: string; unchecked: string[] };
}
export interface FabUpload { name: string; text?: string; base64?: string }
export interface StackBody { layers: { name: string; kind: string; thickness_mm: string }[]; declared_mm: string; declared_source: string; source: string }

export interface SimModel { model_id: string; title: string; required: string[]; units?: Record<string, string>; sweep: boolean; output?: string; output_unit?: string;
  reference?: string; limit: string; tool?: string; tool_present?: boolean }
export interface SimBody { model_id: string; inputs: Record<string, string>; sweep: { key: string; start: string; stop: string; steps: string };
  criterion: { op: "<=" | ">="; limit: string; source: string } }
export interface SimRow { x: number | null; y: number | null; ref?: number | null; status: "pass" | "fail" | "computed" | "failed"; why?: string }
export interface SimResult {
  status: string; detail?: string; title: string; output_label?: string; unit?: string; rows: SimRow[]; missing?: string[];
  bounds?: { x: number; between: number[]; to: string }[]; failures?: number; summary?: string; result_print?: string; engine?: string;
  reference?: { method: string; ok: boolean | null; max_rel_err?: number | null; tol?: number }; sweep?: { key: string } | null; criterion_used?: boolean;
}
export interface SimRec { id: string; label: string; summary: string; result_print: string; rerun_of: string; created_by: string; created_at: string; result?: SimResult }

const enc = encodeURIComponent;
const base = (p: string) => `/api/projects/${enc(p)}`;
const body = (steps: StepBody[], fixed: string[], rules: RulesBody) => ({ steps, fixed, rules });

export const engApi = {
  paths: (p: string) => call<{ paths: PathRow[]; access: { edit: boolean } }>("GET", `${base(p)}/assembly-paths`),
  pathPreview: (p: string, steps: StepBody[], fixed: string[], rules: RulesBody) =>
    call<{ result: PathResult }>("POST", `${base(p)}/assembly-paths/preview`, body(steps, fixed, rules)),
  pathRecord: (p: string, steps: StepBody[], fixed: string[], rules: RulesBody) =>
    call<PathFull>("POST", `${base(p)}/assembly-paths`, body(steps, fixed, rules), requestIdFor("path.record", p, JSON.stringify(body(steps, fixed, rules)))),
  path: (p: string, id: string) => call<PathFull>("GET", `${base(p)}/assembly-paths/${enc(id)}`),
  fabFormats: (p: string) => call<{ tool: string; limits: FabLimit[] }>("GET", `${base(p)}/fab/formats`),
  fabRead: (p: string, files: FabUpload[], stackup: StackBody | null, rules: { min_edge_mm: string; min_edge_source: string }) =>
    call<FabResult>("POST", `${base(p)}/fab/read`, { files, stackup, rules }),
  sims: (p: string) => call<{ runs: SimRec[]; models: SimModel[]; access: { edit: boolean } }>("GET", `${base(p)}/sim-runs`),
  simPreview: (p: string, b: SimBody) => call<{ result: SimResult }>("POST", `${base(p)}/sim-runs/preview`, b),
  simRecord: (p: string, b: SimBody) => call<{ run: SimRec; repeated?: boolean }>("POST", `${base(p)}/sim-runs`, b, requestIdFor("sim.record", p, JSON.stringify(b))),
  sim: (p: string, id: string) => call<{ run: SimRec }>("GET", `${base(p)}/sim-runs/${enc(id)}`),
  simRerun: (p: string, id: string) =>
    call<{ run: SimRec; same: boolean; detail: string; diff: { x: number; was: number | null; now: number | null }[] }>("POST", `${base(p)}/sim-runs/${enc(id)}/rerun`, {}, requestIdFor("sim.rerun", p, id)),
};

// REST & WebSocket 클라이언트 (rd-ax-core FastAPI Control Plane)
import { useEffect, useRef, useState } from "react";
import { checkSession, onFetchFailure } from "../lib/apiClient";
import { bgJobFinished } from "../lib/bgJobs";
import { noteRequestJob, requestIdFor } from "../lib/requestNumber";
import type { EcountPreview, EcountState, PurchaseFull, PurchaseGrade, PurchaseHome } from "../lib/purchase";

// v0.5: 접속 주소(http://localhost:8000 또는 https://rd-ax.도메인)를 자동 감지 → 외부에서는 wss:// 사용
const wsProtocol = window.location.protocol === "https:" ? "wss:" : "ws:";
export const WS_BASE_URL = `${wsProtocol}//${window.location.host}`;
export const API_BASE_URL = ""; // 동일 출처(Same-Origin) 상대 경로 사용

export type Signal = "ok" | "review_rejected" | "gate_waiting";
export type NodeStatus =
  | "idle" | "queued" | "running" | "reviewing" | "rejected" | "passed" | "escalated" | "waiting" | "failed"
  | "cancelled" | "blocked";

export interface Charter {
  core_hypothesis: string;
  success_kpis: Record<string, string | number>;
  proto_budget_krw: number | null;
  target_demo_weeks: number | null;
  regulatory_boundary: string;
}

// ---------------------------------------------------------------- v0.85 병목·지연 / 달력 / 워커
export type BnCategory = "cross_team" | "vendor" | "parts" | "internal" | "approval";
export type BnStatus = "open" | "escalated" | "resolved";
export interface Bottleneck {
  id: string; project_id: string; project_name?: string; project_code?: string; milestone_id: string | null;
  category: BnCategory; category_label: string; title: string; counterparty: string; impact_summary: string;
  owner_email: string; reported_by: string; source: string; reported_at: string; reported_date: string;
  expected_resolve_date: string; status: BnStatus; status_label: string; resolved_at: string; resolution_note: string;
  days_open: number; d_label: string; overdue: boolean; days_to_resolve: number | null; alert: "" | "amber" | "red";
}
export interface BnSummary {
  open: number; escalated: number; overdue: number; alert: number; max_days: number;
  by_category: { category: BnCategory; label: string; count: number }[];
}
export interface BnList { items: Bottleneck[]; summary: BnSummary; categories: { id: BnCategory; label: string }[]; can_report: boolean; can_delete: boolean }
export interface BnParsed { title: string; category: BnCategory; counterparty: string; impact_summary: string; expected_resolve_date: string }
export interface CalEvent {
  id: string; title: string; start: string; end?: string; allDay: boolean; classNames: string[]; editable: boolean;
  extendedProps: Record<string, any> & { kind: "milestone" | "meeting" | "bottleneck"; ref_id: string; project_id: string; project_name: string; status: string;
    collab?: Pick<CollabRequest, "id" | "status_label" | "confirmed_due" | "proposed_due_date" | "turn_text" | "assignee_email" | "assignee_name" | "version"> | null };
}
export interface CalFeed { events: CalEvent[]; summary: BnSummary; can_edit: boolean; can_report: boolean; people?: Record<string, string> }
export interface WorkerConnInfo { conn_id: string; engines: string[]; default_engine: string; hostname: string; version: string; connected_at: string; running_jobs: number; done_jobs: number; failed_jobs: number; last_seen_sec: number }
export interface MyWorker {
  email: string; online: boolean; enabled: boolean; server_enabled: boolean; engines: string[]; preferred_engine: string;
  active_engine: string; active_label: string; connections: WorkerConnInfo[]; server_url: string; public: boolean;
  engines_all: { id: string; label: string }[]; command: string; tokens: McpToken[]; byok: string[];
  team_fallback_limit_usd: number; routing: string[];
  hosted?: { server_engines: string[]; profiles: CliProfile[]; active_engine: string; active_label: string; expired: string[] };
}
// v0.92 서버 호스팅 「내 AI 연결」 (GPT · Gemini 전용, 브라우저 로그인)
export type HostedEngine = "codex" | "gemini";
export interface ProviderOverview {
  version: string;
  hosted_enabled: boolean;
  members: {
    name: string; email: string; eligible: boolean; enabled: boolean;
    policy: Record<HostedEngine | LocalProvider, boolean>;
    install?: Record<LocalProvider, boolean>;
    hosted: Pick<CliProfile, "engine" | "status" | "installed" | "last_verified_at" | "last_used_at">[];
    devices: {
      hostname: string; version: string; seen: number; online: boolean; last_success: number | null;
      reports: Record<string, { status: string; checked: number }>;
    }[];
  }[];
}
export interface CliProfile {
  allowed: boolean;
  engine: HostedEngine; label: string; short: string; flow: "device_poll" | "code_submit"; installed: boolean;
  status: "connected" | "disconnected" | "expired" | string; account_hint: string; last_verified_at: string;
  last_used_at: string; last_error: string;
}
export interface AiConnection {
  email: string; server_engines: string[]; profiles: CliProfile[]; preferred_engine: "" | HostedEngine; enabled: boolean;
  server_enabled: boolean; active_engine: string; active_label: string; expired: string[];
  legacy_worker: { online: boolean; engines: string[]; active_engine: string; connections: WorkerConnInfo[]; server_url: string };
  routing: string[]; team_fallback_limit_usd: number;
}
export interface AiAuthSession {
  session_id: string; engine: HostedEngine; flow: "device_poll" | "code_submit";
  status: "starting" | "awaiting_user" | "awaiting_code" | "verifying" | "connected" | "failed" | "expired" | "cancelled";
  verification_url: string; user_code: string; message: string; expires_in_s: number;
}

interface Release { platform_version: string; engine_version: string; build: string | null }

export interface Project {
  release?: Release | null;
  is_private?: boolean;
  project_id: string;
  project_name: string;
  phase: string;
  phase_label: string;
  signal: Signal;
  gate_kind: string;
  charter: Charter;
  latest_intent: string;
  latest_run_id: string;
  latest_run_status: string;
  latest_run_updated_at?: string; // v0.62
  is_test?: boolean; // v0.62: 테스트/목업 과제
  thread_id: string;
  issues: string[];
  updated_at: string;
  busy: boolean;
  active_run_id?: string | null; // v0.61: 실행 중인 DAG (중단 버튼 대상)
  // v0.7
  lifecycle_stage?: "IDEA" | "ACTIVE" | "ARCHIVED"; // v0.8: 탐색방(INCUBATING) → 아이디어방(IDEA)
  track_type?: string;
  track_name?: string;
  project_code?: string;
  has_brief?: boolean;
  channel_name?: string;
  main_channel_id?: string;
  thread_ts?: string;
  canvas_id?: string;
  canvas_url?: string;
  // v0.85: 병목 인라인 태그 '병목 1건 (기구설계 지연 D+4)'
  bottleneck_count?: number;
  bottleneck_tag?: string;
  bottleneck_alert?: "" | "amber" | "red";
  // 4.29.0: 직접 올린 썸네일 · 담당(PM) · 만든 사람 · 마지막 수정 · 지금 AI 에게 일을 시킨 사람 (기록이 없으면 null)
  thumb?: ThumbImage | null;
  owner?: TeamPerson | null;
  created_by?: TeamPerson | null;
  created_at?: string;
  last_change?: ChangeRow | null;
  busy_by?: { email: string; name: string; role: string; since: string; title: string } | null;
}

// ---- 4.29.0 과제 썸네일 · 변경 이력 · 지금 누가 (서버 core/project_thumbs.py · change_routes.py)
export interface TeamPerson { email: string; name: string; role: string; discipline: string }
export interface ThumbImage { sha: string; /** 올린 사람 이름 */ by: string; at: string }
export interface ThumbState { thumb: ThumbImage | null; past: ThumbImage[]; can_edit: boolean; can_generate?: boolean; can_generate_personal?: boolean }
export interface FieldChange {
  field: string; label: string; kind: "text" | "long" | "date" | "time" | "person" | "project" | "choice" | "list" | "image";
  before: string; after: string;
  /** 고친 긴 글에서 달라진 말 (same 그대로 · del 지운 말 · add 새로 쓴 말). 목록에서는 달라진 곳 앞뒤만 온다 */
  pieces?: ["same" | "del" | "add", string][];
}
export interface ChangeRow {
  id: number; at: string; project_id: string; project_name?: string; area: string; entity: string; entity_id: string;
  /** 무엇 (일정 · 과제 썸네일 …) */ label: string; /** 그 항목의 이름. 과제에 하나뿐인 항목은 빈 값 */ title: string;
  action: string; verb: string; /** 그 사람이 쓴 말 */ summary: string; changes: FieldChange[]; /** 긴 값이 잘려 왔다 */ cut: boolean;
  actor: { email: string; name: string; role: string }; via: string; by_ai: boolean; agent: string; /** 다른 자료를 따라 자동으로 맞춘 값 */ auto: string;
}
export interface ChangePage {
  items: ChangeRow[]; /** 다음 쪽을 부를 번호 (0 = 끝) */ next: number;
  people?: TeamPerson[]; areas?: Record<string, string>; vias?: Record<string, string>; started_at?: string;
}
export interface ChangeQuery { project_id?: string; entity?: string; entity_id?: string; actor?: string; area?: string; before?: number; limit?: number; auto?: boolean }
export interface EarlierRow { id: number; at: string; name: string; email: string; text: string; via: string }
export interface TeamNowPerson extends TeamPerson {
  registered: boolean; me: boolean; online: boolean; last_at: string; project_id: string; project_name: string;
  task: { project_id: string; project_name: string; title: string; since: string } | null; last_change: ChangeRow | null;
}
/** 산출물을 만든 사람. ai: AI 가 만들고 이 사람이 시켰다 */
export interface MadeBy { email: string; name: string; ai: boolean }

// Platform 1.7.0: 현황 홈 라이브 오피스 캐릭터 꾸미기 (이메일별 서버 저장)
/** 4.58.0: 화면은 색과 별명만 쓴다. 서버에는 예전의 테마(preset) · 소품 · 그림이 남아 있을 수 있어, 저장할 때 받은 값을 그대로 돌려보낸다 */
export interface AgentLook { color?: string; nickname?: string }
export interface UiPrefs {
  preset: string; office_collapsed: boolean; /** 4.64.1 라이브 오피스의 불을 껐다 */ office_lights_off: boolean; agents: Record<string, AgentLook>; updated_at?: string;
  /** 4.80.0 오른쪽 「내 작업」 아래 축소 오피스를 펼쳐 둔다(처음은 접힘) */ panel_office_open?: boolean;
}
// Platform 1.7.0: 연간(간트) 보기
export interface AnnualRow {
  project_id: string; project_name: string; project_code: string; track_type: string; track_name: string;
  start: string; end: string; estimated: boolean; status: "active" | "done" | "delayed";
  owner_email?: string; created_by?: string; owner_set_by?: string; owner_set_at?: number | string;
  milestones: { id: string; title: string; date: string; done: boolean }[];
  bottlenecks: { id: string; title: string; start: string; end: string; alert: string; open: boolean }[];
}
export interface AnnualPlan { year: number; today: string; rows: AnnualRow[]; summary: { total: number; active: number; done: number; delayed: number }; people?: Record<string, string>; can_edit?: boolean }

export interface ExecEvent {
  type: "execution";
  id: number;
  run_id: string;
  project_id: string;
  agent_id: string;
  task_id: string;
  status: NodeStatus;
  provider: string;
  model: string;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  message: string;
  data: Record<string, any>;
  created_at: string;
}

// Platform 1.11.0 아이디어방 자유의견 · 내 AI 제안서
export interface IdeaFile { name: string; stored: string; kind: "image" | "doc"; bytes: number; url: string }
export interface IdeaNote {
  id: number; project_id: string; author_email: string; author_name: string; body: string; files: IdeaFile[];
  digest: string; provider: string; status: "waiting" | "running" | "done" | "error"; error: string;
  created_at: string; digested_at: string; mine: boolean;
  /** 4.90.0 (단위 07): 개인방에서 보낸 공유 사본(S-n) · 붙인 의견 · 제안자가 철회한 시각 */
  snapshot_id?: number | null; parent_note_id?: number | null; withdrawn_at?: string;
}
export interface IdeaDraft {
  feedback: string; base_id: number | null; note_ids: number[];
  id: number; author_email: string; author_name: string; content_md: string; provider: string;
  status: "running" | "done" | "error"; error: string; note_count: number; created_at: string; finished_at: string; version?: number;
  /** 1.22.0 초안 당시 내용 미확인으로 제외된 자료 · 이후 정리가 끝난 건수 */
  excluded_files?: { note_id: number; name: string; stored: string }[]; analyzed_after?: number;
}
export interface MyLlm { ready: boolean; reason: string; label: string; pc?: string; providers?: string[] }
export interface IdeaAttachmentStatus { notes: number; files: number; unread: { note_id: number; name: string; stored: string; author: string; reason: string }[] }
export interface IdeaRoom { notes: IdeaNote[]; drafts: IdeaDraft[]; my_llm: MyLlm; me: string; can_moderate: boolean; attachments?: IdeaAttachmentStatus }

export interface BusEvent {
  type: "execution" | "progress" | "result" | "project" | "rules" | "rag" | "hello" | "audit"
    | "team_activity" | "milestones" | "permissions" | "cost_limit" | "bottleneck" | "worker" | "idea" | "settings_changed" | "personal_ai" | "urgent_tasks"
    | "notify" | "bg_job"
    | "dialog" | "brief_revise" | "plan" | "plan_ai" | "plan_read" | "personal_notice" | "collab" // 3.5.0
    | "copilot_proactive"; // 4.2.0 능동형 코파일럿 (본인에게만 온다)
  project_id?: string;
  message?: string;
  kind?: string;
  created_at?: string;
  [k: string]: any;
}

/** Platform 1.24.0: 최근 AI 결과 (서버가 켜진 뒤 끝난 결과 · 새것 먼저) */
export interface RecentResult {
  project_id: string; kind: string; message: string; text: string; truncated?: boolean; files: string[]; run_id: string; created_at: string;
  job_id?: string; // 4.79.0 (ADR 079): 내가 건 작업의 결과면 작업함과 같은 작업 번호
}

export interface RunInfo {
  run_id: string;
  project_id: string;
  thread_id: string;
  playbook_id: string;
  intent: string;
  status: string;
  started_at: string;
  finished_at: string | null;
  plan?: any;
  /** 4.29.0: 이 실행을 시킨 사람 */
  requested_by?: string;
  requested_name?: string;
}

export interface FlowNodeData {
  label: string;
  kind: "router" | "agent" | "reviewer" | "gate";
  status: NodeStatus;
  message: string;
  event: ExecEvent | null;
  agent_id?: string;
  task_id?: string;
  squad?: string;
  instruction?: string;
  require_llm_review?: boolean;
  [k: string]: unknown;
}

export interface Pipeline {
  health?: RunHealth;
  run: RunInfo | null;
  runs: RunInfo[];
  nodes: { id: string; type: string; position: { x: number; y: number }; data: FlowNodeData }[];
  edges: { id: string; source: string; target: string; animated?: boolean }[];
  events: ExecEvent[];
}

export interface DiffRow {
  artifact_type: string;
  agent: string;
  metric: string;
  estimate: any;
  target: any;
  target_label: string;
  status: "OK" | "WARNING" | "CONFLICT";
  note: string;
  /** 추정 ÷ 목표. 둘 다 수로 읽힐 때만 온다(4.30.0) */
  ratio?: number | null;
}

export interface SpecDiff {
  charter: Charter;
  rows: DiffRow[];
  other_metrics: DiffRow[];
  summary: Record<string, number>;
}

export interface RefinementLog {
  used: number; limit: number;
  rounds: {
    round_no: number; stop_reason: string;
    verifier: {verifier: string; status: string; reason: string; findings: {detail: string}[]}[];
    issues: {issue_id: string; claim: string; severity: string; fix: string}[];
    responses: {issue_id: string; action: string; rebuttal: string}[];
    rulings: {issue_id: string; ruling: string; reason: string}[];
  }[];
}

/** 4.20.0 판본 비교(읽기 전용). 위치(pos)는 도면을 만든 자료에서 읽힌 것만 온다 */
export interface RevisionPos { image: string; x: number; y: number; w: number; h: number }
export interface RevisionEvidence { doc_id: string; page: number; sha: string; bbox: number[] | null; original: string; located: boolean }
export interface RevisionChange {
  key: string; no: number; kind: "part" | "claim" | "metric"; title: string; change: "added" | "removed" | "changed"; headline: string;
  rows: { label: string; before: string; after: string; changed: boolean }[];
  before_pos?: RevisionPos | null; after_pos?: RevisionPos | null;
  before_evidence?: RevisionEvidence | null; after_evidence?: RevisionEvidence | null;
}
// Platform 4.22.0: 설계함 · 평면 정합 · 공유 보기
export type DesignPrim = { t: "l"; a: [number, number]; b: [number, number] } | { t: "a"; c: [number, number]; r: number; a: [number, number]; b: [number, number]; sweep: number };
// Engine 4.14.0 과제 기준판(core/baseline_routes.py)
export interface BaselineBrief {
  id: string; name: string; board: string; board_rev: string; seq: number; status: "draft" | "approved"; work_id: string; parent_id: string; reason: string;
  version: number; created_by: string; created_at: string; approved_by: string; approved_at: string; approve_note: string;
}
export interface BaselineFile { type: string; id: string; label: string; type_label?: string; created_at: string; created_by: string; missing?: boolean }
export interface BaselineLoose extends BaselineFile { kind: string; board: string }
export interface BaselineDep { kind: string; keys: string[]; aspects: string[] }
export interface BaselineKind { label: string; fields: { key: string; label: string; unit: string; number: boolean }[]; aspects: string[] }
export interface BaselineHome {
  baselines: BaselineBrief[]; current: string[]; default_id: string; loose: BaselineLoose[]; loose_total: number;
  kinds: Record<string, BaselineKind>; aspects: Record<string, string>;
}
export interface BaselineItem {
  key: string; kind: string; title: string; hidden: boolean; fields: Record<string, string>; values: { label: string; value: string; unit: string }[];
  source: BaselineFile | null; newer: BaselineFile | null; evidence: string; print: string; deps: BaselineDep[]; deps_ok: boolean; deps_by?: string; deps_text: string;
  /** Engine 4.15.0: 확인 전 관계 후보. 연결표에서 만든 것이면 from_link */ proposal?: BaselineDep[] | null; from_link?: boolean;
  set_by: string; set_at: string; verified: { state: "none" | "ok" | "recheck" | "unknown" | "other_rev"; email?: string; note?: string; at?: string; board_rev?: string };
}
export interface BaselineChange {
  key: string; title: string; kind: string; change: "added" | "removed" | "changed"; aspects: string[]; text: string;
  rows: { label: string; before: string; after: string; unit: string }[];
  /** Engine 4.15.0: 부품을 바꿨을 때의 대체 검토. 자료가 없는 칸은 missing 이며 같음으로 치지 않는다 */ check?: BaselinePartCheck | null;
}
export interface BaselinePartCheck {
  rows: { field: string; label: string; state: "same" | "changed" | "missing"; before: string; after: string; nets?: string[] }[];
  height: { state: "none" | "missing" | "over" | "ok"; text: string; over_mm?: string }; differ: number; missing: number;
}
// Engine 4.15.0 회로 자료 읽기(연결표, ADR 067)
export interface BaselineLinkRow { key: string; kind: string; title: string; fields: Record<string, string>; rows: { label: string; before: string; after: string }[] }
export interface BaselineLinkPreview {
  ready: boolean; reads: string; not_read: string; formats?: string[];
  files: { id: string; name: string; format: string; format_label: string; error: string; unit_missing: boolean; unit_chosen?: string; tool?: string; columns: Record<string, string> }[];
  counts?: { parts: number; nets: number; signals: number; no_height: number; dnp: number };
  mcu?: { ref: string; candidates: { ref: string; mpn: string; pins: number; known: boolean }[]; refs: { ref: string; mpn: string; pins: number }[]; chosen_by: string };
  unit_needed?: boolean; unit?: string; clash?: string[]; problems?: string[];
  plan?: { add: BaselineLinkRow[]; change: BaselineLinkRow[]; remove: { key: string; kind: string; title: string }[]; same: number; skipped: string[];
    power_nets: number; total: number; too_many: boolean; print: string };
}
export interface BaselineLinkBody { inputs: string[]; mcu?: string; unit?: string }
export interface BaselineRecheck {
  key: string; title: string; kind: string; token: string; changed: boolean; done: null | { email: string; note: string; at: string };
  causes: { key: string; title: string; aspects: string[]; hop: number }[];
}
export interface BaselineCard {
  baseline: BaselineBrief; parent: BaselineBrief | null; parent_newer: BaselineBrief | null; fingerprint: string; readers: { email: string; at: string }[];
  access: { edit: boolean; approve: boolean; private: boolean }; items: BaselineItem[]; changes: BaselineChange[];
  impact: { recheck: BaselineRecheck[]; unknown: { key: string; title: string; kind: string; changed: boolean; reviewed: boolean; blind: string[]; maybe: string[]; hints: string[] }[];
    keep: { key: string; title: string; kind: string }[] };
}
export interface BaselineItemBody {
  key: string; new?: boolean; kind: string; title: string; fields: Record<string, string>; evidence: string; source: { type: string; id: string } | null; version: number;
  /** 4.86.0: 편집을 시작할 때 읽은 그 항목. 오면 작업안 전체 판 대신 이 항목의 칸만 대조한다 */
  base?: { kind: string; title: string; fields: Record<string, string>; evidence: string; source?: { type: string; id: string } | null };
}
export interface DesignFile {
  id: string; project_id: string; kind: "pcb" | "mech"; kind_label: string; board: string; revision: string; original_name: string;
  sha256: string; size: number; format: string; format_label: string; units: string; units_code: number | null; units_source: string;
  units_set_by: string; parent_id: string; uploaded_by: string; uploaded_at: string; duplicate?: boolean;
  summary: { units_known?: boolean; header_units?: string; size_mm?: [number, number] | null; size_if?: { mm: [number, number]; inch: [number, number] };
    closed_loops?: number; circles?: number; open_chains?: number; skipped?: Record<string, number>; layers?: string[];
    solids?: number; products?: string[]; check?: string; originating_system?: string };
}
export type DesignStatus = "pass" | "fail" | "undetermined" | "na";
export interface DesignItem {
  id: string; no: number; kind: "source" | "alignment" | "hole" | "outline" | "opening" | "keepout" | "roles"; title: string; status: DesignStatus; status_label: string; detail: string;
  at?: [number, number] | null; to?: [number, number] | null; value_mm?: number; limit_mm?: number | null; dx_mm?: number; dy_mm?: number;
  shortfall_mm?: number; worst_mm?: number; margin_mm?: number; nominal_mm?: number;
  // Platform 4.74.0 (FIT-01, ADR 075): 판본이 같으면 늘 같은 열쇠 · 두 원본 좌표 · 개구 일축 계산
  key?: string; source?: DesignSource; offset_mm?: number; opening_width_mm?: number; part_width_mm?: number; axis?: "x" | "y"; layers?: string[];
}
export interface DesignSource { pcb_mm?: [number, number]; mech_mm?: [number, number]; pcb_file?: [number, number]; mech_file?: [number, number]; pcb_unit?: string; mech_unit?: string }
export interface DesignAlignCandidate { index: number; rotation_deg: number; tx_mm: number; ty_mm: number; mirror: boolean; matched: number; reference: number; residual_mm: number | null }
export interface DesignResult {
  verdict: DesignStatus; verdict_label: string; summary: string; counts: Record<string, number>; items: DesignItem[]; reused?: boolean;
  alignment: null | { status: string; how?: string; note?: string; reason?: string; rotation_deg?: number; tx_mm?: number; ty_mm?: number;
    mirror?: boolean; residual_mm?: number | null; reference_holes?: number; candidates: DesignAlignCandidate[];
    max_error_mm?: number | null; reference?: { pcb_hole: number; key: string; pcb_mm: [number, number]; mech_mm: [number, number]; error_mm: number }[] };
  roles?: { pcb: string; mech: string };
  rules: DesignRules; geometry: { housing?: { loops: DesignPrim[][]; circles: { c: [number, number]; r: number }[] };
    pcb?: { outline: DesignPrim[]; loops: DesignPrim[][]; holes: { c: [number, number]; r: number }[] } };
  inputs?: { pcb: { id: string; revision: string; sha256: string; units: string; original_name: string };
    mech: { id: string; revision: string; sha256: string; units: string; original_name: string }; rules_set_by: string; alignment_by: string };
}
export interface DesignRules { min_edge_clearance_mm: number | null; hole_offset_max_mm: number | null; assembly_tol_mm: number | null;
  housing_tol_mm: number | null; align_residual_max_mm: number; source: string; opening_min_margin_mm?: number | null }
export interface DesignPairBrief { id: string; pcb_id: string; mech_id: string; created_at: string; verdict: DesignStatus | ""; verdict_label: string; summary: string }
export interface DesignComment { id: string; item_id: string; x: number | null; y: number | null; body: string; author: string; author_name: string;
  pcb_sha: string; mech_sha: string; created_at: string }
export interface DesignMove { hole: number | null; change: "moved" | "added" | "removed"; dx_mm?: number; dy_mm?: number; distance_mm?: number; at: [number, number] }
export interface DesignPairDetail {
  pair: DesignPairBrief; result: DesignResult; comments: DesignComment[];
  reviews: { reviewer: string; pcb_sha: string; mech_sha: string; verdict: string; reviewed_at: string }[];
  pcb_diff: null | { base: string; comparable: boolean; moves: DesignMove[] }; mech_diff: null | { base: string; comparable: boolean; moves: DesignMove[] };
  pins?: DesignPin[];
}
export interface DesignRoleLayer { layer: string; loops: number; circles: number; proposed: string; basis: "geometry" | "name" | "none"; hint: string;
  conflict: boolean; note: string; role: string; used: string }
export interface DesignRoles { file_id: string; kind: "pcb" | "mech"; layers: DesignRoleLayer[]; confirmed: Record<string, string>;
  choices: Record<string, string>; set_by: string; set_at: string; open?: string[]; note?: string }
export type DesignSnap = Pick<DesignItem, "key" | "kind" | "title" | "status" | "value_mm" | "at" | "to" | "source" | "limit_mm" | "worst_mm" | "offset_mm">;
export interface DesignPin {
  id: string; item_key: string; title: string; note: string; created_by: string; created_name: string; created_at: string; snapshot: DesignSnap;
  conditions: { pcb_sha: string; mech_sha: string; rule_version: string; rules_source: string };
  same_conditions: boolean | null; now: "same" | "changed" | "gone"; now_item: DesignSnap | null;
  checks: { checker: string; checker_name: string; same: boolean; value_mm: number | null; detail: string; checked_at: string }[];
  reproduced_by: string[]; reproduced: boolean;
}
export interface DesignBoxData { files: DesignFile[]; pairs: DesignPairBrief[]; kinds: Record<string, string>;
  rules: Record<string, { board: string; rules: DesignRules; set_by: string; set_at: string }> }
export interface DesignViewState { center?: [number, number]; zoom?: number; item_id?: string; item_key?: string; pin_id?: string }
// Platform 4.23.0: 펌웨어 검증 빌드
export interface FwBinding { signal_id: string; pin: string; function: string; resource: string; active_level: "" | "high" | "low"; pull?: "up" | "down" | "none";
  voltage_v?: number | null; epistemic_state: "verified" | "unverified" }
// Engine 4.20.0 · 핀표 · 조건표로 펌웨어 만들기 (FW-03, ADR 073)
export type FwAction = "pulse" | "on" | "off" | "toggle";
export type FwAfter = "" | "wait_release" | "repeat";
export interface FwRule { id: string; input: string; output: string; action: FwAction; hold_ms: number; on_ms: number | null; after: FwAfter; note: string }
export interface FwSpec { debounce_ms: number; rules: FwRule[] }
export interface FwSpecProblem { code: string; rule: string; field: string; message: string }
export interface FwSpecQuestion { rule: string; field: string; ask: string; choices: { value: string; label: string }[] }
export interface FwSpecCheck { spec: FwSpec; problems: FwSpecProblem[]; questions: FwSpecQuestion[]; ready: boolean }
export interface FwSpecDiff { first: boolean; changes: { rule: string; field: string; label: string; before: string; after: string }[]; recheck: string[]; text: string }
export interface FwSpecRow { id: string; board: string; seq: number; spec: FwSpec; made_by: string; made_at: string }
export interface FwMakeTest { id: string; rule: string; name: string; status: "passed" | "failed" | "skipped"; detail: string }
export interface FwHexCheck { key: string; label: string; ok: boolean; detail: string }
export interface FwMakeRun { id: string; board: string; spec_id: string; template_id: string; status: "running" | "done" | "incomplete";
  steps: FwStep[]; started_by: string; started_at: string; finished_at: string;
  result: null | { spec_seq?: number; modules?: Record<string, string>; bench: { status: string };
    pins?: { ok: boolean; violations: Record<string, any>[]; unknown: Record<string, any>[] };
    compose?: { startup: string; port: string }; tests?: { status: string; passed?: number; total?: number; skipped?: number; tests?: FwMakeTest[]; compile_error?: string };
    target?: { status: string; code?: string; flash_bytes?: number; ram_bytes?: number; startup?: string; log_tail?: string };
    hex?: { ok: boolean; checks: FwHexCheck[]; sha256: string; bytes?: number; pages?: number; segments?: { start: string; end: string; bytes: number }[];
      erase?: { first?: string; last?: string }; vs_previous?: { changed_bytes?: number; changed_pages?: number } };
    write?: { ok: boolean; why: string[] }; bundle?: { name: string } } }
export interface FwMakeHome { board: string; mcu_part: string; spec: FwSpecRow | null; check: FwSpecCheck | null; diff: FwSpecDiff | null;
  specs: { id: string; seq: number; made_by: string; made_at: string }[]; makes: FwMakeRun[];
  templates: { id: string; revision: string; usable: boolean; startup: string; port: string; problems: string[]; uploaded_at: string }[];
  signals: { signal_id: string; function: string; pin: string; active_level: string; verified: boolean }[];
  actions: Record<FwAction, string>; afters: Record<string, string>; modules: Record<string, string>;
  flash_board: { rev: string; keep: { start: string; end: string; label: string }[] } | null;
  limits: { rules: number; hold_ms: number; on_ms: number; debounce_ms: number; repeat_min: number } }
// Platform 4.98.0 · 펌웨어 근거 사슬 · 조건표 초안 · 검증 템플릿 (5.0 단위 18, ADR 100)
export type FwChainState = "ok" | "failed" | "waiting" | "unknown" | "none";
export interface FwChainStage { key: "spec" | "tests" | "hex" | "candidate" | "approve" | "write" | "behavior" | "lab"; name: string; state: FwChainState;
  label: string; detail: string; ref?: Record<string, any>; results?: { result_id: string; test_no: string; sample_id: string; verdict: string; purpose: string }[] }
export interface FwChain { sha256: string; board: string; mcu_part: string; rev: string; hex_id: string; hex_name: string; make_id: string;
  stages: FwChainStage[]; headline: string; verified: boolean; print: string;
  newer_spec: { seq: number; text: string; recheck: string[] } | null;
  replay: { possible: boolean; why?: string; spec_key?: string; modules?: Record<string, string>; startup?: string; modules_now_same?: boolean } }
export interface FwTemplate { id: string; name: string; mcu_part: string; made_by: string; made_at: string;
  summary: { rules: string[]; pins: string[]; tests: string[] }; source: { board: string; rev: string; verified_at: string; project_id: string; hex_sha256: string };
  applicable: string[]; steps: string[] }
export interface FwChainHome { board: string; mcu_part: string; rev: string; chains: FwChain[]; verified: string[]; templates: FwTemplate[];
  can: { save_template: boolean; apply_template: boolean } }
export interface FwDraft { spec: FwSpec; ready: boolean; model_calls: number; problems: FwSpecProblem[]; questions: FwSpecQuestion[];
  filled: { rule: string; field: string; value: string; from: string }[]; assumed: { rule: string; field: string; value: string; why: string }[];
  unsupported: { text: string; kind: string; why: string }[];
  timeline: { rule: string; press: number; recognized: number; basis: string; expected: boolean; edges?: { t: number; level: number }[] }[] }
export interface FwTemplateApplied { board: string; pins_unverified: number; spec: { id: string; seq: number }; plans: { id: string; test_no: string; status: string }[];
  skipped: { test_no: string; why: string }[]; steps: string[]; applicable: string[] }
export interface FwBoard { board: string; mcu_part: string; bindings: FwBinding[]; pc_tests_allowed: boolean; pc_tests_by: string; set_by: string; set_at: string }
export interface FwSource { id: string; board: string; revision: string; tree_sha: string; origin: "upload" | "change"; parent_id: string;
  original_name: string; uploaded_by: string; uploaded_at: string; file_count: number; c_files: number; has_tests: boolean; has_ewp: boolean;
  duplicate?: boolean; change: null | { path: string; hunks: number; requirement_ids: string[]; tests: string[]; assumptions: string[] } }
export type FwStepStatus = "pending" | "ok" | "warn" | "skipped" | "waiting" | "blocked" | "failed";
export interface FwStep { key: string; label: string; status: FwStepStatus; detail: string; data?: Record<string, any> }
export interface FwRun { id: string; board: string; source_id: string; status: "running" | "done" | "incomplete"; started_by: string; started_at: string;
  finished_at: string; steps: FwStep[];
  result: null | { pc: { status: string; passed?: number; total?: number; tests?: { name: string; status: string; output: string }[] };
    target: { status: string; code?: string; verification_badge?: string; flash_bytes?: number; ram_bytes?: number; flash_delta_bytes?: number | null;
      ram_delta_bytes?: number | null; memory_fits?: boolean; log_tail?: string; files?: Record<string, { name: string; sha256: string; bytes: number }> };
    bench: { status: string }; bundle?: { name: string; entries: string[] }; error?: string } }
// Platform 4.63.0 (ADR 065): 보드 기록. 네 값은 서로 대신하지 않는다
export type FlashProof = "ok" | "waiting" | "running" | "failed" | "unknown" | "stopped" | "none";
export interface FlashKeep { start: string; end: string; label: string }
export interface FlashHex { id: string; board: string; rev: string; mcu_part: string; name: string; sha256: string; bytes: number; status: "draft" | "approved" | "withdrawn"; note: string;
  uploaded_by: string; uploaded_at: string; decided_by: string; decided_at: string; info: { start: string; end: string; used: number; pages: number; page: number } }
export interface FlashJob { id: string; board: string; rev: string; basis: string; kind: "write" | "restore"; hex_id: string; device: string; hostname: string; state: "waiting" | "writing" | "verified" | "verify_failed" | "not_written" | "unknown" | "closed";
  state_label: string; reason: string; unit_locked: boolean; requested_by: string; requested_at: string; finished_at: string; behavior: "" | "confirmed" | "failed"; behavior_note: string; behavior_by: string;
  closed_note: string; hex_name: string; hex_sha256: string; pages: number; uid_tail: string; backup_sha256: string; checked_by: "" | "write" | "readback";
  proofs: { file: FlashProof; allowed: FlashProof; verified: FlashProof; behavior: FlashProof } }
export interface FlashPc { id: string; hostname: string; owner: string; online: boolean; allowed: boolean; ready: boolean }
export interface FlashHome { enabled: boolean; engine: boolean; can: { approve: boolean; manage: boolean }; supported: string[]; boards: { board: string; rev: string; basis: string; keep: FlashKeep[] }[];
  hexes: FlashHex[]; jobs: FlashJob[]; pcs: FlashPc[] }
export interface FwHome { boards: FwBoard[]; sources: FwSource[]; runs: FwRun[]; parts: string[]; functions: string[]; tools: Record<string, string>;
  part_memory?: Record<string, { flash_kb: number | null; ram_kb: number | null }> }
// Platform 4.24.0: 회로 모듈 부품 추천. 4.30.0: 표에 적을 값(text) · 요구(need) · 덧붙일 말(note)이 따로 온다
export interface PartCheck { name: string; status: "pass" | "fail" | "need_data"; detail: string; text?: string; need?: string; note?: string }
export interface PartPick { mpn: string; manufacturer: string; approval: string; approval_label: string; status: "fit" | "excluded" | "need_data";
  reasons: string[]; checks: PartCheck[]; loss_W: number | null; footprint: string; height_mm: number | null;
  supply: { price_krw: number | null; price_qty: number | null; stock: number | null; lead_weeks: number | null; checked_at: string };
  evidence: { datasheet: string; page: number | null } }
export interface PartRole { recommended: PartPick | null; alternatives: PartPick[]; excluded: PartPick[]; need_data: PartPick[]; empty: boolean;
  detail: string; need?: Record<string, any> | null; current?: PartPick | null; impact?: { replaceable: boolean | null; work: string[]; detail: string };
  loss_delta_W?: number }
export interface PartRecommendation {
  topology: { kind: string; label: string; reason: string; rows: { item: string; value: string }[] };
  ratings: { notes: string[]; inductor?: { formula: string }; sense_resistor?: { formula: string } };
  driver: string; vref_source: string; roles: Record<"driver_ic" | "inductor" | "sense_resistor", PartRole>;
  library: { rows: number; approved: number; note: string }; caveats: string[]; requirement: Record<string, any>;
}
export interface PartLibrarySummary { count: number; by_category: Record<string, number>; approved: number; uploaded_by: string; uploaded_at: string;
  source_name: string; categories: Record<string, string>; skipped?: string[];
  /** 4.76.0 (ADR 077): 대장 판 번호(판 없이 올린 이전 표는 null) · 최근 판 · 출처 없음 · 자료 필요 행 수 */
  version?: number | null; versions?: { version: number; source_name: string; uploaded_by: string; uploaded_at: string; count: number }[];
  no_source?: number; gaps?: number; report?: LedgerReport }
// Platform 4.76.0: 부품 대장 미리 보기 · 회로 사례(H02) 등록 · 다시 돌리기 · 검토 (ADR 077)
export interface LedgerColumn { column: string; field: string; label: string; unit_from: string; unit_to: string; factor: number;
  state: "ok" | "unmapped" | "duplicate" | "unit_unknown" }
export type LedgerCount = "skipped" | "bad_numbers" | "duplicates" | "conflicts" | "eol" | "no_checked_at" | "no_source" | "gaps" | "unmapped";
export interface LedgerReport { columns: LedgerColumn[]; read: number; kept: number; skipped: string[]; bad_numbers: string[]; duplicates: string[];
  conflicts: { mpn: string; lines: number[]; fields: string[] }[]; eol: string[]; no_checked_at: string[]; no_source: string[];
  gaps: { mpn: string; missing: string[] }[]; counts: Record<LedgerCount, number>;
  diff?: { added: string[]; removed: string[]; changed: string[]; counts: { added: number; removed: number; changed: number } };
  version_now?: number | null; version_next?: number }
export type CasePlace = "recommended" | "alternative" | "need_data" | "excluded";
export interface CaseCand { role: string; mpn: string; place: CasePlace; reasons: string[] }
export interface CaseExpect { mpn: string; role: string; outcome: CasePlace; reason: string; outcome_label: string; got: CasePlace | null; got_label: string;
  got_reasons: string[]; state: "match" | "differ" | "reason_differs" | "not_in_ledger" }
export interface CaseReview { reviewer: string; at: string; ledger_version: number | null; fingerprint: string; verdict: "agree" | "disagree"; note: string;
  marks: { role: string; mpn: string; mark: "ok" | "wrong"; note: string }[] }
export interface CaseReplay { at: string; by: string; ledger_version: number | null; fingerprint: string; same_conditions: boolean; same_candidates: boolean;
  conditions: { item: string; before: unknown; after: unknown }[];
  candidates: { role: string; mpn: string; before: { place: CasePlace; reasons: string[] } | null; after: { place: CasePlace; reasons: string[] } | null }[];
  unregistered: string[]; expect_check: CaseExpect[] }
export interface PartCase { id: string; code: string; title: string; module: string; body: Record<string, any>; created_by: string; created_at: string;
  ledger_version: number | null; fingerprint: string; snapshot: { conditions: Record<string, any>; candidates: CaseCand[] };
  expect_check: CaseExpect[]; last: CaseReplay | null; reviews: CaseReview[]; reviewed: CaseReview | null }
export interface PartCases { cases: PartCase[]; version: number | null; can: { register: boolean; review: boolean } }
export interface RevisionMeta { artifact_id: string; version: number; status: string; author: string; created_at: string; headline: string }
export interface RevisionDiff {
  current: RevisionMeta; base: RevisionMeta | null; bases: RevisionMeta[]; changes: RevisionChange[]; read_keys: string[];
  comparable?: { parts: boolean; claims: boolean; metrics: boolean }; hidden_claims?: number;
  drawing?: { before: string[]; after: string[] } | null;
}

export interface Artifact {
  same_family_review?: boolean;
  refinement_enabled?: boolean;
  assumptions?: {statement: string; value: string; unit: string; owner: string; source: string; confidence: string}[];
  prl?: {level: number; next: string} | null;
  release?: Release | null;
  artifact_id: string;
  artifact_type: string;
  version: number;
  author: { name: string };
  author_model: string;
  /** 시킨 사람(AI 산출물) · 올린 사람. 이력을 남기기 전의 산출물은 null */
  made_by?: MadeBy | null;
  status: string;
  summary: { headline: string; key_findings: string[]; key_metrics: Record<string, any>; open_risks: string[] };
  created_at: string;
  is_latest: boolean;
  content: string | null;
  sub_category?: string;
  visibility?: string;
  file_url?: string | null;
  evidence_notices?: EvidenceNotice[];
}

export interface FileInfo { pc_file_id?:string | null; name: string; kind: string; size: number; url: string; modified: number }
export interface Slide { slide_no: number; image_url: string | null; title?: string; notes?: string; bullets?: string[] }

export interface ArtifactBundle {
  artifacts: Artifact[];
  files: FileInfo[];
  slides: Slide[];
  pptx: FileInfo | null;
  xlsx: FileInfo | null;
  gate: { kind: string; thread_id: string; awaiting_feedback: boolean; escalations: any[] } | null;
  /** 1.22.0 현재 PPT 판본 · 직전 판본 대비 바뀐 장 */
  deck_ref?: { artifact_id: string; version: number } | null;
  changed_slides?: number[];
}

export interface Rule {
  rule_id: string;
  domain: string;
  rule_text: string;
  source_project_id: string;
  status: "proposed" | "approved" | "archived"; // v0.62: pending → proposed
  created_at: string;
  evidence_count?: number; // v0.62: 같은 교훈이 반복된 횟수 (근거)
  source_run_id?: string;
}

export interface RagDoc {
  tier: string;
  project_id: string;
  domain: string;
  source_file: string;
  chunks: number;
  pages: number;
  approval_status: string;
}

export interface CostRow { key: string; input_tokens: number; output_tokens: number; cost_usd: number; calls: number }
export interface Costs {
  days: number;
  today_cost_usd: number;
  total_cost_usd: number;
  daily: Record<string, any>[];
  by_model: CostRow[];
  by_project: CostRow[];
  by_payer?: { billed_to: string; cost_usd: number; tokens: number; calls: number }[];
}

export type LocalProvider = "codex" | "claude" | "agy";
export interface ConnectStatus {
  agy_allowed?: boolean;
  agy_availability?: "ready" | "blocked" | "setup_required";
  install_allowed?: Record<LocalProvider,boolean>;
  priority?: LocalProvider[];
  setup: boolean; reporting: boolean; codex_allowed: boolean; claude_allowed: boolean; route: string; route_requires_pc?: boolean;
  /** Platform 1.17.0: route 가 "@auto" — 켜진 내 기기로 자동 배정 */
  auto_route?: boolean;
  version: string;
  server: string;
  pending: boolean;
  devices: { approval?: Record<LocalProvider,boolean>;
    accounts?: Partial<Record<LocalProvider, Pick<ConnectAccount,"account"|"plan"|"logged_in"|"checked_at"> & {
      installed?: boolean | null; usage?: {group: string; window:"5h"|"weekly"; remaining:number; resets_at:string; observed_at?:string}[];
    }>>;
    ax_consent?: boolean | null; job?: { provider: string; ax: boolean; id: string; state: string; prompt: string; answer: string; check?: string; kind?: string; login_url?: string; code_sent?: boolean; user_code?: string; auto?: boolean; /** 4.27.0: 한 번에 설치하는 공급자 목록 */ batch?: LocalProvider[]; /** 실패한 까닭 */ failure?: string } | null; id: string; hostname: string; version: string; online: boolean; seen: number; expires: number;
    /** 1.17.0: 이 기기에 로그인된 구독 · 마지막으로 AX 작업을 마친 시각(초, 없으면 0) */
    logins?: Partial<Record<LocalProvider, boolean>>; last_used?: number }[];
  /** Platform 1.8.0: 사용자가 누른 응답 확인 결과 (공급자별 마지막 1건) */
  checks?: Partial<Record<LocalProvider, ConnectCheck>>;
  /** Platform 1.9.0: 내 PC가 공식 CLI 상태 명령으로 읽어 보낸 계정 (본인에게만) */
  accounts?: Partial<Record<LocalProvider, ConnectAccount>>;
  models?: Record<LocalProvider, ModelPref>;
  model_options?: {
    models: Record<LocalProvider, ChoiceOpt[]>; efforts: Record<LocalProvider, ChoiceOpt[]>;
    /** 1.17.1: "pc" = 내 PC Codex 가 알려 준 목록, "builtin" = 서버 고정 목록 */
    source?: Partial<Record<LocalProvider, "pc" | "builtin">>;
  };
}
/** Platform 1.17.0: 켜진 내 기기를 기다리는 요청 · 오늘 남은 「팀 엔진으로 실행」 */
export interface ConnectQueue {
  items: { id: string; project_id: string; waited_s: number; left_s: number; team_ok: boolean }[];
  team: { used: number; limit: number; left: number; active_until: number };
  wait_s: number;
}
export const AUTO_ROUTE = "@auto";
export interface ConnectAccount {
  provider: string; installed: boolean; logged_in: boolean; account: string; plan: string; method: string;
  cli_version: string; device: string; hostname: string; checked_at: number;
}
export interface ModelPref { model: string; effort: string }
export interface ChoiceOpt { id: string; label: string; /** 1.17.1: 이 모델이 받는 노력 정도(빈 배열 = 제한 없음) */ efforts?: string[] }
export interface Person { email: string; name: string }
export interface ConnectCheck { provider: string; ok: boolean; detail: string; latency_ms: number | null; hostname: string; checked_at: number; device?: string }

// ---- 1.16.0 · Engine 2.5 오늘 할 일 비서 / Engine 2.6 관리자 통합 관제 (서버 응답 그대로, 화면은 읽기만)
export interface BriefingItem {
  id: number | string; item_type: string; title: string; project_id: string; project_name: string; due_date: string;
  d_label: string; delta_days: number | null; status: string; owner_discipline: string; notes: string; source: string;
}
export interface BriefingAction { priority: "P0_URGENT" | "P0_OVERDUE" | "P1_TODAY" | "P1_GATE" | "P2_BOTTLENECK" | "P3_UPCOMING" | string; label: string; project: string; ref_id: string | number }
export interface DailyBriefing {
  date: string;
  user: { email: string; name: string; discipline: string; role: string };
  counts: { urgent_tasks?: number; overdue: number; due_today: number; upcoming_7d: number; unscheduled: number; bottlenecks: number; pending_gates: number };
  priority_actions: BriefingAction[];
  overdue: BriefingItem[]; due_today: BriefingItem[]; upcoming: BriefingItem[]; unscheduled: BriefingItem[];
  bottlenecks: { id: number; title: string; project_id: string; project_name: string; d_label: string; status: string; alert?: string; expected_resolve_date: string }[];
  pending_gates: { project_id: string; project_name: string; gate_kind: string }[];
  briefing_markdown?: string;
}
export type DailyBriefingAction = BriefingAction;
export interface IntentCapture { ok: boolean; created_count: number; items: { id: number; item_type: string; title: string; due_date: string }[] }

export interface MonitorUser {
  email: string; display_name: string; role: string; is_designated_admin: boolean; discipline: string; slack_user_id: string;
  is_active: boolean; account_status: "active" | "pending" | "rejected" | "suspended" | string;
  online_now: boolean; web_online: boolean; connect_pc_online: boolean; connect_pc_count: number; ai_subscription_label: string;
  registered_devices: string[]; devices: { device_kind: string; last_seen_at: string; hit_count?: number; online: boolean }[];
  last_web_seen_at: string; last_slack_seen_at: string; last_slack_summary: string; slack_7d_count: number; web_total_hits: number;
}
export interface MonitorUsers {
  generated_at: string;
  access_policy: { require_cf_access: boolean; approval_required: boolean; lead_emails_env: string[]; default_role: string;
    persistent_access_note: string; how_to_designate_admin: string[] };
  summary: { total_accounts: number; online_now: number; web_online: number; connect_pc_online: number; pending_approvals: number;
    admins_count: number; mobile_registered_users: number };
  users: MonitorUser[];
}
export interface UsageRow { input_tokens: number; output_tokens: number; total_tokens: number; cost_usd: number; calls: number; [k: string]: any }
export interface ApiUsage {
  generated_at: string; days: number; mock_llm: boolean; system_api_for_final: boolean;
  configured_shared_providers: { provider: string; key_configured: boolean; default_model: string }[];
  budget_guard: { daily_cost_limit_usd: number; team_fallback_daily_limit_usd: number; today_shared_cost_usd: number;
    remaining_daily_budget_usd: number | null; daily_budget_used_pct: number; is_blocked: boolean };
  today_shared: UsageRow; period_shared: UsageRow; period_personal_offload: UsageRow & { token_offload_ratio_pct: number };
  by_provider: UsageRow[]; by_model: UsageRow[]; by_agent: UsageRow[]; by_project: UsageRow[];
  daily_series: { day: string; shared_cost_usd: number; shared_tokens: number; shared_calls: number;
    personal_cost_usd: number; personal_tokens: number; personal_calls: number }[];
}
export interface BenchPoint { timestamp: string; engine_version: string; total_score: number; max_score: number; delta: number; mock_llm: boolean }
export interface MonitorOverview {
  generated_at: string; versions: { platform: string; engine: string; connect: string };
  storage: { sqlite_bytes: number; qdrant_bytes: number; qdrant_files: number; knowledge_base_bytes: number; knowledge_base_files: number;
    workspace_bytes: number; total_managed_bytes: number; table_counts: Record<string, number>; [k: string]: any };
  multimodal_assets: { total_bytes: number; counts: Record<string, number>;
    recent_files: { name?: string; rel_path?: string; kind?: string; bytes: number; modified_at: string; [k: string]: any }[] };
  knowledge_pipeline: { total_documents: number; active_documents: number; quarantined_documents: number; total_chunks: number;
    total_search_hits: number; by_category: Record<string, any>; ontology_entities: number; ontology_relations: number };
  benchmark: { latest: any; history: BenchPoint[] };
  pipeline_health: { days: number; kpis: ImproveKpis; agent_breakdown: Record<string, Record<string, number>>; active_runs: number };
}
export interface UnderFinding { id: string; area: string; priority: "HIGH" | "MEDIUM" | "LOW" | string; title: string; metric: string;
  evidence: string; recommended_patch: string; auto_action: string }
export interface Underutilized {
  generated_at: string; days: number;
  utilization_scoreboard: { agent_coverage_pct: number; rag_hit_coverage_pct: number; studio_visual_ratio_pct: number;
    ontology_populated: boolean; active_member_ratio_pct: number };
  finding_counts: { total: number; high: number; medium: number; low: number };
  recommendations: UnderFinding[];
}

export interface Me { email: string | null; local: boolean; cf_access_required: boolean }

// 코어 PR 3: 공학 툴체인 상태
export interface ToolchainTool {
  tool_id: string; status: "ok" | "tool_required"; source: string; license: string; license_open: boolean;
  auto_install: boolean; version: string; pinned: boolean; install_hint: string; detected_version: string;
  paths: Record<string, string> | null; optional: boolean; installable: boolean; pin_editable: boolean;
}
// 4.28.0: 서버 PC 설치 진행 상태
export interface ToolchainJobItem {
  tool_id: string; status: "queued" | "running" | "done" | "failed";
  step: string; done: number; total: number; message: string;
}
export interface ToolchainJob { running: boolean; started_at: number; finished_at: number | null; items: ToolchainJobItem[] }
export interface ToolchainOverview {
  tools: ToolchainTool[]; policy: { auto_provision_open_tools: boolean }; flash_tools_denied: string[];
  job: ToolchainJob | null;
}
export interface ToolchainCheck {
  status: string; code?: string; message?: string; missing_tool_id?: string; install_hint?: string;
  toolchain?: string; verification_badge?: string; mcu_part?: string; startup?: string; hex_sha256?: string;
  flash_bytes?: number; ram_bytes?: number; memory_fits?: boolean; deployable?: boolean; bench_verified?: boolean; note?: string;
  log_tail?: string;
}

export interface Health {
  ok: boolean;
  version: string;
  platform_version?: string;
  engine_version?: string;
  build?: string | null;
  mock: boolean;
  slack: boolean;
  providers: string[];
  mcp_transport: string;
  mcp_servers: Record<string, string>;
}

// ---------------------------------------------------------------- v0.6 타입
export type Perm =
  | "view_all_projects" | "view_private_projects" | "view_team_pulse" | "view_milestones_meetings"
  | "manage_milestones_meetings" | "view_artifacts" | "view_lead_only_artifacts" | "manage_artifacts"
  | "create_partial_share" | "view_rag_map" | "edit_delete_rag" | "view_api_costs" | "run_commands"
  | "approve_gates" | "manage_rules" | "manage_users_permissions"
  | "use_personal_llm" | "commit_external_work" // v0.8
  | "propose_rules" | "report_bottlenecks" // v0.85
  | "edit_project_plans" // 3.1.0 과제 계획
  | "create_ideas" // 4.25.0 새 아이디어방 만들기 (팀원 포함)
  | "manage_reference_vault" // 코어 PR 2: 팀장 전용 사내 기준 자료실
  | "view_team_operations"; // 4.87.0: 팀 운영(팀장 전용 결정 · 지원 · 근거, 5.0 단위 12)

// 코어 PR 2: 팀장 전용 사내 기준 자료실 (외부 AI 미전송)
export interface VaultItem {
  vault_id: string; category: string; title: string; original_filename: string; current_rev: number;
  sha256: string; visibility: "lead_only" | "team_readonly"; external_llm_allowed: boolean;
  extraction_status: string; uploaded_by: string; notes: string; created_at: string; updated_at: string;
  manifest?: Record<string, any>;
  revisions?: { rev: number; sha256: string; uploaded_by: string; created_at: string }[];
  audit?: { action: string; actor: string; detail: string; created_at: string }[];
}
export interface VaultCategory {
  category: string; label: string; accepts: string[]; guide: string; items: VaultItem[]; empty: boolean;
}

export interface AuthMe {
  account_status: string;
  email: string | null;
  role: string;
  permissions: Record<string, boolean>;
  display_name: string;
  discipline: string;
  slack_user_id: string;
  local: boolean;
  registered: boolean;
  active: boolean;
  preview: boolean;
  cf_access_required: boolean;
  roles: string[];
  labels: Record<string, string>;
  /** 4.29.0: 이 화면에서 한 일이 남는 계정. member = 팀원 목록에 있는 계정 */
  account?: { email: string; name: string; member: boolean; avatar_sha?: string };
  /** 4.77.0 (ADR 078): 계정 전환을 알아채는 불투명 열쇠. 로그인 전이면 빈 값 */
  account_key?: string;
  /** 4.77.0: 자료 경계 기본값(설계안 18.1). confirmed=false 면 확정 전 */
  data_policy?: { personal_visibility: string; project_auto_reference: boolean; lead_reads_personal: boolean;
    ops_reads_personal_body: boolean; lead_private_visibility: string; confirmed: boolean };
}

export type StageStatus = "done" | "in_progress" | "conflict" | "waiting" | "todo";
export interface FlowArtifact {
  artifact_id: string; artifact_type: string; version: number; status: string; title: string;
  sub_category: string; visibility: string; created_at: string;
}
export interface FlowStage { key: string; label: string; status: StageStatus; artifact_count: number; artifacts: FlowArtifact[] }
/** 4.20.0: 마지막 실행의 상태. 원인 · 남은 결과 · 다시 실행 가능 여부는 서버가 판정한다 */
export interface RunHealth {
  run_id: string; status: string; damaged: boolean; can_retry: boolean; can_preview: boolean; retry_blocked: string;
  failed: { task_id: string; agent_id: string; label: string; kind: "garbled" | "empty" | "format" | "timeout" | "other"; reason: string }[];
  preserved: { task_id: string; label: string; artifact_id: string; title: string; status: string; needs_check: boolean }[];
  request?: { text: string; source: "" | "recorded" | "thread" };
  route?: RunRoute;
}
export interface RunRoute { where: string; billing: string }
export interface PlanPreview {
  preview_id: string; run_id: string; status: "running" | "ready" | "failed"; message: string;
  summary?: string; request?: string; answer?: string;
  steps?: { task_id: string; label: string; instruction: string; after: string[] }[];
}
export interface Flow {
  health?: RunHealth;
  recent_done?: {id:string; title:string; at:string}[];
  running_since?: string; last_run_status?: string; last_activity?: string; last_intent?: string;
  design_reason?: string; design_ready?: boolean;
  project_id: string; project_name: string; stages: FlowStage[]; current_index: number; gate_kind: string;
  busy: boolean; run_id: string; spec_conflicts: number;
  track_type?: string; track_name?: string; lifecycle_stage?: string; project_code?: string;
}

// ---------------------------------------------------------------- v0.7
export interface TrackInfo {
  track_type: string; name: string; example: string; stages: { key: string; label: string }[];
  excluded_agents: string[]; excluded_label: string; sub_agents: string[];
}
export interface WorkPackage { name: string; discipline: string; start_week: number; duration_weeks: number; deliverable: string }
export interface Brief {
  title?: string; necessity?: string; background?: string; evidence?: { point: string; source: string }[];
  purpose?: string; final_deliverable?: string;
  core_technologies?: string[]; materials_parts?: string[]; equipment?: string[]; work_packages?: WorkPackage[];
  total_weeks?: number; recommended_track?: string; track_reason?: string; skippable?: string[];
  open_questions?: string[]; updated_at?: string;
}
export interface BriefInfo {
  project_id: string; project_name: string; lifecycle_stage: string; track_type: string; project_code: string;
  brief: Brief; markdown: string; track: TrackInfo; charter: Charter; busy: boolean;
  main_channel_id?: string; thread_ts?: string; canvas_id?: string; canvas_url?: string;
}
export interface Evidence {
  id: string; project_id: string; project_name?: string; project_code?: string; rq_topic: string; claim_summary: string;
  quantitative_data: string; source_type: string; source_ref: string; source_title: string; evidence_grade: "A" | "B" | "C";
  verified_by_sub_verifier: number; verifier_note: string; sub_agent: string; created_at: string; artifact_id: string;
  // Platform 1.21: 같은 이름 자료의 정정 · 별도 측정
  superseded_by?: string; corrects?: string;
  revision?: { id: string; status: "pending" | "correction" | "separate"; prev_quant: string; new_quant: string; is_new: boolean } | null;
}
export interface EvidenceNotice {
  kind: "value_changed" | "new_after"; text: string; name?: string; before?: string; after?: string; count?: number;
  names?: string[]; revision_id?: string;
}
// Platform 1.21: Slack 알림 전달 결과 (저장과 별도)
export interface SlackDelivery {
  id?: string; project_id?: string; kind?: string; summary?: string;
  status: "queued" | "sent" | "failed" | "skipped"; attempts?: number; last_error?: string; created_at?: string; updated_at?: string;
}
export interface CharterConflictItem { field: string; base: any; current: any; mine: any }
export interface MailAttachment {
  name: string; path: string; size: number; file_id: string; sendable: boolean; reason: "" | "missing" | "too_large"; reason_label: string;
  /** 4.96.0 (단위 19): 팀 한정 자료(공유 사본의 가린 그림). 보내기 직전 받는 사람과 대조한다 */
  scope?: boolean;
}
// ---------------------------------------------------------------- v0.8
export interface Segment {
  key: string; label: string; status: StageStatus; artifact_count: number; rejections: number; reject_reason: string;
}
export interface ProjectSegments { project_id: string; segments: Segment[]; current_index: number; progress_pct: number; rejections: number }
export interface AgentRow {
  key: string; label: string; hours: number[]; errors: number[]; state: "RUN" | "IDLE" | "ERR";
  last_at: string; started_at: string; last_message: string; agents: string[];
}
export interface AgentTelemetry {
  hours: number; generated_at: string; agents: AgentRow[];
  running: { project_id: string; run_id: string; project_name: string; started_at: string }[];
}
export interface PendingAction {
  project_id: string; project_name: string; kind: "gate" | "review"; label: string; gate_kind: string;
  issue: string; updated_at: string; can_approve: boolean;
}
export interface PulseMember {
  key: string; slack_user_id: string; email: string; name: string; discipline: string; role: string;
  last_at: string | null; last_summary: string; last_action: string; last_channel: string; channels: string[];
  today_count: number; week_count: number; status: "active" | "today" | "idle"; daily: number[];
  byok_providers?: string[]; mcp_connected?: boolean;
  slack_count?: number; dashboard_count?: number; last_source?: "slack" | "dashboard" | "mobile" | "ai_engine" | string;
  auth_origin?: "manual" | "slack_synced" | string;
}
export interface Pulse8 {
  members: PulseMember[]; timeline: TeamLog[]; days: string[]; counts: Record<string, number>;
  source_counts?: { slack: number; dashboard: number };
}
export interface TeamLog {
  id: number; slack_user_id: string; user_name: string; action_type: string; summary: string; project_id: string;
  channel_name: string; created_at: string; discipline?: string;
  source?: "slack" | "dashboard" | "mobile" | "ai_engine" | string; actor_email?: string;
}
export interface MemberDetail extends PulseMember { timeline: TeamLog[]; byok_providers: string[]; mcp_last_used: string }
export interface Credential {
  user_email: string; provider: string; provider_label: string; masked_key: string; preferred_model: string;
  is_active: boolean; last_test_ok: boolean | null; last_test_at: string; last_error: string; updated_at: string;
}
export interface MyLLM {
  email: string; display_name: string; credentials: Credential[]; providers: { id: string; label: string }[];
  vault_ok: boolean; vault_source: string; team_models: Record<string, string>; today_personal_usd: number;
  team_fallback_limit_usd: number; routing: string;
}
export interface McpToken { token_id: string; label: string; token_hint: string; created_at: string; last_used_at: string; token?: string }
export interface Snippet { client: string; label: string; format: string; where: string; snippet: string }
export interface MyMCP { email: string; enabled: boolean; url: string; public: boolean; tokens: McpToken[]; snippets: Snippet[]; tools: string[] }
export interface PromoteDraft {
  project_id: string; project_name: string; has_brief: boolean; brief: Brief; lifecycle_stage: string;
  suggested_code: string; recommended_track: string; tracks: TrackInfo[]; busy: boolean;
}

export interface EvidenceList { items: Evidence[]; summary: Record<string, number>; total: number }
export interface Improvement {
  id: string; bucket: "RETRIEVAL" | "RESEARCH" | "PLANNING" | "ENGINEERING"; project_id: string; run_id: string;
  symptom: string; proposed_action: Record<string, any>; status: string; created_at: string; source: string;
}
export interface ImproveKpis {
  days: number; first_pass_rate: number | null; reviewed_tasks: number;
  evidence: { total: number; A: number; B: number; C: number; ab_ratio: number | null };
  rag_citation_rate: number | null; agent_tasks: number; approved_improvements: number; approved_rules: number;
  pending: Record<string, number>;
}
export interface GoldenCase {
  id: string; project_id: string; track_type: string; title: string; brief: Brief; actual_duration_days: number;
  key_lessons: string; created_at: string;
}

export interface PulseMember {
  key: string; slack_user_id: string; email: string; name: string; discipline: string; role: string;
  last_at: string | null; last_summary: string; last_action: string; last_channel: string; channels: string[];
  today_count: number; week_count: number; status: "active" | "today" | "idle";
}
export interface ActivityLog {
  id: number; slack_user_id: string; user_name: string; discipline: string; project_id: string; channel_name: string;
  action_type: string; summary: string; created_at: string;
}
export interface TeamPulse { members: PulseMember[]; timeline: ActivityLog[]; counts: Record<string, number> }

export interface MMItem {
  id: string; item_type: "meeting" | "milestone"; project_id: string; title: string; owner_discipline: string;
  attendees: string[]; due_date: string; status: "open" | "in_progress" | "done" | "dismissed";
  agenda_or_notes: string; source: "ai_detected" | "slack_extracted" | "manual"; created_at: string;
  owner_email?: string; created_by?: string; updated_by?: string; updated_at?: string; notes_by?: string; notes_at?: string;
}
export interface Milestones {
  meetings: MMItem[]; milestones: MMItem[]; progress: { done: number; total: number }; can_manage: boolean;
}

export interface LibraryItem {
  artifact_id: string; project_id: string; project_name: string; artifact_type: string; version: number;
  status: string; title: string; key_metrics: Record<string, any>; author: string; created_at: string;
  sub_category: string; visibility: string; group: string; file_name: string; file_url: string | null;
  made_by?: MadeBy | null;
}
export interface Library {
  items: LibraryItem[]; groups: Record<string, string>; counts: Record<string, number>; can_share: boolean; can_manage: boolean;
}
export interface ShareResult {
  token: string; url: string; title: string; expires_at: string; artifact_ids: string[]; removed_sensitive_lines: number;
}
/** 보고서 문장 하나와 그 원문: 수치를 원문과 견준 결과(status)는 ClaimBadge 가 그린다 */
export interface Claim {
  text: string; page?: number; source_page?: number; status?: string; source_doc?: string; sha?: string; bbox?: number[];
  value?: string; unit?: string; original?: string; original_unit?: string;
}
export interface ShareRow {
  token: string; url: string; title: string; artifact_ids: string[]; project_id: string; created_by: string;
  removed_lines: number; expires_at: string; revoked: boolean; expired: boolean; created_at: string;
}

export interface RagCell { tier: string; category: string; category_label: string; docs: number; chunks: number; quarantined: number; hits: number }
export interface RagTotals { docs: number; chunks: number; quarantined: number; hits: number }
export interface RagStats {
  cells: RagCell[]; tiers: Record<string, RagTotals>; total: RagTotals; categories: Record<string, string>;
  tier_labels: Record<string, string>; sync: any;
}
export interface RagCatalogDoc {
  doc_id: string; tier: string; category: string; project_id: string; domain: string; source_file: string;
  status: "active" | "quarantined"; chunk_count: number; hit_count: number; updated_at: string;
}
export interface RagChunk {
  chunk_id: string; page_no: number; chunk_no: number; text: string; image_path: string; approval_status: string;
  edited: boolean; edited_at: string;
}
export interface AdminUser {
  account_status: "active" | "pending" | "rejected" | "suspended";
  email: string; slack_user_id: string; display_name: string; discipline: string; role: string; is_active: boolean; created_at: string;
  auth_origin?: "manual" | "slack_synced" | string;
}

export interface UrgentTaskItem {
  id: string; task_id: string; title: string;
  assignee_name: string; assignee_email: string; assignee_slack_id: string;
  status: "open" | "done"; done_by: string; done_at: string; sort_order: number; created_at: string;
}
export interface UrgentTaskFile {
  id: string; task_id: string; original_name: string; stored_path: string; url_path: string;
  source: "slack" | "dashboard" | "mobile" | string; uploaded_by: string; summary: string; created_at: string;
}
export interface UrgentTask {
  ax_recs?: UrgentAiRec[]; // 3.5.0: 열린 업무마다 미리 붙는 AX 추천 작업 (규칙 기반)
  id: string; title: string; description: string; priority: "urgent" | "high" | "normal";
  priority_label: string; status: "open" | "in_progress" | "done" | "archived";
  due_date: string; d_label: string; delta_days: number | null; overdue: boolean;
  source: "slack" | "dashboard" | "mobile" | string;
  requester_email: string; requester_name: string;
  slack_channel_id: string; slack_thread_ts: string; slack_card_ts: string; slack_url: string;
  summary_md: string; summary_at?: string; summary_stale?: boolean; unchanged?: boolean;
  done_count: number; total_count: number; progress_pct: number;
  items: UrgentTaskItem[]; files: UrgentTaskFile[];
  created_at: string; updated_at: string;
}
export interface UrgentTaskList {
  items: UrgentTask[]; open_count: number; can_manage: boolean; channel_name: string;
}
export interface UrgentParsed {
  title: string; description: string; due_date: string; priority: string;
  items: { title: string; assignee_name: string; assignee_email: string; assignee_slack_id: string }[];
}

export interface NextActionItem {
  impression_id?: string; miss_probability?: number | null;
  key: string; type: string; title: string; reason: string; speech?: string; cta_label: string;
  action_kind: "run_command" | "synthesize_urgent" | "open_mail_draft" | "open_project" | "open_bottlenecks" | "open_route"
    | "answer_commitment";
  needs_mail?: boolean;
  payload: Record<string, any>; project_id: string; badge: string; score: number; weight: number;
  /** 4.71.0 (ADR 072): 제안 근거 지문. [이번만 닫기]는 이 값이 바뀌면 다시 보인다 */
  evidence?: string;
  profile_hint?: string;
  directive_matched?: boolean; // 4.2.0 내 상시 지시와 맞는 제안
  quick_prompt?: string; // 4.2.0 개인 AI 가 다듬은 바로 실행 문장
  source_layer?: "L2_rank" | "L3_personal" | "L2_commitment";
  commitment?: CommitmentDecisionInfo; // 4.3.0 고객 약속 결정 (원문 없음)
}
// Platform 4.3.0: 고객 약속 기반 결정. 제안(suggest) · 확인 질문(ask) 만 화면에 온다
export interface CommitmentDecisionInfo {
  decision: "suggest" | "ask" | "wait"; action: string; commitment_id: string; action_key: string; state_version: string;
  options: string[]; preview: Record<string, any>; forbid: string[]; due_at?: string | null; basis?: string; cycle: number;
  personal?: CommitmentPersonalInfo; // 4.5.0 '왜 이런 추천?'
}
// Platform 4.5.0: 적용된 개인 선호(상시 지시)와 개인 유용성 추정. effect: applied · queued_morning · overridden_by_deadline
export interface CommitmentPersonalInfo {
  applied?: { id: string; kind: "immediate" | "morning_batch"; text: string; effect: string }[];
  usefulness?: number; samples?: number;
}
// 열기 · 실행 · 실패 · 취소 · 나중에 · 이미 처리 · 내 일 아님 · 불필요(=무시). 실행 · 무시만 가중치를 바꾼다
export type NextActionOutcome = "opened" | "executed" | "failed" | "cancelled" | "later" | "morning" | "already_done" | "not_mine"
  | "not_needed" | "dismissed";
// Engine 2.12.0: 팀 공용 키 즉답. route="command" 면 기존 개인 구독 경로(과제 지시)로 넘긴다
export interface QuickAskResponse {
  route: "answer" | "command";
  answer?: string;
  reason?: string;
  provider?: string;
  model?: string;
  elapsed_ms?: number;
  cost_usd?: number;
}

// Engine 3.0.0: 전역 AI 코파일럿 (SSE). 서버는 메일을 보내거나 기록을 바꾸지 않는다 — 초안 모달 · 확인 버튼으로 돌려준다
export interface CopilotViewContext {
  route: string; project_id?: string; project_tab?: string; active_stage_id?: string; selected_item_id?: string;
  /** 4.88.0 (ADR 090): 고른 문단 · 행. 종류 · 번호 · 보이던 글만 보낸다. 서버가 원본을 다시 읽는다 */
  selection?: { kind: string; id: string; text?: string; label?: string; project_id?: string; tab?: string };
  /** 질문 대상을 고정했는가. here 는 지금 보고 있는 화면 */
  pinned?: boolean; here?: { route: string; project_id?: string; tab?: string };
  /** 이번 요청만의 역할 선택: auto(자동) · A(정리만) · B(깊이 검토) · C(작업 맡기기) */
  role_mode?: "auto" | "A" | "B" | "C";
}
/** 4.88.0 (ADR 090): 이번 답을 맡은 역할과 질문 대상 */
export interface CopilotAx {
  role: "A" | "B" | "C"; label: string; reason: string; manual?: boolean; hold?: boolean; screen?: string; scope_line?: string; pinned?: boolean;
  target?: { kind?: string; id?: string; label?: string; verified?: boolean; changed?: boolean; note?: string; rev?: string };
}
/** 선임 연구원(B)의 읽기 전용 검토 — 검증된 계산기로 끝난 경우(모델 0회) */
export interface CopilotReview {
  kind: string; verdict: string; recommendation: string; opinion: string; evidence: { kind: string; text: string }[];
  weakest_assumption?: string; alternative?: { text: string; status: string } | null;
  min_check?: { step: string; what: string; fixed?: string; observe?: string }; question?: string | null;
  life?: { status: string; basis_rev?: string; uncertainty?: string[]; reopen_on?: string[] }; model_calls?: number;
}
export interface CopilotNavigate { type: "navigate"; route: string; project_id?: string; tab?: string; highlight_id?: string }
export interface CopilotConfirm { type: "confirm_action"; label: string; description?: string; method: "POST" | "PATCH"; path: string; body: Record<string, any> }
// Engine 3.3.0: 조건이 모호하면 코파일럿이 되묻는다 (ask_clarification) — 선택지를 누르면 그 prompt 를 그대로 보낸다
export interface CopilotClarifyOption { label: string; prompt: string }
export interface CopilotClarify { type: "clarify"; question: string; options: CopilotClarifyOption[] }
export type CopilotAction =
  | CopilotNavigate
  | CopilotClarify
  | { type: "open_mail_draft"; init: { context_type?: string; context_id?: string; instruction?: string; to_addrs?: string; to_query?: string } }
  | CopilotConfirm
  | { type: "offer_command"; project_id: string; message: string };
export interface CopilotSource { kind: string; title: string; snippet?: string; url?: string; link?: Partial<CopilotNavigate> & { route?: string } }
export interface CopilotFollowup { label: string; prompt?: string; action?: CopilotAction }
export interface CopilotJob { job_id: string; title: string; status: string; project_id?: string; thread_id?: string }
// Engine 4.26.0 가르친 기억 (ADR 085). 카드는 서버 저장소에 적힌 것을 그대로 보인다. 모델의 말로 「기억했다」를 그리지 않는다
export interface CopilotMemory {
  id: string; text: string; status: "active" | "off" | "proposed"; scope_project_id: string; scope_name: string; origin: "say" | "fix" | "legacy"; origin_label: string;
  /** 사용자가 한 말 그대로 */ said: string; where_route: string; where_project_id: string; where_name: string; created_at: string; updated_at: string;
}
export interface CopilotMemoryNews { kind: "saved" | "same" | "proposed"; memory: CopilotMemory; /** 이 기억이 바꾼 앞의 글 */ replaced?: string }
export interface CopilotMemoryBook { items: CopilotMemory[]; proposed: CopilotMemory[]; projects: { id: string; name: string }[]; max_items: number; max_text: number }
export type CopilotEvent =
  | { event: "memory"; data: CopilotMemoryNews }
  | { event: "status"; data: { text: string; tool?: string; session_id?: string } }
  | { event: "delta"; data: { text: string } }
  | { event: "client_action"; data: CopilotAction }
  | { event: "background_job"; data: CopilotJob }
  | { event: "error"; data: { message: string } }
  | { event: "role"; data: CopilotAx }
  | { event: "done"; data: { session_id?: string; elapsed_ms?: number; sources: CopilotSource[]; followups: CopilotFollowup[]; tools?: string[]; mode?: string; budget?: string; tier?: string; recovery?: string; /** 이 답의 지시문에 넣은 기억 수 */ memories?: number; ax?: CopilotAx; review?: CopilotReview } };
export interface CopilotChatBody {
  message: string; session_id?: string; view_context: CopilotViewContext; history: { role: "user" | "assistant"; content: string }[];
}
// 확인 버튼이 부를 수 있는 기존 엔드포인트 (그 외 경로는 화면이 거부한다)
export const COPILOT_CONFIRM_PATHS = [/^\/api\/urgent-tasks$/, /^\/api\/urgent-tasks\/[\w-]+$/, /^\/api\/bottlenecks$/, /^\/api\/bottlenecks\/[\w-]+\/resolve$/,
  /^\/api\/projects\/[\w-]+\/plan\/ai-revise$/]; // 3.1.0 과제 계획 AI 재정리
export function copilotConfirmAllowed(a: CopilotConfirm): boolean {
  return (a.method === "POST" || a.method === "PATCH") && COPILOT_CONFIRM_PATHS.some((re) => re.test(a.path));
}

/** SSE 본문을 이벤트 단위로 자른다 (순수 함수). 남은 조각은 rest 로 돌려준다. */
export function parseSseChunk(buf: string): { events: CopilotEvent[]; rest: string } {
  const events: CopilotEvent[] = [];
  const parts = buf.replace(/\r\n/g, "\n").split("\n\n");
  const rest = parts.pop() ?? "";
  for (const block of parts) {
    let ev = "message";
    const data: string[] = [];
    for (const line of block.split("\n")) {
      if (line.startsWith("event:")) ev = line.slice(6).trim();
      else if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
    }
    if (!data.length) continue;
    try { events.push({ event: ev, data: JSON.parse(data.join("\n")) } as CopilotEvent); } catch { /* 깨진 조각은 버린다 */ }
  }
  return { events, rest };
}

/** 4.2.0: 텔레메트리 배치 전송. 페이지를 떠날 때도 보내도록 keepalive, 실패는 조용히 버린다 (세션 만료 배너도 띄우지 않는다) */
export function sendCopilotTelemetry(events: CopilotTelemetryEvent[]): void {
  if (!events.length || typeof fetch === "undefined") return;
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (devRole()) headers["X-Dev-Role"] = devRole();
  try {
    void fetch(API_BASE_URL + "/api/copilot/telemetry", {
      method: "POST", credentials: "same-origin", headers, keepalive: true,
      body: JSON.stringify({ events: events.slice(0, 20) }),
    }).catch(() => undefined);
  } catch { /* ignore */ }
}

async function copilotChat(body: CopilotChatBody, onEvent: (e: CopilotEvent) => void, signal?: AbortSignal): Promise<void> {
  return ssePost("/api/copilot/chat", body, onEvent as (e: { event: string; data: any }) => void, signal);
}

/** 3.1.0: SSE POST 공통 (코파일럿 대화 · 과제 계획 초안). 이벤트를 하나씩 onEvent 로 넘긴다. */
async function ssePost(path: string, body: unknown, onEvent: (e: { event: string; data: any }) => void, signal?: AbortSignal): Promise<void> {
  const headers: Record<string, string> = { "Content-Type": "application/json", Accept: "text/event-stream" };
  if (devRole()) headers["X-Dev-Role"] = devRole();
  let res: Response;
  try {
    res = await fetch(API_BASE_URL + path, { method: "POST", credentials: "same-origin", headers, body: JSON.stringify(body), signal });
  } catch (e) {
    if ((e as Error)?.name === "AbortError") throw e;
    if (path === "/api/copilot/chat") {
      throw new Error(navigator.onLine === false
        ? "인터넷 연결이 끊겼습니다. 연결한 뒤 다시 시도하세요."
        : "코파일럿 서버에 연결하지 못했습니다. 페이지를 새로 열어 로그인과 서버 상태를 확인하세요.");
    }
    onFetchFailure();
    throw new Error(SESSION_EXPIRED);
  }
  if (checkSession(res, path)) throw new Error(SESSION_EXPIRED);
  if (!res.ok || !res.body) {
    let detail: any = res.statusText;
    try { detail = (await res.json()).detail ?? detail; } catch { /* ignore */ }
    throw new ApiError(typeof detail === "string" ? detail : JSON.stringify(detail), res.status, detail);
  }
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    const { events, rest } = parseSseChunk(buf);
    buf = rest;
    events.forEach(onEvent);
  }
  if (buf.trim()) parseSseChunk(buf + "\n\n").events.forEach(onEvent);
}

export interface NextActionsResponse {
  greeting: string; route: string; llm_polished?: boolean; items: NextActionItem[];
  // 4.2.0 능동형 코파일럿 (구버전 next-actions 응답에는 없다)
  project_id?: string; tab?: string; confidence?: number; teaser_line?: string; inferred_intent?: string;
  secondary_note?: string; active_directives_count?: number; state_hash?: string; copilot_enabled?: boolean;
}
// Platform 4.2.0: 상시 관심 지시 ("앞으로 ~ 알려줘")
export interface CopilotDirective {
  id: string; raw_text: string; scope_route: string; scope_project_id: string; keywords: string[];
  priority: number; active: boolean; created_at: string; updated_at: string;
}
// Platform 4.2.0: 화면 체류 텔레메트리 (메타데이터 · 식별자 · 숫자만. 본문 · 파일 내용은 보내지 않는다)
export interface CopilotTelemetryEvent {
  event_kind: "dwell" | "nav" | "click" | "action" | "idle";
  route: string; project_id?: string; tab?: string; entity_type?: string; entity_id?: string;
  dwell_ms?: number; interactions?: number; ts?: string;
}
export interface WorkProfile {
  email: string; display_name: string; discipline: string; role: string;
  preferred_channel: string; work_rhythm: string;
  strengths: string[]; bottleneck_patterns: string[]; /** 4.87.0 (C5): 팀장 · 관리자 응답에서 뺐다 */ action_weights?: Record<string, number>;
  lead_notes: string; profile_md: string; updated_at: string;
}
export interface MailAccount {
  configured: boolean; verified?: boolean; mail_email: string;
  imap_host: string; imap_port: number; smtp_host: string; smtp_port: number;
  last_test_ok: boolean | null; last_test_at: string; last_error: string;
  contact_count?: number;
  signature_text?: string;
}
export interface MailContact {
  contact_email: string; display_name: string; source: string; freq: number; last_seen_at: string;
}
/** 4.20.0: 받는 사람 추천 한 명 (등록 팀원 + 내 주소록, 이메일 하나당 한 줄) */
export interface MailPerson {
  email: string; name: string; freq: number; last_seen_at: string; member: boolean; team: string;
  rank: number; external: boolean | null; // 회사 도메인 설정이 없으면 null (판정하지 않음)
  /** 4.96.0 (단위 19): 후보 안에서 이름이 같은 사람 수(2 이상일 때만). 서버는 누구도 대신 고르지 않는다 */
  same_name?: number; role?: string;
}
/** 4.96.0 (단위 19): 공유 사본에서 만든 메일의 공개 범위 */
export interface MailScope { kind: "share_snapshot"; project_id: string; snapshot_id: number; source: string; private: boolean; label: string }
export interface MailCheckRow { address: string; name: string; field: "to" | "cc"; kind: "in_scope" | "no_access" | "inactive" | "internal" | "external" | "unknown"; label: string; outside: boolean }
/** 발송 전 확인표: 받는 사람마다 종류, 막힘, 확인 필요, 확인 지문(받는 사람 · 첨부 · 범위가 바뀌면 달라진다) */
export interface MailCheck {
  scope: MailScope | null; recipients: MailCheckRow[]; attachments: { name: string; scoped: boolean; scope_label: string }[];
  outside: MailCheckRow[]; blocked: { code: string; text: string }[]; need_ack: boolean; fingerprint: string; summary: string; external: string[];
}
export interface MailDraft {
  id: string; user_email: string; to_addrs: string; cc_addrs: string;
  subject: string; body_text: string; attachments: MailAttachment[];
  collected_files?: MailAttachment[];
  attachment_summary?: { collected: number; selected: number; sendable: number; blocked: MailAttachment[]; max_bytes: number };
  context_type: string; context_id: string; scope?: MailScope | null; reused?: boolean;
  status: "draft" | "saved_imap" | "sending" | "sent" | "failed" | "unknown"; status_label?: string; message_id?: string;
  imap_folder: string; sent_at: string; error_msg: string; created_at: string; updated_at: string;
}

// ---------------------------------------------------------------- 3.1.0 합의형 과제 계획 · GPS
export type PlanStatus = "draft" | "reviewing" | "locked";
export type PlanStageStatus = "todo" | "active" | "blocked" | "done";
export type DeliverableKind = "tangible" | "intangible";
export interface PlanStage {
  stage_id: string; seq: number; title: string; goal: string; stage_deliverable: string; handoff_criteria: string;
  owner_discipline: string; owner_email: string; owner_name?: string; due_date: string; status: PlanStageStatus;
  status_label?: string; discipline_label?: string; is_current?: boolean; linked_milestone_id: string; updated_at: string;
}
export interface PlanComment {
  id: string; stage_id: string; parent_id?: string; author_email: string; author_name: string;
  author_role?: string; body: string; resolved: boolean; created_at: string;
  reactions?: Record<string, { email: string; name: string }[]>;
  // 3.5.0 읽음 표시: 읽은 사람(화면에 보인 순간 자동) · 아직 안 읽은 사람(PM · 단계 담당 · 의견 단 사람 중)
  read_by?: { email: string; name: string; at: string }[]; unread_names?: string[];
}
export interface ProjectPlan {
  plan_id: string; project_id: string; version: number; status: PlanStatus; status_label: string;
  deliverable_kind: DeliverableKind; kind_label: string; final_deliverable: string; definition_of_done: string; summary: string;
  locked_by: string; locked_by_name: string; locked_at: string; created_at: string; updated_at: string;
  stages: PlanStage[]; comments: PlanComment[]; revisions: { version: number; locked_by: string; locked_by_name?: string; locked_at: string }[];
  open_comments: number; agreed: boolean;
  origin?: "" | "preset" | "ai"; origin_label?: string; // 3.5.0 단계 출처 (트랙 기본 틀 · AI 맞춤 초안)
}
export interface PlanGpsStage {
  stage_id: string; seq: number; title: string; status: PlanStageStatus; owner_email: string; owner_name: string;
  owner_discipline: string; discipline_label: string; due_date: string; goal: string; stage_deliverable: string; handoff_criteria: string;
}
export interface PlanGps {
  plan_id: string; version: number; status: PlanStatus; status_label: string; agreed: boolean;
  deliverable_kind: DeliverableKind; kind_label: string; final_deliverable: string; definition_of_done: string;
  total: number; done: number; position: number; all_done: boolean; current: PlanGpsStage | null; next: PlanGpsStage | null;
}
export interface PlanResponse {
  plan: ProjectPlan | null; gps: PlanGps | null; can_edit: boolean; can_lock: boolean;
  me?: string; unread_ids?: string[]; ai_running?: boolean; status?: string; // 3.5.0
}
export interface PlanStageInput {
  title?: string; goal?: string; stage_deliverable?: string; handoff_criteria?: string;
  owner_discipline?: string; owner_email?: string; due_date?: string;
}
export interface KickoffBody {
  name: string; purpose: string; deliverable_kind: DeliverableKind; final_deliverable: string; target_date: string; references: string;
}
export type PlanDraftEvent =
  | { event: "status"; data: { message: string } }
  | { event: "stage"; data: { index: number; total: number; stage: PlanStageInput } }
  | { event: "done"; data: PlanResponse & { mode: "llm" | "preset"; version: number } }
  | { event: "error"; data: { message: string; status: number } };
export interface MyPlanStage extends PlanStage { project_id: string; project_name: string; version: number; plan_status: PlanStatus; final_deliverable: string }

// ---------------------------------------------------------------- 3.2.0 출근 첫 화면 「내 업무 데스크」 · 내 백그라운드 AI 작업함
export type DeskActionKind = "research" | "report" | "mail" | "handoff" | "open";
export interface DeskAction { kind: DeskActionKind; label: string; prompt: string }
export type DeskFocusKind = "gate" | "urgent" | "overdue" | "stage_blocked" | "stage" | "due_today" | "bottleneck" | "collab_ask" | "collab";
export interface DeskHandoff { text: string; to_stage: string; to_name: string; final: boolean }
export interface DeskFocusCard {
  id: string; kind: DeskFocusKind; title: string; project_id: string; project_name: string; due_date: string; d_label: string;
  why: string; handoff: DeskHandoff | null; actions: DeskAction[]; ref: Record<string, any>;
}
export interface DeskCommand { id: string; label: string; prompt: string }
export interface DeskProjectStage { stage_id: string; seq: number; title: string; status: PlanStageStatus; mine: boolean; is_current: boolean }
export interface DeskProjectCard {
  project_id: string; project_name: string; lifecycle_stage: string; has_plan: boolean;
  track_type?: string; // 4.17.0 트랙 3D 아이콘(아이디어방 · 옛 서버는 빈 값)
  agreed?: boolean; version?: number; final_deliverable?: string; deliverable_kind?: string;
  total?: number; done?: number; position?: number; current_stage_id?: string; stages?: DeskProjectStage[];
}
export type BgJobStatus = "running" | "done" | "failed";
export interface BackgroundJob {
  result_url?: string;
  job_id: string; project_id: string; title: string; kind: string; status: BgJobStatus; thread_id: string; source: string;
  message: string; started_at: string; finished_at: string;
  // 4.79.0 (ADR 079): 작업-결과 연결. check_state 는 서버가 정한다(옛 서버 응답에는 없을 수 있다)
  request_id?: string; run_id?: string; result_kind?: string; needs_review?: boolean; seen_at?: string; interrupted?: boolean;
  check_state?: "running" | "failed" | "basis_changed" | "needs_review" | "seen" | "to_check";
  // 4.80.0 (ADR 080 · 5.0 작업 단위 11): 맡긴 일의 범위(빈 칸은 scope_missing) · 입력 판이 바뀌어 무효가 된 단계 · 한 번 허용되는 보완 확인
  scope?: JobScope; scope_missing?: (keyof Omit<JobScope, "role">)[]; stale_steps?: string[]; supplement_used?: boolean;
}
/** 4.80.0: 맡긴 일의 범위(5.0 설계안 v1.2 27.4). 요청한 사람은 작업 주인(나)이다 */
export interface JobScope {
  role?: "A" | "B" | "C"; origin?: string; target?: string; target_rev?: string; allowed?: string | string[]; output?: string;
  check?: string | string[]; limits?: string; stop_when?: string;
}
export interface ProjectPm {
  project_id: string; pm_email: string; pm_name: string; assigned_by: string; updated_at: string;
}
export interface CollabResponseItem {
  id: string; actor_email: string; actor_name: string; action: string; note: string; proposed_due_date: string; created_at: string;
}
export interface CollabRequest {
  id: string; project_id: string; project_name: string; stage_id: string;
  requester_email: string; requester_name: string; assignee_email: string; assignee_name: string;
  title: string; description: string; due_date: string;
  status: CollabStatus; status_label: string;
  responses: CollabResponseItem[]; linked_milestone_id: string; created_at: string; updated_at: string;
  waiting_on?: string; // 3.5.0: 지금 차례인 사람 이메일
  waiting_role?: "" | "assignee" | "requester"; // 조율 중이면 요청자 쪽(과제 PM · 팀장 포함) 차례
  // 4.20.0: 합의한 기한 · 제안 중인 기한 · 일정 반영 상태를 따로 받는다
  version?: number; confirmed_due?: string; proposed_due_date?: string; turn_text?: string; waiting_name?: string;
  schedule_state?: "" | "pending" | "synced"; calendar_due?: string;
  /** 4.73.0 (COL-01): 설계함 공유 보기에서 만든 요청의 대상 두 판본 · 자리. 완료는 이 조합에 한정한다 */
  target?: CollabTarget | null;
  /** 같은 화면 조작을 다시 받아 새로 만들지 않았다 */
  repeated?: boolean;
}
export interface CollabTargetFile { id: string; board: string; revision: string; sha256: string; original_name: string; uploaded_at: string }
export interface CollabTarget {
  kind: "design_view"; view_token: string; pair_id: string; pcb: CollabTargetFile; mech: CollabTargetFile;
  item_id?: string; item_label?: string; text: string; path: string; scope_text: string;
  newer: { kind: "pcb" | "mech"; kind_label: string; id: string; revision: string }[];
}
/** 4.73.0: 409 충돌 · 동명이인의 구조화된 detail */
export interface CollabConflictDetail { message: string; code: "collab_conflict"; current: CollabRequest; attempted: { action: string; action_label: string; proposed_due_date: string; note: string; seen_version: number } }
export interface AssigneeCandidate { email: string; name: string; discipline: string }
export type CollabStatus = "pending" | "discussing" | "accepted" | "declined" | "cancelled" | "done";
export type CollabAction = "accept" | "propose" | "decline" | "agree" | "counter" | "cancel" | "done" | "comment";
// 3.5.0 「과제 대화」: 지시 · AI 답 · 질문 · 실패를 한 줄기로
export type DialogKind = "brief" | "command" | "result" | "question" | "gate" | "error" | "plan_sync" | "note";
export interface DialogItem {
  msg_id: string; project_id: string; role: "user" | "ai" | "system"; kind: DialogKind;
  author_email: string; author_name: string; text: string; reply_to: string; created_at: string;
  meta: { changes?: { key: string; label: string }[]; engine_kind?: string; label?: string; files?: string[];
    mode?: string; answering?: boolean; run_id?: string };
}
export interface ProjectDialogResponse {
  items: DialogItem[]; busy: boolean; brief_running: boolean;
  awaiting: { kind: "answer" | "approve"; label: string; hint: string; gate_kind?: string } | null;
}
export interface ProjectInputItem {
  material?: { status: string; range: string; excerpt: string; measurements: Record<string, {cell:string; value:string}> };
  id: string; project_id: string; category: string; category_label: string;
  original_name: string; stored_path: string; url_path: string; size_bytes: number;
  memo: string; uploaded_by: string; uploaded_by_name: string; created_at: string;
  ai_status?: "indexing" | "indexed" | "text" | "stored" | "failed"; ai_status_label?: string;
}
export interface UrgentAiRec {
  id: string; kind: "copilot" | "synthesize" | "mail"; badge: string; title: string; reason: string; cta_label: string;
  prompt?: string; task_id?: string; context_type?: string; context_id?: string; instruction?: string;
}
export interface BriefItem {
  key: string; kind: string; project_id: string; project_name: string; title: string;
  reason: string; level: number; tab: string; highlight: string; alert?: string; gate_kind?: string;
}
export interface MorningDesk {
  assistant_brief?: {items: BriefItem[]; draft: string; weekly: string; total: number};
  date: string; user: { email?: string; name?: string; discipline?: string; role?: string };
  focus: DeskFocusCard[]; focus_total: number; collab_requests?: CollabRequest[]; collab_waiting?: CollabRequest[];
  commands: DeskCommand[]; projects: DeskProjectCard[]; projects_total: number;
  jobs: BackgroundJob[]; jobs_running: number; counts: Record<string, number>; is_lead: boolean; elapsed_ms: number;
}

export const DISCIPLINE_LABEL: Record<string, string> = { lead: "팀장", planner: "기획", hw: "회로", fw: "펌웨어", me: "기구" };

export const SESSION_EXPIRED = "로그인 세션이 만료되었거나 연결이 끊겼습니다. 화면을 새로 고친 뒤 다시 시도하세요.";

// v0.6: 팀장이 이 PC 에서 '팀원 화면 미리보기'를 켜면 X-Dev-Role 헤더를 붙인다 (서버는 이 PC 직접 접속일 때만 인정)
export const DEV_ROLE_KEY = "rdax.devRole";
export const devRole = () => localStorage.getItem(DEV_ROLE_KEY) || "";

// Platform 1.21: 상태 코드와 구조화된 detail(예: 409 충돌 · 첨부 차단)을 화면에서 쓸 수 있게 보존한다
// Platform 4.86.0 · 동시 수정(5.0 단위 09, ADR 086). 모든 편집기의 409 본문 모양
export type EditConflictCode = "edit_conflict" | "base_required" | "target_gone" | "sealed" | "rule";
export interface EditConflictItem { field: string; label?: string; base: any; current: any; mine: any; by?: string; at?: string; rule?: boolean }
export interface EditConflictDetail {
  code: EditConflictCode; message: string; conflicts: EditConflictItem[]; version?: number | null;
  draft?: { id: string; kind: string; target_id: string; updated_at: string } | null; linked?: { key: string; title: string }[];
  charter?: any; plan?: any;
}
export type EditDraftKind = "charter" | "plan" | "plan_stage" | "baseline_item";
export interface EditDraft {
  id: string; project_id: string; kind: EditDraftKind; kind_label: string; target_id: string; label: string;
  mine: Record<string, any>; base: Record<string, any>; reason: string; created_at: string; updated_at: string;
}
/** 409 가운데 동시 수정 응답만 골라낸다(다른 409 는 null) */
export function editConflictOf(e: unknown): EditConflictDetail | null {
  const d = e instanceof ApiError && e.status === 409 ? e.detail : null;
  return d && typeof d === "object" && typeof d.code === "string" && Array.isArray(d.conflicts) ? (d as EditConflictDetail) : null;
}

export class ApiError extends Error {
  status: number;
  detail: any;
  constructor(message: string, status: number, detail: any) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

// Engine 4.13.0 · 주간보고 개인 초안 (GET /api/weekly/me/draft). 본인만 보는 값이며 제출 전에는 팀장에게 가지 않는다.
export type WeeklyChoice = { label: string; result?: string; plan?: string };
export type WeeklyQuestion = { field: "result" | "plan"; text: string; choices: WeeklyChoice[]; answer?: string };
export type WeeklyProposal = { field: "result" | "plan"; before: string; after?: string; instruction: string;
  warnings?: string[]; schedule_note?: string; error?: string };
export type WeeklyDraftItem = {
  id: string; title: string; this_week_plan: string;
  draft: { version: number; result: string; plan: string; edited: string[]; warnings: string[]; source: string;
    updated_at: string } | null;
  question: WeeklyQuestion | null; proposal: WeeklyProposal | null;
  submitted: { result: string; plan: string; at: string; via: string } | null;
  new_since_submit?: { id: string; kind: string; text: string }[];
  // Platform 4.94.0 · 5.0 단위 15: 열린 보낸 협조 요청(지원 요청 후보) · 초안에 남은 이미 끝난 요청
  support?: { id: string; title: string; state: string; due: string }[];
  stale_support?: { id: string; title: string; status: string; text: string }[];
};
// 시범 지표(수만). 본인 화면은 본인 것, 팀장 취합은 팀 합계만
export type WeeklyPilot = { items: number; median_minutes: number | null; ai_lines: number; rewritten: number; overclaims: number;
  moved: number; people?: number };
// 「이대로 진행해도 돼?」(S17 보고 행, GET /api/weekly/me/check). 읽기만 한다
export type WeeklyCheck = {
  item_id: string; state: "ok" | "needs_split" | "submitted" | "locked"; answer: string; evidence: string[];
  rows: { line: string; state: "backed" | "unbacked" | "progress" | "unmatched"; evidence: { id: string; kind: string; text: string; contribution: string }[] }[];
  preview?: { lines: string[]; result_before: string; result_after: string; plan_before: string; plan_after: string; version: number; button: string } | null;
  support: { id: string; text: string; due: string }[];
  stale_support?: { id: string; title: string; status: string; text: string }[];
};
export type WeeklyDraftView = {
  week: string; due: string; locked: boolean; state: string; state_label: string; summary: string;
  items: WeeklyDraftItem[]; auto_submit: false;
  ai?: { state: string; attempts: number; error: string; action?: string; message?: string };
  ai_settings?: { enabled: boolean; scheduled: boolean; allow_switch: boolean; scope: string[]; weekly_cap: number; style: string };
  pilot?: WeeklyPilot;
};

// Engine 4.18.0 · 주간보고 취합(팀장, GET /api/admin/weekly/board, WR-01 · ADR 071). 제출본만 담는다. 개인 초안 · 질문 · 근거 ID 는 오지 않는다
export type WeeklyMapBox = { heading: string; status: "same" | "similar"; score?: number } | null;
export type WeeklyMapRow = { id: string; title: string; result: WeeklyMapBox; plan: WeeklyMapBox; status: "same" | "similar" | "missing" };
export type WeeklySetup = {
  ready: boolean; issues: { key: string; text: string }[];
  template: { filename: string; uploaded_at: string; uploaded_by: string; sha256: string; mode: string; slides: number; file_present: boolean; warnings: string[] } | null;
  items: { id: string; title: string; owners: string[]; project_ids: string[]; co_owned: boolean; candidates: { project_id: string; name: string; score: number }[] }[];
  map: { items: WeeklyMapRow[]; headings: { heading: string; box: string; skip: boolean }[]; count: Record<"same" | "similar" | "missing" | "unregistered", number> } | null;
};
export type WeeklyTrial = {
  template: string; item: string; at: string; by: string; mode: string; slide?: number; warnings: string[]; current: boolean; filename: string; original_kept: boolean;
  styles: Partial<Record<"result" | "plan", { lines: number; heading: WeeklyLineStyle | null; detail: WeeklyLineStyle | null }>>;
};
export type WeeklyLineStyle = { font: string; size_pt: number | null; bold: boolean; bullet: boolean; text: string };
export type WeeklyBoard = {
  week: string; due: string; locked: boolean; setup: WeeklySetup;
  status: { submitted: number; total: number; missing: string[]; unassigned: string[]; people: { name: string; items: number; submitted: number; done: boolean }[] };
  items: { id: string; title: string; co_owned: boolean; submitted: number; owners: { email: string; name: string; submitted_at: string }[];
    result_lines: string[]; plan_lines: string[]; conflicts: string[] }[];
  lines: { max: number; result: { count: number; overflow_from: string | null }; plan: { count: number; overflow_from: string | null } };
  draft: { version: number; filename: string; created_at: string; submitted: number; total: number; warnings: string[]; compared: boolean } | null;
  after_draft: { resubmitted: string[]; items: { id: string; title: string; added: number; removed: number }[]; changed_lines: number };
  trial: WeeklyTrial | null;
  pilot?: WeeklyPilot;
};

// Engine 4.16.0 시험 결과 대조(core/lab_routes.py, LAB-01, ADR 068). 판정은 서버가 하고 화면은 읽는 말로만 바꾼다
export type LabVerdict = "PASS" | "FAIL" | "INDETERMINATE";
export type LabPlanBody = {
  test_no: string; req_key: string; title: string; board: string; board_rev: string; channel: string; time_column: string; time_unit: string;
  quantity: "pulse" | "level"; unit: string; target: string; lower: string; upper: string; vih: string; vil: string; level_unit: string;
  max_step: string; rail_lo: string; rail_hi: string; min_repeats: number; hex_sha256: string; baseline_id?: string; req_print?: string; req_text?: string;
};
export type LabInspect = {
  time_column: string; channel: string; time_unit: string; header_time_unit: string; declared_time_unit: string; rows: number;
  step: number | null; step_unit: string; step_limit?: number | null; gaps: { from: number; to: number }[]; order_breaks: number; duplicates: number;
  clipped: number; missing_values: number; reasons: string[]; layout: string;
};
export type LabRepeat = { n: number; value: number | null; rise_s?: number | null; fall_s?: number | null; min?: number | null; max?: number | null;
  reason: string; verdict: LabVerdict; provisional: string };
export type LabWave = { t: number[]; y: number[]; y_unit?: string; edges?: { t: number; edge: "rise" | "fall" }[]; vih?: number; vil?: number };
export type LabResult = {
  id: string; plan_id: string; test_no: string; req_key: string; title: string; sample_id: string; sample: Record<string, string>;
  purpose: "acceptance" | "comparison"; purpose_label: string; verdict: LabVerdict; verdict_label: string; verdict_computed: string;
  reasons: string[]; reason_texts: string[]; repeats: LabRepeat[]; value: number | null; unit: string; diff: number | null; diff_pct: number | null;
  outside: number | null; next_action: string; share: "team" | "lead_only"; owner: string; created_at: string; plan_seq: number; plan_status: string;
  criteria: { target: string; lower: string; upper: string; unit: string }; inspect: LabInspect;
  files: { raw: { name: string; sha256: string; bytes: number } }; wave?: LabWave; reused?: boolean;
};
export type LabPlan = {
  id: string; test_no: string; seq: number; status: "draft" | "approved"; print: string; parent_id: string; reason: string; created_by: string;
  created_at: string; approved_by: string; approved_at: string; approve_note: string; body: LabPlanBody; stale: boolean; summary: string;
  latest: LabResult[]; history: number;
};
export type LabRequirement = { baseline_id: string; board: string; board_rev: string; seq: number; key: string; title: string; value: string; tolerance: string; condition: string };
export type LabHome = {
  plans: LabPlan[]; requirements: LabRequirement[]; quantities: Record<string, string>; shares: Record<string, string>; reasons: Record<string, string>;
  max_upload: number; access: { edit: boolean; approve: boolean; lead: boolean };
};
export type LabUpload = { sha256: string; name: string; bytes: number; duplicate: boolean };
export type LabPreview = { ready: boolean; error?: string; upload: LabUpload; columns?: string[]; skipped_lines?: number; sample_rows: string[][];
  inspect?: LabInspect; layout?: string; problems?: { code: string; text: string }[] };
export type LabSample = { sample_id: string; board: string; board_rev: string; build: string; hex_sha256: string; flash_job: string; note: string };
export type LabFile = "raw" | "derived" | "table" | "result";

// Engine 4.17.0 · AI 요청 관측 (AI-01, ADR 069). 토큰 수는 「API 비용 · 토큰 보기」 권한이 있을 때만 온다. 비용(USD)은 오지 않는다
export type AiTimes = { n: number; values: number[]; median: number | null; p95: number | null };
export type AiTokens = { model_calls: number; cache_hits: number; failed_calls: number; actual?: number; estimated?: number; unavailable_calls?: number; total?: number };
export type AiCall = { seq: number; stage: string; tier: string; outcome: string; elapsed_ms: number; provider?: string; model?: string; token_source?: string; input_tokens?: number; output_tokens?: number };
export type AiBucket = { label: string; parts: string[]; tokens?: number };
export type AiScope = { buckets: Record<string, AiBucket>; kept_tokens?: number; dropped: { bucket: string; label: string; count: number; reason: string; reason_label: string }[] };
export type AiBudget = { calls: number | null; extra: number | null; lo?: number | null; hi?: number | null };
export type AiRequest = {
  id: string; created_at: string; actor: string; project_id: string; surface: "copilot" | "command" | "compare"; surface_label: string; input_fp: string; input_chars: number;
  kinds: string[]; kind_labels: string[]; route: string; route_label: string; budget: AiBudget; scope: AiScope; status: string; status_label: string;
  error_class: string; error_label: string; mode: string; tools: string[]; first_ms: number | null; total_ms: number | null; case_label: string;
  input_text: string; answer_text: string; verdict: "" | "pass" | "fail"; verdict_label: string; verdict_by: string; verdict_at: string; verdict_note: string;
  calls: AiCall[]; tokens: AiTokens; model_path: string; over: string[]; attempt?: number;
};
export type AiPerResult = { judged: number; passed: number; unjudged: number; pass_rate: number | null; model_calls: number; cache_hits: number; calls_per_result: number | null;
  actual?: number; estimated?: number; unavailable_calls?: number; total?: number; missing_rate?: number; per_result?: number | null; label?: string };
export type AiCase = { fp: string; label: string; input_text: string; runs: AiRequest[]; n: number; kinds: string[]; kind_labels: string[]; route: string; route_label: string;
  last_at: string; first_ms: AiTimes; total_ms: AiTimes; per_result: AiPerResult };
export type AiRoute = { route: string; label: string; n: number; budget: AiBudget; model_calls: number; evidence_median?: number | null; over: number; failed: number; total_ms: AiTimes; per_result: AiPerResult };
export type AiObserveHome = { days: number; cases: AiCase[]; recent: AiRequest[]; routes: AiRoute[]; summary: AiPerResult;
  access: { tokens: boolean; judge: boolean; run: boolean }; p95_min: number; target_saving: number };

/** 4.76.0: 부품 대장 CSV 를 한 파일로 보낸다(올리기 · 미리 보기 공용) */
async function postPartFile<T>(url: string, file: File): Promise<T> {
  const fd = new FormData();
  fd.append("file", file);
  const headers: Record<string, string> = {};
  if (devRole()) headers["X-Dev-Role"] = devRole();
  const res = await fetch(`${API_BASE_URL}${url}`, { method: "POST", credentials: "same-origin", headers, body: fd });
  if (!res.ok) {
    const raw = await res.text();
    let msg = raw;
    try { msg = JSON.parse(raw).detail || raw; } catch { /* 글 그대로 */ }
    throw new Error(msg || `올리기 실패 (${res.status})`);
  }
  return res.json() as Promise<T>;
}

/** 4.87.0: 기능별 API 파일(api/lead.ts)도 같은 요청 함수를 쓴다 */
export async function req<T>(method: string, url: string, body?: unknown, requestId?: string): Promise<T> {
  let res: Response;
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (devRole()) headers["X-Dev-Role"] = devRole();
  if (requestId) headers["X-Request-Id"] = requestId; // 4.79.0 (ADR 079): 같은 조작은 같은 번호 → 서버가 한 건만 접수
  try {
    res = await fetch(API_BASE_URL + url, {
      method,
      credentials: "same-origin",
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    // Cloudflare Access 세션 만료 시 로그인 페이지로 리다이렉트되어 fetch 가 실패한다 (v0.91: 상단 [재인증하기] 배너)
    onFetchFailure();
    throw new Error(SESSION_EXPIRED);
  }
  if (checkSession(res, url)) throw new Error(SESSION_EXPIRED);
  if (!res.ok) {
    let detail: any = res.statusText;
    try {
      const j = await res.json();
      detail = j.detail ?? detail;
    } catch {
      /* ignore */
    }
    const message = typeof detail === "string" ? detail
      : (detail && typeof detail === "object" && typeof detail.message === "string" ? detail.message : JSON.stringify(detail));
    throw new ApiError(message, res.status, detail);
  }
  return res.json() as Promise<T>;
}

/** 목록을 받는 조회. 꼭 있어야 할 칸(need)이 빠진 답은 실패로 넘긴다. 칸 이름을 적지 않으면 답 자체가 목록이어야 한다.
 *  서버와 화면의 판이 잠깐 어긋난 사이에 모양이 다른 답이 와도 그리다 멈추지 않고, 화면마다 있는 「불러오지 못했습니다」가 받는다 (4.30.0) */
async function load<T>(url: string, ...need: (keyof T & string)[]): Promise<T> {
  const d = await req<T>("GET", url);
  if (need.length ? !!d && need.every((k) => d[k] != null) : Array.isArray(d)) return d;
  throw new Error("서버 답을 읽지 못했습니다. 화면을 새로 고친 뒤 다시 시도하세요.");
}

const enc = encodeURIComponent;

// v0.62: 관리자 화면 [테스트 항목 포함] 토글 (이 브라우저에만 저장). 기본은 테스트/목업 데이터 숨김.
const TEST_KEY = "rdax.includeTest";
export const includeTest = (): boolean => {
  try {
    return localStorage.getItem(TEST_KEY) === "1";
  } catch {
    return false;
  }
};
export const setIncludeTest = (on: boolean) => {
  try {
    localStorage.setItem(TEST_KEY, on ? "1" : "0");
  } catch {
    /* ignore */
  }
};
const testQ = () => `include_test=${includeTest()}`;

/** 파일 하나 올리기 (같은 출처 쿠키 · 개발용 역할 머리글). 실패하면 서버가 쓴 안내를 그대로 던진다 */
async function sendFile<T>(url: string, file: Blob, name: string): Promise<T> {
  const fd = new FormData();
  fd.append("file", file, name);
  const headers: Record<string, string> = {};
  if (devRole()) headers["X-Dev-Role"] = devRole();
  const res = await fetch(`${API_BASE_URL}${url}`, { method: "POST", credentials: "same-origin", headers, body: fd });
  if (res.ok) return res.json() as Promise<T>;
  const raw = await res.text();
  let msg = raw;
  try { msg = JSON.parse(raw).detail || raw; } catch { /* 글 그대로 */ }
  throw new Error(typeof msg === "string" && msg && !msg.startsWith("<") ? msg : `올리지 못했습니다 (${res.status}).`);
}

export function accountAvatarUrl(sha: string): string {
  return `${API_BASE_URL}/api/me/avatar?v=${enc(sha)}`;
}

async function generateThumb(projectId: string, preset: string, signal: AbortSignal, personal = false): Promise<Blob> {
  if (personal) {
    let image = "";
    let failure = "";
    await ssePost(`/api/projects/${enc(projectId)}/thumb/generate-personal`, { preset }, (e) => {
      if (e.event === "image" && typeof e.data.base64 === "string") image = e.data.base64;
      if (e.event === "error" && typeof e.data.message === "string") failure = e.data.message;
    }, signal);
    if (failure) throw new Error(failure);
    if (!image) throw new Error("PC에서 이미지 미리보기를 받지 못했습니다. 내 AI 연결 상태를 확인한 뒤 다시 시도하세요.");
    return new Blob([Uint8Array.from(atob(image), (c) => c.charCodeAt(0))], { type: "image/webp" });
  }
  const url = `/api/projects/${enc(projectId)}/thumb/generate`;
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (devRole()) headers["X-Dev-Role"] = devRole();
  const res = await fetch(API_BASE_URL + url, {
    method: "POST", credentials: "same-origin", headers, body: JSON.stringify({ preset }), signal,
  });
  if (checkSession(res, url)) throw new Error(SESSION_EXPIRED);
  if (!res.ok) {
    const err = await res.json().catch(() => null);
    throw new Error(typeof err?.detail === "string" ? err.detail : "이미지를 만들지 못했습니다. 잠시 뒤 다시 시도하세요.");
  }
  return res.blob();
}


// ---------------------------------------------------------------- 4.71.0 개인 비서 일정 (PA-01, ADR 072). 장비 예약은 범위 밖
export type Span = [string, string];
export interface AssistantPrefs {
  work: Span[]; workdays: number[]; focus: [number, string, string][]; prefer: Span[]; quiet: string[]; personal: boolean;
  _saved: string[]; _updated_at: string;
}
export type HideMode = "once" | "until" | "kind";
export interface AssistantHide { id: string; mode: HideMode; mode_label: string; suggestion_key: string; suggestion_type: string; label: string; until: string; via: string; created_at: string; expires: string }
export interface AssistantMemory { kind: "pref" | "offer" | "hide"; id: string; what: string; used_for: string; expires: string; source: string }
export interface AssistantOffer { key: string; text: string; span: Span; seen: string }
export interface TeamMember { email: string; name: string; discipline: string }
export interface AssistantHome {
  prefs: AssistantPrefs; hides: AssistantHide[]; memory: AssistantMemory[]; offer: AssistantOffer | null; team: TeamMember[];
  parts: Record<string, Span>; hide_modes: Record<HideMode, string>; scopes: Record<RepeatScope, string>;
}
export type RepeatScope = "this" | "following" | "all";
export interface WhenRead { date: string; choices: { date: string; label: string }[]; part: string; window: string[]; duration_min: number; label: string; ask: string }
export interface SlotCandidate { date: string; start: string; end: string; label: string; preferred: boolean; focus: string[]; why: string }
export interface SlotResult {
  date: string; day_label: string; window: Span; duration_min: number; prep_min: number; candidates: SlotCandidate[];
  short: { start: string; end: string; why: string }[]; gaps: { start: string; end: string; who: string[]; why: string }[];
  unknown: string[]; off: { name: string; why: string }[];
  people: { email: string; name: string; me: boolean; known: boolean; busy?: { start: string; end: string; why: string }[] }[];
  choose: { role: string; options: TeamMember[]; why: string }[]; rechecked_at: string;
}
export interface PaEventBody {
  title: string; date: string; start: string; end: string; attendees: string[]; project_id?: string; place?: string; agenda?: string;
  alarm_min?: number; repeat?: { count: number }; skip_dates?: string[]; idem_key?: string; prep_min?: number;
}
export interface PaEvent {
  id: string; owner: string; title: string; project_id: string; date: string; start: string; end: string; label: string; attendees: string[];
  place: string; agenda: string; alarm_min: number; status: "confirmed" | "cancelled"; series_id: string; seq: number; exception: boolean;
  created_at: string; updated_at: string; cancelled_at: string;
}
export interface PaPreview {
  title: string; owner: { email: string; name: string }; attendees: { email: string; name: string; known: boolean }[]; place: string; agenda: string;
  alarm_min: number; project_id: string; project_name: string; dates: { date: string; label: string; skipped: boolean }[]; time: string; sends: string; equipment: string;
}
export interface PaConflict { message: string; conflicts: { date: string; email: string; why: string }[]; alternatives: SlotCandidate[] }

/** Platform 4.79.0 (ADR 079): 작업을 세우는 요청. 같은 화면 · 대상 · 내용이면 같은 요청 번호를 실어
 *  새로 고침 · 연속 클릭 뒤에도 작업이 한 건만 선다. 서버가 돌려준 작업이 끝나면 다음 전송은 새 작업이다 */
export interface Accepted { status: string; job_id: string; thread_id?: string; msg_id?: string; request_id?: string; repeated?: boolean }
async function startOnce<T extends { job_id?: string }>(form: string, scope: string, content: string,
  method: string, url: string, body?: unknown): Promise<T> {
  const rid = requestIdFor(form, scope, content, bgJobFinished);
  const out = await req<T>(method, url, body, rid);
  noteRequestJob(form, scope, content, out?.job_id);
  return out;
}

export const api = {
  generateThumb,
  uploadAvatar: (image: Blob) => sendFile<{ sha: string }>("/api/me/avatar", image, "avatar"),
  deleteAvatar: () => req<{ sha: string }>("DELETE", "/api/me/avatar"),
  // ---- 4.29.0 과제 썸네일 · 변경 이력 · 지금 누가
  thumb: (projectId: string) => load<ThumbState>(`/api/projects/${enc(projectId)}/thumb`, "past"),
  uploadThumb: (projectId: string, image: Blob) => sendFile<{ thumb: ThumbImage | null }>(`/api/projects/${enc(projectId)}/thumb`, image, "thumb.jpg"),
  /** 전에 쓰던 그림으로 (빈 값 = 기본 그림) */
  restoreThumb: (projectId: string, sha: string) => req<{ thumb: ThumbImage | null }>("POST", `/api/projects/${enc(projectId)}/thumb/use`, { sha }),
  changes: (q: ChangeQuery) => {
    const p = new URLSearchParams();
    Object.entries(q).forEach(([k, v]) => { if (v) p.set(k, String(v)); });
    return load<ChangePage>(`/api/changes?${p}`, "items");
  },
  change: (id: number) => req<ChangeRow>("GET", `/api/changes/${id}`),
  earlierChanges: (projectId: string) => load<{ items: EarlierRow[] }>(`/api/projects/${enc(projectId)}/changes/earlier`, "items"),
  teamNow: (viewing: string) => load<{ people: TeamNowPerson[]; everyone: boolean }>(`/api/team/now?viewing=${enc(viewing)}`, "people"),
  refinement: (project: string, artifact: string) =>
    load<RefinementLog>(`/api/projects/${enc(project)}/artifacts/${enc(artifact)}/refinement`, "rounds"),
  health: () => req<Health>("GET", "/api/health"),
  // ---- 1.16.0 · Engine 2.5 / 2.6 화면 연결
  dailyBriefing: () => load<DailyBriefing>("/api/me/daily-briefing", "counts", "priority_actions"),
  captureIntent: (text: string, project_id = "") => req<IntentCapture>("POST", "/api/me/intent/capture", { text, project_id }),
  monitorUsers: () => load<MonitorUsers>("/api/admin/monitor/users", "users", "summary", "access_policy"),
  designateAdmin: (email: string, is_admin: boolean) =>
    req<{ ok: boolean }>("POST", `/api/admin/users/${enc(email)}/designate-admin`, { is_admin }),
  monitorOverview: (days = 30) => load<MonitorOverview>(`/api/admin/monitor/overview?days=${days}`, "storage", "multimodal_assets", "knowledge_pipeline", "benchmark", "pipeline_health"),
  monitorApiUsage: (days = 30) => load<ApiUsage>(`/api/admin/monitor/api-usage?days=${days}`, "budget_guard", "today_shared", "period_shared", "period_personal_offload", "by_provider", "daily_series"),
  monitorUnderutilized: (days = 30) => load<Underutilized>(`/api/admin/monitor/underutilized?days=${days}`, "utilization_scoreboard", "recommendations"),
  benchmarkRun: () => req<{ total_score: number; max_score: number; project_id: string }>("POST", "/api/admin/benchmark/run"),
  recursiveImprove: () => req<{ promoted_rules_count: number; [k: string]: any }>("POST", "/api/admin/recursive-improve", { run_benchmark: true }),

  me: () => req<Me>("GET", "/api/me"),
  projects: () => load<Project[]>(`/api/projects?${testQ()}`),
  command: (projectId: string, message: string, projectName?: string) =>
    startOnce<Accepted>("command", projectId, message, "POST", `/api/projects/${enc(projectId)}/command`, {
      message,
      project_name: projectName || undefined,
    }),
  pipeline: (projectId: string, runId?: string) =>
    req<Pipeline>("GET", `/api/projects/${enc(projectId)}/pipeline${runId ? `?run_id=${enc(runId)}` : ""}`),
  cancelRun: (projectId: string) => req<{ ok: boolean; run_id: string; message: string }>("POST", `/api/projects/${enc(projectId)}/cancel`),
  previewPlan: (projectId: string, runId: string, message = "") =>
    req<{ preview_id: string; status: string; route: RunRoute }>("POST", `/api/projects/${enc(projectId)}/runs/${enc(runId)}/plan-preview`, { message }),
  planPreview: (projectId: string, previewId: string) => req<PlanPreview>("GET", `/api/projects/${enc(projectId)}/plan-previews/${enc(previewId)}`),
  runPlanPreview: (projectId: string, previewId: string) =>
    startOnce<Accepted>("plan_run", projectId, previewId, "POST", `/api/projects/${enc(projectId)}/plan-previews/${enc(previewId)}/run`),
  retryRun: (projectId: string, runId: string) => req("POST", `/api/projects/${enc(projectId)}/runs/${enc(runId)}/retry`),
  rerun: (projectId: string, runId: string, taskId: string) =>
    req("POST", `/api/projects/${enc(projectId)}/runs/${enc(runId)}/tasks/${enc(taskId)}/rerun`),
  specDiff: (projectId: string) => load<SpecDiff>(`/api/projects/${enc(projectId)}/spec-diff`, "charter", "rows"),
  // 4.24.0: 부품 추천
  partLibrary: () => req<PartLibrarySummary>("GET", "/api/parts/library"),
  uploadPartLibrary: (file: File) => postPartFile<PartLibrarySummary>("/api/parts/library", file),
  // 4.76.0: 올리기 전 미리 보기(저장하지 않는다) · 회로 사례
  previewPartLibrary: (file: File) => postPartFile<LedgerReport>("/api/parts/library/preview", file),
  partCases: (projectId: string) => load<PartCases>(`/api/projects/${enc(projectId)}/parts/cases`, "cases", "can"),
  addPartCase: (projectId: string, body: { code: string; title: string; conditions: Record<string, any>; expect: { mpn: string; role: string; outcome: CasePlace; reason: string }[] }) =>
    req<PartCase>("POST", `/api/projects/${enc(projectId)}/parts/cases`, body),
  replayPartCase: (projectId: string, caseId: string) => req<PartCase>("POST", `/api/projects/${enc(projectId)}/parts/cases/${enc(caseId)}/replay`),
  reviewPartCase: (projectId: string, caseId: string, body: { verdict: "agree" | "disagree"; fingerprint: string; note: string; marks: CaseReview["marks"] }) =>
    req<PartCase>("POST", `/api/projects/${enc(projectId)}/parts/cases/${enc(caseId)}/review`, body),
  recommendParts: (projectId: string, body: Record<string, any>) =>
    req<PartRecommendation>("POST", `/api/projects/${enc(projectId)}/parts/recommend`, body),
  // 4.23.0: 펌웨어 검증 빌드
  fwHome: (projectId: string) => load<FwHome>(`/api/projects/${enc(projectId)}/fw`, "boards", "sources", "runs"),
  setFwBoard: (projectId: string, body: { board: string; mcu_part: string; bindings: FwBinding[]; pc_tests_allowed?: boolean }) =>
    req<FwBoard>("PUT", `/api/projects/${enc(projectId)}/fw/boards`, body),
  uploadFwSource: async (projectId: string, file: File, board: string, revision: string) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("board", board);
    fd.append("revision", revision);
    const headers: Record<string, string> = {};
    if (devRole()) headers["X-Dev-Role"] = devRole();
    const res = await fetch(`${API_BASE_URL}/api/projects/${enc(projectId)}/fw/sources`, { method: "POST", credentials: "same-origin", headers, body: fd });
    if (!res.ok) {
      const raw = await res.text();
      let msg = raw;
      try { msg = JSON.parse(raw).detail || raw; } catch { /* 글 그대로 */ }
      throw new Error(res.status === 413 ? "파일이 너무 큽니다 (50MB 이하)." : msg || `올리기 실패 (${res.status})`);
    }
    return res.json() as Promise<FwSource>;
  },
  applyFwChange: (projectId: string, sourceId: string, response: string) =>
    req<FwSource>("POST", `/api/projects/${enc(projectId)}/fw/sources/${enc(sourceId)}/change`, { response }),
  startFwRun: (projectId: string, sourceId: string) =>
    req<{ run: FwRun; reused: boolean }>("POST", `/api/projects/${enc(projectId)}/fw/runs`, { source_id: sourceId }),
  fwRun: (projectId: string, runId: string) => req<FwRun>("GET", `/api/projects/${enc(projectId)}/fw/runs/${enc(runId)}`),
  fwBundleUrl: (projectId: string, runId: string) => `${API_BASE_URL}/api/projects/${enc(projectId)}/fw/runs/${enc(runId)}/bundle`,
  // Engine 4.20.0: 핀표 · 조건표로 펌웨어 만들기
  fwMakeHome: (projectId: string, board: string) => load<FwMakeHome>(`/api/projects/${enc(projectId)}/fw/make?board=${enc(board)}`, "specs", "makes", "templates", "signals", "actions", "limits"),
  saveFwSpec: (projectId: string, board: string, spec: FwSpec) =>
    req<{ spec: FwSpecRow; new: boolean; check: FwSpecCheck; diff: FwSpecDiff }>("PUT", `/api/projects/${enc(projectId)}/fw/make/spec`, { board, spec }),
  startFwMake: (projectId: string, board: string, specId: string, templateId: string) =>
    req<{ make: FwMakeRun; reused: boolean }>("POST", `/api/projects/${enc(projectId)}/fw/make`, { board, spec_id: specId, template_id: templateId }),
  fwMake: (projectId: string, makeId: string) => req<FwMakeRun>("GET", `/api/projects/${enc(projectId)}/fw/make/${enc(makeId)}`),
  offerFwMake: (projectId: string, makeId: string) => req<{ id: string; duplicate: boolean }>("POST", `/api/projects/${enc(projectId)}/fw/make/${enc(makeId)}/offer`),
  fwMakeHexUrl: (projectId: string, makeId: string) => `${API_BASE_URL}/api/projects/${enc(projectId)}/fw/make/${enc(makeId)}/hex`,
  fwMakeBundleUrl: (projectId: string, makeId: string) => `${API_BASE_URL}/api/projects/${enc(projectId)}/fw/make/${enc(makeId)}/bundle`,
  fwChain: (projectId: string, board: string) => load<FwChainHome>(`/api/projects/${enc(projectId)}/fw/chain?board=${enc(board)}`, "chains", "templates", "can"),
  fwDraft: (projectId: string, board: string, text: string) => req<FwDraft>("POST", `/api/projects/${enc(projectId)}/fw/make/draft`, { board, text }),
  saveFwTemplate: (projectId: string, board: string, sha256: string, name = "") =>
    req<{ template: FwTemplate; new: boolean }>("POST", `/api/projects/${enc(projectId)}/fw/templates`, { board, sha256, name }),
  applyFwTemplate: (projectId: string, templateId: string, board: string) =>
    req<FwTemplateApplied>("POST", `/api/projects/${enc(projectId)}/fw/templates/${enc(templateId)}/apply`, { board }),
  // Platform 4.86.0: 본인만 보는 개인 초안 (동시 수정 때 저장하지 못한 내 입력)
  editDrafts: (q: { project_id?: string; kind?: EditDraftKind; target_id?: string } = {}) =>
    req<{ items: EditDraft[] }>("GET", `/api/me/edit-drafts?${new URLSearchParams(q as Record<string, string>).toString()}`),
  keepEditDraft: (b: { project_id: string; kind: EditDraftKind; target_id: string; mine: Record<string, any>; base?: Record<string, any>; label?: string }) =>
    req<EditDraft>("POST", "/api/me/edit-drafts", b),
  dropEditDraft: (id: string) => req<{ dropped: string }>("DELETE", `/api/me/edit-drafts/${enc(id)}`),
  // Engine 4.14.0: 과제 기준판 · 변경 영향
  baselineHome: (projectId: string) => load<BaselineHome>(`/api/projects/${enc(projectId)}/baselines`, "baselines", "loose", "kinds"),
  baseline: (projectId: string, id: string) => load<BaselineCard>(`/api/projects/${enc(projectId)}/baselines/${enc(id)}`, "baseline", "items", "impact"),
  openBaseline: (projectId: string, b: { board: string; board_rev: string; from_id: string; reason: string }) => req<BaselineCard>("POST", `/api/projects/${enc(projectId)}/baselines`, b),
  dropBaseline: (projectId: string, id: string) => req<{ dropped: string }>("DELETE", `/api/projects/${enc(projectId)}/baselines/${enc(id)}`),
  putBaselineItem: (projectId: string, id: string, b: BaselineItemBody) => req<BaselineCard>("PUT", `/api/projects/${enc(projectId)}/baselines/${enc(id)}/items`, b),
  removeBaselineItem: (projectId: string, id: string, key: string, version: number) =>
    req<BaselineCard>("POST", `/api/projects/${enc(projectId)}/baselines/${enc(id)}/items/remove`, { key, version }),
  setBaselineRelations: (projectId: string, id: string, relations: Record<string, BaselineDep[] | null>, version: number) =>
    req<BaselineCard>("PUT", `/api/projects/${enc(projectId)}/baselines/${enc(id)}/relations`, { relations, version }),
  recheckBaseline: (projectId: string, id: string, key: string, token: string, note: string) =>
    req<BaselineCard>("POST", `/api/projects/${enc(projectId)}/baselines/${enc(id)}/recheck`, { key, token, note }),
  verifyBaseline: (projectId: string, id: string, key: string, print: string, note: string) =>
    req<BaselineCard>("POST", `/api/projects/${enc(projectId)}/baselines/${enc(id)}/verify`, { key, print, note }),
  readBaseline: (projectId: string, id: string, fingerprint: string) => req<BaselineCard>("PUT", `/api/projects/${enc(projectId)}/baselines/${enc(id)}/read`, { fingerprint }),
  approveBaseline: (projectId: string, id: string, b: { fingerprint: string; version: number; note: string }) =>
    req<BaselineCard>("POST", `/api/projects/${enc(projectId)}/baselines/${enc(id)}/approve`, b),
  previewBaselineLink: (projectId: string, id: string, b: BaselineLinkBody) =>
    req<BaselineLinkPreview>("POST", `/api/projects/${enc(projectId)}/baselines/${enc(id)}/link/preview`, b),
  applyBaselineLink: (projectId: string, id: string, b: BaselineLinkBody & { print: string; version: number }) =>
    req<BaselineCard>("POST", `/api/projects/${enc(projectId)}/baselines/${enc(id)}/link/apply`, b),
  // Engine 4.16.0: 시험 결과 대조
  labHome: (projectId: string) => load<LabHome>(`/api/projects/${enc(projectId)}/lab`, "plans", "requirements", "access"),
  openLabPlan: (projectId: string, plan: Partial<LabPlanBody>, fromId = "", reason = "") =>
    req<LabPlan>("POST", `/api/projects/${enc(projectId)}/lab/plans`, { plan, from_id: fromId, reason }),
  editLabPlan: (projectId: string, id: string, plan: Partial<LabPlanBody>) => req<LabPlan>("PUT", `/api/projects/${enc(projectId)}/lab/plans/${enc(id)}`, { plan }),
  dropLabPlan: (projectId: string, id: string) => req<{ dropped: string }>("DELETE", `/api/projects/${enc(projectId)}/lab/plans/${enc(id)}`),
  approveLabPlan: (projectId: string, id: string, print: string, note = "") =>
    req<LabPlan>("POST", `/api/projects/${enc(projectId)}/lab/plans/${enc(id)}/approve`, { print, note }),
  uploadLab: (projectId: string, file: File) => sendFile<LabUpload>(`/api/projects/${enc(projectId)}/lab/uploads`, file, file.name),
  previewLab: (projectId: string, planId: string, upload: string) =>
    req<LabPreview>("POST", `/api/projects/${enc(projectId)}/lab/plans/${enc(planId)}/preview`, { upload }),
  runLab: (projectId: string, planId: string, body: { upload: string; layout: string; sample: LabSample; share: string }) =>
    req<LabResult>("POST", `/api/projects/${enc(projectId)}/lab/plans/${enc(planId)}/runs`, body),
  labResult: (projectId: string, id: string) => req<LabResult>("GET", `/api/projects/${enc(projectId)}/lab/results/${enc(id)}`), // 목록의 줄이 먼저 보이고, 답이 없으면 줄의 값만 쓴다
  labFileUrl: (projectId: string, id: string, which: LabFile) => `${API_BASE_URL}/api/projects/${enc(projectId)}/lab/results/${enc(id)}/files/${which}`,
  // Engine 4.22.0 · 구매 품의 · ERP 대응표 · 이카운트 (ERP-01, ADR 076)
  purchaseHome: (projectId: string) => load<PurchaseHome>(`/api/projects/${enc(projectId)}/purchase`, "cases", "boards", "access"),
  purchaseCase: (projectId: string, id: string) => req<PurchaseFull>("GET", `/api/projects/${enc(projectId)}/purchase/${enc(id)}`),
  openPurchase: (projectId: string, body: { board: string; builds: number; purpose?: string; needed_by?: string; title?: string }) =>
    req<PurchaseFull>("POST", `/api/projects/${enc(projectId)}/purchase`, body),
  editPurchase: (projectId: string, id: string, version: number, set: Record<string, unknown>) =>
    req<PurchaseFull>("PATCH", `/api/projects/${enc(projectId)}/purchase/${enc(id)}`, { expected_version: version, set }),
  purchaseTable: (projectId: string, id: string, kind: string, version: number, file: File, opts: { as_of?: string; header?: Record<string, unknown> } = {}) =>
    sendFile<PurchaseFull & { ignored: string[] }>(`/api/projects/${enc(projectId)}/purchase/${enc(id)}/tables/${enc(kind)}?expected_version=${version}`
      + (opts.as_of ? `&as_of=${enc(opts.as_of)}` : "") + (opts.header ? `&header=${enc(JSON.stringify(opts.header))}` : ""), file, file.name),
  purchaseRows: (projectId: string, id: string, kind: string, version: number, rows: Record<string, string>[], header?: Record<string, unknown>) =>
    req<PurchaseFull>("POST", `/api/projects/${enc(projectId)}/purchase/${enc(id)}/rows/${enc(kind)}`, { expected_version: version, rows, header }),
  savePurchaseDraft: (projectId: string, id: string, version: number, print: string) =>
    req<PurchaseFull>("POST", `/api/projects/${enc(projectId)}/purchase/${enc(id)}/draft`, { expected_version: version, print }),
  // 5.0 단위 19: 구매 코드 대조표(print)를 본 그대로 「코드 확인」
  confirmPurchaseCodes: (projectId: string, id: string, version: number, print: string) =>
    req<PurchaseFull>("POST", `/api/projects/${enc(projectId)}/purchase/${enc(id)}/codes`, { expected_version: version, print }),
  linkPurchaseNumber: (projectId: string, id: string, version: number, number: string) =>
    req<PurchaseFull>("POST", `/api/projects/${enc(projectId)}/purchase/${enc(id)}/external`, { expected_version: version, number }),
  purchaseExportUrl: (projectId: string, id: string, fmt: "csv" | "md" | "json") => `${API_BASE_URL}/api/projects/${enc(projectId)}/purchase/${enc(id)}/export?fmt=${fmt}`,
  erpMap: () => load<{ tables: { kind: string; label: string; version: number; rows: Record<string, string>[]; more: number; file_name: string; set_by: string; set_at: string }[]; grade: PurchaseGrade; access: { manage: boolean } }>("/api/erp/map", "tables"),
  putErpMap: (kind: string, version: number, file: File, apply: boolean) =>
    sendFile<{ count?: number; rows: number | Record<string, string>[]; version?: number }>(`/api/erp/map/${enc(kind)}?apply=${apply}&expected_version=${version}`, file, file.name),
  ecountState: () => req<EcountState>("GET", "/api/erp/ecount"),
  ecountCheck: () => req<EcountState>("POST", "/api/erp/ecount/check"),
  ecountSync: (projectId: string, id: string, version: number) =>
    req<PurchaseFull>("POST", `/api/projects/${enc(projectId)}/purchase/${enc(id)}/ecount/sync`, { expected_version: version }),
  ecountItems: (projectId: string, id: string) =>
    req<{ lines: { key: string; name: string; mpn: string; candidates: { erp_code: string; erp_name: string; spec: string; unit: string }[] }[]; count: number }>("GET", `/api/projects/${enc(projectId)}/purchase/${enc(id)}/ecount/items`),
  linkErpItems: (version: number, links: { mpn: string; manufacturer: string; erp_code: string }[]) =>
    req<{ version: number; rows: number }>("POST", "/api/erp/map/item/link", { expected_version: version, links }),
  ecountPreview: (projectId: string, id: string, ioDate: string) =>
    req<EcountPreview>("GET", `/api/projects/${enc(projectId)}/purchase/${enc(id)}/ecount/purchase?io_date=${enc(ioDate)}`),
  ecountRegister: (projectId: string, id: string, print: string, ioDate: string) =>
    req<PurchaseFull>("POST", `/api/projects/${enc(projectId)}/purchase/${enc(id)}/ecount/purchase`, { print, io_date: ioDate }),
  ecountResolve: (projectId: string, id: string, job: string, registered: boolean, slipNo: string) =>
    req<PurchaseFull>("POST", `/api/projects/${enc(projectId)}/purchase/${enc(id)}/ecount/jobs/${enc(job)}/resolve`, { registered, slip_no: slipNo }),
  // Engine 4.17.0: AI 요청 관측
  aiObserve: (projectId: string) => load<AiObserveHome>(`/api/projects/${enc(projectId)}/ai-observe`, "cases", "recent", "routes", "access"),
  runAiCompare: (projectId: string, message: string, label = "") => req<AiRequest>("POST", `/api/projects/${enc(projectId)}/ai-observe/runs`, { message, label }),
  judgeAiRun: (projectId: string, id: string, verdict: "" | "pass" | "fail", note = "") =>
    req<AiRequest>("POST", `/api/projects/${enc(projectId)}/ai-observe/${enc(id)}/verdict`, { verdict, note }),
  // 4.63.0: 보드 기록
  flashHome: (projectId: string) => load<FlashHome>(`/api/projects/${enc(projectId)}/fw/flash`, "boards", "hexes", "jobs", "pcs"),
  setFlashBoard: (projectId: string, body: { board: string; rev: string; keep: FlashKeep[] }) => req("PUT", `/api/projects/${enc(projectId)}/fw/flash/boards`, body),
  uploadFlashHex: async (projectId: string, file: File, board: string) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("board", board);
    const headers: Record<string, string> = {};
    if (devRole()) headers["X-Dev-Role"] = devRole();
    const res = await fetch(`${API_BASE_URL}/api/projects/${enc(projectId)}/fw/flash/hex`, { method: "POST", credentials: "same-origin", headers, body: fd });
    if (!res.ok) {
      const raw = await res.text();
      let msg = raw;
      try { msg = JSON.parse(raw).detail || raw; } catch { /* 글 그대로 */ }
      throw new Error(msg || `올리기 실패 (${res.status})`);
    }
    return res.json() as Promise<{ id: string; duplicate: boolean }>;
  },
  decideFlashHex: (projectId: string, id: string, approve: boolean, note = "") => req("POST", `/api/projects/${enc(projectId)}/fw/flash/hex/${enc(id)}/decision`, { approve, note }),
  flashHexUrl: (projectId: string, id: string) => `${API_BASE_URL}/api/projects/${enc(projectId)}/fw/flash/hex/${enc(id)}/file`,
  requestFlash: (projectId: string, body: { hex_id?: string; restore_of?: string; device_id: string }) =>
    req<{ id: string; reused: boolean }>("POST", `/api/projects/${enc(projectId)}/fw/flash/jobs`, body),
  flashJob: (projectId: string, id: string, act: "cancel" | "behavior" | "close" | "release", body: Record<string, unknown> = {}) =>
    req("POST", `/api/projects/${enc(projectId)}/fw/flash/jobs/${enc(id)}/${act}`, body),
  switchFlash: (enabled: boolean) => req("PUT", "/api/admin/fw-flash", { enabled }),
  allowFlashPc: (deviceId: string, allowed: boolean) => req("PUT", `/api/admin/fw-flash/pcs/${enc(deviceId)}`, { allowed }),
  // 4.22.0: 설계함
  designBox: (projectId: string) => load<DesignBoxData>(`/api/projects/${enc(projectId)}/design-box`, "files", "pairs", "rules"),
  uploadDesignFile: async (projectId: string, file: File, kind: string, board: string, revision: string) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("kind", kind);
    fd.append("board", board);
    fd.append("revision", revision);
    const headers: Record<string, string> = {};
    if (devRole()) headers["X-Dev-Role"] = devRole();
    const res = await fetch(`${API_BASE_URL}/api/projects/${enc(projectId)}/design-box/files`, { method: "POST", credentials: "same-origin", headers, body: fd });
    if (!res.ok) {
      const raw = await res.text();
      let msg = raw;
      try { msg = JSON.parse(raw).detail || raw; } catch { /* 글 그대로 */ }
      throw new Error(res.status === 413 ? "파일이 너무 큽니다 (25MB 이하)." : msg || `올리기 실패 (${res.status})`);
    }
    return res.json() as Promise<{ file: DesignFile; pair: DesignPairDetail | null }>;
  },
  designRawUrl: (projectId: string, fileId: string) => `${API_BASE_URL}/api/projects/${enc(projectId)}/design-box/files/${enc(fileId)}/raw`,
  setDesignUnits: (projectId: string, fileId: string, units: string) =>
    req<{ file: DesignFile }>("PUT", `/api/projects/${enc(projectId)}/design-box/files/${enc(fileId)}/units`, { units }),
  setDesignRules: (projectId: string, board: string, rules: Partial<DesignRules>) =>
    req<{ board: string; rules: DesignRules; set_by: string; set_at: string }>("PUT", `/api/projects/${enc(projectId)}/design-box/rules`, { board, ...rules }),
  designPair: (projectId: string, pairId: string) => load<DesignPairDetail>(`/api/projects/${enc(projectId)}/design-box/pairs/${enc(pairId)}`, "pair", "result", "comments", "reviews"),
  makeDesignPair: (projectId: string, pcbId: string, mechId: string) =>
    req<DesignPairDetail>("POST", `/api/projects/${enc(projectId)}/design-box/pairs`, { pcb_id: pcbId, mech_id: mechId }),
  setDesignAlignment: (projectId: string, pairId: string, choice: DesignAlignCandidate | null) =>
    req<DesignPairDetail>("PUT", `/api/projects/${enc(projectId)}/design-box/pairs/${enc(pairId)}/alignment`, { choice }),
  addDesignComment: (projectId: string, pairId: string, body: { body: string; x?: number; y?: number; item_id?: string; request_id: string }) =>
    req<{ comments: DesignComment[] }>("POST", `/api/projects/${enc(projectId)}/design-box/pairs/${enc(pairId)}/comments`, body),
  reviewDesignPair: (projectId: string, pairId: string, pcbSha: string, mechSha: string, verdict: "checked" | "needs_change") =>
    req<{ reviews: DesignPairDetail["reviews"] }>("POST", `/api/projects/${enc(projectId)}/design-box/pairs/${enc(pairId)}/review`,
      { pcb_sha: pcbSha, mech_sha: mechSha, verdict }),
  shareDesignView: (projectId: string, pairId: string, state: DesignViewState) =>
    req<{ token: string; path: string }>("POST", `/api/projects/${enc(projectId)}/design-box/views`, { pair_id: pairId, state }),
  designRoles: (projectId: string, fileId: string) => load<DesignRoles>(`/api/projects/${enc(projectId)}/design-box/files/${enc(fileId)}/roles`, "layers", "confirmed", "choices"),
  setDesignRoles: (projectId: string, fileId: string, roles: Record<string, string>) =>
    req<DesignRoles>("PUT", `/api/projects/${enc(projectId)}/design-box/files/${enc(fileId)}/roles`, { roles }),
  pinDesignItem: (projectId: string, pairId: string, body: { item_key: string; note?: string; request_id: string }) =>
    req<{ pins: DesignPin[] }>("POST", `/api/projects/${enc(projectId)}/design-box/pairs/${enc(pairId)}/pins`, body),
  checkDesignPin: (projectId: string, pairId: string, pinId: string) =>
    req<{ pins: DesignPin[] }>("POST", `/api/projects/${enc(projectId)}/design-box/pairs/${enc(pairId)}/pins/${enc(pinId)}/check`, {}),
  designView: (token: string) =>
    req<{ project_id: string; pair_id: string; file_id: string; state: DesignViewState; created_by: string; created_at: string }>("GET", `/api/design-box/views/${enc(token)}`),
  revisionDiff: (projectId: string, artifactId: string, base = "") =>
    req<RevisionDiff>("GET", `/api/projects/${enc(projectId)}/artifacts/${enc(artifactId)}/changes?base=${enc(base)}`),
  markRevisionRead: (projectId: string, artifactId: string, base: string, key: string, read: boolean) =>
    req<{ read_keys: string[] }>("PUT", `/api/projects/${enc(projectId)}/artifacts/${enc(artifactId)}/changes/${enc(key)}/read`, { base, read }),
  artifacts: (projectId: string) => load<ArtifactBundle>(`/api/projects/${enc(projectId)}/artifacts`, "artifacts", "files", "slides"),
  approve: (projectId: string) =>
    req<{ status: string; slack_notified: boolean; slack_delivery?: SlackDelivery }>("POST", `/api/projects/${enc(projectId)}/gate/approve`),
  revise: (projectId: string, feedback: string) =>
    req<{ status: string; slack_delivery?: SlackDelivery }>("POST", `/api/projects/${enc(projectId)}/gate/revise`, { feedback }),
  // 1.21: base = 편집을 시작할 때 읽은 헌장. 같은 항목을 다른 사람이 먼저 바꾸면 409 (detail.conflicts)
  putCharter: (projectId: string, charter: Partial<Charter>, base?: Charter) =>
    req<{ charter: Charter; changed: Record<string, any>; saved?: boolean; slack_notified: boolean; slack_delivery?: SlackDelivery }>(
      "PUT", `/api/projects/${enc(projectId)}/charter`, base ? { ...charter, base } : charter),
  notifications: (projectId: string, status = "") =>
    req<{ items: SlackDelivery[] }>("GET", `/api/projects/${enc(projectId)}/notifications${status ? `?status=${enc(status)}` : ""}`),
  retryNotification: (id: string) => req<SlackDelivery>("POST", `/api/notifications/${enc(id)}/retry`),
  decideEvidenceRevision: (id: string, decision: "correction" | "separate") =>
    req<{ id: string; status: string }>("POST", `/api/evidences/revisions/${enc(id)}`, { decision }),
  ragDocs: () => load<RagDoc[]>(`/api/rag/documents?${testQ()}`),
  ragDelete: (d: RagDoc) =>
    req("DELETE", `/api/rag/documents/${enc(d.source_file)}?tier=${enc(d.tier)}&project_id=${enc(d.project_id)}`),
  rules: () => load<Rule[]>("/api/rules"),
  addRule: (domain: string, rule_text: string, source_project_id = "") =>
    req<Rule>("POST", "/api/rules", { domain, rule_text, source_project_id }),
  approveRule: (id: string) => req<Rule>("POST", `/api/rules/${enc(id)}/approve`),
  rejectRule: (id: string) => req<Rule>("POST", `/api/rules/${enc(id)}/reject`),
  costs: (days = 30) => req<Costs>("GET", `/api/telemetry/costs?days=${days}`),
  // ---- v0.6
  authMe: () => req<AuthMe>("GET", "/api/auth/me"),
  flow: (projectId: string) => load<Flow>(`/api/projects/${enc(projectId)}/flow`, "stages"),
  teamPulse: (days = 7) => req<TeamPulse>("GET", `/api/team-pulse?days=${days}`),
  milestones: (projectId = "", includeDone = false) =>
    load<Milestones>(`/api/milestones?project_id=${enc(projectId)}&include_done=${includeDone}`, "meetings", "milestones"),
  createItem: (body: Partial<MMItem> & { item_type: string; title: string }) => req<MMItem>("POST", "/api/milestones", body),
  updateItem: (id: string, body: Partial<MMItem>) => req<MMItem>("PATCH", `/api/milestones/${enc(id)}`, body),
  deleteItem: (id: string) => req("DELETE", `/api/milestones/${enc(id)}`),
  library: (projectId = "", group = "") => load<Library>(`/api/library?project_id=${enc(projectId)}&group=${enc(group)}`, "items", "groups", "counts"),
  setArtifactMeta: (id: string, body: { sub_category?: string; visibility?: string }) =>
    req<{ artifact_id: string; sub_category: string; visibility: string }>("PATCH", `/api/artifacts/${enc(id)}/meta`, body),
  createShare: (artifact_ids: string[], share_title: string, expire_days = 7, include_summary = true) =>
    req<ShareResult>("POST", "/api/artifacts/share", { artifact_ids, share_title, expire_days, include_summary }),
  shares: () => load<ShareRow[]>("/api/artifacts/shares"),
  claims: (projectId: string, artifactId: string) => load<{ claims: Claim[] }>(`/api/projects/${enc(projectId)}/artifacts/${enc(artifactId)}/claims`, "claims"),
  revokeShare: (token: string) => req("DELETE", `/api/artifacts/shares/${enc(token)}`),
  ragStats: (sync = true) => load<RagStats>(`/api/admin/rag/stats?sync=${sync}&${testQ()}`, "cells", "tiers", "total"),
  ragCatalog: (tier = "", category = "", status = "") =>
    load<RagCatalogDoc[]>(`/api/admin/rag/documents?tier=${enc(tier)}&category=${enc(category)}&status=${enc(status)}&${testQ()}`),
  ragChunks: (docId: string) => load<RagChunk[]>(`/api/admin/rag/documents/${enc(docId)}/chunks`),
  ragUpdateChunk: (docId: string, chunkId: string, text: string) =>
    req("PUT", `/api/admin/rag/documents/${enc(docId)}/chunks/${enc(chunkId)}`, { corrected_text: text }),
  ragAction: (docId: string, action: "quarantine" | "restore" | "delete_permanent") =>
    req<any>("POST", `/api/admin/rag/documents/${enc(docId)}/action`, { action }),
  ragCategory: (docId: string, category: string) =>
    req("PUT", `/api/admin/rag/documents/${enc(docId)}/category`, { category }),
  permissions: () => load<{ roles: Record<string, Record<string, boolean>>; labels: Record<string, string>; locked: string[][]; saved_path: string }>("/api/admin/permissions", "roles", "labels", "locked"),
  putPermissions: (changes: Record<string, Record<string, boolean>>) =>
    req<{ roles: Record<string, Record<string, boolean>> }>("PUT", "/api/admin/permissions", changes),
  providerOverview: () => req<ProviderOverview>("GET", "/api/admin/providers"),
  vaultList: () => load<{ categories: VaultCategory[]; total: number }>("/api/admin/reference-vault", "categories"),
  vaultItem: (vaultId: string) => req<VaultItem>("GET", `/api/admin/reference-vault/${enc(vaultId)}`),
  vaultSetVisibility: (vaultId: string, visibility: "lead_only" | "team_readonly") =>
    req<VaultItem>("PUT", `/api/admin/reference-vault/${enc(vaultId)}/visibility`, { visibility }),
  vaultRevoke: (vaultId: string) =>
    req<{ vault_id: string; revoked: boolean; gate_seconds: number }>("DELETE", `/api/admin/reference-vault/${enc(vaultId)}`),
  vaultDownloadUrl: (vaultId: string) => `${API_BASE_URL}/api/admin/reference-vault/${enc(vaultId)}/download`,
  vaultUpload: async (category: string, file: File, title: string, notes: string, vaultId = "") => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("category", category);
    fd.append("title", title);
    fd.append("notes", notes);
    if (vaultId) fd.append("vault_id", vaultId);
    const headers: Record<string, string> = {};
    if (devRole()) headers["X-Dev-Role"] = devRole();
    const res = await fetch(`${API_BASE_URL}/api/admin/reference-vault/upload`, { method: "POST", credentials: "same-origin", headers, body: fd });
    if (!res.ok) {
      const raw = await res.text();
      let msg = raw;
      try {
        const d = JSON.parse(raw).detail;
        msg = typeof d === "string" ? d : (d?.message || raw);
      } catch { /* 글 그대로 */ }
      throw new Error(res.status === 413 ? "파일이 너무 큽니다 (200MB 이하)." : msg || `업로드 실패 (${res.status})`);
    }
    return res.json() as Promise<VaultItem>;
  },
  setSubscription: (email: string, provider: HostedEngine | LocalProvider, allowed: boolean, install?: boolean) =>
    req("PUT", "/api/admin/providers/" + enc(email) + "/" + provider, { allowed, install }),
  signup: () => req("POST", "/api/auth/signup", {}),
  setApproval: (required: boolean) => req("PUT", "/api/admin/approval", { required }),
  approveSignup: (email: string) => req("POST", `/api/admin/users/${enc(email)}/approve`, {}),
  rejectSignup: (email: string) => req("POST", `/api/admin/users/${enc(email)}/reject`, {}),
  users: () => load<{ approval_required: boolean; users: AdminUser[]; roles: string[]; lead_emails: string[]; default_role: string }>("/api/admin/users", "users", "roles"),
  putUser: (email: string, body: Partial<AdminUser>) => req<AdminUser>("PUT", `/api/admin/users/${enc(email)}`, body),
  deleteUser: (email: string) => req("DELETE", `/api/admin/users/${enc(email)}`),
  setPrivate: (projectId: string, is_private: boolean) =>
    req("PUT", `/api/admin/projects/${enc(projectId)}/private`, { is_private }),
  // v0.7
  tracks: () => load<TrackInfo[]>("/api/tracks"),
  brief: (projectId: string) => load<BriefInfo>(`/api/projects/${enc(projectId)}/brief`, "project_name", "lifecycle_stage"),
  regenerateBrief: (projectId: string) => req("POST", `/api/projects/${enc(projectId)}/brief/regenerate`),
  renameProject: (projectId: string, name: string) => req<{ ok: boolean; project_name: string }>("PUT", `/api/projects/${enc(projectId)}/name`, { name }),
  promote: (projectId: string, track_type: string) =>
    req<{ status: string; thread_id: string }>("POST", `/api/projects/${enc(projectId)}/promote`, { track_type, run_research: true }),
  setTrack: (projectId: string, track_type: string) => req("PUT", `/api/projects/${enc(projectId)}/track`, { track_type }),
  setLifecycle: (projectId: string, lifecycle_stage: string) =>
    req("PUT", `/api/projects/${enc(projectId)}/lifecycle`, { lifecycle_stage }),
  evidences: (q: { project_id?: string; grade?: string; source_type?: string; q?: string; verified_only?: boolean; limit?: number }) => {
    const p = new URLSearchParams();
    Object.entries(q).forEach(([k, v]) => { if (v !== undefined && v !== "" && v !== false) p.set(k, String(v)); });
    return load<EvidenceList>(`/api/evidences?${p.toString()}`, "items", "summary");
  },
  improvements: (status = "proposed", bucket = "") =>
    load<{ items: Improvement[]; counts: Record<string, number> }>(`/api/admin/improvements?status=${enc(status)}&bucket=${enc(bucket)}`, "items", "counts"),
  approveImprovement: (id: string, edits: Record<string, any> = {}) =>
    req<{ applied: string[]; message: string }>("POST", `/api/admin/improvements/${enc(id)}/approve`, edits),
  dismissImprovement: (id: string) => req("POST", `/api/admin/improvements/${enc(id)}/dismiss`),
  improveKpis: (days = 30) => load<ImproveKpis>(`/api/admin/improvements/kpis?days=${days}`, "evidence", "pending"),
  goldenCases: () => load<GoldenCase[]>("/api/admin/golden-cases"),
  addGolden: (projectId: string, key_lessons: string) => req<GoldenCase>("POST", `/api/projects/${enc(projectId)}/golden`, { key_lessons }),
  deleteGolden: (id: string) => req("DELETE", `/api/admin/golden-cases/${enc(id)}`),
  // v0.8
  segments: () => load<ProjectSegments[]>(`/api/overview/segments?${testQ()}`),
  agentTelemetry: (hours = 24) => load<AgentTelemetry>(`/api/agents/telemetry?hours=${hours}&${testQ()}`, "agents", "running"),
  pendingActions: () => load<PendingAction[]>(`/api/pending-actions?${testQ()}`),
  pulse: (days = 7, source = "") => req<Pulse8>("GET", `/api/team-pulse?days=${days}${source ? `&source=${enc(source)}` : ""}`),
  member: (key: string) => load<MemberDetail>(`/api/team/members/${enc(key)}`, "timeline", "byok_providers"),
  myLLM: () => load<MyLLM>("/api/me/llm", "credentials", "providers", "team_models"),
  putLLM: (body: { provider: string; api_key?: string; preferred_model?: string; is_active?: boolean }) =>
    req<Credential>("PUT", "/api/me/llm", body),
  deleteLLM: (provider: string) => req("DELETE", `/api/me/llm/${enc(provider)}`),
  testLLM: (provider: string) => req<{ ok: boolean; message: string; model: string }>("POST", `/api/me/llm/${enc(provider)}/test`),
  myMCP: () => load<MyMCP>("/api/me/mcp", "tokens", "snippets", "tools"),
  issueToken: (label: string) => req<McpToken & { token: string; snippets: Snippet[]; url: string }>("POST", "/api/me/mcp/tokens", { label }),
  revokeToken: (id: string) => req("DELETE", `/api/me/mcp/tokens/${enc(id)}`),
  contextPack: (projectId: string) => req<{ markdown: string }>("GET", `/api/projects/${enc(projectId)}/context-pack`),
  externalCommit: (projectId: string, body: { stage: string; title: string; content_md: string; post_to_slack: boolean; client?: string }) =>
    req<{ artifact_id: string; artifact_type: string; version: number; slack: boolean }>("POST", `/api/projects/${enc(projectId)}/external-commit`, body),
  // v0.85
  bottlenecks: (projectId = "", status: "open" | "resolved" | "all" = "open") =>
    load<BnList>(`/api/bottlenecks?project_id=${enc(projectId)}&status=${status}`, "items", "summary"),
  parseBottleneck: (text: string) => req<BnParsed>("POST", "/api/bottlenecks/parse", { text }),
  createBottleneck: (body: Partial<Bottleneck>) => req<Bottleneck>("POST", "/api/bottlenecks", body),
  updateBottleneck: (id: string, body: Partial<Bottleneck>) => req<Bottleneck>("PATCH", `/api/bottlenecks/${enc(id)}`, body),
  resolveBottleneck: (id: string, note: string) => req<Bottleneck>("POST", `/api/bottlenecks/${enc(id)}/resolve`, { feedback: note }),
  deleteBottleneck: (id: string) => req("DELETE", `/api/bottlenecks/${enc(id)}`),
  calendar: (start: string, end: string, layers: string[], projectId = "") =>
    load<CalFeed>(`/api/calendar/events?start=${enc(start)}&end=${enc(end)}&layers=${enc(layers.join(","))}&project_id=${enc(projectId)}`, "events", "summary"),
  goldenPublic: () => load<{ items: GoldenCase[]; can_manage: boolean }>("/api/golden-cases", "items"),
  editRule: (id: string, body: { domain?: string; rule_text?: string }) => req<Rule>("PUT", `/api/rules/${enc(id)}`, body),
  deleteRule: (id: string) => req("DELETE", `/api/rules/${enc(id)}`),
  routeConnect: (device: string, automatic = true) => req<{ ok: boolean }>("PUT", "/api/me/connect/route?device=" + encodeURIComponent(device) + "&ax_consent=" + automatic, {}),
  askConnect: (device: string, prompt: string, provider: string) => req<{ id: string }>("POST", "/api/me/connect/devices/" + device + "/jobs", { prompt, provider }),
  clearConnect: (device: string, job: string) => req("DELETE", "/api/me/connect/devices/" + device + "/jobs/" + job),
  connectStatus: () => load<ConnectStatus>("/api/me/connect", "devices"),
  connectQueue: () => load<ConnectQueue>("/api/me/connect/queue", "items"),
  cancelQueued: (id: string) => req("DELETE", "/api/me/connect/queue/" + encodeURIComponent(id)),
  teamEngine: (wait = "") => req<{ ok: boolean; team: ConnectQueue["team"] }>("POST", "/api/me/connect/team-engine" + (wait ? "?wait=" + encodeURIComponent(wait) : ""), {}),
  teamEngineOff: () => req<{ ok: boolean; team: ConnectQueue["team"] }>("DELETE", "/api/me/connect/team-engine"),
  pairDevice: () => req<{ code: string; expires_in: number }>("POST", "/api/me/connect/pair", {}),
  cancelPair: () => req<{ ok: boolean }>("DELETE", "/api/me/connect/pair"),
  installAllProviders: (device: string) =>
    req<{ id: string; providers: LocalProvider[] }>("POST", "/api/me/connect/devices/" + enc(device) + "/install-all", {}),
  installProvider: (device: string, provider: LocalProvider, remote = false) =>
    req<{id:string}>("POST", "/api/me/connect/devices/" + enc(device) + "/install?remote=" + remote, {provider}),
  providerApproval: (device: string, provider: LocalProvider, ask: boolean) =>
    req<{ask:boolean}>("PUT", "/api/me/connect/devices/" + enc(device) + "/approval?ask=" + ask, {provider}),
  connectAccount: (device: string, provider: LocalProvider, action: "login" | "status", remote = false) =>
    req<{ id: string }>("POST", "/api/me/connect/devices/" + enc(device) + "/account", { provider, action, remote, ax_consent: action === "login" }),
  claudeLoginCode: (device: string, job: string, code: string) =>
    req<{ ok: boolean }>("POST", "/api/me/connect/devices/" + enc(device) + "/login-code", { job, code }),
  setPriority: (provider: LocalProvider, order?: LocalProvider[]) => req<string[]>("PUT", "/api/me/connect/priority", {provider, order}),
  startDesign: (id: string, message: string) => startOnce<Accepted>("design", id, message, "POST", `/api/projects/${enc(id)}/design`, {message}),
  setConnectModel: (provider: LocalProvider, model: string, effort: string) =>
    req<ModelPref>("PUT", "/api/me/connect/models", { provider, model, effort }),
  teamPeople: () => load<{ people: Person[] }>("/api/team/people", "people"),
  setProjectOwner: (projectId: string, owner_email: string) => req<{ ok: boolean }>("PUT", `/api/projects/${enc(projectId)}/owner`, { owner_email }),
  checkConnect: (device: string, provider: LocalProvider) => req<{ id: string }>("POST", "/api/me/connect/devices/" + enc(device) + "/check", { provider }),
  forgetDevice: (id: string) => req<{ ok: boolean }>("DELETE", "/api/me/connect/devices/" + enc(id)),
  myWorker: () => load<MyWorker>("/api/me/worker", "tokens"),
  aiConnection: () => load<AiConnection>("/api/me/ai-connection", "profiles"),
  aiAuthStart: (engine: HostedEngine) => req<AiAuthSession>("POST", "/api/me/ai-auth/start", { engine }),
  aiAuthSession: (id: string) => req<AiAuthSession>("GET", `/api/me/ai-auth/sessions/${encodeURIComponent(id)}`),
  aiAuthSubmit: (id: string, code: string) => req<AiAuthSession>("POST", `/api/me/ai-auth/sessions/${encodeURIComponent(id)}/submit-code`, { code }),
  aiAuthCancel: (id: string) => req<AiAuthSession>("DELETE", `/api/me/ai-auth/sessions/${encodeURIComponent(id)}`),
  aiAuthTest: (engine: HostedEngine) => req<{ ok: boolean; engine: string; status: string; message: string }>("POST", `/api/me/ai-auth/${engine}/test`),
  aiAuthDisconnect: (engine: HostedEngine) => req<{ ok: boolean; engine: string; status: string }>("DELETE", `/api/me/ai-auth/${engine}`),
  putWorker: (body: { preferred_engine?: string; enabled?: boolean }) => req<MyWorker>("PUT", "/api/me/worker", body),
  issueWorkerToken: (label: string) => req<McpToken & { token: string; command: string; server_url: string }>("POST", "/api/me/worker/token", { label }),
  // v0.91 모바일 빠른 입력
  addNote: (projectId: string, text: string) => req<{ ok: boolean; slack: boolean }>("POST", `/api/projects/${enc(projectId)}/notes`, { text }),
  slideFeedback: (projectId: string, slideNo: number, text: string, ident: { artifact_id?: string; slide_title?: string } = {}) =>
    req<{ ok: boolean; slide_no: number; slack: boolean; stale?: boolean; suggested_slide_no?: number | null; target_missing?: boolean }>(
      "POST", `/api/projects/${enc(projectId)}/slides/${slideNo}/feedback`, { text, ...ident }),
  newIdea: (name: string, note = "") => req<{ project_id: string }>("POST", "/api/ideas", { name, note }),
  // 3.1.0 합의형 과제 계획 · GPS
  plan: (projectId: string) => load<PlanResponse>(`/api/projects/${enc(projectId)}/plan`, "can_edit"),
  planRevision: (projectId: string, version: number) =>
    load<{ version: number; locked_by: string; locked_at: string; plan: Partial<ProjectPlan> & { stages: PlanStageInput[] } }>(
      `/api/projects/${enc(projectId)}/plan/revisions/${version}`, "plan"),
  kickoff: (body: KickoffBody) => req<{ project_id: string; project_name: string; plan: ProjectPlan }>("POST", "/api/projects/kickoff", body),
  planDraft: (projectId: string, body: { purpose?: string; references?: string; target_date?: string },
    onEvent: (e: PlanDraftEvent) => void, signal?: AbortSignal) =>
    ssePost(`/api/projects/${enc(projectId)}/plan/draft`, body, onEvent as (e: { event: string; data: any }) => void, signal),
  planConvert: (projectId: string, body: { deliverable_kind?: DeliverableKind; final_deliverable?: string } = {}) =>
    req<PlanResponse>("POST", `/api/projects/${enc(projectId)}/plan/convert`, body),
  planUpdate: (projectId: string, body: { deliverable_kind?: DeliverableKind; final_deliverable?: string; definition_of_done?: string; summary?: string; base?: string; base_values?: Record<string, any> }) =>
    req<PlanResponse>("PUT", `/api/projects/${enc(projectId)}/plan`, body),
  planAddStage: (projectId: string, body: PlanStageInput & { after_seq?: number; base?: string }) =>
    req<PlanResponse>("POST", `/api/projects/${enc(projectId)}/plan/stages`, body),
  planUpdateStage: (projectId: string, stageId: string, body: PlanStageInput & { base?: string; base_values?: Record<string, any> }) =>
    req<PlanResponse>("PUT", `/api/projects/${enc(projectId)}/plan/stages/${enc(stageId)}`, body),
  planDeleteStage: (projectId: string, stageId: string, base = "") =>
    req<PlanResponse>("DELETE", `/api/projects/${enc(projectId)}/plan/stages/${enc(stageId)}?base=${enc(base)}`),
  planMoveStage: (projectId: string, stageId: string, direction: "up" | "down", base = "") =>
    req<PlanResponse>("POST", `/api/projects/${enc(projectId)}/plan/stages/${enc(stageId)}/move`, { direction, base }),
  planProgress: (projectId: string, stageId: string, status: PlanStageStatus) =>
    req<PlanResponse>("POST", `/api/projects/${enc(projectId)}/plan/stages/${enc(stageId)}/progress`, { status }),
  planHandoff: (projectId: string) => req<PlanResponse>("POST", `/api/projects/${enc(projectId)}/plan/handoff`),
  planComment: (projectId: string, body: string, stageId = "", parentId = "") =>
    req<PlanResponse>("POST", `/api/projects/${enc(projectId)}/plan/comments`, { body, stage_id: stageId, parent_id: parentId }),
  // design-lint-disable-next-line L12: 계획 의견 반응 이모지(대화 관습, 아이콘 아님)
  planReactComment: (projectId: string, commentId: string, emoji: "👀" | "✅" | "👍") =>
    req<PlanResponse>("POST", `/api/projects/${enc(projectId)}/plan/comments/${enc(commentId)}/react`, { emoji }),
  planResolveComment: (projectId: string, commentId: string, resolved = true) =>
    req<PlanResponse>("POST", `/api/projects/${enc(projectId)}/plan/comments/${enc(commentId)}/resolve`, { resolved }),
  planAiRevise: (projectId: string, instruction = "") =>
    req<PlanResponse & { resolved: number; summary: string }>("POST", `/api/projects/${enc(projectId)}/plan/ai-revise`, { instruction }),
  // 3.5.0: 백그라운드 재정리 (내 PC AI 는 몇 분 걸릴 수 있음) — 끝나면 plan_ai · plan 이벤트로 화면이 바뀐다
  planAiReviseBg: (projectId: string, instruction = "") =>
    req<PlanResponse & { job_id: string }>("POST", `/api/projects/${enc(projectId)}/plan/ai-revise`, { instruction, background: true }),
  planLock: (projectId: string, base = "") => req<PlanResponse>("POST", `/api/projects/${enc(projectId)}/plan/lock`, { base }),
  myPlanStages: () => req<{ stages: MyPlanStage[] }>("GET", "/api/me/plan-stages"),
  // 3.2.0 내 업무 데스크 · 내 백그라운드 AI 작업함
  morningDesk: () => load<MorningDesk>("/api/me/morning-desk", "focus", "commands", "projects", "jobs"),
  weeklyDraft: () => load<WeeklyDraftView>("/api/weekly/me/draft", "items"),
  weeklyDraftEdit: (week: string, item_id: string, field: "result" | "plan", text: string, version?: number) =>
    req<WeeklyDraftView>("PATCH", "/api/weekly/me/draft", { week, item_id, [field]: text, version }),
  weeklyAnswer: (week: string, item_id: string, choice: string) =>
    req<WeeklyDraftView>("POST", "/api/weekly/me/draft/answer", { week, item_id, choice }),
  weeklyGenerate: (week: string) => req<{ ai: WeeklyDraftView["ai"] }>("POST", "/api/weekly/me/draft/generate", { week }),
  weeklyRevise: (week: string, item_id: string, field: "result" | "plan", instruction: string) =>
    req<{ revision: { state: string } }>("POST", "/api/weekly/me/draft/revise", { week, item_id, field, instruction }),
  weeklyProposal: (week: string, item_id: string, accept: boolean) =>
    req<WeeklyDraftView>("POST", "/api/weekly/me/draft/proposal", { week, item_id, accept }),
  // Engine 4.18.0 · 팀장 「주간보고 취합」 (WR-01)
  weeklyCheck: (week: string, item_id: string) =>
    req<WeeklyCheck>("GET", `/api/weekly/me/check?week=${enc(week)}&item_id=${enc(item_id)}`),
  weeklySplit: (week: string, item_id: string, lines: string[], version: number) =>
    req<WeeklyDraftView>("POST", "/api/weekly/me/draft/split", { week, item_id, lines, version }),
  weeklyBoard: (week = "") => req<WeeklyBoard>("GET", `/api/admin/weekly/board${week ? `?week=${enc(week)}` : ""}`),
  weeklyTrial: (item_id: string) => req<WeeklyTrial>("POST", "/api/admin/weekly/template/trial", { item_id }),
  weeklyTrialUrl: () => `${API_BASE_URL}/api/admin/weekly/template/trial`,
  weeklyMakeDraft: (week: string) => req<{ week: string; version: number; filename: string; created_at: string }>("POST", "/api/admin/weekly/draft", { week }),
  weeklyDraftUrl: (week: string) => `${API_BASE_URL}/api/admin/weekly/draft?week=${enc(week)}`,
  weeklyLock: (week: string, locked: boolean) => req<{ locked: boolean }>("PUT", "/api/admin/weekly/lock", { week, locked }),
  weeklyLinkItem: (item_id: string, project_ids: string[]) => req<{ item: unknown }>("PUT", `/api/admin/weekly/items/${enc(item_id)}`, { project_ids }),
  weeklySubmitDraft: (week: string, versions: Record<string, number>) =>
    req<{ week: string; entries: unknown[] }>("PUT", "/api/weekly/me", { week, from_draft: true, versions }),
  myJobs: (limit = 20) => load<{ jobs: BackgroundJob[]; running: number }>(`/api/me/jobs?limit=${limit}`, "jobs"),
  promoteDraft: (projectId: string) => req<PromoteDraft>("GET", `/api/projects/${enc(projectId)}/promote-draft`),
  generateDraft: (projectId: string) => req<PromoteDraft>("POST", `/api/projects/${enc(projectId)}/promote-draft`),
  // Platform 1.7.0
  uiPrefs: () => load<UiPrefs>("/api/me/ui-prefs", "agents"),
  putUiPrefs: (body: Omit<UiPrefs, "updated_at">) => req<UiPrefs>("PUT", "/api/me/ui-prefs", body),
  annual: (year: number) => load<AnnualPlan>(`/api/calendar/annual?year=${year}&${testQ()}`, "rows", "summary"),
  recentEvents: (limit = 60) => load<ExecEvent[]>(`/api/events?limit=${limit}`),
  recentResults: (limit = 20) => load<{ items: RecentResult[] }>(`/api/me/recent-results?limit=${limit}`, "items"),
  uploadPhoto: (projectId: string, body: { name: string; data_url: string; caption: string; client_request_id?: string }) =>
    req<{ ok: boolean; stored_name: string; slack: boolean; duplicate?: boolean }>("POST", `/api/projects/${enc(projectId)}/photos`, body),
  ideaRoom: (projectId: string) => load<IdeaRoom>(`/api/projects/${enc(projectId)}/idea`, "notes", "drafts", "my_llm"),
  addIdeaNote: (projectId: string, body: { text: string; files: { name: string; data_url: string }[] }) =>
    req<{ ok: boolean; id: number; digesting: boolean }>("POST", `/api/projects/${enc(projectId)}/idea/notes`, body),
  digestIdeaNote: (projectId: string, id: number) => req("POST", `/api/projects/${enc(projectId)}/idea/notes/${id}/digest`),
  deleteIdeaNote: (projectId: string, id: number) => req("DELETE", `/api/projects/${enc(projectId)}/idea/notes/${id}`),
  ideaDraft: (projectId: string, feedback = "", base_id?: number) =>
    req<{ ok: boolean; id: number }>("POST", `/api/projects/${enc(projectId)}/idea/drafts`, { feedback, base_id }),
  promoteWith: (projectId: string, body: { track_type: string; run_research: boolean; project_code: string; brief_updates: Partial<Brief> }) =>
    req<{ status: string }>("POST", `/api/projects/${enc(projectId)}/promote`, body),
  // Engine 2.7 / Platform 1.18: Slack 팀원 동기화 & `#긴급업무` 양방향 관리 API
  syncSlackMembers: () => req<{ ok: boolean; slack_connected: boolean; added: number; updated: number; total_synced: number; message?: string }>("POST", "/api/admin/slack/sync-members", {}),
  urgentTasks: (includeDone = false) => load<UrgentTaskList>(`/api/urgent-tasks?include_done=${includeDone}`, "items"),
  parseUrgentTask: (text: string) => req<UrgentParsed>("POST", "/api/urgent-tasks/parse", { text }),
  createUrgentTask: (body: { raw_text?: string; title?: string; description?: string; due_date?: string; priority?: string; items?: Partial<UrgentTaskItem>[] }) =>
    req<UrgentTask>("POST", "/api/urgent-tasks", body),
  updateUrgentTask: (id: string, body: Record<string, any>) => req<UrgentTask>("PATCH", `/api/urgent-tasks/${enc(id)}`, body),
  addUrgentItem: (taskId: string, body: { title: string; assignee_name?: string; assignee_email?: string }) =>
    req<UrgentTask>("POST", `/api/urgent-tasks/${enc(taskId)}/items`, body),
  toggleUrgentItem: (taskId: string, itemId: string, status?: "open" | "done") =>
    req<UrgentTask>("PATCH", `/api/urgent-tasks/${enc(taskId)}/items/${enc(itemId)}`, status ? { status } : {}),
  deleteUrgentItem: (taskId: string, itemId: string) => req<UrgentTask>("DELETE", `/api/urgent-tasks/${enc(taskId)}/items/${enc(itemId)}`),
  synthesizeUrgentTask: (taskId: string) => req<UrgentTask>("POST", `/api/urgent-tasks/${enc(taskId)}/synthesize`, {}),
  urgentRecommendations: (taskId: string) => req<{ task_id: string; items: UrgentAiRec[] }>("GET", `/api/urgent-tasks/${enc(taskId)}/recommend`),
  deleteUrgentTask: (id: string) => req<{ deleted: string }>("DELETE", `/api/urgent-tasks/${enc(id)}`),
  // Engine 2.8~2.9 / Platform 1.19~1.20: 플로팅 AI 비서 · 팀장 PC 업무 성향 메모리 · 이카운트 회사 메일 + 주소록
  nextActions: (projectId = "", limit = 4, route = "home") =>
    req<NextActionsResponse>("GET", `/api/me/next-actions?project_id=${enc(projectId)}&route=${enc(route)}&limit=${limit}`),
  quickAsk: (q: string, projectId = "") =>
    req<QuickAskResponse>("POST", "/api/me/quick-ask", { q, project_id: projectId || undefined }),
  copilotChat,
  openOnPc: (pid:string,id:string) => req<{hostname:string}>("POST", `/api/projects/${enc(pid)}/files/${enc(id)}/open-on-pc`, {}),
  fileRevisions: (pid:string) => req<{name:string;revision:string;diff:{conflict:boolean;bytes_delta:number;changed_pages?:number[];geometry?:{bbox_delta_mm:number[];volume_delta_mm3:number};geometry_check?:string;lines_delta?:number;lab?:{status:string;measurements:{metric:string;value:string;verdict:string}[]} | null;candidates?:{node:string;before:string;after:string}[]}}[]>("GET",`/api/projects/${enc(pid)}/files/revisions`),
  acceptRevision: (pid:string,id:string,index:number) => req("POST", `/api/projects/${enc(pid)}/files/revisions/${enc(id)}/${index}/approve`, {}),
  copilotSeen: (impression_id: string) => req("POST", "/api/copilot/seen", { impression_id }),
  copilotQuality: () => load<{rows: {cand_type:string;position:number;n:number;executed:number;ignored:number;missed:number}[]; pushes:{day:string;n:number}[];models:{model_id:string;trained_at:string}[]}>("/api/admin/copilot/quality", "rows", "pushes", "models"),
  copilotProactive: (route = "home", projectId = "", tab = "") =>
    req<NextActionsResponse>("GET", `/api/copilot/proactive?route=${enc(route)}&project_id=${enc(projectId)}&tab=${enc(tab)}`),
  // 4.2.0 능동형 코파일럿: 텔레메트리 (keepalive) · 상시 지시 CRUD
  sendCopilotTelemetry,
  listCopilotDirectives: (all = true) =>
    req<{ items: CopilotDirective[]; active_count: number }>("GET", `/api/copilot/directives?all=${all ? "true" : "false"}`),
  addCopilotDirective: (raw_text: string, scope_project_id = "", priority = 1) =>
    req<CopilotDirective>("POST", "/api/copilot/directives", { raw_text, scope_project_id: scope_project_id || undefined, priority }),
  toggleCopilotDirective: (id: string, active: boolean) =>
    req<CopilotDirective>("PATCH", `/api/copilot/directives/${enc(id)}`, { active }),
  deleteCopilotDirective: (id: string) => req<{ deleted: string }>("DELETE", `/api/copilot/directives/${enc(id)}`),
  forgetCopilotMemory: (keepDirectives = false) =>
    req<{ ok: boolean; deleted: Record<string, number> }>("DELETE", `/api/me/copilot/memory?keep_directives=${keepDirectives ? "true" : "false"}`),
  // 4.85.0 가르친 기억: 본인 것만
  memories: () => load<CopilotMemoryBook>("/api/me/memories", "items", "proposed", "projects"),
  editMemory: (id: string, body: { text?: string; scope_project_id?: string; active?: boolean }) => req<CopilotMemory>("PATCH", `/api/me/memories/${enc(id)}`, body),
  deleteMemory: (id: string) => req<{ deleted: string }>("DELETE", `/api/me/memories/${enc(id)}`),
  acceptMemory: (id: string) => req<CopilotMemoryNews>("POST", `/api/me/memories/${enc(id)}/accept`, {}),
  declineMemory: (id: string) => req<{ declined: string }>("POST", `/api/me/memories/${enc(id)}/decline`, {}),
  undoMemory: (id: string) => req<{ undone: string; restored: CopilotMemory | null }>("POST", `/api/me/memories/${enc(id)}/undo`, {}),
  copilotConfirm: (a: CopilotConfirm) => {
    if (!copilotConfirmAllowed(a)) return Promise.reject(new Error("허용되지 않은 동작입니다."));
    return req<Record<string, any>>(a.method, a.path, a.body || {});
  },
  nextActionFeedback: (body: { impression_id?: string; suggestion_key: string; suggestion_type: string; outcome: NextActionOutcome; project_id?: string; from_state?: string; commitment_id?: string }) =>
    req<{ outcome: string; weights_changed: boolean }>("POST", "/api/me/next-actions/feedback", body),
  answerCommitment: (body: { project_id: string; commitment_id: string; action_key: string; state_version: string; option: string; value?: number }) =>
    req<{ ok: boolean; option: string }>("POST", "/api/copilot/commitment-actions/answer", body),
  workProfiles: () => load<{ items: WorkProfile[]; profiles_dir: string }>("/api/admin/work-profiles", "items"),
  refreshWorkProfiles: () => req<{ ok: boolean; count: number; items: WorkProfile[] }>("POST", "/api/admin/work-profiles/refresh", {}),
  saveWorkProfileNotes: (email: string, lead_notes: string) =>
    req<WorkProfile>("PUT", `/api/admin/work-profiles/${enc(email)}/notes`, { lead_notes }),
  mailAccount: () => load<MailAccount>("/api/me/mail/account", "configured"),
  saveMailAccount: (body: { mail_email: string; password?: string; imap_host?: string; imap_port?: number; smtp_host?: string; smtp_port?: number; verify?: boolean }) =>
    req<MailAccount>("PUT", "/api/me/mail/account", body),
  deleteMailAccount: () => req<{ deleted: boolean }>("DELETE", "/api/me/mail/account"),
  testMailAccount: () => req<{ ok: boolean; message: string; drafts_folder?: string }>("POST", "/api/me/mail/test", {}),
  mailContacts: (q = "") => load<{ items: MailContact[] }>(`/api/me/mail/contacts?q=${enc(q)}`, "items"),
  mailRecipients: (q = "") => req<{ items: MailPerson[]; total: number; synced: boolean; org_domains: string[] }>("GET", `/api/me/mail/recipients?q=${enc(q)}`),
  syncMailContacts: () => req<{ ok: boolean; scanned_messages: number; team_contacts: number; total_contacts: number; error: string; items: MailContact[] }>("POST", "/api/me/mail/contacts/sync", {}),
  importMailContacts: (text: string) => req<{ ok: boolean; imported: number; items: MailContact[] }>("POST", "/api/me/mail/contacts/import", { text }),
  importMailContactsFile: async (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    const headers: Record<string, string> = {};
    if (devRole()) headers["X-Dev-Role"] = devRole();
    const res = await fetch(`${API_BASE_URL}/api/me/mail/contacts/import-file`, { method: "POST", credentials: "same-origin", headers, body: fd });
    if (!res.ok) throw new Error(await res.text());
    return res.json() as Promise<{ ok: boolean; imported: number; items: MailContact[] }>;
  },
  addMailContact: (contact_email: string, display_name = "") =>
    req<{ ok: boolean; items: MailContact[] }>("POST", "/api/me/mail/contacts/add", { contact_email, display_name }),
  deleteMailContact: (email: string) =>
    req<{ deleted: boolean }>("DELETE", `/api/me/mail/contacts?email=${enc(email)}`),
  saveMailSignature: (signature_text: string) =>
    req<MailAccount>("PUT", "/api/me/mail/signature", { signature_text }),
  extractMailSignature: () =>
    req<{ ok: boolean; message: string; signature_text: string; scanned: number }>("POST", "/api/me/mail/signature/extract", {}),
  // 3.4.0 PM · @멘션 협업 요청 · 과제 입력물 · 개요서 실시간 수정
  projectPm: (projectId: string) => req<ProjectPm>("GET", `/api/projects/${enc(projectId)}/pm`),
  setProjectPm: (projectId: string, pm_email: string) => req<ProjectPm>("PUT", `/api/projects/${enc(projectId)}/pm`, { pm_email }),
  projectCollabs: (projectId: string) => load<{ items: CollabRequest[] }>(`/api/projects/${enc(projectId)}/collab-requests`, "items"),
  myCollabs: (includeClosed = false) => req<{ items: CollabRequest[] }>("GET", `/api/me/collab-requests?include_closed=${includeClosed}`),
  createCollab: (projectId: string, body: { assignee_email?: string; title: string; description?: string; due_date?: string; stage_id?: string; request_id?: string; view_token?: string }) =>
    req<CollabRequest>("POST", `/api/projects/${enc(projectId)}/collab-requests`, body),
  respondCollab: (reqId: string, body: { action: CollabAction | "discuss"; note?: string; proposed_due_date?: string; request_id?: string; expected_version?: number }) =>
    req<CollabRequest>("POST", `/api/collab-requests/${enc(reqId)}/respond`, body),
  retryCollabSchedule: (reqId: string) => req<CollabRequest>("POST", `/api/collab-requests/${enc(reqId)}/schedule`),
  projectInputs: (projectId: string) => load<{ items: ProjectInputItem[]; categories: Record<string, string> }>(`/api/projects/${enc(projectId)}/inputs`, "items"),
  uploadProjectInput: async (projectId: string, file: File, category: string, memo: string, analyzeImages = false) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("category", category);
    fd.append("memo", memo);
    if (analyzeImages) fd.append("analyze_images", "true");
    const headers: Record<string, string> = {};
    if (devRole()) headers["X-Dev-Role"] = devRole();
    const res = await fetch(`${API_BASE_URL}/api/projects/${enc(projectId)}/inputs`, { method: "POST", credentials: "same-origin", headers, body: fd });
    if (!res.ok) {
      const raw = await res.text();
      let msg = raw;
      try { msg = JSON.parse(raw).detail || raw; } catch { /* 글 그대로 */ }
      throw new Error(res.status === 413 ? "파일이 너무 큽니다 (25MB 이하)." : msg || `업로드 실패 (${res.status})`);
    }
    return res.json() as Promise<ProjectInputItem>;
  },
  deleteProjectInput: (projectId: string, inputId: string) =>
    req<{ deleted: string }>("DELETE", `/api/projects/${enc(projectId)}/inputs/${enc(inputId)}`),
  // 3.5.0: 개요서 수정은 백그라운드 작업 — 곧바로 started, 답은 「과제 대화」(projectDialog)에 온다
  reviseBriefLive: (projectId: string, instruction: string, syncPlan = true) =>
    startOnce<Accepted & { msg_id: string }>("brief", projectId, instruction,
      "POST", `/api/projects/${enc(projectId)}/brief/revise`, { instruction, sync_plan: syncPlan }),
  // 4.79.0: 결과를 실제로 연 뒤에만 부른다(본인 작업만). 승인 · 질문이 남은 결과는 「검토 필요」로 남는다
  markJobSeen: (jobId: string) => req<{ job: BackgroundJob }>("POST", `/api/me/jobs/${enc(jobId)}/seen`),
  /** 4.80.0: 오른쪽 「내 작업」의 작업 중지. 과제 실행을 실제로 멈춘 뒤에만 중단으로 닫힌다(못 멈추면 409) */
  stopMyJob: (jobId: string) => req<{ job: BackgroundJob; stopped: boolean }>("POST", `/api/me/jobs/${enc(jobId)}/stop`),
  projectDialog: (projectId: string, limit = 40) => load<ProjectDialogResponse>(`/api/projects/${enc(projectId)}/dialog?limit=${limit}`, "items"),
  planMarkRead: (projectId: string, ids: string[]) =>
    req<{ marked: number }>("POST", `/api/projects/${enc(projectId)}/plan/comments/read`, { ids }),
  recentDialog: (projectId: string, limit = 12) =>
    req<{ events: { event_id: string; actor_name: string; is_ai: boolean; message: string; created_at: string }[]; runs: any[] }>(
      "GET", `/api/projects/${enc(projectId)}/recent-dialog?limit=${limit}`),
  mailDrafts: () => req<{ items: MailDraft[] }>("GET", "/api/me/mail/drafts"),
  generateMailDraft: (body: { context_type?: string; context_id?: string; instruction?: string; to_addrs?: string; cc_addrs?: string;
    project_id?: string; commitment_id?: string; action_key?: string; state_version?: string; regenerate?: boolean }) =>
    req<MailDraft>("POST", "/api/me/mail/drafts/generate", body),
  updateMailDraft: (id: string, body: { to_addrs?: string; cc_addrs?: string; subject?: string; body_text?: string; attachment_ids?: string[] }) =>
    req<MailDraft>("PATCH", `/api/me/mail/drafts/${enc(id)}`, body),
  saveMailDraftImap: (id: string) => req<MailDraft>("POST", `/api/me/mail/drafts/${enc(id)}/save-imap`, {}),
  // 1.21: expected_attachments = 확인 화면에 보인 첨부 이름. 실제 발송 목록과 다르면 서버가 409로 막는다
  // 4.73.0: resend_unknown = 앞선 발송이 도착하지 않았음을 사람이 확인함, confirm_inactive = 비활성 팀원 주소를 확인함
  // 4.96.0 (단위 19): scope_ack = 확인표의 지문. 팀 한정 자료를 범위 밖 사람에게 보낼 때 사람이 본 그 확인표와 같아야 보낸다
  mailDraftCheck: (id: string) => req<MailCheck>("GET", `/api/me/mail/drafts/${enc(id)}/check`),
  sendMailDraft: (id: string, confirm_send = true, expected_attachments?: string[], opts: { resend_unknown?: boolean; confirm_inactive?: boolean; scope_ack?: string } = {}) =>
    req<MailDraft & { confirmed_from_sent?: boolean }>("POST", `/api/me/mail/drafts/${enc(id)}/send`, { confirm_send, expected_attachments, ...opts }),
  // 코어 PR 3: 공학 툴체인 (팀장 전용). 설치는 고정된 공식 주소 + SHA256 일치 시에만, 보드 기록은 서버가 하지 않음
  toolchains: (probe = false) => load<ToolchainOverview>(`/api/admin/toolchains?probe=${probe ? "true" : "false"}`, "tools", "policy"),
  toolchainCheck: () => req<ToolchainCheck>("POST", "/api/admin/toolchains/check", {}),
  toolchainInstall: (toolId: string) => req<{ started: boolean; job: ToolchainJob | null }>("POST", `/api/admin/toolchains/${enc(toolId)}/install`, {}),
  toolchainInstallAll: () => req<{ started: boolean; job: ToolchainJob | null }>("POST", "/api/admin/toolchains/install-all", {}),
  toolchainPin: (toolId: string, body: { url: string; sha256: string; archive?: string; version?: string }) =>
    req<{ url: string; sha256: string; archive: string; version: string }>("PUT", `/api/admin/toolchains/${enc(toolId)}/pin`, body),
  toolchainPolicy: (auto_provision_open_tools: boolean) =>
    req<{ auto_provision_open_tools: boolean }>("PUT", "/api/admin/toolchains/policy", { auto_provision_open_tools }),  // 4.71.0 개인 비서 일정 (PA-01, ADR 072)
  assistantHome: () => load<AssistantHome>("/api/me/assistant", "prefs", "hides", "memory"),
  assistantPrefs: (prefs: Partial<Omit<AssistantPrefs, "_saved" | "_updated_at">>) => req<AssistantPrefs>("PUT", "/api/me/assistant/prefs", { prefs }),
  assistantHide: (body: { mode: HideMode; suggestion_key?: string; suggestion_type?: string; evidence?: string; until?: string; label?: string; via?: string }) =>
    req<AssistantHide>("POST", "/api/me/assistant/hide", body),
  assistantUnhide: (id: string) => req<{ released: string }>("DELETE", `/api/me/assistant/hide/${enc(id)}`),
  assistantOffer: (key: string, accept: boolean) => req<{ key: string; accepted: boolean; prefs: AssistantPrefs }>("POST", "/api/me/assistant/offer", { key, accept }),
  assistantForget: (kind: AssistantMemory["kind"], id: string) => req<{ memory: AssistantMemory[] }>("DELETE", `/api/me/assistant/memory?kind=${enc(kind)}&id=${enc(id)}`),
  scheduleRead: (text: string) => req<WhenRead>("POST", "/api/me/schedule/read", { text }),
  scheduleFind: (body: { date: string; part?: string; window?: Span; duration_min: number; prep_min?: number; attendees: string[]; roles?: string[]; project_id?: string }) =>
    req<SlotResult>("POST", "/api/me/schedule/find", body),
  schedulePreview: (body: PaEventBody) => req<PaPreview>("POST", "/api/me/schedule/preview", body),
  scheduleCreate: (body: PaEventBody) => req<{ created: boolean; duplicate: string; events: PaEvent[]; skipped?: string[] }>("POST", "/api/me/schedule/events", body),
  scheduleCancel: (id: string, scope: RepeatScope) => req<{ cancelled: PaEvent[]; already: boolean; kept_exceptions: PaEvent[] }>("POST", `/api/me/schedule/events/${enc(id)}/cancel`, { scope }),
  scheduleMove: (id: string, body: { date?: string; start: string; end: string; scope: RepeatScope }) =>
    req<{ moved: PaEvent[]; kept_exceptions: PaEvent[] }>("POST", `/api/me/schedule/events/${enc(id)}/move`, body),
};

type Named = { project_name?: string; project_code?: string };
/** 과제를 부르는 이름. 4.30.0: 과제 코드는 과제 화면의 머리줄에만 쓰고 목록 · 이력 · 근거에는 이름만 적는다 */
export const projectLabel = (p: Named): string => p.project_name || "제목 미정 과제";
/** 고르는 목록의 이름. 같은 이름이 둘 이상일 때만 과제 코드를 붙여 가른다 */
export const pickLabel = (p: Named, all: Named[]): string =>
  p.project_code && all.some((x) => x !== p && projectLabel(x) === projectLabel(p)) ? `${projectLabel(p)} (${p.project_code})` : projectLabel(p);

/** "10분 전" 같은 상대 시간 */
export const fmtAgo = (iso?: string | null) => {
  if (!iso) return "기록 없음";
  const t = new Date(iso).getTime();
  if (isNaN(t)) return iso;
  const s = Math.max(0, (Date.now() - t) / 1000);
  if (s < 60) return "방금";
  if (s < 3600) return `${Math.floor(s / 60)}분 전`;
  if (s < 86400) return `${Math.floor(s / 3600)}시간 전`;
  return `${Math.floor(s / 86400)}일 전`;
};

/** 4.29.0: 과제 썸네일 주소. 내용 번호(sha)가 들어 있어 바꾸면 모두가 새 그림을 받는다 */
export const thumbUrl = (projectId: string, sha: string, size: "s" | "l" = "l") =>
  `${API_BASE_URL}/api/projects/${encodeURIComponent(projectId)}/thumb/${sha}?size=${size}`;

const WS_RETRY_MIN_MS = 3000;
const WS_RETRY_MAX_MS = 30000;

/** /ws/events 구독. 끊기면 3초부터 지수 백오프(최대 30초)로 자동 재연결 (터널 재연결·서버 재시작 대비). */
export function useEventStream(onEvent: (e: BusEvent) => void, onReconnect?: () => void): boolean {
  const [connected, setConnected] = useState(false);
  const cb = useRef(onEvent);
  cb.current = onEvent;
  const rc = useRef(onReconnect);
  rc.current = onReconnect;
  useEffect(() => {
    let ws: WebSocket | null = null;
    let stop = false;
    let timer: number | undefined;
    let delay = WS_RETRY_MIN_MS;
    let everOpened = false;
    const schedule = () => {
      if (stop) return;
      window.clearTimeout(timer);
      timer = window.setTimeout(connect, delay);
      delay = Math.min(Math.round(delay * 1.7), WS_RETRY_MAX_MS);
    };
    const connect = () => {
      if (stop) return;
      try {
        ws = new WebSocket(`${WS_BASE_URL}/ws/events`);
      } catch {
        schedule();
        return;
      }
      ws.onopen = () => {
        setConnected(true);
        delay = WS_RETRY_MIN_MS;
        if (everOpened) rc.current?.(); // 끊긴 사이 놓친 상태를 다시 불러오도록
        everOpened = true;
      };
      ws.onmessage = (m) => {
        try {
          cb.current(JSON.parse(m.data));
        } catch {
          /* ignore */
        }
      };
      ws.onclose = () => {
        setConnected(false);
        schedule();
      };
      ws.onerror = () => ws?.close();
    };
    // 노트북/폰이 잠자기에서 깨거나 탭으로 돌아오면 바로 재연결 시도
    const wake = () => {
      if (document.visibilityState === "visible" && (!ws || ws.readyState === WebSocket.CLOSED)) {
        delay = WS_RETRY_MIN_MS;
        window.clearTimeout(timer);
        connect();
      }
    };
    document.addEventListener("visibilitychange", wake);
    window.addEventListener("online", wake);
    connect();
    return () => {
      stop = true;
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", wake);
      window.removeEventListener("online", wake);
      ws?.close();
    };
  }, []);
  return connected;
}

export const fmtUsd = (n: number) => `$${(n ?? 0).toFixed(n >= 1 ? 2 : 4)}`;
// 날짜 · 시각 표기의 원본은 lib/dates.ts 하나다(4.30.0 · ADR 050). 화면은 이 파일에서 함께 가져다 쓴다
export { dayWord, dday, fmtClock, fmtDay, fmtNear, fmtTime } from "../lib/dates";

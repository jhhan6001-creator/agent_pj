// REST & WebSocket 클라이언트 (rd-ax-core FastAPI Control Plane)
import { useEffect, useRef, useState } from "react";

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

export interface Project {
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
}

// v0.61: 실패·중단·비용 차단된 실행은 [🔄 이 단계부터 재시도] 가능
export const RETRYABLE_RUN = ["error", "cancelled", "blocked", "interrupted", "failed"];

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

export interface BusEvent {
  type: "execution" | "progress" | "result" | "project" | "rules" | "rag" | "hello" | "audit"
    | "team_activity" | "milestones" | "permissions" | "cost_limit";
  project_id?: string;
  message?: string;
  kind?: string;
  created_at?: string;
  [k: string]: any;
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
}

export interface SpecDiff {
  charter: Charter;
  rows: DiffRow[];
  other_metrics: DiffRow[];
  summary: Record<string, number>;
}

export interface Artifact {
  artifact_id: string;
  artifact_type: string;
  version: number;
  author: { name: string };
  author_model: string;
  status: string;
  summary: { headline: string; key_findings: string[]; key_metrics: Record<string, any>; open_risks: string[] };
  created_at: string;
  is_latest: boolean;
  content: string | null;
  sub_category?: string;
  visibility?: string;
  file_url?: string | null;
}

export interface FileInfo { name: string; kind: string; size: number; url: string; modified: number }
export interface Slide { slide_no: number; image_url: string | null; title?: string; notes?: string; bullets?: string[] }

export interface ArtifactBundle {
  artifacts: Artifact[];
  files: FileInfo[];
  slides: Slide[];
  pptx: FileInfo | null;
  xlsx: FileInfo | null;
  gate: { kind: string; thread_id: string; awaiting_feedback: boolean; escalations: any[] } | null;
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
}

export interface Me { email: string | null; local: boolean; cf_access_required: boolean }

export interface Health {
  ok: boolean;
  version: string;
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
  | "approve_gates" | "manage_rules" | "manage_users_permissions";

export interface AuthMe {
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
}

export type StageStatus = "done" | "in_progress" | "conflict" | "waiting" | "todo";
export interface FlowArtifact {
  artifact_id: string; artifact_type: string; version: number; status: string; title: string;
  sub_category: string; visibility: string; created_at: string;
}
export interface FlowStage { key: string; label: string; status: StageStatus; artifact_count: number; artifacts: FlowArtifact[] }
export interface Flow {
  project_id: string; project_name: string; stages: FlowStage[]; current_index: number; gate_kind: string;
  busy: boolean; run_id: string; spec_conflicts: number;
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
}
export interface Milestones {
  meetings: MMItem[]; milestones: MMItem[]; progress: { done: number; total: number }; can_manage: boolean;
}

export interface LibraryItem {
  artifact_id: string; project_id: string; project_name: string; artifact_type: string; version: number;
  status: string; title: string; key_metrics: Record<string, any>; author: string; created_at: string;
  sub_category: string; visibility: string; group: string; file_name: string; file_url: string | null;
}
export interface Library {
  items: LibraryItem[]; groups: Record<string, string>; counts: Record<string, number>; can_share: boolean; can_manage: boolean;
}
export interface ShareResult {
  token: string; url: string; title: string; expires_at: string; artifact_ids: string[]; removed_sensitive_lines: number;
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
  email: string; slack_user_id: string; display_name: string; discipline: string; role: string; is_active: boolean; created_at: string;
}

export const DISCIPLINE_LABEL: Record<string, string> = { lead: "팀장", planner: "기획", hw: "회로", fw: "펌웨어", me: "기구" };
export const DISCIPLINE_COLOR: Record<string, string> = {
  lead: "bg-sky-900/70 text-sky-200 border-sky-700/60",
  planner: "bg-violet-900/60 text-violet-200 border-violet-700/60",
  hw: "bg-amber-900/50 text-amber-200 border-amber-700/60",
  fw: "bg-emerald-900/50 text-emerald-200 border-emerald-700/60",
  me: "bg-rose-900/50 text-rose-200 border-rose-700/60",
};

export const SESSION_EXPIRED = "로그인 세션이 만료되었거나 연결이 끊겼습니다. 새로고침(F5) 후 다시 시도하세요.";

// v0.6: 팀장이 이 PC 에서 '팀원 화면 미리보기'를 켜면 X-Dev-Role 헤더를 붙인다 (서버는 이 PC 직접 접속일 때만 인정)
export const DEV_ROLE_KEY = "rdax.devRole";
export const devRole = () => localStorage.getItem(DEV_ROLE_KEY) || "";

async function req<T>(method: string, url: string, body?: unknown): Promise<T> {
  let res: Response;
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (devRole()) headers["X-Dev-Role"] = devRole();
  try {
    res = await fetch(API_BASE_URL + url, {
      method,
      credentials: "same-origin",
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    // Cloudflare Access 세션 만료 시 로그인 페이지로 리다이렉트되어 fetch 가 실패한다
    throw new Error(SESSION_EXPIRED);
  }
  if (res.redirected && !res.url.startsWith(window.location.origin)) throw new Error(SESSION_EXPIRED);
  if (res.status === 403 && (res.headers.get("content-type") || "").includes("text/html")) throw new Error(SESSION_EXPIRED);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const j = await res.json();
      detail = j.detail ?? detail;
    } catch {
      /* ignore */
    }
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return res.json() as Promise<T>;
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

export const api = {
  health: () => req<Health>("GET", "/api/health"),
  me: () => req<Me>("GET", "/api/me"),
  projects: () => req<Project[]>("GET", `/api/projects?${testQ()}`),
  command: (projectId: string, message: string, projectName?: string) =>
    req<{ status: string; thread_id: string }>("POST", `/api/projects/${enc(projectId)}/command`, {
      message,
      project_name: projectName || undefined,
    }),
  pipeline: (projectId: string, runId?: string) =>
    req<Pipeline>("GET", `/api/projects/${enc(projectId)}/pipeline${runId ? `?run_id=${enc(runId)}` : ""}`),
  cancelRun: (projectId: string) => req<{ ok: boolean; run_id: string; message: string }>("POST", `/api/projects/${enc(projectId)}/cancel`),
  retryRun: (projectId: string, runId: string) => req("POST", `/api/projects/${enc(projectId)}/runs/${enc(runId)}/retry`),
  rerun: (projectId: string, runId: string, taskId: string) =>
    req("POST", `/api/projects/${enc(projectId)}/runs/${enc(runId)}/tasks/${enc(taskId)}/rerun`),
  specDiff: (projectId: string) => req<SpecDiff>("GET", `/api/projects/${enc(projectId)}/spec-diff`),
  artifacts: (projectId: string) => req<ArtifactBundle>("GET", `/api/projects/${enc(projectId)}/artifacts`),
  approve: (projectId: string) =>
    req<{ status: string; slack_notified: boolean }>("POST", `/api/projects/${enc(projectId)}/gate/approve`),
  revise: (projectId: string, feedback: string) =>
    req("POST", `/api/projects/${enc(projectId)}/gate/revise`, { feedback }),
  putCharter: (projectId: string, charter: Partial<Charter>) =>
    req<{ charter: Charter; changed: Record<string, any>; slack_notified: boolean }>(
      "PUT", `/api/projects/${enc(projectId)}/charter`, charter),
  ragDocs: () => req<RagDoc[]>("GET", `/api/rag/documents?${testQ()}`),
  ragDelete: (d: RagDoc) =>
    req("DELETE", `/api/rag/documents/${enc(d.source_file)}?tier=${enc(d.tier)}&project_id=${enc(d.project_id)}`),
  rules: () => req<Rule[]>("GET", "/api/rules"),
  addRule: (domain: string, rule_text: string, source_project_id = "") =>
    req<Rule>("POST", "/api/rules", { domain, rule_text, source_project_id }),
  approveRule: (id: string) => req<Rule>("POST", `/api/rules/${enc(id)}/approve`),
  rejectRule: (id: string) => req<Rule>("POST", `/api/rules/${enc(id)}/reject`),
  costs: (days = 30) => req<Costs>("GET", `/api/telemetry/costs?days=${days}`),
  // ---- v0.6
  authMe: () => req<AuthMe>("GET", "/api/auth/me"),
  flow: (projectId: string) => req<Flow>("GET", `/api/projects/${enc(projectId)}/flow`),
  teamPulse: (days = 7) => req<TeamPulse>("GET", `/api/team-pulse?days=${days}`),
  milestones: (projectId = "", includeDone = false) =>
    req<Milestones>("GET", `/api/milestones?project_id=${enc(projectId)}&include_done=${includeDone}`),
  createItem: (body: Partial<MMItem> & { item_type: string; title: string }) => req<MMItem>("POST", "/api/milestones", body),
  updateItem: (id: string, body: Partial<MMItem>) => req<MMItem>("PATCH", `/api/milestones/${enc(id)}`, body),
  deleteItem: (id: string) => req("DELETE", `/api/milestones/${enc(id)}`),
  library: (projectId = "", group = "") => req<Library>("GET", `/api/library?project_id=${enc(projectId)}&group=${enc(group)}`),
  setArtifactMeta: (id: string, body: { sub_category?: string; visibility?: string }) =>
    req<{ artifact_id: string; sub_category: string; visibility: string }>("PATCH", `/api/artifacts/${enc(id)}/meta`, body),
  createShare: (artifact_ids: string[], share_title: string, expire_days = 7, include_summary = true) =>
    req<ShareResult>("POST", "/api/artifacts/share", { artifact_ids, share_title, expire_days, include_summary }),
  shares: () => req<ShareRow[]>("GET", "/api/artifacts/shares"),
  revokeShare: (token: string) => req("DELETE", `/api/artifacts/shares/${enc(token)}`),
  ragStats: (sync = true) => req<RagStats>("GET", `/api/admin/rag/stats?sync=${sync}&${testQ()}`),
  ragCatalog: (tier = "", category = "", status = "") =>
    req<RagCatalogDoc[]>("GET", `/api/admin/rag/documents?tier=${enc(tier)}&category=${enc(category)}&status=${enc(status)}&${testQ()}`),
  ragChunks: (docId: string) => req<RagChunk[]>("GET", `/api/admin/rag/documents/${enc(docId)}/chunks`),
  ragUpdateChunk: (docId: string, chunkId: string, text: string) =>
    req("PUT", `/api/admin/rag/documents/${enc(docId)}/chunks/${enc(chunkId)}`, { corrected_text: text }),
  ragAction: (docId: string, action: "quarantine" | "restore" | "delete_permanent") =>
    req<any>("POST", `/api/admin/rag/documents/${enc(docId)}/action`, { action }),
  ragCategory: (docId: string, category: string) =>
    req("PUT", `/api/admin/rag/documents/${enc(docId)}/category`, { category }),
  permissions: () => req<{ roles: Record<string, Record<string, boolean>>; labels: Record<string, string>; locked: string[][]; saved_path: string }>(
    "GET", "/api/admin/permissions"),
  putPermissions: (changes: Record<string, Record<string, boolean>>) =>
    req<{ roles: Record<string, Record<string, boolean>> }>("PUT", "/api/admin/permissions", changes),
  users: () => req<{ users: AdminUser[]; roles: string[]; lead_emails: string[]; default_role: string }>("GET", "/api/admin/users"),
  putUser: (email: string, body: Partial<AdminUser>) => req<AdminUser>("PUT", `/api/admin/users/${enc(email)}`, body),
  deleteUser: (email: string) => req("DELETE", `/api/admin/users/${enc(email)}`),
  setPrivate: (projectId: string, is_private: boolean) =>
    req("PUT", `/api/admin/projects/${enc(projectId)}/private`, { is_private }),
};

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

/** 마감일 D-day 배지 텍스트 */
export const dday = (due: string) => {
  if (!due) return null;
  const d = new Date(due + "T00:00:00");
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const n = Math.round((d.getTime() - today.getTime()) / 86400000);
  return { n, label: n === 0 ? "D-Day" : n > 0 ? `D-${n}` : `D+${-n}` };
};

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

export const fmtKrw = (n: any) => (typeof n === "number" ? `${Math.round(n).toLocaleString("ko-KR")}원` : String(n ?? "-"));
export const fmtUsd = (n: number) => `$${(n ?? 0).toFixed(n >= 1 ? 2 : 4)}`;
export const fmtTime = (iso?: string) => {
  if (!iso) return "";
  const d = new Date(iso);
  return isNaN(d.getTime()) ? iso : d.toLocaleString("ko-KR", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" });
};

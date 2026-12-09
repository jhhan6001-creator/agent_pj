// REST & WebSocket 클라이언트 (rd-ax-core FastAPI Control Plane)
import { useEffect, useRef, useState } from "react";

// v0.5: 접속 주소(http://localhost:8000 또는 https://rd-ax.도메인)를 자동 감지 → 외부에서는 wss:// 사용
const wsProtocol = window.location.protocol === "https:" ? "wss:" : "ws:";
export const WS_BASE_URL = `${wsProtocol}//${window.location.host}`;
export const API_BASE_URL = ""; // 동일 출처(Same-Origin) 상대 경로 사용

export type Signal = "ok" | "review_rejected" | "gate_waiting";
export type NodeStatus =
  | "idle" | "queued" | "running" | "reviewing" | "rejected" | "passed" | "escalated" | "waiting" | "failed";

export interface Charter {
  core_hypothesis: string;
  success_kpis: Record<string, string | number>;
  proto_budget_krw: number | null;
  target_demo_weeks: number | null;
  regulatory_boundary: string;
}

export interface Project {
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
  thread_id: string;
  issues: string[];
  updated_at: string;
  busy: boolean;
}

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
  type: "execution" | "progress" | "result" | "project" | "rules" | "rag" | "hello" | "audit";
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
  status: "pending" | "approved" | "archived";
  created_at: string;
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

export const SESSION_EXPIRED = "로그인 세션이 만료되었거나 연결이 끊겼습니다. 새로고침(F5) 후 다시 시도하세요.";

async function req<T>(method: string, url: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(API_BASE_URL + url, {
      method,
      credentials: "same-origin",
      headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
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

export const api = {
  health: () => req<Health>("GET", "/api/health"),
  me: () => req<Me>("GET", "/api/me"),
  projects: () => req<Project[]>("GET", "/api/projects"),
  command: (projectId: string, message: string, projectName?: string) =>
    req<{ status: string; thread_id: string }>("POST", `/api/projects/${enc(projectId)}/command`, {
      message,
      project_name: projectName || undefined,
    }),
  pipeline: (projectId: string, runId?: string) =>
    req<Pipeline>("GET", `/api/projects/${enc(projectId)}/pipeline${runId ? `?run_id=${enc(runId)}` : ""}`),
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
  ragDocs: () => req<RagDoc[]>("GET", "/api/rag/documents"),
  ragDelete: (d: RagDoc) =>
    req("DELETE", `/api/rag/documents/${enc(d.source_file)}?tier=${enc(d.tier)}&project_id=${enc(d.project_id)}`),
  rules: () => req<Rule[]>("GET", "/api/rules"),
  addRule: (domain: string, rule_text: string, source_project_id = "") =>
    req<Rule>("POST", "/api/rules", { domain, rule_text, source_project_id }),
  approveRule: (id: string) => req<Rule>("POST", `/api/rules/${enc(id)}/approve`),
  rejectRule: (id: string) => req<Rule>("POST", `/api/rules/${enc(id)}/reject`),
  costs: (days = 30) => req<Costs>("GET", `/api/telemetry/costs?days=${days}`),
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

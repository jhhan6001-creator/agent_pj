// Platform 4.91.0 · 검토할 제안 · 반영 · 결과 회신 주소 (5.0 단위 08, ADR 093). 공용 client.ts 와 파일을 나눠 병렬 작업과 겹치지 않게 한다
import { checkSession, onFetchFailure } from "../lib/apiClient";
import { requestIdFor } from "../lib/requestNumber";
import { API_BASE_URL, ApiError, SESSION_EXPIRED, devRole } from "./client";

export type ProposalStatus = "received" | "reviewing" | "needs_info" | "adopted" | "applied" | "verified" | "held" | "rejected" | "withdrawn" | "merged";
export type ProposalAction = "take" | "ask" | "resubmit" | "adopt" | "apply" | "verify" | "correct" | "hold" | "reopen" | "reject" | "withdraw" | "merge";
export interface ProposalTarget {
  kind: string; label: string; ref?: string;
  baseline_id?: string; board?: string; board_rev?: string; item_key?: string; version?: number; state?: string;
}
export interface ProposalChangeRow { field: string; label: string; unit: string; before: string; after: string }
export interface ProposalEvent {
  id: number; at: string; actor_name: string; action: string; action_label: string; from_status: string; to_status: string;
  stage: string; stage_label: string; reason: string; change_id: number; cite: string; signal: string;
}
export interface Proposal {
  id: string; number: string; project_id: string; title: string; status: ProposalStatus; status_label: string;
  proposer_name: string; current_text: string; proposed_text: string; basis: string; success: string; source_label: string;
  reviewer_name: string; decision_no: number; decided_by: string; decided_at: string; reason: string; recheck: string; question: string;
  adopted_at: string; merged_into: string; created_at: string; updated_at: string;
  target: ProposalTarget; related: ProposalTarget[]; base: { baseline_id?: string; version?: number; state?: string };
  changes: ProposalChangeRow[]; adopted: string[];
  copies: { n: number; text: string; basis: string; by: string; at: string; answers?: string }[];
  contributors: { name: string; proposal: string }[];
  change: { change_id?: number; mode?: "write" | "link"; board?: string; board_rev?: string; version_before?: number; version_after?: number; title?: string; at?: string };
  checks: { label: string; result: string; by: string; at: string }[];
  mine: boolean; actions?: { action: ProposalAction; label: string }[]; events?: ProposalEvent[];
}
export interface ProposalConflict { field: string; label: string; unit: string; base: string; current: string; mine: string; by: string; at: string }
export interface Placement { target: ProposalTarget; why: string[]; result: string; not: string; strength: "exact" | "topic" | "related" | "none" }
export interface ChangeCandidate { change_id: number; at: string; label: string; title: string; verb: string; by: string }
export interface ProposalReturn { id: number; stage: string; stage_label: string; status: ProposalStatus; status_label: string; at: string; text: string; cite: string; read: boolean }
export interface ProposalCard {
  proposal_id: string; number: string; title: string; project_id: string; status: ProposalStatus; status_label: string;
  visible: boolean; unread: number; returns: ProposalReturn[]; origin: { room_id: string; turn_id?: string } | null;
}

async function call<T>(method: string, url: string, body?: unknown, requestId?: string): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (devRole()) headers["X-Dev-Role"] = devRole();
  if (requestId) headers["X-Request-Id"] = requestId; // ADR 079: 같은 조작은 같은 번호 → 제안은 한 번만 접수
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

const enc = encodeURIComponent;
const base = (projectId: string) => `/api/projects/${enc(projectId)}/proposals`;

export interface ActBody {
  action: ProposalAction; decision_no: number; reason?: string; recheck?: string; parts?: string[];
  change_id?: number; mode?: "write" | "link"; checks?: { label: string; result: string }[]; copy?: { proposed: string; basis?: string }; into?: string;
}

export const proposalsApi = {
  list: (projectId: string, status = "open") =>
    call<{ proposals: Proposal[]; status: string; can: Record<string, boolean> }>("GET", `${base(projectId)}?status=${enc(status)}`),
  one: (projectId: string, id: string) => call<Proposal>("GET", `${base(projectId)}/${enc(id)}`),
  placements: (projectId: string, text: string, board = "") =>
    call<{ candidates: Placement[]; auto: number | null; ask: string; refs: string[] }>("POST", `${base(projectId)}/placements`, { text, board }),
  create: (projectId: string, body: { title: string; proposed: string; current?: string; basis?: string; target?: ProposalTarget; changes?: { field: string; after: string }[] }) => {
    const content = JSON.stringify(body);
    return call<Proposal>("POST", base(projectId), body, requestIdFor("proposal.new", projectId, content));
  },
  act: (projectId: string, id: string, body: ActBody) => call<Proposal>("POST", `${base(projectId)}/${enc(id)}/actions`, body),
  changeCandidates: (projectId: string, id: string) => call<{ changes: ChangeCandidate[] }>("GET", `${base(projectId)}/${enc(id)}/change-candidates`),
  mine: (unread = false) => call<{ proposals: ProposalCard[] }>("GET", `/api/me/proposals${unread ? "?unread=true" : ""}`),
  inRoom: (roomId: string) => call<{ proposals: ProposalCard[]; linked: boolean }>("GET", `/api/me/rooms/${enc(roomId)}/proposals`),
  read: (proposalId: string) => call<{ ok: boolean; read: number }>("POST", `/api/me/proposals/${enc(proposalId)}/read`),
};

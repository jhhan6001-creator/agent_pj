// Platform 4.100.0 · 개인 이력 학습 주소 (5.0 단위 24, ADR 102). 공용 client.ts 와 파일을 나눠 병렬 작업과 겹치지 않게 한다
import { checkSession, onFetchFailure } from "../lib/apiClient";
import { API_BASE_URL, ApiError, SESSION_EXPIRED, devRole } from "./client";

export type ConsentKind = "behavior" | "ranking";
export interface Consent { on: boolean; since: string; label: string }
export interface HistoryCandidate {
  id: string; output_kind: string; kind_label: string; signature: string; question: string; rule: string;
  state: "pending" | "asked" | "later" | "once" | "confirmed" | "declined" | "stale"; evidence: number; window: number; because: string;
  created_at: string; memory_id: string;
}
export interface HistoryCase {
  id: string; kind: string; kind_label: string; work_kind: string; work_label: string; target_ref: string; revision: string;
  conditions: string; text: string; source_ref: string; verified: boolean; created_at: string;
}
export interface HistoryComparison {
  id: string; verdict: "gain" | "no_gain" | "worse" | "insufficient"; verdict_label: string; note: string;
  prep_n: number; eval_n: number; requests?: number; created_at: string; applied: false;
}
export interface HistoryStatus {
  available: boolean; why: string; consent: Record<ConsentKind, Consent>; candidates: HistoryCandidate[]; cases: HistoryCase[];
  comparisons: HistoryComparison[]; case_kinds: Record<string, string>; work_kinds: Record<string, string>; actual_ranking_changed: false;
}
export type Answer = "apply" | "once" | "later" | "discard";

async function call<T>(method: string, url: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (devRole()) headers["X-Dev-Role"] = devRole();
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

const B = "/api/me/history-learning";
export const historyApi = {
  status: () => call<HistoryStatus>("GET", B),
  consent: (kind: ConsentKind, on: boolean) => call<HistoryStatus & { removed: Record<string, number> }>("PUT", `${B}/consent`, { kind, on }),
  ask: () => call<{ ask: HistoryCandidate | null }>("GET", `${B}/ask`),
  answer: (id: string, answer: Answer) => call<{ candidate: HistoryCandidate }>("POST", `${B}/candidates/${encodeURIComponent(id)}`, { answer }),
  addCase: (body: { kind: string; text: string; work_kind: string; source_ref: string; verified: boolean }) =>
    call<{ case: HistoryCase }>("POST", `${B}/cases`, body),
  deleteCase: (id: string) => call<{ deleted: string }>("DELETE", `${B}/cases/${encodeURIComponent(id)}`),
  compare: () => call<{ comparison: HistoryComparison }>("POST", `${B}/compare`),
  forget: () => call<HistoryStatus>("DELETE", B),
};

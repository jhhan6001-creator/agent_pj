// 4.19.0: 결과를 열어 본 AI 작업. 끝났는데 아직 열지 않은 작업 · 실패한 작업이 있으면 작업함을 오른쪽 맨 위로 올린다
import { useSyncExternalStore } from "react";
import type { BackgroundJob } from "../api/client";

const KEY = "rdax.jobsSeen";
const read = (): string[] => { try { const v = JSON.parse(localStorage.getItem(KEY) || "[]"); return Array.isArray(v) ? v : []; } catch { return []; } };
let seen = read();
const subs = new Set<() => void>();

export function markJobSeen(id: string): void {
  if (!id || seen.includes(id)) return;
  seen = [...seen, id].slice(-60);
  try { localStorage.setItem(KEY, JSON.stringify(seen)); } catch { /* ignore */ }
  subs.forEach((f) => f());
}
export const useJobsSeen = () => useSyncExternalStore((f) => { subs.add(f); return () => { subs.delete(f); }; }, () => seen);
export const jobsToCheck = (jobs: BackgroundJob[], done: string[]) => jobs.filter((j) => j.status !== "running" && !done.includes(j.job_id)).length;

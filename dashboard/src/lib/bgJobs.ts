// Platform 3.2.0 · 내 백그라운드 AI 작업함 (RD-AX 3.0 Phase 3)
//  · 서버가 요청자 본인 화면에만 보내는 bg_job 이벤트와 /api/me/jobs 응답을 한곳에 모은다
//  · 진행 중 먼저, 그다음 최신순. 본문은 담지 않는다 (제목 · 과제 · 상태 · 시각)
import { useSyncExternalStore } from "react";
import type { BackgroundJob, BusEvent } from "../api/client";

const MAX = 30;
let jobs: BackgroundJob[] = [];
const subs = new Set<() => void>();
const emit = () => subs.forEach((f) => f());

export function sortJobs(list: BackgroundJob[]): BackgroundJob[] {
  return [...list].sort((a, b) =>
    (a.status === "running" ? 0 : 1) - (b.status === "running" ? 0 : 1) || (b.started_at || "").localeCompare(a.started_at || ""));
}

/** 서버 목록으로 갈아 끼운다 (데스크 · 작업함을 다시 불러왔을 때) */
export function setBgJobs(list: BackgroundJob[]): void {
  jobs = sortJobs(list).slice(0, MAX);
  emit();
}

/** bg_job 이벤트 한 건을 반영한다. 끝난 작업이면 그 작업을 돌려준다 (알림용) */
export function feedBgJob(e: BusEvent): BackgroundJob | null {
  if (e.type !== "bg_job" || !e.job || !e.job.job_id) return null;
  const job = e.job as BackgroundJob;
  const prev = jobs.find((j) => j.job_id === job.job_id);
  jobs = sortJobs([job, ...jobs.filter((j) => j.job_id !== job.job_id)]).slice(0, MAX);
  emit();
  return job.status !== "running" && (!prev || prev.status === "running") ? job : null;
}

export function useBgJobs(): BackgroundJob[] {
  return useSyncExternalStore(
    (f) => { subs.add(f); return () => { subs.delete(f); }; },
    () => jobs,
    () => jobs,
  );
}

export const JOB_KIND_LABEL: Record<string, string> = {
  research: "조사", report: "보고서", ppt: "PPT", plan: "계획", command: "AI 지시", urgent: "긴급업무", other: "AI 작업",
};

// Platform 3.2.0 · 내 백그라운드 AI 작업함 (RD-AX 3.0 Phase 3)
//  · 서버가 요청자 본인 화면에만 보내는 bg_job 이벤트와 /api/me/jobs 응답을 한곳에 모은다
//  · 진행 중 먼저, 그다음 최신순. 본문은 담지 않는다 (제목 · 과제 · 상태 · 시각)
import { useSyncExternalStore } from "react";
import type { BackgroundJob, BusEvent } from "../api/client";

const MAX = 30;
const ARRIVED_MS = 2500;
const arrivedAt = new Map<string, number>(); // 보고 있는 동안 끝난 작업(4.59.0). 결과 그림이 한 번 튀어나올 때만 쓴다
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

/** 4.80.0: 일부 목록(홈 데스크의 최근 몇 건)을 덮어쓰지 않고 합친다. 전체는 lib/myWork 의 reloadMyJobs 가 갈아 끼운다 */
export function mergeBgJobs(list: BackgroundJob[]): void {
  const ids = new Set(list.map((j) => j.job_id));
  jobs = sortJobs([...list, ...jobs.filter((j) => !ids.has(j.job_id))]).slice(0, MAX);
  emit();
}

/** bg_job 이벤트 한 건을 반영한다. 끝난 작업이면 그 작업을 돌려준다 (알림용) */
export function feedBgJob(e: BusEvent): BackgroundJob | null {
  if (e.type !== "bg_job" || !e.job || !e.job.job_id) return null;
  const job = e.job as BackgroundJob;
  const prev = jobs.find((j) => j.job_id === job.job_id);
  jobs = sortJobs([job, ...jobs.filter((j) => j.job_id !== job.job_id)]).slice(0, MAX);
  emit();
  if (job.status === "done" && prev?.status === "running") arrivedAt.set(job.job_id, Date.now());
  return job.status !== "running" && (!prev || prev.status === "running") ? job : null;
}

/** 4.79.0: 서버가 돌려준 한 건으로 갈아 끼운다 (확인 표시 등) */
export function setBgJob(job: BackgroundJob): void {
  if (!job?.job_id) return;
  jobs = sortJobs([job, ...jobs.filter((j) => j.job_id !== job.job_id)]).slice(0, MAX);
  emit();
}

/** 4.79.0 (ADR 079): 이 작업이 끝났다고 알고 있는가. 모르는 작업은 false(요청 번호를 그대로 쓴다) */
export const bgJobFinished = (id: string): boolean => jobs.some((j) => j.job_id === id && j.status !== "running");

/** 방금 이 화면에서 끝난 작업인가 */
export const justArrived = (id: string): boolean => Date.now() - (arrivedAt.get(id) ?? 0) < ARRIVED_MS;

export function useBgJobs(): BackgroundJob[] {
  return useSyncExternalStore(
    (f) => { subs.add(f); return () => { subs.delete(f); }; },
    () => jobs,
    () => jobs,
  );
}

export const JOB_KIND_LABEL: Record<string, string> = {
  research: "조사", report: "보고서", ppt: "PPT", plan: "계획",
  circuit: "회로 설계", hw: "회로 설계", firmware: "펌웨어", fw: "펌웨어", flash: "보드 기록",
  housing: "기구 설계", cad: "기구 설계", lab: "시험 대조", sim: "시뮬레이션",
  bom: "부품 · 구매", parts: "부품 대장", procure: "구매 품의", image: "시각 자료",
  command: "AI 지시", urgent: "긴급업무", other: "AI 작업",
};

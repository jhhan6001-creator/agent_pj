// 4.19.0: 결과를 열어 본 AI 작업. 끝났는데 아직 열지 않은 작업 · 실패한 작업이 있으면 작업함을 오른쪽 맨 위로 올린다
// 4.79.0 (5.0 작업 단위 04 · 26장 U05, ADR 079): 확인 상태는 서버가 정한다(check_state · seen_at)
//  · 결과가 실제로 열렸을 때만 서버에 알린다. 기기마다 따로 두던 브라우저 저장값(rdax.jobsSeen)은 쓰지 않는다
//    → 휴대폰에서 연 결과는 PC 작업함에서도 「확인함」
//  · 승인 · 질문이 남은 결과는 열어도 「검토 필요」로 남는다
import { api, type BackgroundJob } from "../api/client";
import { setBgJob } from "./bgJobs";

export type JobCheck = NonNullable<BackgroundJob["check_state"]>;

/** 서버 판정. 옛 서버 응답(check_state 없음)은 상태 · seen_at 으로 같은 규칙을 따른다 — 순수 함수 */
export function jobCheck(j: BackgroundJob): JobCheck {
  if (j.check_state) return j.check_state;
  if (j.status === "running") return "running";
  if (j.status === "failed") return "failed";
  if (j.stale_steps?.length) return "basis_changed"; // 4.80.0: 입력 판이 바뀌어 일부 단계가 무효. 결과는 남기고 반영을 보류
  if (j.needs_review) return "needs_review";
  return j.seen_at ? "seen" : "to_check";
}

/** 사람이 볼 것: 아직 열지 않은 결과 · 열지 않은 실패 · 검토가 남은 결과 */
export const needsLook = (j: BackgroundJob): boolean => {
  const c = jobCheck(j);
  return c === "to_check" || c === "needs_review" || c === "basis_changed" || (c === "failed" && !j.seen_at);
};
export const jobsToCheck = (jobs: BackgroundJob[]): number => jobs.filter(needsLook).length;

/** 결과가 열린 뒤에 부른다. 실패해도 화면은 그대로(다음에 열 때 다시 알린다) */
export async function markJobSeen(job: BackgroundJob): Promise<void> {
  if (!job.job_id || job.status === "running" || job.seen_at) return;
  try {
    const out = await api.markJobSeen(job.job_id);
    if (out?.job) setBgJob(out.job);
  } catch { /* 확인 표시를 못 해도 결과 열기는 이미 끝났다 */ }
}

/** 작업함 밖(모바일 「최근 AI 결과」 전문 시트 등)에서 결과를 연 경우. 작업 번호만 안다 */
export function markJobIdSeen(jobId: string | undefined): void {
  if (!jobId) return;
  void api.markJobSeen(jobId).then((out) => { if (out?.job) setBgJob(out.job); }).catch(() => undefined);
}

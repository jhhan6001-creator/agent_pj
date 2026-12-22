// Platform 3.2.0 · RD-AX 3.0 Phase 3: 내 백그라운드 AI 작업함
//  · 코파일럿 · 데스크 · 과제 지시로 시켜 둔 조사 · 보고서 · PPT 작업을 진행 중 먼저 보여 준다 (본인 작업만)
//  · 실시간: 서버의 bg_job 이벤트(요청자 본인 화면에만) → lib/bgJobs 저장소. 끝나면 App 이 알림을 띄운다
//  · 결과 열기: 그 과제 「결과 파일 또는 관련」 탭으로 바로 간다
import { ChevronRight, Loader2 } from "lucide-react";
import { IconApprove, IconFail } from "./icons/AxIcons";
import type { BackgroundJob } from "../api/client";
import { JOB_KIND_LABEL, useBgJobs } from "../lib/bgJobs";
import { requestProjectTab } from "../lib/copilotBus";
import { jobsToCheck, markJobSeen, useJobsSeen } from "../lib/jobsSeen";
import { jobAgentKey } from "../lib/tactileAssets";
import { openCopilot } from "../lib/copilotBus";
import { TactileIcon } from "./fx/TactileIcon";

function since(iso: string): string {
  const t = Date.parse(iso);
  if (!Number.isFinite(t)) return "";
  const min = Math.max(0, Math.round((Date.now() - t) / 60000));
  if (min < 1) return "방금";
  if (min < 60) return `${min}분 전`;
  const h = Math.round(min / 60);
  return h < 24 ? `${h}시간 전` : `${Math.round(h / 24)}일 전`;
}

export default function BackgroundJobTray({ onOpen, mobile = false, limit = 6 }: {
  onOpen: (projectId: string) => void; mobile?: boolean; limit?: number;
}) {
  const jobs = useBgJobs();
  const shown = jobs;
  const running = jobs.filter((j) => j.status === "running").length;
  const toCheck = jobsToCheck(jobs, useJobsSeen());
  const open = (j: BackgroundJob) => {
    if (j.status !== "running") markJobSeen(j.job_id);
    if (!j.project_id) return;
    if (j.result_url?.startsWith("/static/workspace/")) {
      window.open(j.result_url, "_blank", "noopener,noreferrer");
      return;
    }
    if (j.kind === "plan") requestProjectTab(j.project_id, "plan");
    else if (j.status === "done" && ["ppt", "report"].includes(j.kind)) requestProjectTab(j.project_id, "files");
    else requestProjectTab(j.project_id, "flow");
    onOpen(j.project_id);
  };
  return (
    <div className={`panel ${mobile ? "p-4" : "p-5"}`} data-desk="jobs" aria-live="polite">
      <div className="mb-2.5 flex items-baseline justify-between gap-2">
        <h2 className="text-t3 text-fg-strong">내 백그라운드 AI 작업함</h2>
        <span className="text-xs text-fg-muted">{[toCheck ? `확인 필요 ${toCheck}건` : "", running ? `진행 중 ${running}건` : ""].filter(Boolean).join(" · ") || "진행 중인 작업 없음"}</span>
      </div>
      {shown.length === 0 ? (
        <div className="space-y-3">
          <p className="text-sm text-fg-muted">코파일럿이나 위 버튼으로 시킨 조사 · 보고서 · PPT 작업이 여기에 모입니다.</p>
          <button type="button" className="btn-ghost" onClick={openCopilot}>코파일럿에 작업 맡기기</button>
        </div>
      ) : (
        <ul style={{ maxHeight: limit * 72, overflowY: "auto" }} className="divide-y divide-line">
          {shown.map((j) => (
            <li key={j.job_id}>
              <button type="button" disabled={!j.project_id} onClick={() => open(j)}
                className="flex w-full items-center gap-3 py-2.5 text-left disabled:cursor-default">
                {/* 4.17.0 맡은 에이전트 3D 아이콘(40px, 장식). 상태는 옆 lucide 아이콘과 글자가 말한다 */}
                <TactileIcon agent={jobAgentKey(j.kind)} size={40} />
                {j.status === "running" ? <Loader2 className="h-4 w-4 shrink-0 animate-spin motion-reduce:animate-none text-accent-icon" aria-label="진행 중" />
                  : j.status === "done" ? <IconApprove className="h-4 w-4 shrink-0 text-ok" aria-label="완료" />
                  : <IconFail className="h-4 w-4 shrink-0 text-danger" aria-label="실패" />}
                <span className="min-w-0 flex-1">
                  <span className={`block truncate text-sm ${j.status === "running" ? "text-fg-strong" : "text-fg-muted"}`}>{j.title}</span>
                  <span className="block truncate text-xs text-fg-muted">
                    {JOB_KIND_LABEL[j.kind] ?? "AI 작업"} · {j.status === "running" ? `${since(j.started_at)} 시작` : `${since(j.finished_at)} ${j.status === "done" ? "완료" : "실패"}`}
                    {j.status !== "running" && j.message ? ` · ${j.message}` : ""}
                  </span>
                </span>
                {j.project_id && <ChevronRight className="h-4 w-4 shrink-0 text-fg-subtle" aria-hidden />}
              </button>
              {/* 4.14.0 10.1: 실행 중 항목 아래 쓸기 선(엔진 청록 · 내 AI 파랑) */}
              {j.status === "running" && <div className="light-sweep mb-2" data-source={j.source === "personal" ? "personal" : "engine"} data-state="run" aria-hidden />}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// Platform 3.2.0 · RD-AX 3.0 Phase 3: 내 백그라운드 AI 작업함
//  · 코파일럿 · 데스크 · 과제 지시로 시켜 둔 조사 · 보고서 · PPT 작업을 진행 중 먼저 보여 준다 (본인 작업만)
//  · 실시간: 서버의 bg_job 이벤트(요청자 본인 화면에만) → lib/bgJobs 저장소. 끝나면 App 이 알림을 띄운다
//  · 결과 열기: 그 과제 「결과 파일 또는 관련」 탭으로 바로 간다
//  4.30.0 (ADR 050): 상태는 오른쪽 글자 하나로만 말한다(확인 필요 · 진행 중 · 실패 · 확인함). 아이콘 옆의 작은 상태 그림은 뺐다.
//    도는 중 · 실패한 줄은 선 그림(KindMark), 끝난 줄은 결과물 그림(ResultArt · 4.59.0 ADR 061). 제목은 두 줄까지 보인다
//  4.79.0 (ADR 079 · 26장 U05): 확인은 결과가 열렸을 때만. 파일 결과는 파일을 실제로 받을 수 있을 때만 「확인함」,
//    승인 · 질문이 남은 결과는 열어도 「검토 필요」. 서버 재시작으로 멈춘 작업은 「멈춤」과 그 이유를 보인다
import { ChevronRight } from "lucide-react";
import { fmtAgo, type BackgroundJob } from "../api/client";
import { resultLine } from "../lib/aiActivity";
import { JOB_KIND_LABEL, justArrived, useBgJobs } from "../lib/bgJobs";
import { jobCheck, jobsToCheck, markJobSeen } from "../lib/jobsSeen";
import { knit } from "../lib/text";
import { taskIcon } from "../lib/workIcons";
import { openCopilot, requestProjectTab } from "../lib/copilotBus";
import { KindMark } from "./AgentMark";
import { artOfKind } from "./fx/fxClips";
import ResultArt from "./fx/ResultArt";
import { Word } from "./ui";

export default function BackgroundJobTray({ onOpen, limit = 6 }: {
  onOpen: (projectId: string) => void; limit?: number;
}) {
  const jobs = useBgJobs();
  const running = jobs.filter((j) => j.status === "running").length;
  const toCheck = jobsToCheck(jobs);
  const open = (j: BackgroundJob) => {
    if (!j.project_id) return;
    if (j.result_url?.startsWith("/static/workspace/")) {
      const url = j.result_url;
      window.open(url, "_blank", "noopener,noreferrer");
      // 새 창이 실제로 열렸는지는 알 수 없다. 파일을 받을 수 있을 때만 확인으로 본다
      if (j.status !== "running") {
        void fetch(url, { method: "HEAD", credentials: "same-origin" })
          .then((r) => { if (r.ok) void markJobSeen(j); }).catch(() => undefined);
      }
      return;
    }
    if (j.status !== "running") void markJobSeen(j); // 앱 안의 결과 탭은 이 자리에서 바로 열린다
    if (j.kind === "plan") requestProjectTab(j.project_id, "plan");
    else if (j.status === "done" && ["ppt", "report"].includes(j.kind)) requestProjectTab(j.project_id, "files");
    else requestProjectTab(j.project_id, "flow");
    onOpen(j.project_id);
  };
  return (
    <div className="panel overflow-hidden" data-desk="jobs" aria-live="polite">
      <div className="sec-h">
        <h2>내 백그라운드 AI 작업함</h2>
        <span className="sec-n num">{[toCheck ? `확인 필요 ${toCheck}건` : "", running ? `진행 중 ${running}건` : ""].filter(Boolean).join(" · ") || (jobs.length ? `${jobs.length}건` : "")}</span>
      </div>
      {jobs.length === 0 ? (
        <div className="space-y-3 px-5 py-4 max-md:px-4">
          <p className="text-sm text-fg-muted">코파일럿이나 위 버튼으로 시킨 조사 · 보고서 · PPT 작업이 여기에 모입니다.</p>
          <button type="button" className="btn-ghost" onClick={openCopilot}>코파일럿에 작업 맡기기</button>
        </div>
      ) : (
        <ul style={{ maxHeight: limit * 72, overflowY: "auto" }} className="divide-y divide-line">
          {jobs.map((j) => (
            <li key={j.job_id}>
              <button type="button" disabled={!j.project_id} onClick={() => open(j)}
                className="hover-row flex w-full items-center gap-3 px-5 py-3 text-left disabled:cursor-default max-md:px-4">
                {j.status === "done" ? <ResultArt art={artOfKind(j.kind)} arrive={justArrived(j.job_id)} className="fx-row" />
                  : <span className="fx-row"><KindMark icon={taskIcon(j.kind)} size={36} lit={j.status === "running" ? "run" : false} /></span>}
                <span className="min-w-0 flex-1">
                  <span className="line-clamp-2 break-keep text-t4 font-semibold text-fg-strong">{j.title}</span>
                  <span className="line-clamp-2 break-keep text-t5 text-fg-muted">
                    {knit([JOB_KIND_LABEL[j.kind] ?? "AI 작업",
                      j.status === "running" ? `${fmtAgo(j.started_at)} 시작` : `${fmtAgo(j.finished_at)} ${j.status === "done" ? "완료" : "멈춤"}`,
                      j.status !== "running" && j.message && resultLine(j)].filter(Boolean).join(" · "))}
                  </span>
                </span>
                {(() => {
                  const c = jobCheck(j);
                  if (c === "running") return <Word tone="run" shape="run">진행 중</Word>;
                  if (c === "failed") return <Word tone="danger" shape="stop">{j.result_kind === "cancelled" ? "중단" : j.interrupted ? "멈춤" : "실패"}</Word>;
                  if (c === "needs_review") return <Word tone="accent" shape="ok">검토 필요</Word>;
                  return c === "seen" ? <Word>확인함</Word> : <Word tone="accent" shape="ok">확인 필요</Word>;
                })()}
                {j.project_id && <ChevronRight className="h-4 w-4 shrink-0 text-fg-subtle" aria-hidden />}
              </button>
              {/* 4.14.0 10.1: 실행 중 항목 아래 쓸기 선(엔진 청록 · 내 AI 파랑) */}
              {j.status === "running" && <div className="light-sweep mx-5 mb-2 max-md:mx-4" data-source={j.source === "personal" ? "personal" : "engine"} data-state="run" aria-hidden />}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

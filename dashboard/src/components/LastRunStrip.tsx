// Platform 4.29.0 · 「최근 AI 작업」 한 줄 (ADR 049): 무엇을 시켰고 어떻게 끝났는지만 적는다.
//  탈이 났거나 사람이 이어 갈 일(children)이 있을 때만 판으로 떠오른다. 휴대폰은 한 줄 전체가 단추이고 자세한 내용은 시트에서 본다.
import type { ReactNode } from "react";
import { fmtAgo, type Flow } from "../api/client";
import { IconNext } from "./icons/AxIcons";

const RUN_LABEL: Record<string, string> = { completed: "완료", direct: "답변 완료", gate: "승인 대기", error: "실패", failed: "실패", interrupted: "중단", cancelled: "취소",
  blocked: "차단", clarify: "답변 대기" };
const RUN_BAD = new Set(["error", "failed", "blocked"]);

/** 마지막 실행의 이름과 색 (순수 함수) */
export function lastRunState(status: string | undefined, busy: boolean): { label: string; tone: "danger" | "warn" | "run" | "neutral" } {
  if (!status) return { label: "첫 실행 전", tone: "neutral" };
  if (status === "running") return busy ? { label: "진행 중", tone: "run" } : { label: "실행 상태 확인 필요", tone: "warn" };
  return { label: RUN_LABEL[status] ?? "기록 확인", tone: RUN_BAD.has(status) ? "danger" : status === "gate" || status === "clarify" ? "warn" : "neutral" };
}

export function LastRunText({ flow, empty = "" }: { flow: Flow; empty?: string }) {
  if (!flow.last_run_status) return empty ? <span className="min-w-0 truncate text-fg-muted" title={empty}>{empty}</span> : null;
  const what = flow.last_intent || (flow.health?.damaged ? "이전 지시를 읽을 수 없습니다" : "AI 작업");
  return <span className="min-w-0 truncate text-fg" title={what}>{what}</span>;
}

export default function LastRunStrip({ flow, busy, compact = false, track, note, onHistory, onSteps, children }: {
  flow: Flow; busy: boolean; compact?: boolean; track?: ReactNode; note?: string; onHistory: () => void; onSteps: () => void; children?: ReactNode;
}) {
  const st = lastRunState(flow.last_run_status, busy);
  const chip = <span className="chip shrink-0" data-tone={st.tone}>{st.label}</span>;
  const ago = flow.last_activity && <span className="shrink-0 text-t5 text-fg-muted">{fmtAgo(flow.last_activity)}</span>;
  const recent = flow.recent_done?.length ? <>최근 완료 · {flow.recent_done.map((r) => <span key={r.id} className="mr-3 inline-block">{r.title} ({fmtAgo(r.at)})</span>)}</> : flow.last_run_status ? note : "";
  return (
    <section aria-label="최근 AI 작업" className={children ? "panel space-y-3 p-4 text-t4-sub" : "border-t border-line pt-2 text-t4-sub"}>
      {compact ? (
        <button type="button" onClick={onSteps} className="grid min-h-[44px] w-full content-center text-left">
          <span className="flex items-center gap-2"><span className="text-t5 text-fg-muted">최근 AI 작업</span>{chip}{ago}
            <span className="ml-auto inline-flex shrink-0 items-center gap-0.5 text-t5 text-fg-muted">단계 보기<IconNext className="h-4 w-4" /></span></span>
        </button>
      ) : (
        <div className="flex min-h-[2.4rem] items-center gap-3">
          <h2 className="shrink-0 text-t5 text-fg-muted">최근 AI 작업</h2>{chip}<LastRunText flow={flow} empty={note} />{ago}
          {track && <div className="ml-auto flex w-64 shrink-0 items-center gap-3 text-t5 text-fg-muted"><span className="shrink-0">AI 산출물 단계</span>{track}</div>}
          <button type="button" className={`btn-ghost shrink-0 ${track ? "" : "ml-auto"}`} onClick={onHistory}>{flow.health?.can_retry ? "실행 이력 · 재시도" : "실행 이력"}</button>
        </div>
      )}
      {!compact && !children && recent && <p className="pb-1 text-t5 text-fg-muted">{recent}</p>}
      {children}
    </section>
  );
}

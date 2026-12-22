// Platform 4.19.0 · 과제 머리 한 줄(계획 4.2): 현재 단계 · 담당 · 마감 · 다음 행동. 비어 있는 값은 감추지 않고 무엇이 빠졌는지 적는다.
import { dday, type Flow, type PlanResponse, type Project } from "../api/client";

export type StageTab = "plan" | "spec" | "files" | "flow";
export interface StageNow { stage: string; pos: string; owner: string; due: string; next: string; tab: StageTab; urgent: boolean }

export function stageNow({ flow, plan, project, pmName = "", busy, canApprove, canArtifacts }: {
  flow: Flow | null; plan: PlanResponse | null; project?: Project; pmName?: string; busy: boolean; canApprove: boolean; canArtifacts: boolean;
}): StageNow | null {
  if (!flow) return null;
  const g = plan?.gps?.agreed ? plan.gps : null;
  const cur = g?.current ?? null;
  const at = Math.min(flow.current_index, flow.stages.length - 1);
  const done = !!g?.all_done || (!g && flow.stages.length > 0 && flow.stages.every((s) => s.status === "done"));
  const waiting = project?.signal === "gate_waiting";
  const review: StageTab = canArtifacts ? "files" : "flow";
  const [next, tab]: [string, StageTab] = waiting ? [canApprove ? "승인할 결과 검토" : "팀장 승인을 기다리는 중", review]
    : busy ? ["AI 결과를 기다리는 중", "flow"]
    : cur?.status === "blocked" ? ["막힌 이유 확인", "plan"]
    : done ? ["완료한 결과 보기", review]
    : plan?.plan && !g ? ["과제 계획 합의", "plan"]
    : cur ? [cur.stage_deliverable ? `산출물 준비 · ${cur.stage_deliverable}` : "완료 기준 확인", "plan"]
    : canArtifacts ? ["조건과 입력자료 확인", "spec"] : ["실행 과정 확인", "flow"];
  return {
    stage: done ? "모든 단계 완료" : cur?.title || flow.stages[at]?.label || "단계 없음",
    pos: g ? `${Math.min(cur?.seq ?? g.total, g.total)}/${g.total}` : flow.stages.length ? `${at + 1}/${flow.stages.length}` : "",
    owner: cur ? cur.owner_name || cur.discipline_label : pmName,
    due: cur?.due_date ?? "", next, tab, urgent: waiting || cur?.status === "blocked",
  };
}

export default function StageLine({ now, onOpen }: { now: StageNow | null; onOpen: (t: StageTab) => void }) {
  if (!now) return <div className="min-h-[2.2rem] text-t4-sub text-fg-muted" role="status">현재 단계를 불러오는 중</div>;
  const d = dday(now.due);
  const late = !!d && d.n < 0;
  return (
    <dl data-stage-line className="flex min-h-[2.2rem] flex-wrap items-center gap-x-4 gap-y-1 text-t4-sub text-fg">
      <div className="flex min-w-0 items-baseline gap-1.5"><dt className="shrink-0 text-t5 text-fg-muted">현재 단계</dt>
        <dd className="break-keep font-semibold text-fg-strong">{now.stage}{now.pos && <span className="num ml-1.5 font-normal text-fg-muted">{now.pos}</span>}</dd></div>
      <div className="flex items-baseline gap-1.5"><dt className="text-t5 text-fg-muted">담당</dt>
        <dd className={now.owner ? "" : "text-warn"}>{now.owner || "담당자 지정 필요"}</dd></div>
      <div className="flex items-baseline gap-1.5"><dt className="text-t5 text-fg-muted">마감</dt>
        <dd className={`num ${late ? "text-danger" : now.due ? "" : "text-fg-muted"}`}>{now.due ? <>{now.due.slice(5).replace("-", "/")} <span className={late ? "" : "text-fg-muted"}>{late ? `${-d!.n}일 지남` : d?.label}</span></> : "기한 미정"}</dd></div>
      <div className="flex min-w-0 items-center gap-1.5 max-md:basis-full"><dt className="shrink-0 text-t5 text-fg-muted">다음 행동</dt>
        <dd className="min-w-0"><button type="button" onClick={() => onOpen(now.tab)}
          className={`max-w-full max-md:min-h-[44px] break-keep rounded-md py-1 text-left font-medium underline-offset-2 hover:underline ${now.urgent ? "text-warn" : "text-accent"}`}>{now.next}</button></dd></div>
    </dl>
  );
}

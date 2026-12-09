// v0.6: 직관적 가로형 프로젝트 흐름 바 — [1. 과제 발의] → … → [5. 경영진 PPT]
// 단계별 상태 배지(완료/진행중/충돌·반려/승인 대기) + 연결된 세부 산출물 개수. 단계 클릭 → 산출물 드릴다운.
import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, ChevronRight, Circle, Clock, Loader2, Workflow } from "lucide-react";
import { api, fmtTime, type Flow, type StageStatus } from "../api/client";
import { Card, Empty } from "./ui";

const STATUS: Record<StageStatus, { label: string; cls: string; icon: typeof Circle }> = {
  done: { label: "완료", cls: "border-emerald-500/70 bg-emerald-950/50 text-emerald-200", icon: CheckCircle2 },
  in_progress: { label: "진행중", cls: "border-sky-400/80 bg-sky-950/60 text-sky-200", icon: Loader2 },
  conflict: { label: "충돌·반려", cls: "border-rose-500/80 bg-rose-950/60 text-rose-200", icon: AlertTriangle },
  waiting: { label: "승인 대기", cls: "border-amber-400/80 bg-amber-950/50 text-amber-200", icon: Clock },
  todo: { label: "대기 전", cls: "border-slate-700 bg-slate-900 text-slate-400", icon: Circle },
};

const TYPE_LABEL: Record<string, string> = {
  research: "기술 리서치", business: "사업성", prd: "PRD", hw: "HW 검토", fw: "FW 검토", me: "기구 검토",
  wbs: "WBS", ppt: "경영진 PPT", detail: "세부 산출물",
};

export default function FlowPipelineBar({ projectId, tick, onOpenPipeline, onOpenStudio }: {
  projectId: string; tick: number; onOpenPipeline: () => void; onOpenStudio: () => void;
}) {
  const [flow, setFlow] = useState<Flow | null>(null);
  const [err, setErr] = useState("");
  const [sel, setSel] = useState<string | null>(null);

  useEffect(() => {
    if (!projectId) return;
    api.flow(projectId).then((f) => { setFlow(f); setErr(""); }).catch((e) => setErr(e.message));
  }, [projectId, tick]);

  if (!projectId) return <Card title="프로젝트 흐름" icon={<Workflow className="h-4 w-4 text-sky-400" />}><Empty>과제를 선택하세요.</Empty></Card>;
  const stage = flow?.stages.find((s) => s.key === sel) ?? null;

  return (
    <Card title={<>프로젝트 흐름 · <span className="text-sky-300">{flow?.project_name ?? projectId}</span></>}
      icon={<Workflow className="h-4 w-4 text-sky-400" />}
      right={
        <div className="flex items-center gap-2 text-xs font-normal">
          {flow?.busy && <span className="rounded bg-sky-900/60 px-2 py-0.5 text-sky-200">실행 중…</span>}
          {!!flow?.spec_conflicts && <span className="rounded bg-rose-900/60 px-2 py-0.5 text-rose-200">스펙 충돌 {flow.spec_conflicts}건</span>}
          <button className="btn-ghost py-0.5 text-xs" onClick={onOpenPipeline}>에이전트 흐름도</button>
        </div>
      }>
      {err ? <Empty>{err}</Empty> : !flow ? <Empty>불러오는 중…</Empty> : (
        <div className="p-4">
          <ol className="flex flex-col gap-2 lg:flex-row lg:items-stretch">
            {flow.stages.map((s, i) => {
              const m = STATUS[s.status];
              const Icon = m.icon;
              const current = i === flow.current_index && s.status !== "done";
              return (
                <li key={s.key} className="flex flex-1 items-center gap-2">
                  <button onClick={() => setSel(sel === s.key ? null : s.key)}
                    aria-pressed={sel === s.key}
                    className={`flex w-full flex-col rounded-xl border px-3 py-2.5 text-left transition hover:brightness-125 ${m.cls} ${
                      sel === s.key ? "ring-2 ring-sky-400/70" : ""} ${current ? "shadow-[0_0_0_1px_rgba(56,189,248,0.4)]" : ""}`}>
                    <span className="text-[11px] text-slate-400">{i + 1}단계</span>
                    <span className="text-sm font-semibold text-slate-100">{s.label}</span>
                    <span className="mt-1 flex items-center gap-1.5 text-xs">
                      <Icon className={`h-3.5 w-3.5 ${s.status === "in_progress" ? "animate-spin" : ""}`} />
                      {m.label}
                      <span className="ml-auto rounded bg-slate-950/60 px-1.5 text-[11px] text-slate-300" title="연결된 산출물">
                        📎 {s.artifact_count}
                      </span>
                    </span>
                  </button>
                  {i < flow.stages.length - 1 && <ChevronRight className="hidden h-5 w-5 shrink-0 text-slate-600 lg:block" />}
                </li>
              );
            })}
          </ol>
          {stage && (
            <div className="mt-3 rounded-lg border border-slate-800 bg-slate-950/60 p-3">
              <div className="mb-2 flex items-center gap-2 text-sm font-semibold text-slate-200">
                {stage.label} · 세부 산출물 {stage.artifact_count}건
                <button className="btn-ghost ml-auto py-0.5 text-xs" onClick={onOpenStudio}>스펙·산출물 스튜디오에서 보기</button>
              </div>
              {stage.artifacts.length === 0 ? (
                <div className="text-xs text-slate-500">{stage.key === "ideation" ? "PoC 헌장(핵심 가설·예산·일정)이 이 단계의 기준입니다." : "아직 연결된 산출물이 없습니다."}</div>
              ) : (
                <ul className="divide-y divide-slate-800 text-sm">
                  {stage.artifacts.map((a) => (
                    <li key={a.artifact_id} className="flex items-center gap-2 py-1.5">
                      <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[11px] text-slate-300">{TYPE_LABEL[a.artifact_type] ?? a.artifact_type} v{a.version}</span>
                      <span className="min-w-0 flex-1 truncate text-slate-200">{a.title}</span>
                      {a.sub_category && <span className="text-[11px] text-slate-500">{a.sub_category}</span>}
                      <span className={`text-[11px] ${a.status === "rejected" ? "text-rose-300" : a.status === "draft" ? "text-slate-400" : "text-emerald-300"}`}>{a.status}</span>
                      <span className="text-[11px] text-slate-500">{fmtTime(a.created_at)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      )}
    </Card>
  );
}

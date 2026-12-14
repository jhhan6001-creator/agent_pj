// 탭 2: 실시간 에이전트 흐름도 — React Flow DAG (Router → Squad A/B/C → Reviewer → Human Gate) + 노드 상세 패널
import { useAuth } from "../context/AuthContext";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Background, Controls, Handle, MiniMap, Position, ReactFlow, type Edge, type Node, type NodeProps,
} from "@xyflow/react";
import { Bot, GitBranch, History, RotateCcw, ShieldCheck, Square, UserCheck, Workflow } from "lucide-react";
import { api, fmtTime, RETRYABLE_RUN, type BusEvent, type ExecEvent, type FlowNodeData, type Pipeline, type Project } from "../api/client";
import { Card, Empty, STATUS_META, StatusPill } from "../components/ui";
import { ProviderMark } from "../components/ProviderMark";
import { useIsMobile } from "../hooks/useIsMobile";

type AgentNode = Node<FlowNodeData, "agent">;

const KIND_ICON = { router: GitBranch, agent: Bot, reviewer: ShieldCheck, gate: UserCheck };
const SQUAD_TAG: Record<string, string> = { A: "Squad A · 기획", B: "Squad B · 설계", C: "Squad C · 실행" };

function AgentNodeView({ data, selected }: NodeProps<AgentNode>) {
  const meta = STATUS_META[data.status] ?? STATUS_META.idle;
  const Icon = KIND_ICON[data.kind] ?? Bot;
  return (
    <div className={`w-[200px] rounded-none border-2 px-3 py-2 shadow-lg ${meta.cls} ${selected ? "ring-2 ring-white/60" : ""}`}>
      <Handle type="target" position={Position.Left} className="!bg-zinc-500" />
      <div className="flex items-center gap-2">
        <Icon className="h-4 w-4 shrink-0" />
        <div className="truncate text-sm font-semibold">{data.label}</div>
      </div>
      <div className="mt-1 flex items-center justify-between text-xs opacity-80">
        <span>{data.squad ? SQUAD_TAG[data.squad] ?? data.squad : data.kind === "gate" ? "팀장 승인" : data.kind === "reviewer" ? "교차 모델 감사" : "의도 분석"}</span>
        <span className="font-medium">{meta.label}</span>
      </div>
      {data.message && <div className="mt-1 line-clamp-2 text-xs opacity-70">{data.message}</div>}
      <Handle type="source" position={Position.Right} className="!bg-zinc-500" />
    </div>
  );
}

const nodeTypes = { agent: AgentNodeView };

/** 1.7.0 모바일(767px 이하): React Flow 대신 세로 아코디언 타임라인 — 터치 스크롤과 충돌하지 않고 노드가 겹치지 않는다 */
export function orderNodes<T extends { position: { x: number; y: number } }>(nodes: T[]): T[] {
  return [...nodes].sort((a, b) => a.position.x - b.position.x || a.position.y - b.position.y);
}

function MobileFlow({ nodes, events, sel, setSel }: { nodes: AgentNode[]; events: ExecEvent[]; sel: string; setSel: (id: string) => void }) {
  return (
    <ol className="relative divide-y divide-line" aria-label="에이전트 진행 단계">
      {orderNodes(nodes).map((n, i) => {
        const open = sel === n.id;
        const evs = events.filter((e) => (["router", "reviewer", "human_gate"].includes(n.id) ? e.agent_id === n.id : e.task_id === n.id)).slice(-5).reverse();
        return (
          <li key={n.id}>
            <button className="flex min-h-[52px] w-full items-center gap-3 px-4 py-2 text-left active:bg-[#1C1C21]" aria-expanded={open}
              onClick={() => setSel(open ? "" : n.id)}>
              <span className="mono w-5 shrink-0 text-xs text-zinc-500">{i + 1}</span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-base text-zinc-100">{n.data.label}</span>
                <span className="block truncate text-xs text-zinc-400">{n.data.squad ? SQUAD_TAG[n.data.squad] ?? n.data.squad : n.data.kind === "gate" ? "팀장 승인" : n.data.kind === "reviewer" ? "교차 모델 검토" : "의도 분석"}</span>
              </span>
              <StatusPill status={n.data.status} />
            </button>
            {open && (
              <div className="space-y-2 bg-ink-900 px-4 pb-3 pt-1 text-sm">
                {n.data.message && <p className="text-zinc-300">{n.data.message}</p>}
                {n.data.instruction && <p className="text-xs text-zinc-400">지시: {n.data.instruction}</p>}
                {evs.map((e) => <div key={e.id} className="flex gap-2 text-xs"><span className="mono text-zinc-500">{fmtTime(e.created_at)}</span><span className="text-zinc-300">{e.message || e.status}</span></div>)}
              </div>
            )}
          </li>
        );
      })}
    </ol>
  );
}

interface Props {
  projectId: string;
  project?: Project;
  tick: number;
  progress: BusEvent[];
  toast: (t: string, tone?: "info" | "ok" | "err") => void;
}

export default function LivePipeline({ projectId, project, tick, progress, toast }: Props) {
  const canRun = useAuth().can("run_commands");
  const mobile = useIsMobile();
  const [data, setData] = useState<Pipeline | null>(null);
  const [runId, setRunId] = useState<string>("");
  const [sel, setSel] = useState<string>("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    if (!projectId) return;
    try {
      setData(await api.pipeline(projectId, runId || undefined));
      setError("");
    } catch (e: any) {
      setError(e.message);
    }
  }, [projectId, runId]);

  useEffect(() => {
    setRunId("");
    setSel("");
  }, [projectId]);
  useEffect(() => {
    load();
  }, [load, tick]);

  const nodes: AgentNode[] = useMemo(
    () => (data?.nodes ?? []).map((n) => ({ ...n, type: "agent" as const, selected: n.id === sel })),
    [data, sel],
  );
  const edges: Edge[] = useMemo(
    () =>
      (data?.edges ?? []).map((e) => ({
        ...e,
        style: { stroke: e.animated ? "#38bdf8" : "#475569", strokeWidth: e.animated ? 2 : 1.5 },
      })),
    [data],
  );

  const selNode = data?.nodes.find((n) => n.id === sel);
  const taskEvents: ExecEvent[] = useMemo(() => {
    if (!data || !selNode) return [];
    const id = selNode.id;
    return data.events.filter((e) =>
      ["router", "reviewer", "human_gate"].includes(id) ? e.agent_id === id : e.task_id === id,
    );
  }, [data, selNode]);
  const reviewEvents = useMemo(
    () => (data && selNode?.data.task_id ? data.events.filter((e) => e.agent_id === "reviewer" && e.task_id === selNode.data.task_id) : []),
    [data, selNode],
  );
  const lastSummary = [...taskEvents].reverse().find((e) => e.data?.summary)?.data.summary;
  const runProgress = progress.filter((p) => p.project_id === projectId).slice(-12);

  const rerun = async () => {
    if (!data?.run || !selNode?.data.task_id) return;
    try {
      await api.rerun(projectId, data.run.run_id, selNode.data.task_id);
      toast(`${selNode.data.label} 재실행을 시작했습니다.`, "ok");
      setRunId("");
    } catch (e: any) {
      toast(`재실행 실패: ${e.message}`, "err");
    }
  };

  // v0.61: [작업 중단] / [이 단계부터 재시도]
  const [busyBtn, setBusyBtn] = useState(false);
  const stopRun = async () => {
    if (!window.confirm("실행 중인 에이전트를 멈출까요? 이미 끝난 단계 결과는 남습니다.")) return;
    setBusyBtn(true);
    try {
      const r = await api.cancelRun(projectId);
      toast(r.message || "작업 중단을 요청했습니다.", "ok");
    } catch (e: any) {
      toast(`중단 실패: ${e.message}`, "err");
    } finally {
      setBusyBtn(false);
    }
  };
  const retry = async () => {
    if (!data?.run) return;
    setBusyBtn(true);
    try {
      await api.retryRun(projectId, data.run.run_id);
      toast("실패한 단계부터 다시 실행합니다.", "ok");
      setRunId("");
    } catch (e: any) {
      toast(`재시도 실패: ${e.message}`, "err");
    } finally {
      setBusyBtn(false);
    }
  };
  const runStatus = data?.run?.status ?? "";
  const canRetry = canRun && !!data?.run && RETRYABLE_RUN.includes(runStatus) && !project?.busy;
  const failEvent = [...(data?.events ?? [])].reverse().find((e) => ["failed", "blocked", "cancelled"].includes(e.status));

  if (!projectId) return <Empty>과제를 선택하세요.</Empty>;

  return (
    <div className="grid gap-5 xl:grid-cols-[1fr_380px]">
      <div className="space-y-5">
        <Card
          title={<>실시간 에이전트 흐름도 <span className="font-normal text-zinc-400">· {project?.project_name ?? projectId}</span></>}
          icon={<Workflow className="h-4 w-4 text-zinc-400" />}
          right={<>
            {project?.busy && canRun && (
              <button className="btn-ghost border-rose-700 py-1 text-xs text-rose-200 hover:bg-rose-950" onClick={stopRun} disabled={busyBtn}
                title="실행 중인 AI 분석 단계를 즉시 안전하게 멈춥니다">
                <Square className="h-3.5 w-3.5" /> 작업 중단
              </button>
            )}
            <select className="input w-80 py-1 text-xs max-md:w-full" value={runId} onChange={(e) => setRunId(e.target.value)}>
              <option value="">최신 실행 (실시간 따라가기)</option>
              {data?.runs.map((r) => (
                <option key={r.run_id} value={r.run_id}>
                  {fmtTime(r.started_at)} · {r.intent.slice(0, 30)} [{r.status}]
                </option>
              ))}
            </select>
          </>}
        >
          {canRetry && (
            <div className="flex flex-wrap items-center gap-3 border-b border-rose-900/60 bg-rose-950/40 px-4 py-2.5 text-sm text-rose-100">
              <span>
                {runStatus === "cancelled" ? "작업이 중단되었습니다." : runStatus === "blocked" ? "일일 비용 한도로 멈췄습니다." :
                  runStatus === "interrupted" ? "프로그램 재시작으로 실행이 끊겼습니다." : "일부 단계가 실패했습니다."}
                {failEvent?.message && <span className="text-rose-300"> {failEvent.agent_id}: {failEvent.message.slice(0, 120)}</span>}
              </span>
              <button className="btn-primary ml-auto py-1 text-xs" onClick={retry} disabled={busyBtn}>
                <RotateCcw className="h-3.5 w-3.5" /> 이 단계부터 재시도
              </button>
            </div>
          )}
          <div className={mobile ? "" : "h-[560px]"}>
            {error ? (
              <Empty>{error}</Empty>
            ) : mobile && data?.run ? (
              <MobileFlow nodes={nodes} events={data.events} sel={sel} setSel={setSel} />
            ) : error ? (
              <Empty>{error}</Empty>
            ) : !data?.run ? (
              <Empty art="flow">아직 실행 기록이 없습니다. Slack 이나 관제판에서 지시하면 여기에서 노드가 실시간으로 움직입니다.</Empty>
            ) : (
              <ReactFlow
                nodes={nodes}
                edges={edges}
                nodeTypes={nodeTypes}
                fitView
                fitViewOptions={{ padding: 0.2 }}
                nodesDraggable
                onNodeClick={(_, n) => setSel(n.id)}
                onPaneClick={() => setSel("")}
                colorMode="dark"
                proOptions={{ hideAttribution: true }}
              >
                <Background color="#1e293b" gap={20} bgColor="#020617" />
                <MiniMap pannable zoomable bgColor="#0f172a" maskColor="rgba(2,6,23,0.6)" nodeColor={(n) => {
                  const s = (n.data as FlowNodeData).status;
                  return s === "passed" ? "#10b981" : s === "running" || s === "reviewing" ? "#38bdf8" : s === "rejected" ? "#f59e0b" : s === "escalated" || s === "waiting" || s === "failed" ? "#f43f5e" : "#334155";
                }} />
                <Controls showInteractive={false} />
              </ReactFlow>
            )}
          </div>
        </Card>

        <Card title="실행 타임라인" icon={<History className="h-4 w-4 text-zinc-400" />}
          right={data?.run && <span className="text-xs font-normal text-zinc-400">{fmtTime(data.run.started_at)} · {data.run.status}</span>}>
          <div className="max-h-72 overflow-y-auto">
            <table className="w-full">
              <thead className="sticky top-0 bg-ink-850">
                <tr><th className="th">시각</th><th className="th">노드</th><th className="th">상태</th><th className="th">내용</th><th className="th th-num">토큰</th></tr>
              </thead>
              <tbody>
                {[...(data?.events ?? [])].reverse().map((e) => (
                  <tr key={e.id} className="border-t border-line/70">
                    <td className="td whitespace-nowrap text-xs text-zinc-400">{fmtTime(e.created_at)}</td>
                    <td className="td whitespace-nowrap text-xs">{e.agent_id}{e.task_id ? <span className="text-zinc-400"> · {e.task_id}</span> : null}</td>
                    <td className="td"><StatusPill status={e.status} /></td>
                    <td className="td text-xs text-zinc-300">{e.message}</td>
                    <td className="td td-num text-xs text-zinc-400">
                      {e.input_tokens + e.output_tokens > 0 ? `${(e.input_tokens + e.output_tokens).toLocaleString()}` : ""}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>

      <div className="space-y-5">
        <Card title="노드 상세" icon={<Bot className="h-4 w-4 text-zinc-400" />}>
          {!selNode ? (
            <Empty>흐름도에서 노드를 눌러 요약 카드와 보완 필요 사유를 확인하세요.</Empty>
          ) : (
            <div className="space-y-4 p-4 text-sm">
              <div className="flex items-center gap-2">
                <div className="text-base font-semibold text-zinc-100">{selNode.data.label}</div>
                <StatusPill status={selNode.data.status} />
              </div>
              {selNode.data.instruction && (
                <div>
                  <div className="label">지시</div>
                  <div className="rounded-none bg-ink-950 p-2 text-xs text-zinc-300">{selNode.data.instruction}</div>
                </div>
              )}
              {lastSummary && (
                <div>
                  <div className="label">SummaryCard</div>
                  <div className="space-y-2 rounded-none bg-ink-950 p-3">
                    <div className="font-medium text-zinc-100">{lastSummary.headline}</div>
                    <ul className="list-disc space-y-0.5 pl-4 text-xs text-zinc-300">
                      {(lastSummary.key_findings ?? []).map((f: string, i: number) => <li key={i}>{f}</li>)}
                    </ul>
                    {Object.keys(lastSummary.key_metrics ?? {}).length > 0 && (
                      <div className="grid grid-cols-2 gap-1 text-xs">
                        {Object.entries(lastSummary.key_metrics).map(([k, v]) => (
                          <div key={k} className="rounded bg-ink-850 px-2 py-1"><span className="text-zinc-400">{k}</span> <span className="text-zinc-200">{String(v)}</span></div>
                        ))}
                      </div>
                    )}
                    {(lastSummary.open_risks ?? []).length > 0 && (
                      <div className="text-xs text-amber-300">{lastSummary.open_risks[0]}</div>
                    )}
                  </div>
                </div>
              )}
              {reviewEvents.length > 0 && (
                <div>
                  <div className="label">기술 검토 기록</div>
                  <div className="space-y-2">
                    {reviewEvents.map((r) => (
                      <div key={r.id} className="rounded-none border border-line bg-ink-950 p-2 text-xs">
                        <div className="flex items-center gap-2"><StatusPill status={r.status} /><span className="inline-flex items-center gap-1 text-zinc-400"><ProviderMark provider={String(r.data.reviewer_model ?? "")} size={14} />{r.data.reviewer_model}</span></div>
                        {(r.data.issues ?? []).map((i: any, k: number) => (
                          <div key={k} className="mt-1.5">
                            <div className="text-amber-200">[{i.severity}/{i.category}] {i.description}</div>
                            <div className="text-zinc-400">→ {i.fix_instruction}</div>
                          </div>
                        ))}
                        {(r.data.advisory_notes ?? []).map((n: string, k: number) => <div key={k} className="mt-1 text-zinc-400">{n}</div>)}
                      </div>
                    ))}
                  </div>
                </div>
              )}
              {selNode.data.task_id && canRun && (
                <button className="btn-ghost w-full justify-center" onClick={rerun} disabled={!data?.run || project?.busy}>
                  <RotateCcw className="h-4 w-4" /> 이 에이전트 재실행
                </button>
              )}
              <div>
                <div className="label">이 노드의 이벤트</div>
                <div className="space-y-1 text-xs">
                  {taskEvents.map((e) => (
                    <div key={e.id} className="flex gap-2">
                      <span className="text-zinc-400">{fmtTime(e.created_at)}</span>
                      <StatusPill status={e.status} />
                      {e.model && <span className="inline-flex items-center gap-1 text-zinc-400"><ProviderMark provider={e.model} size={14} />{e.model}</span>}
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}
        </Card>

        <Card title="진행 메시지" icon={<History className="h-4 w-4 text-zinc-400" />}>
          <div className="max-h-64 space-y-1 overflow-y-auto p-3 text-xs">
            {runProgress.length === 0 ? <div className="text-zinc-400">아직 없음</div> : runProgress.map((p, i) => (
              <div key={i}><span className="text-zinc-400">{fmtTime(p.created_at)} </span>{p.message}</div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}

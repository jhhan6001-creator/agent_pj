// Platform 1.15.0: 흐름도 → 오류 상세 — 실시간 갱신으로 단계 상태가 바뀌면 그 노드의 아이콘 · 상태 이름만 한 번 밝아진다
//  (같은 상태가 다시 와도 재생하지 않는다). 단계를 고르면 들어오고 나가는 연결선만 Teal 로 강조하고 나머지는 흐리게,
//  상세는 오른쪽 패널(AdaptiveInspector · 400/250ms)로 연다. Esc 로 닫으면 패널을 연 노드 · 단계 단추로 초점이 돌아간다.
//  모바일은 기존처럼 단계 목록 안에서 펼친다.
// Platform 1.14.0: 흐름도 위 「지금 볼 단계」(실행 중 · 멈춘 단계 바로 고르기) + 오른쪽 순서 있는 단계 목록.
//  흐름도 · 단계 목록 · 노드 상세가 같은 선택(sel)을 쓴다. 실시간 갱신은 노드 데이터만 바꾸고 확대율 · 위치 · 열린 상세는 그대로 둔다.
//  전체 작업량을 모르므로 진행률(%)은 만들지 않는다. 쓰이지 않던 미니맵과 끌어도 저장되지 않던 노드 끌기는 뺐다.
// 탭 2: 실시간 에이전트 흐름도 — React Flow DAG (Router → Squad A/B/C → Reviewer → Human Gate) + 노드 상세 패널
import { useAuth } from "../context/AuthContext";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import {
  Controls, Handle, Position, ReactFlow, type Edge, type Node, type NodeProps,
} from "@xyflow/react";
import { Square } from "lucide-react";
import { IconAgent, IconFlow, IconHistory, IconOwner, IconRefresh, IconShield } from "../components/icons/AxIcons";
import { api, fmtClock, fmtTime, type BusEvent, type ExecEvent, type FlowNodeData, type Pipeline, type Project } from "../api/client";
import { Card, Empty, STATUS_META, StatusPill } from "../components/ui";
import { ProviderMark } from "../components/ProviderMark";
import { TactileIcon } from "../components/fx/TactileIcon";
import { agentAssetKey } from "../lib/tactileAssets";
import RunHealthPanel from "../components/RunHealthPanel";
import AdaptiveInspector from "../components/AdaptiveInspector";
import { useIsMobile } from "../hooks/useIsMobile";
import { useTheme } from "../lib/theme";
import { ask } from "../lib/ask";

type AgentNode = Node<FlowNodeData & { changed?: string }, "agent">;

const KIND_ICON = { router: IconFlow, agent: IconAgent, reviewer: IconShield, gate: IconOwner };
const SQUAD_TAG: Record<string, string> = { A: "Squad A · 기획", B: "Squad B · 설계", C: "Squad C · 실행" };

// 4.15.0 10.11 「Widen the bottleneck for cause and next step」: 실패 · 막힘 노드 안에 원인 한 줄 + 재시도 단추
const RetryCtx = createContext<{ can: boolean; busy: boolean; retry: () => void }>({ can: false, busy: false, retry: () => undefined });
const BOTTLENECK: string[] = ["failed", "blocked", "escalated"];

function AgentNodeView({ data, selected }: NodeProps<AgentNode>) {
  const meta = STATUS_META[data.status] ?? STATUS_META.idle;
  const Icon = KIND_ICON[data.kind] ?? IconAgent;
  const rt = useContext(RetryCtx);
  const wide = BOTTLENECK.includes(data.status);
  // 4.17.0 3D 아이콘(40px): 전문 에이전트 단계만. 작업 배분 · 검토 · 승인 단계는 lucide 아이콘 그대로
  const agent = data.kind === "agent" ? agentAssetKey(data.agent_id) : null;
  return (
    // 4.15.0 10.11: 카드(반경 12 · e1, 폭 220), 고르면 accent-softer + 1.5px accent-line, 실행 중이면 바닥 쓸기 선
    <div className={`${wide ? "w-[280px]" : "w-[220px]"} rounded-xl border px-3 py-2.5 shadow-e1 ${meta.cls} ${selected ? "!bg-accent-softer outline outline-[1.5px] outline-offset-0 outline-accent-line" : ""}`}>
      <Handle type="target" position={Position.Left} className="!bg-fg-subtle" />
      <div className="flex items-center gap-2.5">
        {agent && <TactileIcon agent={agent} size={40} />}
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <Icon key={data.changed || "i"} className={`h-4 w-4 shrink-0 ${data.changed ? "node-changed" : ""}`} />
            <div className="truncate text-sm font-semibold">{data.label}</div>
          </div>
          <div className="mt-1 flex items-center justify-between gap-2 text-xs opacity-80">
            <span className="truncate">{data.squad ? SQUAD_TAG[data.squad] ?? data.squad : data.kind === "gate" ? "팀장 승인" : data.kind === "reviewer" ? "교차 모델 감사" : "의도 분석"}</span>
            <span key={data.changed || "s"} className={`shrink-0 font-medium ${data.changed ? "node-changed" : ""}`}>{meta.label}</span>
          </div>
        </div>
      </div>
      {data.message && <div className={`mt-1 text-xs ${wide ? "font-medium" : "line-clamp-2 opacity-70"}`}>{wide ? "원인: " : ""}{data.message}</div>}
      {wide && rt.can && (
        <button type="button" className="btn-ghost nodrag mt-2 h-8 w-full justify-center bg-surface text-xs" disabled={rt.busy}
          onClick={(e) => { e.stopPropagation(); rt.retry(); }}>
          <IconRefresh className="h-3.5 w-3.5" aria-hidden />이 단계부터 재시도
        </button>
      )}
      {(data.status === "running" || data.status === "reviewing") && <div className="light-sweep mt-2" data-source="engine" data-state="run" aria-hidden />}
      <Handle type="source" position={Position.Right} className="!bg-fg-subtle" />
    </div>
  );
}

const nodeTypes = { agent: AgentNodeView };

const LIVE: string[] = ["running", "reviewing"];
const STOP: string[] = ["failed", "escalated", "blocked", "rejected", "waiting"];
const roleOf = (d: FlowNodeData) => (d.squad ? SQUAD_TAG[d.squad] ?? d.squad : d.kind === "gate" ? "팀장 승인" : d.kind === "reviewer" ? "교차 모델 검토" : "의도 분석");

/** 1.14.0 데스크톱 단계 목록 — 흐름도와 같은 순서 · 같은 선택. 키보드로 단계를 고를 수 있는 길 */
function StepList({ nodes, sel, setSel }: { nodes: AgentNode[]; sel: string; setSel: (id: string) => void }) {
  return (
    <ol className="divide-y divide-line" aria-label="에이전트 단계 (순서대로)">
      {orderNodes(nodes).map((n, i) => {
        const on = sel === n.id;
        const hot = LIVE.includes(n.data.status) || STOP.includes(n.data.status);
        return (
          <li key={n.id}>
            <button aria-pressed={on} data-step={n.id} onClick={() => setSel(on ? "" : n.id)}
              className={`flex min-h-[44px] w-full items-center gap-3 px-4 py-2 text-left transition-colors duration-fast ${on ? "bg-surface-subtle" : "hover:bg-surface"}`}>
              <span className="num w-5 shrink-0 text-xs text-fg-subtle">{i + 1}</span>
              <span className="min-w-0 flex-1">
                <span className={`block truncate text-sm ${hot ? "font-semibold text-fg-strong" : "text-fg"}`}>{n.data.label}</span>
                <span className="block truncate text-xs text-fg-muted">{roleOf(n.data)}</span>
              </span>
              <StatusPill status={n.data.status} />
            </button>
          </li>
        );
      })}
    </ol>
  );
}

/** 1.7.0 모바일(767px 이하): React Flow 대신 세로 아코디언 타임라인 — 터치 스크롤과 충돌하지 않고 노드가 겹치지 않는다 */
export function orderNodes<T extends { position: { x: number; y: number } }>(nodes: T[]): T[] {
  return [...nodes].sort((a, b) => a.position.x - b.position.x || a.position.y - b.position.y);
}

function MobileFlow({ nodes, events, sel, setSel }: { nodes: AgentNode[]; events: ExecEvent[]; sel: string; setSel: (id: string) => void }) {
  // 4.15.0 10.11 phone 「Show one stage and adjacent counts. Move by button」
  const ordered = orderNodes(nodes);
  return (
    <ol className="relative divide-y divide-line" aria-label="에이전트 진행 단계">
      {ordered.map((n, i) => {
        const open = sel === n.id;
        const evs = events.filter((e) => (["router", "reviewer", "human_gate"].includes(n.id) ? e.agent_id === n.id : e.task_id === n.id)).slice(-5).reverse();
        return (
          <li key={n.id}>
            <button className="flex min-h-[52px] w-full items-center gap-3 px-4 py-2 text-left active:bg-surface-press" aria-expanded={open}
              onClick={() => setSel(open ? "" : n.id)}>
              <span className="num w-5 shrink-0 text-xs text-fg-subtle">{i + 1}</span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-base text-fg-strong">{n.data.label}</span>
                <span className="block truncate text-xs text-fg-muted">{n.data.squad ? SQUAD_TAG[n.data.squad] ?? n.data.squad : n.data.kind === "gate" ? "팀장 승인" : n.data.kind === "reviewer" ? "교차 모델 검토" : "의도 분석"}</span>
              </span>
              <StatusPill status={n.data.status} />
            </button>
            {open && (
              <div className="space-y-2 bg-surface px-4 pb-3 pt-1 text-sm">
                {n.data.message && <p className="text-fg-secondary">{n.data.message}</p>}
                {n.data.instruction && <p className="text-xs text-fg-muted">지시: {n.data.instruction}</p>}
                {evs.map((e) => <div key={e.id} className="flex gap-2 text-xs"><span className="num text-fg-subtle">{fmtClock(e.created_at, true)}</span><span className="text-fg-secondary">{e.message || e.status}</span></div>)}
                <div className="flex items-center gap-2 pt-1 text-t5 text-fg-muted">
                  <span className="num">앞 {i}단계 · 뒤 {ordered.length - i - 1}단계</span>
                  {i < ordered.length - 1 && <button type="button" className="btn-ghost ml-auto h-11 px-3 text-sm" onClick={() => setSel(ordered[i + 1].id)}>다음 단계</button>}
                </div>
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
  const [theme] = useTheme(); // 4.15.0: 흐름도 색 모드는 화면 테마를 따른다
  const canRun = useAuth().can("run_commands");
  const mobile = useIsMobile();
  const [data, setData] = useState<Pipeline | null>(null);
  const [runId, setRunId] = useState<string>("");
  const [sel, setSel] = useState<string>("");
  const lastSel = useRef("");
  if (sel) lastSel.current = sel;
  /** 상세를 어디서 열었는지(단계 목록 단추면 그 단추로, 흐름도면 그 노드로 초점을 돌려준다) */
  const openedFrom = useRef<"graph" | "list">("graph");
  const pickFromList = useCallback((id: string) => { openedFrom.current = "list"; setSel(id); }, []);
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
  // 1.15.0: 단계 상태가 바뀐 순간만 기록한다. 실행 · 과제가 바뀌면 처음 그리는 것이라 표시하지 않는다
  const prevStatus = useRef<{ key: string; map: Map<string, string> }>({ key: "", map: new Map() });
  const [changed, setChanged] = useState<Record<string, string>>({});
  useEffect(() => {
    if (!data) return;
    const key = `${projectId}:${data.run?.run_id ?? ""}`;
    const prev = prevStatus.current;
    const next = new Map(data.nodes.map((n) => [n.id, n.data.status] as const));
    if (prev.key !== key) { prevStatus.current = { key, map: next }; setChanged({}); return; }
    const diff: Record<string, string> = {};
    next.forEach((st, id) => { const was = prev.map.get(id); if (was !== undefined && was !== st) diff[id] = `${st}:${Date.now()}`; });
    prev.map = next;
    if (Object.keys(diff).length) setChanged((c) => ({ ...c, ...diff }));
  }, [data, projectId]);
  useEffect(() => {
    load();
  }, [load, tick]);

  const nodes: AgentNode[] = useMemo(
    () => (data?.nodes ?? []).map((n) => ({ ...n, data: { ...n.data, changed: changed[n.id] }, type: "agent" as const, selected: n.id === sel })),
    [data, sel, changed],
  );
  const edges: Edge[] = useMemo(
    () =>
      (data?.edges ?? []).map((e) => {
        const near = !!sel && (e.source === sel || e.target === sel);
        return {
          ...e,
          // 4.15.0 10.11(T-21): 고른 단계와 이웃한 선은 팀 색 2px, 실행 중 구간은 run, 나머지는 line-strong 1.5px
          style: near ? { stroke: "var(--chart-team)", strokeWidth: 2 }
            : { stroke: e.animated ? "rgb(var(--c-run-icon))" : "rgb(var(--c-line-strong))", strokeWidth: e.animated ? 2 : 1.5, opacity: sel ? 0.35 : 1 },
        };
      }),
    [data, sel],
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
    if (!(await ask({ title: "실행 중인 에이전트를 멈출까요?", body: "이미 끝난 단계 결과는 남습니다.", ok: "작업 중단", no: "계속 실행", danger: true }))) return;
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
  const canRetry = canRun && !!data?.run && !!data.health?.can_retry && !project?.busy;
  const failEvent = [...(data?.events ?? [])].reverse().find((e) => ["failed", "blocked", "cancelled"].includes(e.status));
  const liveNodes = nodes.filter((n) => LIVE.includes(n.data.status));
  const stopNodes = nodes.filter((n) => STOP.includes(n.data.status));
  const stageTotals = (() => {
    const m = new Map<string, { name: string; done: number; total: number }>();
    for (const n of orderNodes(nodes)) {
      const name = roleOf(n.data);
      const g = m.get(name) ?? { name, done: 0, total: 0 };
      g.total += 1;
      if (n.data.status === "passed") g.done += 1;
      m.set(name, g);
    }
    return Array.from(m.values());
  })();
  // 「Say who acts next」: 고른 단계 다음 차례
  const nextOf = (id: string) => { const o = orderNodes(nodes); const i = o.findIndex((n) => n.id === id); return i >= 0 ? o[i + 1] : undefined; };

  if (!projectId) return <Empty>과제를 선택하세요.</Empty>;

  return (
    <div className="grid gap-5 xl:grid-cols-[1fr_380px]">
      <div className="space-y-5">
        <Card
          title={<>실시간 에이전트 흐름도 <span className="font-normal text-fg-muted">· {project?.project_name ?? projectId}</span></>}
          icon={<IconFlow className="h-4 w-4 text-fg-muted" />}
          right={<>
            {project?.busy && canRun && (
              <button className="btn-ghost border-danger-icon/40 py-1 text-xs text-danger hover:bg-danger-tint" onClick={stopRun} disabled={busyBtn}
                title="실행 중인 AI 분석 단계를 즉시 안전하게 멈춥니다">
                <Square className="h-3.5 w-3.5" /> 작업 중단
              </button>
            )}
            <select className="input w-80 py-1 text-xs max-md:w-full" value={runId} onChange={(e) => setRunId(e.target.value)} aria-label="볼 실행 기록">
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
            <div className="flex flex-wrap items-center gap-3 border-b border-danger-icon/40 bg-danger-tint/40 px-4 py-2.5 text-sm text-danger">
              <span>
                {runStatus === "cancelled" ? "작업이 중단되었습니다." : runStatus === "blocked" ? "일일 비용 한도로 멈췄습니다." :
                  runStatus === "interrupted" ? "프로그램 재시작으로 실행이 끊겼습니다." : "일부 단계가 실패했습니다."}
                {failEvent?.message && <span className="text-danger"> {failEvent.agent_id}: {failEvent.message.slice(0, 120)}</span>}
              </span>
              <button className="btn-primary ml-auto py-1 text-xs" onClick={retry} disabled={busyBtn}>
                <IconRefresh className="h-3.5 w-3.5" /> 이 단계부터 재시도
              </button>
            </div>
          )}
          {data?.health?.damaged && (
            <div className="border-b border-line bg-surface-subtle px-4 py-3 text-sm">
              <RunHealthPanel projectId={projectId} health={data.health} canRun={canRun} toast={toast} onStarted={() => setRunId("")} />
            </div>
          )}
          {(liveNodes.length > 0 || stopNodes.length > 0) && (
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line px-4 py-2.5 text-sm" aria-label="지금 볼 단계">
              {liveNodes.map((n) => (
                <button key={n.id} className={`inline-flex items-center gap-1.5 rounded-md px-1.5 py-0.5 ${sel === n.id ? "bg-surface-subtle" : "hover:bg-surface-subtle"}`} onClick={() => setSel(n.id)}>
                  <StatusPill status={n.data.status} /><span className="font-medium text-fg-strong">{n.data.label}</span>
                  {n.data.message && <span className="max-w-[22rem] truncate text-fg-muted" title={n.data.message}>· {n.data.message}</span>}
                </button>
              ))}
              {stopNodes.map((n) => (
                <button key={n.id} className={`inline-flex items-center gap-1.5 rounded-md px-1.5 py-0.5 ${sel === n.id ? "bg-surface-subtle" : "hover:bg-surface-subtle"}`} onClick={() => setSel(n.id)}>
                  <StatusPill status={n.data.status} /><span className="font-medium text-fg-strong">{n.data.label}</span>
                  {n.data.message && <span className="text-danger">· {n.data.message}</span>}
                </button>
              ))}
            </div>
          )}
          {/* 4.15.0 10.11 「Give each stage a column and total」: 캔버스 위 단계 띠 한 줄 */}
          {!mobile && stageTotals.length > 0 && (
            <div className="flex flex-wrap items-center gap-x-5 gap-y-1 border-b border-line px-4 py-2 text-t5 text-fg-muted" aria-label="단계별 완료">
              {stageTotals.map((g) => (
                <span key={g.name} className="inline-flex items-center gap-1.5"><span className="font-medium text-fg-secondary">{g.name}</span>
                  <span className="num">완료 {g.done} / {g.total}</span></span>
              ))}
            </div>
          )}
          <div className={mobile ? "" : "h-[560px] bg-canvas"}>
            {error ? (
              <Empty>{error}</Empty>
            ) : mobile && data?.run ? (
              <MobileFlow nodes={nodes} events={data.events} sel={sel} setSel={setSel} />
            ) : error ? (
              <Empty>{error}</Empty>
            ) : !data?.run ? (
              <Empty art="flow">아직 실행 기록이 없습니다. Slack 이나 관제판에서 지시하면 여기에서 노드가 실시간으로 움직입니다.</Empty>
            ) : (
              <RetryCtx.Provider value={{ can: canRetry, busy: busyBtn, retry }}>
              <ReactFlow
                nodes={nodes}
                edges={edges}
                nodeTypes={nodeTypes}
                fitView
                fitViewOptions={{ padding: 0.15, maxZoom: 1 }}
                nodesDraggable={false}
                onNodeClick={(_, n) => { openedFrom.current = "graph"; setSel(n.id); }}
                onPaneClick={() => setSel("")}
                colorMode={theme}
                proOptions={{ hideAttribution: true }}
              >
                <Controls showInteractive={false} />
              </ReactFlow>
              </RetryCtx.Provider>
            )}
          </div>
        </Card>

        <Card title="실행 타임라인" icon={<IconHistory className="h-4 w-4 text-fg-muted" />}
          right={data?.run && <span className="text-xs font-normal text-fg-muted">{fmtTime(data.run.started_at)} · {data.run.status}</span>}>
          <div className="max-h-72 overflow-y-auto">
            <table className="w-full">
              <thead className="sticky top-0 bg-surface">
                <tr><th className="th">시각</th><th className="th">노드</th><th className="th">상태</th><th className="th">내용</th><th className="th th-num">토큰</th></tr>
              </thead>
              <tbody>
                {[...(data?.events ?? [])].reverse().map((e) => (
                  <tr key={e.id} className="border-t border-line/70">
                    <td className="td whitespace-nowrap text-xs text-fg-muted">{fmtTime(e.created_at, true)}</td>
                    <td className="td whitespace-nowrap text-xs">{e.agent_id}{e.task_id ? <span className="text-fg-muted"> · {e.task_id}</span> : null}</td>
                    <td className="td"><StatusPill status={e.status} /></td>
                    <td className={`td text-xs ${STOP.includes(e.status) ? "text-danger" : "text-fg-secondary"}`}>{e.message}</td>
                    <td className="td td-num text-xs text-fg-muted">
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
        {!mobile && data?.run && nodes.length > 0 && (
          <Card title="단계" icon={<IconFlow className="h-4 w-4 text-fg-muted" />}
            right={<span className="text-xs font-normal text-fg-muted">실행 순서 · 누르면 상세</span>}>
            <StepList nodes={nodes} sel={sel} setSel={pickFromList} />
          </Card>
        )}
        {!mobile && !selNode && data?.run && (
          <p className="px-1 text-sm text-fg-muted">흐름도나 단계 목록에서 단계를 고르면 지시 · 요약 · 보완 사유 · 오류가 오른쪽 패널에 열립니다.</p>
        )}
        <Card title="진행 메시지" icon={<IconHistory className="h-4 w-4 text-fg-muted" />}>
          <div className="max-h-64 space-y-1 overflow-y-auto p-3 text-xs">
            {runProgress.length === 0 ? <div className="text-fg-muted">아직 없음</div> : runProgress.map((p, i) => (
              <div key={i}><span className="text-fg-muted">{fmtClock(p.created_at, true)} </span>{p.message}</div>
            ))}
          </div>
        </Card>
      </div>
      {!mobile && (
        <AdaptiveInspector open={!!selNode} onClose={() => setSel("")} label="단계 상세" kicker="단계 상세" bodyClass=""
          returnFocus={() => document.querySelector<HTMLElement>(openedFrom.current === "list"
            ? `[data-step="${CSS.escape(lastSel.current)}"]` : `.react-flow__node[data-id="${CSS.escape(lastSel.current)}"]`)}
          title={selNode?.data.label ?? ""}>
          {selNode && (
            <div className="space-y-4 p-4 text-sm">
                  <div className="flex flex-wrap items-center gap-2 text-fg-muted">
                    <StatusPill status={selNode.data.status} /><span>{roleOf(selNode.data)}</span>
                    {nextOf(selNode.id) && <span className="ml-auto text-t5">다음: <b className="font-medium text-fg-secondary">{nextOf(selNode.id)!.data.label}</b></span>}
                  </div>
                  {selNode.data.message && (
                    <p className={`text-sm ${STOP.includes(selNode.data.status) ? "text-danger" : "text-fg-secondary"}`}>{selNode.data.message}</p>
                  )}
                  {selNode.data.instruction && (
                    <div>
                      <div className="label">지시</div>
                      <div className="rounded-lg bg-surface-sunken p-2 text-xs text-fg-secondary">{selNode.data.instruction}</div>
                    </div>
                  )}
                  {lastSummary && (
                    <div>
                      <div className="label">SummaryCard</div>
                      <div className="space-y-2 rounded-lg bg-surface-sunken p-3">
                        <div className="font-medium text-fg-strong">{lastSummary.headline}</div>
                        <ul className="list-disc space-y-0.5 pl-4 text-xs text-fg-secondary">
                          {(lastSummary.key_findings ?? []).map((f: string, i: number) => <li key={i}>{f}</li>)}
                        </ul>
                        {Object.keys(lastSummary.key_metrics ?? {}).length > 0 && (
                          <div className="grid grid-cols-2 gap-1 text-xs">
                            {Object.entries(lastSummary.key_metrics).map(([k, v]) => (
                              <div key={k} className="rounded bg-surface px-2 py-1"><span className="text-fg-muted">{k}</span> <span className="text-fg">{String(v)}</span></div>
                            ))}
                          </div>
                        )}
                        {(lastSummary.open_risks ?? []).length > 0 && (
                          <div className="text-xs text-warn">{lastSummary.open_risks[0]}</div>
                        )}
                      </div>
                    </div>
                  )}
                  {reviewEvents.length > 0 && (
                    <div>
                      <div className="label">기술 검토 기록</div>
                      <div className="space-y-2">
                        {reviewEvents.map((r) => (
                          <div key={r.id} className="rounded-lg border border-line bg-canvas p-2 text-xs">
                            <div className="flex items-center gap-2"><StatusPill status={r.status} /><span className="inline-flex items-center gap-1 text-fg-muted"><ProviderMark provider={String(r.data.reviewer_model ?? "")} size={14} />{r.data.reviewer_model}</span></div>
                            {(r.data.issues ?? []).map((i: any, k: number) => (
                              <div key={k} className="mt-1.5">
                                <div className="text-warn">[{i.severity}/{i.category}] {i.description}</div>
                                <div className="text-fg-muted">→ {i.fix_instruction}</div>
                              </div>
                            ))}
                            {(r.data.advisory_notes ?? []).map((n: string, k: number) => <div key={k} className="mt-1 text-fg-muted">{n}</div>)}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                  {selNode.data.task_id && canRun && !data?.health?.damaged && (
                    <button className="btn-ghost w-full justify-center" onClick={rerun} disabled={!data?.run || project?.busy}>
                      <IconRefresh className="h-4 w-4" /> 이 에이전트 재실행
                    </button>
                  )}
                  <div>
                    <div className="label">이 노드의 이벤트</div>
                    <div className="space-y-1 text-xs">
                      {taskEvents.map((e) => (
                        <div key={e.id} className="flex gap-2">
                          <span className="text-fg-muted">{fmtTime(e.created_at, true)}</span>
                          <StatusPill status={e.status} />
                          {e.model && <span className="inline-flex items-center gap-1 text-fg-muted"><ProviderMark provider={e.model} size={14} />{e.model}</span>}
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
          )}
        </AdaptiveInspector>
      )}
    </div>
  );
}

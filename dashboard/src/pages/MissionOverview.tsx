// 탭 1: 전 과제 관제판 — KPI 요약 + 과제 카드(신호등) + 지휘통제실 직접 지시 + 실시간 진행 로그
import { useAuth } from "../context/AuthContext";
import { useEffect, useState } from "react";
import { AlertTriangle, CircleDollarSign, FolderKanban, Gauge, Send, ShieldAlert, Terminal } from "lucide-react";
import { api, fmtKrw, fmtTime, fmtUsd, type BusEvent, type Costs, type Project } from "../api/client";
import { Card, GuideCard, Kpi, SIGNAL_META, SignalBadge } from "../components/ui";

interface Props {
  projects: Project[];
  progress: BusEvent[];
  tick: number;
  onOpen: (projectId: string, tab?: "pipeline" | "studio") => void;
  toast: (t: string, tone?: "info" | "ok" | "err") => void;
  reload: () => void;
}

// v0.62: projects.latest_run_status 표준값 → 한국어
const RUN_LABEL: Record<string, string> = {
  queued: "대기", running: "실행 중", reviewing: "리뷰 중", waiting_approval: "승인 대기", completed: "완료",
  failed: "실패", cancelled: "중단됨", interrupted: "끊김(재시작)",
};

export default function MissionOverview({ projects, progress, tick, onOpen, toast, reload }: Props) {
  const { can } = useAuth();
  const [costs, setCosts] = useState<Costs | null>(null);
  const [pid, setPid] = useState("");
  const [pname, setPname] = useState("");
  const [msg, setMsg] = useState("");
  const [sending, setSending] = useState(false);

  useEffect(() => {
    if (can("view_api_costs")) api.costs(30).then(setCosts).catch(() => setCosts(null));
  }, [tick, can]);

  const active = projects.filter((p) => p.busy || p.latest_run_status === "running" || p.latest_run_status === "reviewing").length;
  const gates = projects.filter((p) => p.signal === "gate_waiting").length;
  const rejected = projects.filter((p) => p.signal === "review_rejected").length;

  const send = async () => {
    const id = (pid || "web_demo").trim();
    if (!msg.trim()) return;
    setSending(true);
    try {
      await api.command(id, msg.trim(), pname.trim() || undefined);
      toast(`'${id}' 과제에 지시를 보냈습니다. 흐름도 탭에서 실시간으로 볼 수 있습니다.`, "ok");
      setMsg("");
      reload();
    } catch (e: any) {
      toast(`지시 실패: ${e.message}`, "err");
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi icon={<FolderKanban className="h-5 w-5" />} label="전체 선행과제" value={projects.length} sub={`실행 중 ${active}건`} />
        <Kpi icon={<ShieldAlert className="h-5 w-5" />} label="승인 대기 (Human Gate)" value={gates}
          tone={gates ? "text-rose-300" : "text-slate-100"} sub="팀장 승인/판단이 필요한 과제" />
        <Kpi icon={<AlertTriangle className="h-5 w-5" />} label="리뷰 수정 중" value={rejected}
          tone={rejected ? "text-amber-300" : "text-slate-100"} sub="리뷰어 반려 후 재작성" />
        {can("view_api_costs") && <Kpi icon={<CircleDollarSign className="h-5 w-5" />} label="오늘 누적 API 비용" value={fmtUsd(costs?.today_cost_usd ?? 0)}
          sub={`최근 30일 ${fmtUsd(costs?.total_cost_usd ?? 0)}`} />}
      </div>

      <div className="grid gap-5 xl:grid-cols-3">
        <div className="xl:col-span-2">
          <Card title="선행과제 현황" icon={<Gauge className="h-4 w-4 text-sky-400" />}
            right={<span className="text-xs font-normal text-slate-500">카드를 누르면 실시간 흐름도로 이동</span>}>
            {projects.length === 0 ? (
              <GuideCard title={<>Slack 채널에 <b>@AI팀장</b>을 초대해 첫 과제를 시작해 보세요</>}>
                <div>또는 오른쪽 '지휘통제실 지시' 칸에 바로 지시를 입력해도 됩니다.</div>
              </GuideCard>
            ) : (
              <div className="grid gap-3 p-4 md:grid-cols-2">
                {projects.map((p) => (
                  <button key={p.project_id} onClick={() => onOpen(p.project_id)}
                    className={`group rounded-xl border bg-slate-950/60 p-4 text-left transition hover:bg-slate-900 ${SIGNAL_META[p.signal].ring}`}>
                    <div className="flex items-start gap-2">
                      <div className="min-w-0 flex-1">
                        <div className="truncate font-semibold text-slate-100">{p.project_name}</div>
                        <div className="truncate text-xs text-slate-500">{p.project_id}</div>
                      </div>
                      <SignalBadge signal={p.signal} />
                    </div>
                    <div className="mt-3 flex flex-wrap gap-2 text-xs">
                      <span className="rounded bg-slate-800 px-2 py-0.5 text-slate-300">Phase: {p.phase_label}</span>
                      {p.busy && <span className="rounded bg-sky-900/60 px-2 py-0.5 text-sky-200">실행 중…</span>}
                      {p.is_test && <span className="rounded bg-violet-900/60 px-2 py-0.5 text-violet-200">🧪 테스트</span>}
                      {p.latest_run_status && RUN_LABEL[p.latest_run_status] && (
                        <span className="rounded bg-slate-800 px-2 py-0.5 text-slate-300">최근 실행: {RUN_LABEL[p.latest_run_status]}</span>
                      )}
                      {p.gate_kind && (
                        <span className="rounded bg-rose-900/50 px-2 py-0.5 text-rose-200">
                          {p.gate_kind === "ppt_approval" ? "PPT 생성 승인 대기" : p.gate_kind === "escalation" ? "에스컬레이션" : p.gate_kind}
                        </span>
                      )}
                    </div>
                    <div className="mt-3 line-clamp-2 text-sm text-slate-300">{p.latest_intent || "최근 실행 없음"}</div>
                    <div className="mt-3 grid grid-cols-2 gap-2 text-xs text-slate-400">
                      <div>예산 <span className="text-slate-200">{p.charter.proto_budget_krw ? fmtKrw(p.charter.proto_budget_krw) : "-"}</span></div>
                      <div>시연 목표 <span className="text-slate-200">{p.charter.target_demo_weeks ? `${p.charter.target_demo_weeks}주` : "-"}</span></div>
                    </div>
                    {p.issues.length > 0 && (
                      <ul className="mt-2 space-y-0.5 text-xs text-amber-300/90">
                        {p.issues.slice(0, 2).map((i, k) => <li key={k} className="truncate">❗ {i}</li>)}
                      </ul>
                    )}
                    <div className="mt-2 text-right text-[11px] text-slate-500">{fmtTime(p.updated_at)}</div>
                  </button>
                ))}
              </div>
            )}
          </Card>
        </div>

        <div className="space-y-5">
          {can("run_commands") && <Card title="지휘통제실 지시" icon={<Send className="h-4 w-4 text-sky-400" />}>
            <div className="space-y-3 p-4">
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="label">과제 ID</label>
                  <input className="input" list="project-ids" placeholder="web_demo" value={pid} onChange={(e) => setPid(e.target.value)} />
                  <datalist id="project-ids">
                    {projects.map((p) => <option key={p.project_id} value={p.project_id}>{p.project_name}</option>)}
                  </datalist>
                </div>
                <div>
                  <label className="label">과제 이름 (새 과제)</label>
                  <input className="input" placeholder="예: RF 리프팅" value={pname} onChange={(e) => setPname(e.target.value)} />
                </div>
              </div>
              <div>
                <label className="label">지시 내용</label>
                <textarea className="input h-24 resize-none" value={msg} onChange={(e) => setMsg(e.target.value)}
                  placeholder="예: 홈뷰티 RF 리프팅 디바이스 PoC 제안서 만들어줘. 예산 2000만원, 8주 내 시연" />
              </div>
              <button className="btn-primary w-full justify-center" disabled={sending || !msg.trim()} onClick={send}>
                <Send className="h-4 w-4" /> {sending ? "보내는 중…" : "에이전트에게 지시"}
              </button>
              <p className="text-xs text-slate-500">
                Slack 채널 과제는 Slack 에서 지시하세요. 여기서 보낸 지시는 대시보드에서만 진행 상황이 보입니다.
              </p>
            </div>
          </Card>}

          <Card title="실시간 진행 로그" icon={<Terminal className="h-4 w-4 text-sky-400" />}>
            <div className="h-80 overflow-y-auto px-4 py-3 font-mono text-xs">
              {progress.length === 0 ? (
                <div className="text-slate-500">에이전트가 움직이면 여기에 실시간으로 표시됩니다.</div>
              ) : (
                [...progress].reverse().map((e, i) => (
                  <div key={i} className="border-b border-slate-800/60 py-1">
                    <span className="text-slate-500">{fmtTime(e.created_at)} </span>
                    <span className="text-sky-400">[{e.project_id}] </span>
                    <span className={e.type === "result" ? "text-emerald-300" : "text-slate-300"}>{e.message}</span>
                  </div>
                ))
              )}
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}

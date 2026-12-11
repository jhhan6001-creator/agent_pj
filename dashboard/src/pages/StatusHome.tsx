// v0.7 현황 홈 — 정식 과제 + 탐색방 + 팀원 활동 + 미팅/할 일 (구 운영 홈 + 전 과제 관제판 통합)
import { useMemo, useState } from "react";
import { api, fmtAgo, type BusEvent, type Project } from "../api/client";
import ActionRadarWidget from "../components/ActionRadarWidget";
import TeamPulseWidget from "../components/TeamPulseWidget";
import { Card, Empty, GuideCard, Kpi, SignalBadge, clean } from "../components/ui";
import { useAuth } from "../context/AuthContext";

const RUN_LABEL: Record<string, string> = {
  queued: "대기", running: "실행 중", reviewing: "리뷰 중", waiting_approval: "승인 대기", completed: "완료",
  failed: "실패", cancelled: "중단됨", interrupted: "끊김(재시작)",
};

export default function StatusHome({ projects, tick, progress, onOpen, toast, reload }: {
  projects: Project[]; tick: number; progress: BusEvent[]; onOpen: (id: string) => void;
  toast: (t: string, tone?: "info" | "ok" | "err") => void; reload: () => void;
}) {
  const { can, me } = useAuth();
  const active = projects.filter((p) => (p.lifecycle_stage ?? "ACTIVE") === "ACTIVE");
  const incubating = projects.filter((p) => p.lifecycle_stage === "INCUBATING");
  const gates = active.filter((p) => p.signal === "gate_waiting");
  const running = projects.filter((p) => p.busy);
  const [radarPid, setRadarPid] = useState("");
  const names = useMemo(() => Object.fromEntries(projects.map((p) => [p.project_id, p.project_name])), [projects]);
  const feed = progress.filter((e) => e.message).slice(-8).reverse();
  const [pname, setPname] = useState("");
  const [msg, setMsg] = useState("");

  const start = async () => {
    if (!msg.trim()) return;
    const id = `web_${Date.now().toString(36)}`;
    try {
      await api.command(id, msg.trim(), pname.trim() || undefined);
      toast("지시를 보냈습니다.", "ok");
      setMsg(""); setPname(""); reload();
      onOpen(id);
    } catch (e: any) { toast(e.message, "err"); }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-zinc-100">이지템 선행연구팀 AX 현황</h1>
        <p className="mt-1 text-sm text-zinc-500">정식 과제와 탐색방, 팀원 활동, 필요한 미팅과 할 일을 한 화면에서 봅니다.</p>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi label="정식 과제" value={active.length} sub={`실행 중 ${running.length}건`} />
        <Kpi label="탐색방" value={incubating.length} sub="개요서 작성 · 발의 전" />
        <Kpi label="팀장 판단 대기" value={gates.length} tone={gates.length ? "text-rose-300" : "text-zinc-100"} sub="Human Gate" />
        <Kpi label="리뷰 수정 중" value={active.filter((p) => p.signal === "review_rejected").length} sub="리뷰어 반려 후 재작성" />
      </div>

      {projects.length === 0 && (
        <Card>
          <GuideCard title="Slack 채널에 봇을 초대해 첫 탐색방을 열어 보세요">
            <div>1. 과제용 Slack 채널을 만들고 봇을 초대합니다.</div>
            <div>2. 아이디어 PPT/PDF 를 올리고 봇을 멘션하면 '탐색방' 과 프로젝트 개요서가 자동으로 생깁니다.</div>
            <div>3. 개요서가 정리되면 팀장이 [정식 과제 발의] 를 눌러 정식 과제로 전환합니다.</div>
            {me?.role !== "lead" && <div className="text-amber-300/90">과제가 있는데 안 보이면 팀장에게 권한을 문의하세요.</div>}
          </GuideCard>
        </Card>
      )}

      {active.length > 0 && (
        <Card title="정식 과제">
          <table className="w-full text-sm">
            <thead className="border-b border-line">
              <tr><th className="th">과제</th><th className="th">트랙</th><th className="th">상태</th><th className="th">최근 작업</th><th className="th text-right">갱신</th></tr>
            </thead>
            <tbody className="divide-y divide-line">
              {active.map((p) => (
                <tr key={p.project_id} className="cursor-pointer hover:bg-ink-800/60" onClick={() => onOpen(p.project_id)}>
                  <td className="td">
                    <div className="text-zinc-100">{p.project_name}</div>
                    <div className="text-[11px] text-zinc-500">{[p.project_code, p.channel_name].filter(Boolean).join(" · ")}</div>
                  </td>
                  <td className="td text-[13px] text-zinc-400">{p.track_name}</td>
                  <td className="td"><SignalBadge signal={p.signal} />{p.busy && <span className="ml-2 text-xs text-zinc-300">실행 중</span>}</td>
                  <td className="td max-w-[360px] text-[13px] text-zinc-400">
                    <div className="truncate">{clean(p.latest_intent) || "-"}</div>
                    {p.latest_run_status && <div className="text-[11px] text-zinc-600">{RUN_LABEL[p.latest_run_status] ?? p.latest_run_status}</div>}
                  </td>
                  <td className="td num text-right text-xs text-zinc-500">{fmtAgo(p.latest_run_updated_at || p.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <Card title="탐색방 · 티키타카">
          {incubating.length === 0 ? <Empty>진행 중인 탐색방이 없습니다.</Empty> : (
            <ul className="divide-y divide-line">
              {incubating.map((p) => (
                <li key={p.project_id}>
                  <button className="flex w-full items-center gap-3 px-4 py-2.5 text-left hover:bg-ink-800/60" onClick={() => onOpen(p.project_id)}>
                    <span className="h-1.5 w-1.5 shrink-0 rounded-full border border-zinc-500" />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm text-zinc-100">{p.project_name}</span>
                      <span className="block text-[11px] text-zinc-500">
                        {p.has_brief ? `개요서 있음 · 추천 트랙 ${p.track_name}` : "개요서 작성 전"}{p.channel_name ? ` · ${p.channel_name}` : ""}
                      </span>
                    </span>
                    <span className="num text-xs text-zinc-500">{fmtAgo(p.updated_at)}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card title="실시간 진행">
          {feed.length === 0 ? <Empty>최근 진행 메시지가 없습니다.</Empty> : (
            <ul className="divide-y divide-line">
              {feed.map((e, i) => (
                <li key={i} className="px-4 py-2 text-[13px]">
                  <div className="text-[11px] text-zinc-500">{names[e.project_id ?? ""] ?? "과제"} · {fmtAgo(e.created_at)}</div>
                  <div className="truncate text-zinc-300">{clean(e.message)}</div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <div className="grid gap-5 xl:grid-cols-2">
        {can("view_team_pulse") && <TeamPulseWidget tick={tick} />}
        {can("view_milestones_meetings") && (
          <ActionRadarWidget projectId={radarPid} projects={projects} tick={tick} toast={toast} />
        )}
      </div>
      {can("view_milestones_meetings") && projects.length > 1 && (
        <div className="-mt-3 flex justify-end">
          <select className="input w-64 py-1 text-xs" value={radarPid} onChange={(e) => setRadarPid(e.target.value)}>
            <option value="">미팅 · 할 일: 전체 과제</option>
            {projects.map((p) => <option key={p.project_id} value={p.project_id}>{p.project_name}</option>)}
          </select>
        </div>
      )}

      {can("run_commands") && (
        <Card title="웹에서 새 과제 지시 (Slack 없이)">
          <div className="flex flex-wrap gap-2 px-4 py-3">
            <input className="input w-60" placeholder="과제 이름 (선택)" value={pname} onChange={(e) => setPname(e.target.value)} />
            <input className="input min-w-[280px] flex-1" placeholder="예: 저출력 RF 리프팅 디바이스 PoC 제안서 만들어줘"
              value={msg} onChange={(e) => setMsg(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") start(); }} />
            <button className="btn-primary" disabled={!msg.trim()} onClick={start}>지시</button>
          </div>
        </Card>
      )}
    </div>
  );
}

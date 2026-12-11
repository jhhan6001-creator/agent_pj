// v0.8 현황 홈 — 1px 헤어라인 직각 분할 그리드 (둥근 카드 · gap 없음)
//  ┌ 헤더: 현황 홈 ··························· [+ 새 아이디어방]
//  ├ KPI 스트립 (클릭 → 우측 480px 인스펙터): 정식과제 · 아이디어방 · 판단대기 · 가동에이전트 · 오늘활동
//  ├ ACTIVE PROJECTS 40px 고밀도 테이블: 코드 · 과제명 · 트랙 · 진행 세그먼트 · 상태
//  ├ IDEA ROOMS 40px 테이블 + [정식 프로젝트 발의]
//  └ AGENT RUNTIME TELEMETRY (24h) │ TEAM PULSE (Slack 7일 스파크바)
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowUpRight, Plus, X } from "lucide-react";
import {
  api, fmtAgo, type AgentTelemetry, type BusEvent, type PendingAction, type Project, type ProjectSegments, type Pulse8,
} from "../api/client";
import ActionRadarWidget from "../components/ActionRadarWidget";
import AgentTelemetryPanel from "../components/AgentTelemetryPanel";
import InspectorDrawer, { readInspect, writeInspect, type InspectKey } from "../components/InspectorDrawer";
import PromoteModal from "../components/PromoteModal";
import SegmentedTrackBar from "../components/SegmentedTrackBar";
import TeamPulseMatrix from "../components/TeamPulseMatrix";
import { SIGNAL_META, clean } from "../components/ui";
import { useAuth } from "../context/AuthContext";

function KpiCell({ label, value, onClick, tone = "text-zinc-100", sub, last = false }: {
  label: string; value: number | string; onClick?: () => void; tone?: string; sub?: string; last?: boolean;
}) {
  const inner = (
    <>
      <div className="flex items-center gap-1 text-[11px] font-medium uppercase tracking-wider text-[#71717A]">
        {label}{onClick && <ArrowUpRight className="h-3 w-3 text-zinc-600" />}
      </div>
      <div className="mt-1 flex items-baseline gap-2">
        <span className={`font-mono text-2xl font-semibold tabular-nums ${tone}`}>{value}</span>
        {sub && <span className="truncate text-[12px] text-zinc-500">{sub}</span>}
      </div>
    </>
  );
  const cls = `kpi-cell ${last ? "border-r-0" : ""}`;
  return onClick ? <button className={cls} onClick={onClick}>{inner}</button> : <div className={`${cls} hover:bg-transparent`}>{inner}</div>;
}

function NewIdeaModal({ onClose, onCreated, toast }: {
  onClose: () => void; onCreated: (id: string) => void; toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const [name, setName] = useState("");
  const [note, setNote] = useState("");
  const save = async () => {
    try { const r = await api.newIdea(name.trim(), note.trim()); toast("아이디어방을 열었습니다.", "ok"); onCreated(r.project_id); }
    catch (e: any) { toast(e.message, "err"); }
  };
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-6" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div role="dialog" aria-label="새 아이디어방" className="w-[520px] max-w-full border border-line-inspect bg-ink-900">
        <div className="flex h-12 items-center border-b border-line px-5">
          <span className="text-[13px] font-medium text-zinc-100">새 아이디어방</span>
          <button className="ml-auto rounded-sm p-1 text-zinc-500 hover:bg-ink-800" onClick={onClose} aria-label="닫기"><X className="h-4 w-4" /></button>
        </div>
        <div className="space-y-3 px-5 py-4">
          <label className="block"><span className="label">이름</span>
            <input autoFocus className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="예: 실리콘 접착 신소재 검토" /></label>
          <label className="block"><span className="label">첫 메모 (선택)</span>
            <textarea className="input h-24" value={note} onChange={(e) => setNote(e.target.value)} placeholder="배경 · 떠오른 아이디어 · 참고 자료" /></label>
          <div className="text-[12px] text-zinc-500">아이디어방에서는 무거운 파이프라인을 자동 실행하지 않습니다. Slack 채널로 시작하려면 새 채널에 봇을 초대하세요.</div>
        </div>
        <div className="flex justify-end gap-2 border-t border-line px-5 py-3">
          <button className="btn-ghost" onClick={onClose}>취소</button>
          <button className="btn-primary" disabled={!name.trim()} onClick={save}>열기</button>
        </div>
      </div>
    </div>
  );
}

export default function StatusHome({ projects, tick, progress, onOpen, toast, reload }: {
  projects: Project[]; tick: number; progress: BusEvent[]; onOpen: (id: string) => void;
  toast: (t: string, tone?: "info" | "ok" | "err") => void; reload: () => void;
}) {
  const { can } = useAuth();
  const [inspect, setInspectState] = useState<InspectKey | null>(() => readInspect());
  const [segments, setSegments] = useState<ProjectSegments[]>([]);
  const [telemetry, setTelemetry] = useState<AgentTelemetry | null>(null);
  const [pending, setPending] = useState<PendingAction[]>([]);
  const [pulse, setPulse] = useState<Pulse8 | null>(null);
  const [promoteId, setPromoteId] = useState("");
  const [newIdea, setNewIdea] = useState(false);
  const [trackFilter, setTrackFilter] = useState("");
  const [msg, setMsg] = useState("");

  const setInspect = useCallback((k: InspectKey | null) => { setInspectState(k); writeInspect(k); }, []);
  const load = useCallback(() => {
    api.segments().then(setSegments).catch(() => undefined);
    api.agentTelemetry(24).then(setTelemetry).catch(() => undefined);
    api.pendingActions().then(setPending).catch(() => undefined);
    if (can("view_team_pulse")) api.pulse(7).then(setPulse).catch(() => undefined);
  }, [can]);
  useEffect(() => { load(); }, [load, tick]);
  useEffect(() => { const t = window.setInterval(load, 30000); return () => window.clearInterval(t); }, [load]);

  const active = projects.filter((p) => (p.lifecycle_stage ?? "ACTIVE") === "ACTIVE");
  const ideas = projects.filter((p) => p.lifecycle_stage === "IDEA");
  const tracks = useMemo(() => Array.from(new Set(active.map((p) => p.track_name).filter(Boolean))) as string[], [active]);
  const shown = trackFilter ? active.filter((p) => p.track_name === trackFilter) : active;
  const segOf = (pid: string) => segments.find((s) => s.project_id === pid);
  const todayActs = (pulse?.members ?? []).reduce((n, m) => n + (m.today_count || 0), 0);
  const runningN = telemetry?.running.length ?? projects.filter((p) => p.busy).length;

  const start = async () => {
    if (!msg.trim()) return;
    const id = `web_${Date.now().toString(36)}`;
    try { await api.command(id, msg.trim()); toast("지시를 보냈습니다.", "ok"); setMsg(""); reload(); onOpen(id); }
    catch (e: any) { toast(e.message, "err"); }
  };

  return (
    <div className="min-h-screen">
      <header className="flex h-14 items-center gap-3 border-b border-line px-6">
        <h1 className="text-[15px] font-semibold tracking-tight text-zinc-100">현황 홈</h1>
        <span className="text-[12px] text-zinc-500">정식 과제 · 아이디어방 · 에이전트 · 팀원 활동</span>
        {can("run_commands") && (
          <button className="btn-ghost ml-auto px-2.5 py-1 text-xs" onClick={() => setNewIdea(true)}>
            <Plus className="h-3.5 w-3.5" />새 아이디어방
          </button>
        )}
      </header>

      <div className="grid grid-cols-2 border-b border-line md:grid-cols-5">
        <KpiCell label="정식과제" value={active.length} onClick={() => setInspect("active_projects")}
          sub={segments.some((s) => s.rejections) ? `반려 ${segments.reduce((n, s) => n + s.rejections, 0)}` : undefined} />
        <KpiCell label="아이디어방" value={ideas.length} onClick={() => setInspect("idea_rooms")} />
        <KpiCell label="판단대기" value={pending.length} onClick={() => setInspect("pending_actions")}
          tone={pending.some((p) => p.kind === "gate") ? "text-[#EF4444]" : "text-zinc-100"} />
        <KpiCell label="가동에이전트" value={runningN} onClick={() => setInspect("agent_runs")}
          tone={runningN ? "text-[#3B82F6]" : "text-zinc-100"} />
        <KpiCell label="오늘활동" value={todayActs} sub="Slack · 대시보드" last />
      </div>

      <section className="border-b border-line">
        <div className="sec-h">
          Active Projects <span className="mono normal-case tracking-normal text-zinc-600">({shown.length})</span>
          {tracks.length > 1 && (
            <select className="input ml-auto h-7 w-44 py-0 text-xs normal-case tracking-normal" value={trackFilter}
              onChange={(e) => setTrackFilter(e.target.value)} aria-label="트랙 필터">
              <option value="">필터: 전체 트랙</option>
              {tracks.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
          )}
        </div>
        {shown.length === 0 ? (
          <div className="px-6 py-8 text-[13px] text-zinc-500">
            정식 과제가 없습니다. Slack 과제 채널에 봇을 초대해 아이디어방을 열고, 개요서가 정리되면 [정식 프로젝트 발의]로 전환하세요.
          </div>
        ) : (
          <table className="w-full table-fixed text-[13px]">
            <thead>
              <tr className="h-8 border-b border-line text-left text-[11px] uppercase tracking-wider text-[#71717A]">
                <th className="w-28 px-4 font-medium">코드</th><th className="px-4 font-medium">과제명</th>
                <th className="w-36 px-4 font-medium">트랙</th><th className="w-[300px] px-4 font-medium">진행 세그먼트</th>
                <th className="w-32 px-4 font-medium">상태</th><th className="w-20 px-4 text-right font-medium">갱신</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {shown.map((p) => {
                const s = segOf(p.project_id);
                const cur = s?.segments[s.current_index];
                const sig = SIGNAL_META[p.signal] ?? SIGNAL_META.ok;
                return (
                  <tr key={p.project_id} className="h-10 cursor-pointer hover:bg-ink-850" onClick={() => onOpen(p.project_id)}>
                    <td className="mono truncate px-4 text-zinc-400">{p.project_code || "-"}</td>
                    <td className="truncate px-4 text-zinc-100" title={clean(p.latest_intent)}>{p.project_name}</td>
                    <td className="truncate px-4 text-zinc-400">{p.track_name}</td>
                    <td className="px-4">
                      <SegmentedTrackBar segments={s?.segments ?? []} pct={s?.progress_pct}
                        note={cur ? `(${s && s.rejections ? `반려${s.rejections}` : cur.label})` : undefined} />
                    </td>
                    <td className="px-4">
                      <span className={`inline-flex items-center gap-1.5 text-[12px] ${sig.text}`}>
                        <span className={`h-1.5 w-1.5 rounded-full ${p.busy ? "animate-subtle bg-[#3B82F6]" : sig.dot}`} />
                        {p.busy ? "실행 중" : sig.label}
                      </span>
                    </td>
                    <td className="mono px-4 text-right text-zinc-500">{fmtAgo(p.latest_run_updated_at || p.updated_at).replace(" 전", "")}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </section>

      {ideas.length > 0 && (
        <section className="border-b border-line">
          <div className="sec-h">Idea Rooms <span className="mono normal-case tracking-normal text-zinc-600">({ideas.length})</span></div>
          <div className="divide-y divide-line">
            {ideas.map((p) => (
              <div key={p.project_id} className="drow hover:bg-ink-850">
                <span className="h-1.5 w-1.5 shrink-0 rounded-full border border-zinc-500" />
                <button className="min-w-0 flex-1 truncate text-left text-zinc-100" onClick={() => onOpen(p.project_id)}>{p.project_name}</button>
                <span className="w-56 shrink-0 truncate text-[12px] text-zinc-500">
                  {p.has_brief ? `개요서 · 추천 ${p.track_name}` : "자유 논의 중"}{p.channel_name ? ` · ${p.channel_name}` : ""}
                </span>
                <span className="mono w-16 shrink-0 text-right text-zinc-500">{fmtAgo(p.updated_at).replace(" 전", "")}</span>
                {can("approve_gates") && (
                  <button className="btn-ghost shrink-0 px-2 py-0.5 text-xs" onClick={() => setPromoteId(p.project_id)}>발의</button>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      <div className="grid border-b border-line xl:grid-cols-2">
        <div className="border-b border-line xl:border-b-0 xl:border-r">
          <AgentTelemetryPanel data={telemetry} onRow={() => setInspect("agent_runs")} />
        </div>
        {can("view_team_pulse") ? <TeamPulseMatrix pulse={pulse} onMember={(m) => setInspect(`member:${m.key}`)} />
          : <div className="px-6 py-8 text-[13px] text-zinc-500">팀원 활동 보기 권한이 없습니다.</div>}
      </div>

      {can("view_milestones_meetings") && (
        <div className="border-b border-line [&_.card]:border-0">
          <ActionRadarWidget projectId="" projects={projects} tick={tick} toast={toast} />
        </div>
      )}

      {can("run_commands") && (
        <div className="flex h-12 items-center gap-2 border-b border-line px-4">
          <span className="shrink-0 text-[11px] font-medium uppercase tracking-wider text-[#71717A]">웹 지시</span>
          <input className="input h-8 flex-1 py-0" placeholder="Slack 없이 새 과제 지시 (예: 저출력 RF 리프팅 디바이스 PoC 제안서 만들어줘)"
            value={msg} onChange={(e) => setMsg(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") start(); }} />
          <button className="btn-primary h-8 py-0" disabled={!msg.trim()} onClick={start}>지시</button>
        </div>
      )}

      <InspectorDrawer inspect={inspect} onClose={() => setInspect(null)} projects={projects} segments={segments}
        pending={pending} telemetry={telemetry} progress={progress} toast={toast}
        reload={() => { reload(); load(); }}
        onOpen={(id) => { setInspect(null); onOpen(id); }} onPromote={(id) => setPromoteId(id)} />
      {promoteId && <PromoteModal projectId={promoteId} onClose={() => setPromoteId("")} toast={toast}
        onDone={() => { reload(); load(); setInspect(null); }} />}
      {newIdea && <NewIdeaModal onClose={() => setNewIdea(false)} toast={toast}
        onCreated={(id) => { setNewIdea(false); reload(); onOpen(id); }} />}
    </div>
  );
}

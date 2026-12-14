// v0.91 모바일: 팀장 승인 대기 상태면 하단 엄지 영역(Thumb Zone)에 [보완 요청] / [승인 확정] 50:50 고정 바
// v0.8 과제 워크스페이스 — 트랙 스테퍼 + 단계별 상세 (개요·근거 / 스펙·산출물 / 산출물 목록 / 에이전트 흐름도)
// v0.8: 상단 [내 AI용 컨텍스트 복사] · [외부 작업 결과 붙여넣기 & 커밋], 아이디어방은 [정식 프로젝트 발의] 모달
// 아이디어방(IDEA)이면 개요서 + [정식 과제 발의] 패널, 정식 과제면 트랙 변경 · 모범 과제 등록 (팀장)
import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Pencil, RefreshCw, Send } from "lucide-react";
import { useIsMobile } from "../hooks/useIsMobile";
import { MemoSheet } from "../components/MobileBottomSheet";
import { api, fmtAgo, type BriefInfo, type BusEvent, type Evidence, type Flow, type Project, type TrackInfo } from "../api/client";
import { BriefView, EvidenceTable, TrackStepper } from "../components/Workspace";
import { Card, Empty, SignalBadge } from "../components/ui";
import { useAuth } from "../context/AuthContext";
import ExternalWorkBar from "../components/ExternalWorkBar";
import PromoteModal from "../components/PromoteModal";
import ArtifactStudio from "./ArtifactStudio";
import ArtifactLibrary from "./ArtifactLibrary";
import LivePipeline from "./LivePipeline";
import { TrackLabel } from "../components/Glyphs";

type Sub = "brief" | "spec" | "files" | "flow";

export default function ProjectWorkspace({ projectId, project, tick, progress, toast, reload }: {
  projectId: string; project?: Project; tick: number; progress: BusEvent[];
  toast: (t: string, tone?: "info" | "ok" | "err") => void; reload: () => void;
}) {
  const { can } = useAuth();
  const [flow, setFlow] = useState<Flow | null>(null);
  const [info, setInfo] = useState<BriefInfo | null>(null);
  const [tracks, setTracks] = useState<TrackInfo[]>([]);
  const [evs, setEvs] = useState<Evidence[]>([]);
  const [sub, setSub] = useState<Sub>("brief");
  const [track, setTrack] = useState("");
  const [msg, setMsg] = useState("");
  const [lessons, setLessons] = useState("");
  const [err, setErr] = useState("");
  const [promoting, setPromoting] = useState(false);
  const mobile = useIsMobile();
  const [reviseOpen, setReviseOpen] = useState(false);
  const [gateBusy, setGateBusy] = useState(false);

  const load = useCallback(() => {
    api.flow(projectId).then((f) => { setFlow(f); setErr(""); }).catch((e) => setErr(e.message));
    api.brief(projectId).then((b) => { setInfo(b); setTrack((t) => t || b.brief?.recommended_track || b.track_type); }).catch(() => undefined);
    if (can("view_artifacts")) api.evidences({ project_id: projectId }).then((r) => setEvs(r.items)).catch(() => setEvs([]));
  }, [projectId, can]);
  useEffect(() => { load(); }, [load, tick]);
  useEffect(() => { api.tracks().then(setTracks).catch(() => undefined); }, []);

  if (err && !flow) return <Card><Empty>{err}</Empty></Card>;
  const incubating = (info?.lifecycle_stage ?? project?.lifecycle_stage) === "IDEA";
  const name = info?.project_name || project?.project_name || "과제";
  const step = flow ? Math.min(flow.current_index + 1, flow.stages.length) : 0;
  const busy = project?.busy || info?.busy;

  const act = async (fn: () => Promise<unknown>, ok: string) => {
    try { await fn(); toast(ok, "ok"); reload(); load(); } catch (e: any) { toast(e.message, "err"); }
  };
  const subs: { id: Sub; label: string; show: boolean }[] = [
    { id: "brief", label: "개요 · 근거", show: true },
    { id: "spec", label: "스펙 · 산출물 · 결과 PPT", show: can("view_artifacts") && !incubating },
    { id: "files", label: "세부 산출물", show: can("view_artifacts") && (!incubating || !!project?.thread_ts) },
    { id: "flow", label: "AI 분석 흐름도", show: !incubating },
  ];
  const curSub = subs.find((s) => s.id === sub && s.show) ? sub : "brief";
  const verified = evs.filter((e) => e.verified_by_sub_verifier);
  const gateKind = project?.gate_kind ?? "";
  const thumbBar = mobile && can("approve_gates") && !incubating && !busy && (project?.signal === "gate_waiting" || ["ppt_approval", "escalation"].includes(gateKind))
    && gateKind !== "stage_input";
  const approveNow = async () => {
    setGateBusy(true);
    try {
      const r = await api.approve(projectId);
      toast(`승인했습니다${r.slack_notified ? " · Slack 스레드에도 알렸습니다" : ""}. 다음 단계를 실행합니다.`, "ok");
      reload(); load();
    } catch (e: any) { toast(e.message, "err"); } finally { setGateBusy(false); }
  };

  return (
    <div className={`space-y-5 ${thumbBar ? "pb-20" : ""}`}>
      <header className="space-y-3">
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <h1 className="page-t">{name}</h1>
          {project?.channel_name && <span className="text-sm text-zinc-400">{project.channel_name}</span>}
          {info?.project_code && <span className="num text-sm text-zinc-400">{info.project_code}</span>}
        </div>
        <p className="page-d">{incubating ? "정식 과제 전, 이슈와 자료를 자유롭게 공유·논의하는 아이디어방입니다." : "이 과제의 개요서 · 근거 · 산출물 · AI 분석 흐름을 단계별로 확인하고 승인합니다."}
          {project?.bottleneck_tag && <span className={`bn-tag ml-2 ${project.bottleneck_alert === "red" ? "bn-tag-red" : ""}`}>{project.bottleneck_tag}</span>}</p>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-zinc-400">
          <span className="inline-flex items-center gap-1.5">트랙: {incubating ? <span className="text-zinc-200">미확정 (아이디어방)</span> : <TrackLabel className="text-zinc-200" type={project?.track_type} name={flow?.track_name ?? project?.track_name} />}</span>
          {project?.release && <span title={project.release.build || undefined}>생성 당시 Platform v{project.release.platform_version} · AX Engine v{project.release.engine_version}</span>}
          {incubating ? <span className="text-zinc-400">아이디어방 단계</span>
            : <span className="flex items-center gap-2">{project && <SignalBadge signal={project.signal} />}<span className="num text-zinc-400">({step}/{flow?.stages.length ?? 0}단계)</span></span>}
          {busy && <span className="text-zinc-300">실행 중</span>}
          {project?.updated_at && <span className="text-zinc-400">갱신 {fmtAgo(project.updated_at)}</span>}
          {project?.main_channel_id && project.thread_ts && (
            <a className="btn-ghost" target="_blank" rel="noreferrer"
              href={`https://app.slack.com/archives/${encodeURIComponent(project.main_channel_id)}/p${project.thread_ts.replace(".", "")}`}>Slack 스레드</a>
          )}
          {(info?.canvas_url || project?.canvas_url) && (
            <a className="btn-ghost" target="_blank" rel="noreferrer" href={info?.canvas_url || project?.canvas_url}>Slack Canvas</a>
          )}
          <div className="ml-auto"><ExternalWorkBar projectId={projectId} toast={toast} onCommitted={() => { reload(); load(); }} /></div>
        </div>
        {!incubating && <TrackStepper flow={flow} />}
      </header>

      {incubating && (
        <Card>
          <div className="flex flex-wrap items-end gap-3 px-5 py-4">
            <div className="min-w-[240px] flex-1">
              <div className="text-sm font-medium text-zinc-100">아이디어방 · 자유 논의</div>
              <div className="mt-0.5 text-xs text-zinc-400">
                무거운 자동 분석 단계는 실행하지 않습니다. Slack 에서 자연스럽게 대화하거나 <span className="mono">@봇 요약</span> · <span className="mono">@봇 기술 제안</span> 으로 아이디어를 다듬고,
                준비되면 팀장이 [정식 프로젝트 등록] 으로 개요(설명 · 필요성 · 목적 · 산출물)를 확정해 정식 과제로 전환합니다.
              </div>
            </div>
            <select className="input w-56" value={track} onChange={(e) => setTrack(e.target.value)} disabled={!can("approve_gates")}>
              {tracks.map((t) => <option key={t.track_type} value={t.track_type}>{t.name}{t.track_type === info?.brief?.recommended_track ? " (추천)" : ""}</option>)}
            </select>
            {can("run_commands") && (
              <button className="btn-ghost" disabled={!!busy}
                onClick={() => act(() => api.regenerateBrief(projectId), "개요서를 다시 만들고 있습니다.")}>
                <RefreshCw className="h-4 w-4" />개요서 다시 만들기
              </button>
            )}
            {can("approve_gates") && (
              <button className="btn-primary" disabled={!!busy} onClick={() => setPromoting(true)}>
                정식 프로젝트 등록
              </button>
            )}
          </div>
          {track && (
            <div className="border-t border-line px-5 py-2.5 text-xs text-zinc-400">
              {(() => { const t = tracks.find((x) => x.track_type === track); return t ? `단계: ${t.stages.map((s) => s.label).join(" → ")} · 제외: ${t.excluded_label}` : ""; })()}
            </div>
          )}
        </Card>
      )}

      <div className="flex flex-wrap items-center gap-1 border-b border-line pb-2">
        {subs.filter((s) => s.show).map((s) => (
          <button key={s.id} onClick={() => setSub(s.id)} className={`seg ${curSub === s.id ? "seg-on" : ""}`}>{s.label}</button>
        ))}
        {!incubating && can("approve_gates") && (
          <select className="input ml-auto w-48 py-1 text-xs" value={info?.track_type ?? ""} title="트랙 변경 (이후 실행부터 적용)"
            onChange={(e) => act(() => api.setTrack(projectId, e.target.value), "트랙을 바꿨습니다. 다음 실행부터 적용됩니다.")}>
            {tracks.map((t) => <option key={t.track_type} value={t.track_type}>{t.name}</option>)}
          </select>
        )}
      </div>

      {curSub === "brief" && (
        <div className="space-y-5">
          <div className="grid gap-5 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
            <Card title="프로젝트 개요서" right={info?.brief?.updated_at ? <span className="text-xs font-normal text-zinc-400">{fmtAgo(info.brief.updated_at)} 갱신</span> : null}>
              <div className="px-5 py-4">
                {info?.brief && Object.keys(info.brief).length
                  ? <BriefView brief={info.brief} tracks={tracks} />
                  : <Empty>아직 개요서가 없습니다. Slack 스레드의 논의를 바탕으로 이 화면에서 개요서를 갱신할 수 있습니다.</Empty>}
              </div>
            </Card>
            <div className="space-y-5">
              {can("run_commands") && (
                <Card title="과제 지시">
                  <div className="flex gap-2 px-4 py-3">
                    <input className="input" placeholder={incubating ? "예: 경쟁사 스펙도 정리해서 개요서에 반영해줘" : "예: PoC 제안서 만들어줘 / 회로 BOM 검토해줘"}
                      value={msg} onChange={(e) => setMsg(e.target.value)}
                      onKeyDown={(e) => { if (e.key === "Enter" && msg.trim()) { act(() => api.command(projectId, msg.trim()), "지시를 보냈습니다."); setMsg(""); } }} />
                    <button aria-label="지시 보내기" className="btn-primary" disabled={!msg.trim() || !!busy}
                      onClick={() => { act(() => api.command(projectId, msg.trim()), "지시를 보냈습니다."); setMsg(""); }}>
                      <Send className="h-4 w-4" />
                    </button>
                  </div>
                </Card>
              )}
              {!incubating && can("manage_rules") && (
                <Card title="표준 레퍼런스 과제로 지정">
                  <div className="space-y-2 px-4 py-3">
                    <div className="text-xs text-zinc-400">완료된 과제의 개요서 · 트랙 · 실제 작업/소요일정 · 근거 매트릭스를 저장해, 다음 아이디어방 개요서의 기준선으로 씁니다.</div>
                    <textarea className="input h-16" placeholder="핵심 시사점 (예: GaN 보드 외주 리드타임 3주, 프로브 접지 길이 주의)"
                      value={lessons} onChange={(e) => setLessons(e.target.value)} />
                    <button className="btn-ghost" onClick={() => act(() => api.addGolden(projectId, lessons), "표준 레퍼런스 과제로 지정했습니다.")}>표준 레퍼런스 과제로 지정</button>
                  </div>
                </Card>
              )}
            </div>
          </div>
          {can("view_artifacts") && !incubating && (
            <Card title="근거 매트릭스 (Evidence Table)" right={<span className="num text-xs font-normal text-zinc-400">
              검증 {verified.length} · A {verified.filter((e) => e.evidence_grade === "A").length} · B {verified.filter((e) => e.evidence_grade === "B").length} · C {verified.filter((e) => e.evidence_grade === "C").length}
            </span>}>
              <EvidenceTable items={evs} />
            </Card>
          )}
        </div>
      )}
      {promoting && <PromoteModal projectId={projectId} onClose={() => setPromoting(false)} toast={toast}
        onDone={() => { reload(); load(); }} />}
      {curSub === "spec" && <ArtifactStudio projectId={projectId} project={project} tick={tick} toast={toast} />}
      {curSub === "files" && <ArtifactLibrary projects={project ? [project] : []} lockProject={projectId} tick={tick} toast={toast} />}
      {curSub === "flow" && <LivePipeline projectId={projectId} project={project} tick={tick} progress={progress} toast={toast} />}

      {thumbBar && (
        <div className="fixed inset-x-0 z-20 border-t border-line bg-ink-950/95 px-3 py-2 backdrop-blur" style={{ bottom: "var(--tabbar-h)" }}>
          <div className="mb-1.5 truncate text-xs text-rose-300">
            {gateKind === "escalation" ? "기술 검토 2회 보완 필요 · 팀장 승인 필요" : "기술 검토 완료 · 결과 PPT 생성 팀장 승인 대기"}
          </div>
          <div className="grid grid-cols-2 gap-2">
            <button className="btn-ghost justify-center" disabled={gateBusy} onClick={() => setReviseOpen(true)}><Pencil className="h-4 w-4" />보완 요청</button>
            <button className="btn-primary justify-center" disabled={gateBusy} onClick={approveNow}><CheckCircle2 className="h-4 w-4" />승인 확정</button>
          </div>
        </div>
      )}
      <MemoSheet open={reviseOpen} onClose={() => setReviseOpen(false)} title="보완 요청" kicker={name}
        placeholder="무엇을 보완할지 적어 주세요 (예: 예산 1,500만원으로 줄여서 다시)" submitLabel="보완 요청 보내기"
        onSubmit={async (t) => {
          try { await api.revise(projectId, t); toast("보완 요청을 보냈습니다. 에이전트가 다시 작업합니다.", "ok"); setReviseOpen(false); reload(); load(); }
          catch (e: any) { toast(e.message, "err"); }
        }} />
    </div>
  );
}

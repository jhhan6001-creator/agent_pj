// v0.6 메인 관제 화면 (팀원/팀장 공용): 프로젝트 흐름 바 + 팀원 활동 + 필요 미팅·마일스톤 + 과제 신호등
import { FolderKanban, ShieldAlert } from "lucide-react";
import type { Project } from "../api/client";
import ActionRadarWidget from "../components/ActionRadarWidget";
import FlowPipelineBar from "../components/FlowPipelineBar";
import TeamPulseWidget from "../components/TeamPulseWidget";
import { Card, GuideCard, SignalBadge } from "../components/ui";
import { useAuth } from "../context/AuthContext";

interface Props {
  projects: Project[];
  selected: string;
  setSelected: (id: string) => void;
  tick: number;
  onOpen: (projectId: string, tab: "pipeline" | "studio") => void;
  toast: (t: string, tone?: "info" | "ok" | "err") => void;
}

export default function OperationsHome({ projects, selected, setSelected, tick, onOpen, toast }: Props) {
  const { can, me } = useAuth();
  const gates = projects.filter((p) => p.signal === "gate_waiting");
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap gap-2">
        {projects.length === 0 ? (
          <Card className="w-full">
            <GuideCard title={<>Slack 채널에 <b>@AI팀장</b>을 초대해 첫 과제를 시작해 보세요</>}>
              <div>1. 과제용 Slack 채널을 만들고 <code>/invite @AI팀장</code> 으로 봇을 초대합니다.</div>
              <div>2. <code>@AI팀장 저출력 RF 리프팅 디바이스 PoC 제안서 만들어줘</code> 처럼 멘션하면 과제가 자동으로 생깁니다.</div>
              <div>3. 진행 상황은 이 화면과 '에이전트 흐름도' 탭에서 실시간으로 볼 수 있습니다.</div>
              {me?.role !== "lead" && <div className="text-amber-300">과제가 있는데 안 보이면 팀장에게 권한을 문의하세요.</div>}
            </GuideCard>
          </Card>
        ) : projects.map((p) => (
          <button key={p.project_id} onClick={() => setSelected(p.project_id)}
            className={`flex items-center gap-2 rounded-lg border px-3 py-1.5 text-sm transition ${
              selected === p.project_id ? "border-sky-500 bg-sky-950/50 text-sky-100" : "border-slate-800 bg-slate-900/60 text-slate-300 hover:bg-slate-800"}`}>
            <FolderKanban className="h-4 w-4 text-slate-500" />
            <span className="max-w-[180px] truncate">{p.project_name}</span>
            {p.is_private && <span title="비공개 과제">🔒</span>}
            <SignalBadge signal={p.signal} />
          </button>
        ))}
        {gates.length > 0 && can("approve_gates") && (
          <span className="ml-auto flex items-center gap-1.5 rounded-lg border border-rose-600/60 bg-rose-950/40 px-3 py-1.5 text-sm text-rose-200">
            <ShieldAlert className="h-4 w-4" /> 승인 대기 {gates.length}건
          </span>
        )}
      </div>

      <FlowPipelineBar projectId={selected} tick={tick}
        onOpenPipeline={() => onOpen(selected, "pipeline")} onOpenStudio={() => onOpen(selected, "studio")} />

      <div className="grid gap-5 xl:grid-cols-2">
        {can("view_team_pulse") && <TeamPulseWidget tick={tick} />}
        {can("view_milestones_meetings") && <ActionRadarWidget projectId={selected} projects={projects} tick={tick} toast={toast} />}
      </div>
    </div>
  );
}

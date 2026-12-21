// RD-AX Design Asset Pack v2.0 — 8대 전문 에이전트 & 5대 트랙 시그니처 SVG 배지
const AGENT_LABELS: Record<string, string> = {
  researcher: "Researcher",
  strategist: "Strategist",
  planner: "Planner",
  hw_eng: "HW Eng",
  fw_eng: "FW Eng",
  me_eng: "ME Eng",
  pmo_wbs: "PMO",
  ppt_builder: "PPT Builder",
};

const TRACK_IDS = new Set([
  "integrated_poc",
  "circuit_device",
  "fw_algorithm",
  "material_me",
  "tech_patent_study",
]);

export function AgentSignatureBadge({
  agentId,
  size = 28,
  showLabel = false,
  className = "",
}: {
  agentId: string;
  size?: number;
  showLabel?: boolean;
  className?: string;
}) {
  const key = AGENT_LABELS[agentId] ? agentId : "researcher";
  const label = AGENT_LABELS[agentId] || agentId;
  return (
    <span className={`inline-flex items-center gap-2 ${className}`}>
      <img
        src={`/brand/agents/${key}.svg`}
        alt={label}
        width={size}
        height={size}
        className="shrink-0 select-none"
        draggable={false}
      />
      {showLabel && <span className="text-sm font-semibold text-fg-strong">{label}</span>}
    </span>
  );
}

export function TrackSignatureIcon({
  trackType,
  size = 20,
  className = "",
}: {
  trackType?: string;
  size?: number;
  className?: string;
}) {
  const key = trackType && TRACK_IDS.has(trackType) ? trackType : "integrated_poc";
  return (
    <img
      src={`/brand/tracks/${key}.svg`}
      alt=""
      aria-hidden
      width={size}
      height={size}
      className={`shrink-0 select-none ${className}`}
      draggable={false}
    />
  );
}

// Platform 4.17.0 (ADR 042): Tactile Optical Bench 에셋 묶음(rdax-tactile-assets-v1)의 경로 · 키 대응표.
//  · 파일은 dashboard/public/assets/rdax-tactile-assets-v1/ 에 있고, 값(크기 · 9-Slice 수치)은 그 폴더의 manifest.json 이 원본이다.
//  · 3D 아이콘(256×256 RGBA)은 40px 이상 포인트 자리에만 쓴다. 16~18px 메뉴 · 표 · 단추 아이콘은 lucide-react 를 그대로 둔다.
//  · 질감 · 9-Slice · 로그인 그림의 CSS 쪽 경로는 styles/tactile.css 의 --tactile-* 변수에 있다.
import { trackKey } from "../components/Glyphs";

export const TACTILE_BUNDLE = "rdax-tactile-assets-v1";
export const TACTILE_BASE = `/assets/${TACTILE_BUNDLE}`;

/** 3D 아이콘 최소 크기(px). 이보다 작게 부르면 이 값으로 올린다 */
export const TACTILE_ICON_MIN = 40;

export const AGENT_ASSET_KEYS = ["researcher", "strategist", "planner", "hw_eng", "fw_eng", "me_eng", "pmo_wbs", "ppt_builder"] as const;
export type AgentAssetKey = (typeof AGENT_ASSET_KEYS)[number];

export const TRACK_ASSET_KEYS = ["integrated_poc", "circuit_device", "fw_algorithm", "material_me", "tech_patent_study"] as const;
export type TrackAssetKey = (typeof TRACK_ASSET_KEYS)[number];

export const agentAssetUrl = (k: AgentAssetKey) => `${TACTILE_BASE}/agents/${k}.webp`;
export const trackAssetUrl = (k: TrackAssetKey) => `${TACTILE_BASE}/tracks/${k}.webp`;
export const AUTH_ARTWORK_URL = `${TACTILE_BASE}/auth-optical-bench-light.webp`;

const AGENT_SET = new Set<string>(AGENT_ASSET_KEYS);
const TRACK_SET = new Set<string>(TRACK_ASSET_KEYS);

/** 실행 이벤트 · 흐름도 노드의 agent_id → 3D 아이콘 키. 하위 에이전트는 상위로 묶는다(라이브 오피스 officeAgentOf 와 같은 규칙).
 *  작업 배분(router) · 기술 검토(reviewer) · 팀장 승인(human_gate)은 전문 에이전트가 아니라서 아이콘이 없다(null). */
export function agentAssetKey(agentId?: string | null): AgentAssetKey | null {
  const a = (agentId || "").toLowerCase();
  if (!a) return null;
  if (AGENT_SET.has(a)) return a as AgentAssetKey;
  if (a.startsWith("researcher") || a.startsWith("sub_") || a === "lead_researcher") return "researcher";
  if (a.startsWith("strateg")) return "strategist";
  if (a.startsWith("planner") || a.startsWith("plan_")) return "planner";
  if (a.startsWith("hw")) return "hw_eng";
  if (a.startsWith("fw")) return "fw_eng";
  if (a.startsWith("me_") || a === "me") return "me_eng";
  if (a.startsWith("pmo") || a.startsWith("wbs")) return "pmo_wbs";
  if (a.startsWith("ppt")) return "ppt_builder";
  return null;
}

/** 과제 트랙 키(또는 한글 트랙 이름) → 3D 아이콘 키. 모르면 null */
export function trackAssetKey(trackType?: string | null, trackName?: string | null): TrackAssetKey | null {
  const k = trackKey(trackType, trackName);
  return k && TRACK_SET.has(k) ? (k as TrackAssetKey) : null;
}

/** 백그라운드 AI 작업 종류 → 맡는 에이전트 아이콘. 조사는 리서치, 보고서는 전략, PPT는 PPT, 계획 · 지시는 기획, 긴급업무는 일정 · WBS */
export const JOB_KIND_AGENT: Record<string, AgentAssetKey> = {
  research: "researcher",
  report: "strategist",
  ppt: "ppt_builder",
  plan: "planner",
  command: "planner",
  urgent: "pmo_wbs",
  other: "planner",
};
export const jobAgentKey = (kind?: string | null): AgentAssetKey => JOB_KIND_AGENT[kind || "other"] ?? "planner";

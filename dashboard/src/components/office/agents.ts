// Platform 1.7.0 라이브 오피스: 에이전트 목록 · 구역 · 실행 이벤트 → 상태 계산 (순수 함수)
import type { AgentLook, ExecEvent } from "../../api/client";

export type Zone = "plan" | "research" | "lab" | "review" | "lounge";
export type OfficeState = "working" | "review" | "research" | "idle" | "error";

export interface AgentMeta { id: string; label: string; en: string; home: Zone; color: string; /** 차림새 한 줄(이름표에 마우스를 올리면 나온다) */ wear: string }

export const OFFICE_AGENTS: AgentMeta[] = [
  { id: "router", label: "작업 배분", en: "Router", home: "plan", color: "#A1A1AA", wear: "폴로셔츠 · 헤드셋" },
  { id: "planner", label: "기획", en: "Planner", home: "plan", color: "#D6C7A1", wear: "블레이저 · 클립보드" },
  { id: "strategist", label: "사업 전략", en: "Strategist", home: "plan", color: "#C4B5FD", wear: "정장 · 넥타이 · 태블릿" },
  { id: "researcher", label: "리서치", en: "Researcher", home: "research", color: "#60A5FA", wear: "카디건 · 안경 · 책" },
  { id: "hw_eng", label: "회로", en: "HW Eng", home: "lab", color: "#01B2BA", wear: "실험 가운 · 보안경 · 프로브" },
  { id: "fw_eng", label: "펌웨어", en: "FW Eng", home: "lab", color: "#73B956", wear: "후드티 · 노트북" },
  { id: "me_eng", label: "기구", en: "ME Eng", home: "lab", color: "#94A3B8", wear: "안전 조끼 · 안전모 · 캘리퍼스" },
  { id: "reviewer", label: "기술 검토", en: "Reviewer", home: "review", color: "#E4E4E7", wear: "셔츠 · 안경 · 체크리스트" },
  { id: "ppt_builder", label: "보고서(PPT)", en: "PPT Builder", home: "review", color: "#F9A8D4", wear: "스카프 · 베레모 · 팔레트" },
  { id: "pmo_wbs", label: "일정·WBS", en: "PMO", home: "review", color: "#FCD34D", wear: "니트 조끼 · 일정표" },
];

export const ZONES: { id: Zone; label: string; sub: string }[] = [
  { id: "plan", label: "기획 · 화이트보드", sub: "과제 분석 · 역질문 · 계획" },
  { id: "research", label: "리서치 데스크", sub: "문헌 · 특허 · 부품 조사" },
  { id: "lab", label: "엔지니어링 랩", sub: "회로 · 펌웨어 · 기구 검토" },
  { id: "review", label: "검토 · 회의 테이블", sub: "설계 조건 검토 · PPT · WBS" },
  { id: "lounge", label: "휴식(커피)", sub: "대기 중" },
];

export const STATE_LABEL: Record<OfficeState, string> = {
  working: "작업 중", review: "검토 · 회의", research: "자료 조사", idle: "대기", error: "오류 · 보완",
};

/** 사용자가 고를 수 있는 캐릭터 색 (어두운 배경에서 4.5:1 이상) */
export const PALETTE = ["#E4E4E7", "#A1A1AA", "#01B2BA", "#73B956", "#60A5FA", "#C4B5FD", "#F9A8D4", "#FCD34D", "#D6C7A1", "#94A3B8"];
/** 실행 이벤트의 agent_id → 오피스 캐릭터 id (하위 에이전트는 상위로 묶는다) */
export function officeAgentOf(agentId: string): string | null {
  const a = (agentId || "").toLowerCase();
  if (!a) return null;
  if (a === "researcher" || a.startsWith("sub_") || a === "lead_researcher" || a.startsWith("researcher")) return "researcher";
  if (a.startsWith("hw")) return "hw_eng";
  if (a.startsWith("fw")) return "fw_eng";
  if (a.startsWith("me_") || a === "me") return "me_eng";
  if (a.startsWith("ppt")) return "ppt_builder";
  if (a.startsWith("pmo")) return "pmo_wbs";
  if (a.startsWith("reviewer") || a === "human_gate") return "reviewer";
  if (a.startsWith("router")) return "router";
  if (a.startsWith("planner")) return "planner";
  if (a.startsWith("strategist")) return "strategist";
  return null;
}

export interface AgentLive { id: string; state: OfficeState; zone: Zone; message: string; at: string; projectId: string; status: string }

const ACTIVE = new Set(["running", "reviewing"]);
const ERROR = new Set(["failed", "escalated", "rejected", "blocked"]);
export const STALE_MS = 15 * 60 * 1000; // 실행 중 표시가 15분 넘게 갱신이 없으면 대기로 본다
export const ERROR_MS = 30 * 60 * 1000; // 오류 표시는 30분 유지

/** 에이전트별 최신 이벤트 → 상태·구역. events 는 시간순이 아니어도 된다. */
export function deriveOffice(events: Pick<ExecEvent, "agent_id" | "status" | "message" | "created_at" | "project_id">[], now = Date.now()): Record<string, AgentLive> {
  const latest: Record<string, (typeof events)[number]> = {};
  for (const e of events) {
    const id = officeAgentOf(e.agent_id);
    if (!id) continue;
    const prev = latest[id];
    if (!prev || (e.created_at || "") >= (prev.created_at || "")) latest[id] = e;
  }
  const out: Record<string, AgentLive> = {};
  for (const a of OFFICE_AGENTS) {
    const e = latest[a.id];
    const age = e?.created_at ? now - new Date(e.created_at).getTime() : Infinity;
    let state: OfficeState = "idle";
    if (e && ACTIVE.has(e.status) && age < STALE_MS) {
      state = a.id === "researcher" ? "research" : (a.home === "review" || e.status === "reviewing") ? "review" : "working";
    } else if (e && ERROR.has(e.status) && age < ERROR_MS) state = "error";
    const zone: Zone = state === "idle" ? "lounge" : state === "review" && a.home !== "review" ? "review" : a.home;
    out[a.id] = { id: a.id, state, zone, message: state === "idle" ? "" : (e?.message || "").trim(), at: e?.created_at || "", projectId: e?.project_id || "", status: e?.status || "" };
  }
  return out;
}

export function countStates(live: Record<string, AgentLive>): Record<OfficeState, number> {
  const c: Record<OfficeState, number> = { working: 0, review: 0, research: 0, idle: 0, error: 0 };
  Object.values(live).forEach((x) => { c[x.state] += 1; });
  return c;
}

/** 내 설정에서 쓰는 것은 색과 별명뿐이다. 4.57.0 까지 저장된 테마 · 소품 · 그림은 남겨 두되 쓰지 않는다 */
export const lookOf = (meta: AgentMeta, look?: AgentLook) => ({ color: look?.color || meta.color, nickname: look?.nickname || "" });

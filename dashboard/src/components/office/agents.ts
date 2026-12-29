// Platform 1.7.0 라이브 오피스: 에이전트 목록 · 구역 · 실행 이벤트 → 상태 계산 (순수 함수)
import type { AgentLook, ExecEvent } from "../../api/client";

export type Zone = "plan" | "research" | "lab" | "review" | "lounge";
export type OfficeState = "working" | "review" | "research" | "idle" | "error";

/** Platform 1.8.1 역할별 기본 복장: 상의 · 머리 · 손에 든 소품 (사용자 소품이 머리 자리를 쓰면 머리 복장은 숨긴다) */
export type Torso = "polo" | "blazer" | "suit" | "cardigan" | "labcoat" | "hoodie" | "safety" | "shirt" | "scarf" | "knitvest";
export type HeadWear = "" | "headset" | "glasses" | "goggles" | "helmet" | "beret";
export type Prop = "" | "clipboard" | "tablet" | "book" | "probe" | "laptop" | "caliper" | "checklist" | "palette" | "calendar";
export interface Outfit { torso: Torso; head: HeadWear; prop: Prop; desc: string }

export interface AgentMeta { id: string; label: string; en: string; home: Zone; color: string; shape: "circle" | "square" | "triangle" | "diamond" | "hex"; outfit: Outfit }

export const OFFICE_AGENTS: AgentMeta[] = [
  { id: "router", label: "작업 배분", en: "Router", home: "plan", color: "#A1A1AA", shape: "diamond", outfit: { torso: "polo", head: "headset", prop: "", desc: "폴로셔츠 · 헤드셋" } },
  { id: "planner", label: "기획", en: "Planner", home: "plan", color: "#D6C7A1", shape: "square", outfit: { torso: "blazer", head: "", prop: "clipboard", desc: "블레이저 · 클립보드" } },
  { id: "strategist", label: "사업 전략", en: "Strategist", home: "plan", color: "#C4B5FD", shape: "triangle", outfit: { torso: "suit", head: "", prop: "tablet", desc: "정장 · 넥타이 · 태블릿" } },
  { id: "researcher", label: "리서치", en: "Researcher", home: "research", color: "#60A5FA", shape: "circle", outfit: { torso: "cardigan", head: "glasses", prop: "book", desc: "카디건 · 안경 · 책" } },
  { id: "hw_eng", label: "회로", en: "HW Eng", home: "lab", color: "#01B2BA", shape: "square", outfit: { torso: "labcoat", head: "goggles", prop: "probe", desc: "실험 가운 · 보안경 · 프로브" } },
  { id: "fw_eng", label: "펌웨어", en: "FW Eng", home: "lab", color: "#73B956", shape: "hex", outfit: { torso: "hoodie", head: "", prop: "laptop", desc: "후드티 · 노트북" } },
  { id: "me_eng", label: "기구", en: "ME Eng", home: "lab", color: "#94A3B8", shape: "triangle", outfit: { torso: "safety", head: "helmet", prop: "caliper", desc: "안전 조끼 · 안전모 · 캘리퍼스" } },
  { id: "reviewer", label: "기술 검토", en: "Reviewer", home: "review", color: "#E4E4E7", shape: "circle", outfit: { torso: "shirt", head: "glasses", prop: "checklist", desc: "셔츠 · 안경 · 체크리스트" } },
  { id: "ppt_builder", label: "보고서(PPT)", en: "PPT Builder", home: "review", color: "#F9A8D4", shape: "square", outfit: { torso: "scarf", head: "beret", prop: "palette", desc: "스카프 · 베레모 · 팔레트" } },
  { id: "pmo_wbs", label: "일정·WBS", en: "PMO", home: "review", color: "#FCD34D", shape: "diamond", outfit: { torso: "knitvest", head: "", prop: "calendar", desc: "니트 조끼 · 일정표" } },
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
export const ACCESSORY_LABEL: Record<string, string> = {
  "": "없음", glasses: "안경", headset: "헤드셋", helmet: "안전모", laptop: "노트북", coffee: "커피", badge: "사원증",
};
export const PRESET_LABEL: Record<string, string> = {
  minimal: "미니멀 봇(기본)", pixel: "픽셀 연구원", mascot: "귀여운 마스코트", geometric: "기하학 아이콘(초간결)",
};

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

/** 색만 바꾼 캐릭터는 Blender 그림에 색을 입힌다(4.58.0). 소품은 도형 캐릭터에만 있어 소품을 고른 설정은 도형으로 남긴다 */
export const lookOf = (meta: AgentMeta, look?: AgentLook) => ({
  color: look?.color || meta.color, accessory: look?.accessory || "", nickname: look?.nickname || "", avatar: look?.avatar || "", bodyImage: look?.bodyImage, classic: look?.classic ?? Boolean(look?.accessory),
});

/** 브라우저에서 이미지를 64×64 PNG data URL 로 줄인다 (SVG·GIF 도 첫 장면만 PNG 로) */
export async function toAvatar(file: File): Promise<string> {
  if (file.size > 512 * 1024) throw new Error("512KB 이하 이미지만 올릴 수 있습니다.");
  if (!/^image\/(png|jpeg|gif|svg\+xml|webp)$/.test(file.type)) throw new Error("PNG · JPG · GIF · SVG 이미지만 올릴 수 있습니다.");
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.decoding = "async";
    await new Promise<void>((ok, bad) => { img.onload = () => ok(); img.onerror = () => bad(new Error("이미지를 열 수 없습니다.")); img.src = url; });
    const c = document.createElement("canvas");
    c.width = 64; c.height = 64;
    const g = c.getContext("2d")!;
    const s = Math.min(img.naturalWidth || 64, img.naturalHeight || 64);
    const sx = ((img.naturalWidth || 64) - s) / 2, sy = ((img.naturalHeight || 64) - s) / 2;
    g.imageSmoothingQuality = "high";
    g.drawImage(img, sx, sy, s, s, 0, 0, 64, 64);
    return c.toDataURL("image/png");
  } finally { URL.revokeObjectURL(url); }
}

export async function toBodyImage(file: File): Promise<string> {
  if (!/^image\/(png|jpeg|webp)$/.test(file.type) || file.size > 2 * 1024 * 1024) {
    throw new Error("2MB 이하 PNG, JPG, WebP 그림을 선택하세요.");
  }
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    const canvas = document.createElement("canvas");
    canvas.width = 128;
    canvas.height = 160;
    const ctx = canvas.getContext("2d");
    if (!ctx || !img.naturalWidth || !img.naturalHeight) throw new Error("그림을 열 수 없습니다.");
    const scale = Math.min(120 / img.naturalWidth, 144 / img.naturalHeight);
    const width = img.naturalWidth * scale;
    const height = img.naturalHeight * scale;
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(img, (128 - width) / 2, 150 - height, width, height);
    for (const quality of [0.86, 0.72, 0.55]) {
      const data = canvas.toDataURL("image/webp", quality);
      if (data.startsWith("data:image/webp;base64,") && data.length <= 19000) return data;
    }
    throw new Error("이 그림을 저장할 수 없습니다. 배경이 단순한 그림을 선택하세요.");
  } finally {
    URL.revokeObjectURL(url);
  }
}

// Platform 4.83.0 · 나의 워크스페이스 개인방 (5.0 설계안 작업 단위 05, ADR 083) — 화면 판단만 모은 순수 함수
//  · 방 · 발화 · 기억 본문은 서버에만 둔다. 이 브라우저에는 아무것도 저장하지 않는다(계정 전환 때 남는 것이 없다, ADR 078)
//  · 다른 기기에서 열면 서버의 마지막 위치 · 초안을 그대로 연다(resume)

import type { AssetRef, RouteUsed, TurnAsset } from "./assets";

export type RoomKind = "general" | "work" | "temp";
export type MemoryMode = "on" | "room" | "off";
export type TurnStatus = "pending" | "done" | "error" | "stopped" | "interrupted";

export interface Room {
  room_id: string; kind: RoomKind; kind_label: string; title: string; memory_mode: MemoryMode; active_leaf: string;
  last_read: string; created_at: string; updated_at: string; pinned: boolean; archived: boolean; deleted_at: string;
  purge_after?: string; project_reference: "none"; last_line?: string; pending?: boolean; unread?: boolean;
  /** 4.90.0 (단위 06): 답을 보낼 경로와 팀 경로 동의 */ model_route: string; team_consent: boolean;
  match?: { where: "title" | "turn"; turn_id?: string; snippet: string };
}
export interface Turn {
  turn_id: string; room_id: string; parent_id: string; role: "user" | "assistant"; content: string; status: TurnStatus;
  reason: string; memory_rev: number; memory_ids: string[]; excluded_memory_ids: string[]; created_at: string; updated_at: string;
  siblings?: string[]; branch_index?: number; stale?: boolean; memory_notice?: string; recovery?: string;
  memory_created?: { memory_id: string; text: string; scope_label: string; replaced?: string };
  /** 4.90.0 (단위 06): 질문에 붙인 자료 · 답이 참조한 자료와 읽은 범위 · 실제 경로 · 복구 행동 · 진행 단계 */
  assets?: TurnAsset[]; refs?: AssetRef[]; route_used?: RouteUsed; recovery_actions?: string[]; other_families?: string[];
  stage?: string; stage_label?: string; excluded_assets?: string[];
}
export interface Memory {
  memory_id: string; scope: "room" | "all"; scope_label: string; room_id: string; room_title?: string; text: string;
  active: boolean; source_turn_id: string; last_used_at: string; created_at: string; updated_at: string;
}
export interface RoomView { room: Room; turns: Turn[]; draft: { text: string; parent_id: string; at: string }; memory_rev: number }

export const MEMORY_MODE_LABEL: Record<MemoryMode, string> = { on: "이 방 + 모든 곳", room: "이 방만", off: "기억 쓰지 않음" };

/** 첫 화면의 연결 없이도 해 볼 수 있는 질문 세 개(U01). 과제 자료는 읽지 않는다 */
export const STARTERS = ["애자일 뜻이 뭐야?", "회의록을 실적과 다음 할 일로 나누는 틀을 만들어 줘", "기억해: 표에는 단위 열을 넣어"];

/** 갈래 표시: 형제가 둘 이상이면 "2/3", 아니면 빈 값 */
export function branchLabel(t: Pick<Turn, "siblings" | "branch_index">): string {
  const n = t.siblings?.length ?? 0;
  return n > 1 ? `${t.branch_index ?? 1}/${n}` : "";
}

/** 이전 · 다음 갈래 번호. 끝이면 빈 값 */
export function branchStep(t: Pick<Turn, "siblings" | "turn_id">, dir: -1 | 1): string {
  const s = t.siblings ?? [];
  const i = s.indexOf(t.turn_id);
  const j = i + dir;
  return i >= 0 && j >= 0 && j < s.length ? s[j] : "";
}

/** 보낼 때 부모 번호: 지금 갈래의 끝 */
export const leafOf = (v: Pick<RoomView, "room" | "turns">): string => v.room.active_leaf || (v.turns.length ? v.turns[v.turns.length - 1].turn_id : "");

/** 아직 도는 답이 있는가 — 있으면 그 답 자리를 읽어 붙는다(다시 실행하지 않는다) */
export const pendingTurn = (turns: Turn[]): Turn | undefined => turns.find((t) => t.status === "pending");

/** 409 를 받았을 때 화면이 할 일 */
export function conflictAction(detail: unknown): { kind: "busy" | "stale" | "reused" | "other"; message: string } {
  const d = (detail && typeof detail === "object" ? detail : {}) as { code?: string; message?: string };
  const message = d.message || "보내지 못했습니다.";
  if (d.code === "busy") return { kind: "busy", message: "앞 질문의 답을 준비하는 중입니다. 답이 끝난 뒤 보내거나, 여기서 새 대화로 시작할 수 있습니다." };
  if (d.code === "stale_parent") return { kind: "stale", message: "다른 창이나 기기에서 이 방에 먼저 보낸 내용이 있습니다. 최신 대화를 불러왔습니다. 쓰던 글은 입력창에 남아 있습니다." };
  if (d.code === "request_id_reused") return { kind: "reused", message };
  return { kind: "other", message };
}

/** 답 상태의 한 줄 */
export function statusLine(t: Pick<Turn, "status" | "reason" | "recovery"> & Partial<Pick<Turn, "stage_label">>): string {
  if (t.status === "pending") return (t as Pick<Turn, "stage_label">).stage_label || "답을 준비하는 중입니다.";
  if (t.status === "stopped") return t.reason === "room_deleted" ? "방을 지워 답을 멈췄습니다." : "멈춘 답입니다. 받은 곳까지 남겼습니다.";
  if (t.status === "interrupted") return "서버가 다시 켜져 답이 멈췄습니다. 질문은 남아 있습니다.";
  if (t.status === "error") return t.recovery || "AI 답변을 받지 못했습니다. 질문은 남아 있습니다.";
  return "";
}

/** 목록 묶음: 고정 → 오늘 → 지난 7일 → 그 전 (기준 시각 now) */
export function groupRooms(rooms: Room[], now: Date): { label: string; rooms: Room[] }[] {
  const day = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const week = day - 6 * 86400000;
  const buckets: Record<string, Room[]> = { 고정: [], 오늘: [], "지난 7일": [], 이전: [] };
  for (const r of rooms) {
    const at = Date.parse(r.updated_at) || 0;
    const key = r.pinned ? "고정" : at >= day ? "오늘" : at >= week ? "지난 7일" : "이전";
    buckets[key].push(r);
  }
  return Object.entries(buckets).filter(([, v]) => v.length).map(([label, v]) => ({ label, rooms: v }));
}

/** 휴지통에서 영구 삭제까지 남은 날 */
export function daysLeft(purgeAfter: string | undefined, now: Date): number {
  const t = Date.parse(purgeAfter || "");
  return Number.isFinite(t) ? Math.max(0, Math.ceil((t - now.getTime()) / 86400000)) : 0;
}

/** 답에 쓴 기억 중 지금도 있는 것 · 사라진 것 */
export function usedMemories(t: Pick<Turn, "memory_ids">, all: Memory[]): { kept: Memory[]; gone: number } {
  const byId = new Map(all.map((m) => [m.memory_id, m]));
  const kept = t.memory_ids.map((id) => byId.get(id)).filter((m): m is Memory => !!m);
  return { kept, gone: t.memory_ids.length - kept.length };
}

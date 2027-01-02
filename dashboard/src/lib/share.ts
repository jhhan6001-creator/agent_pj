// Platform 4.90.0 · 팀에 제안: 공유 사본 (RD-AX 5.0 작업 단위 07, ADR 092) — 화면 판단만 모은 순수 함수와 형식
//  · 고른 문장과 표시한 그림 영역만 사본이 된다. 문장 나누기는 서버(core/me_share.split_sentences)와 같은 규칙이다
//  · 받는 화면은 서버가 고정한다. 칸 하나라도 고치면 이전 미리보기는 쓸 수 없다(다시 미리 보기)

import type { Placement, ProposalChangeRow, ProposalTarget } from "../api/proposals";

export interface Rect { x: number; y: number; w: number; h: number }
export interface ShareImage { asset_id: string; rect: Rect; masks: Rect[] }
export type ShareFields = { problem: string; proposal: string; effect: string; unknowns: string; first_step: string };
export type LearnFields = { problem: string; missed: string; approach: string; check: string };

export interface ShareFlag { kind: string; field: string; text: string; label: string; blocking: boolean }
export interface ShareDup { /** 과제 목적지는 PRP 번호 */ note_id: number | string; author: string; created_at: string; excerpt: string; shared_words: string[]; snapshot: string; reason: string }
export interface SharePreview {
  preview_id: string; confirm: string; expires_at: string; ready: boolean; team_learning: boolean;
  recipient_view: { title: string; body_md: string; source_label: string; audience: { private: boolean; label: string };
    files: { n: number; width: number; height: number; bytes: number; url: string }[] };
  destination: { kind: "idea" | "project"; project_id: string; project_name: string; mode: "new" | "attach"; note_id: number | null;
    /** 4.91.0 과제 목적지(단위 08): 반영 위치와 바꿀 값(제안할 때 값은 서버가 읽은 것) */ target?: ProposalTarget; changes?: ProposalChangeRow[] };
  excluded: { other_turns: number; unselected_sentences: number; memories: number; original_images: number; other_files: number };
  flags: ShareFlag[]; blocking: ShareFlag[]; duplicates: ShareDup[];
  /** 4.91.0 과제 목적지: 반영 위치 후보(최대 3) */ placements?: { candidates: Placement[]; auto: number | null; ask: string };
}
export interface ShareResult {
  ok: boolean; handoff_id: string; snapshot_id: number; snapshot_label: string; note_id: number; project_id: string; project_name: string;
  mode: "new" | "attach"; parent_note_id: number | null; status: string; created_at: string; repeated?: boolean;
  dest_kind?: "idea" | "project"; proposal_id?: string; proposal_number?: string; target?: string;
}
export interface Handoff {
  handoff_id: string; room_id: string; turn_id: string; snapshot_label: string; created_at: string; visible: boolean;
  status: string; /* submitted · withdrawn · hidden, 과제 목적지는 제안 상태(received · applied …) */ status_label: string; project_id?: string; project_name?: string; title?: string;
  note_id?: number; parent_note_id?: number | null; dest_kind?: "idea" | "project"; proposal_number?: string;
}

export const FIELD_LABEL: [keyof ShareFields, string, string][] = [
  ["problem", "문제", "무엇이 불편하거나 막혔는지"], ["proposal", "제안", "해 보자는 것"], ["effect", "기대 효과", "잘되면 무엇이 달라지는지"],
  ["unknowns", "미확인 사항", "아직 모르는 것"], ["first_step", "첫 실험", "작게 먼저 해 볼 일"]];
export const LEARN_LABEL: [keyof LearnFields, string][] = [["problem", "문제"], ["missed", "놓친 조건"], ["approach", "수정한 접근"], ["check", "확인 방법"]];
export const EMPTY_FIELDS: ShareFields = { problem: "", proposal: "", effect: "", unknowns: "", first_step: "" };
export const EMPTY_LEARN: LearnFields = { problem: "", missed: "", approach: "", check: "" };

/** 답을 고를 수 있는 문장으로 나눈다: 줄 · 문장 끝. 빈 줄과 표 구분선은 뺀다(서버와 같은 규칙) */
export function splitSentences(content: string): string[] {
  const out: string[] = [];
  for (const raw of (content || "").split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || /^[|\-: ]+$/.test(line)) continue;
    for (const p of line.split(/(?<=[.!?。])\s+|(?<=다\.)\s*|(?<=요\.)\s*/)) if (p && p.trim()) out.push(p.trim());
  }
  return out;
}

/** 표시한 영역: 끌기 시작점과 끝점(0–1) → 정규화한 사각형. 너무 작으면 null */
export function rectFrom(a: { x: number; y: number }, b: { x: number; y: number }, min = 0.02): Rect | null {
  const clamp = (v: number) => Math.min(1, Math.max(0, v));
  const x = clamp(Math.min(a.x, b.x)), y = clamp(Math.min(a.y, b.y));
  const w = clamp(Math.max(a.x, b.x)) - x, h = clamp(Math.max(a.y, b.y)) - y;
  return w < min || h < min ? null : { x, y, w, h };
}

export const FULL: Rect = { x: 0, y: 0, w: 1, h: 1 };

/** 제외한 것 한 줄: 「이전 대화 8개 · 고르지 않은 문장 3개 · 참고한 기억 1개 · 원본 사진 1장」 */
export function excludedLine(e: SharePreview["excluded"] | undefined): string {
  if (!e) return "";
  const parts = [
    e.other_turns ? `이전 대화 ${e.other_turns}개` : "", e.unselected_sentences ? `고르지 않은 문장 ${e.unselected_sentences}개` : "",
    e.memories ? `참고한 기억 ${e.memories}개` : "", e.original_images ? `원본 사진 ${e.original_images}장` : "",
    e.other_files ? `이 방의 다른 자료 ${e.other_files}개` : ""].filter(Boolean);
  return parts.length ? parts.join(" · ") : "없음";
}

/** 지워야 보낼 수 있는 강조 문구와 연락처(그대로 보내기를 고를 수 있음)를 나눈다 */
export function flagGroups(flags: ShareFlag[]): { must: ShareFlag[]; contacts: ShareFlag[] } {
  return { must: flags.filter((f) => f.blocking), contacts: flags.filter((f) => f.kind === "contact") };
}

/** 사본 409 사유 → 사람이 할 일 */
export function shareConflict(detail: any): string {
  switch (detail?.code) {
    case "preview_expired": case "confirm_mismatch": return "확인한 뒤 바뀐 것이 있습니다. 다시 미리 본 뒤 보내 주세요.";
    case "preview_blocked": return "지워야 할 문구가 남아 있습니다.";
    case "audience_changed": return "받는 곳의 공개 범위가 바뀌었습니다. 다시 미리 보세요.";
    case "target_changed": return "붙이려던 의견이 지워졌거나 철회됐습니다. 다시 미리 보세요.";
    case "in_progress": return "보내는 중입니다. 잠시 뒤 이 방의 보낸 사본에서 확인하세요.";
    default: return typeof detail?.message === "string" ? detail.message : "보내지 못했습니다.";
  }
}

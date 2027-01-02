// Platform 4.86.0 · 개인방 자료 · 모델 경로 (5.0 설계안 작업 단위 06, ADR 086) — 화면 판단만 모은 순수 함수
//  · 자료 본문과 파일은 서버에만 둔다. 이 브라우저에는 저장하지 않는다(계정 전환 때 남지 않는다, ADR 078)
//  · 상태: 올리는 중(화면) → 검사 중 → 읽는 중 → 사용 가능 / 일부 읽음 / 열 수 없음 / 이름만 보관 (4.3)
//  · 보내기 전 고를 것(409): 준비되면 보내기 · 해당 파일 빼고 보내기 · 그 파일 다시 올리기 · 파일 이름만 보내기 · 팀 경로로 바꾸기
import type { WordTone } from "../components/ui";

export type AssetStatus = "uploading" | "checking" | "reading" | "ready" | "partial" | "failed" | "kept";
export interface Asset {
  asset_id: string; room_id: string; name: string; ext: string; kind: string; kind_label: string; size: number; status: AssetStatus;
  status_label: string; summary: string; range: Record<string, unknown>; notes: string[]; has_display: boolean; revision: number;
  source: string; created_at: string; updated_at: string; error?: string;
}
export interface TurnAsset { asset_id: string; name: string; kind: string; status: string; summary: string; revision?: number; send?: "content" | "name" }
export interface AssetRef {
  asset_id: string; name: string; kind: string; status: string; summary: string; sent: "all" | "part" | "name" | "image" | "none";
  sent_chars?: number; total_chars?: number; note?: string; revision?: number;
}
export interface RouteUsed { mode: string; path: "personal" | "team"; label: string; family?: string; provider?: string; note?: string }
export interface RouteMode { id: string; label: string; available: boolean; reason: string; reason_label: string; image_input: boolean }
export interface AiRoutes {
  personal: { state: string; label: string; ready: boolean; pc: string; ready_families: string[]; image_note: string;
    families: { family: string; label: string; state: string; state_label?: string; usage: string }[] };
  team: { enabled: boolean; available: boolean; label: string; image_input: boolean };
  modes: RouteMode[]; files_to_personal: boolean; actions: Record<string, string>; checked_at: string;
}
export type IssueOption = "send_when_ready" | "send_without" | "retry" | "name_only" | "use_team";
export interface Issue { code: string; message: string; assetIds: string[]; options: { id: IssueOption; label: string }[] }

/** 올릴 수 있는 형식(서버 me_assets 와 같다) */
export const ACCEPT = ".png,.jpg,.jpeg,.webp,.pdf,.csv,.tsv,.xlsx,.xlsm,.txt,.md,.docx,.pptx,.step,.stp,.dxf,.hex,.igs,.iges,.stl,.hwp,.hwpx,.doc,.xls,.ppt";
export const MAX_BYTES = 15 * 1024 * 1024;

export const FAMILY_LABEL: Record<string, string> = { openai: "GPT", claude: "Claude", gemini: "Gemini" };
const OPTION_LABEL: Record<IssueOption, string> = {
  send_when_ready: "준비되면 보내기", send_without: "해당 파일 빼고 보내기", retry: "그 파일 다시 올리기", name_only: "파일 이름만 보내기",
  use_team: "팀 경로로 바꾸기",
};
const ACTION_LABEL: Record<string, string> = {
  connect: "내 AI 연결", other_model: "다른 내 모델", later: "나중에", retry: "다시 답하기", team: "팀 경로로 바꾸기", mine: "내 연결로 바꾸기",
};
const SENT_LABEL: Record<AssetRef["sent"], string> = { all: "전부 보냄", part: "일부 보냄", name: "이름만 보냄", image: "그림 보냄", none: "보내지 않음" };

/** 읽는 중이라 기다려야 하는가 */
export const busyAsset = (a: Pick<Asset, "status">) => a.status === "uploading" || a.status === "checking" || a.status === "reading";

/** 자료 상태의 색 */
export function assetTone(s: AssetStatus): WordTone {
  if (s === "ready") return "accent";
  if (s === "partial" || s === "kept") return "warn";
  if (s === "failed") return "danger";
  return "run";
}

/** 붙여 넣은 글이 표인가: 두 줄 이상에 탭이 있다(엑셀 · 시트에서 복사) */
export function looksLikeTable(text: string): boolean {
  const lines = text.replace(/\r/g, "").split("\n").filter((l) => l.trim());
  return lines.length >= 2 && lines.filter((l) => l.includes("\t")).length >= 2;
}

/** 올리기 전 검사: 빈 이름 · 크기. 형식은 서버가 내용까지 본다 */
export function precheck(name: string, size: number): string {
  if (!name) return "이름이 없는 파일입니다.";
  if (size > MAX_BYTES) return `파일이 너무 큽니다(15MB 이하): ${name}`;
  if (size === 0) return `파일이 비어 있습니다: ${name}`;
  return "";
}

/** 409 를 고를 수 있는 선택으로. 자료 문제가 아니면 null */
export function assetIssue(detail: unknown): Issue | null {
  const d = (detail && typeof detail === "object" ? detail : {}) as { code?: string; message?: string; asset_ids?: string[]; options?: string[] };
  if (!d.code || !["assets_not_ready", "assets_failed", "image_unsupported", "files_blocked"].includes(d.code)) return null;
  const options = (d.options ?? []).filter((o): o is IssueOption => o in OPTION_LABEL).map((id) => ({ id, label: OPTION_LABEL[id] }));
  return { code: d.code, message: d.message || "보낼 자료를 확인해 주세요.", assetIds: d.asset_ids ?? [], options };
}

/** 답에 남은 복구 행동의 단추 이름 */
export const actionLabel = (id: string) => ACTION_LABEL[id] ?? id;

/** 참조한 자료 한 줄: 이름 · 읽은 범위 · 보낸 만큼 · 덧붙임 */
export function refLine(r: AssetRef): string {
  if (r.status === "deleted") return `${r.name || "이름 없는 자료"} · 지운 자료`;
  const parts = [r.summary, SENT_LABEL[r.sent] + (r.sent === "part" && r.sent_chars ? `(앞 ${r.sent_chars.toLocaleString()}자)` : "")];
  if (r.note) parts.push(r.note);
  return parts.filter(Boolean).join(" · ");
}

/** 일부만 읽었거나 보냈는가 — 답 옆에 「일부만 읽음」 표시 */
export const partialRef = (r: AssetRef) => r.status === "partial" || r.sent === "part" || r.sent === "name";

/** 답한 경로 한 줄 */
export function routeUsedLine(r?: RouteUsed): string {
  if (!r) return "";
  const who = r.path === "team" ? "팀 경로" : `내 ${r.provider || FAMILY_LABEL[r.family ?? ""] || "AI"} (내 PC 연결)`;
  return r.note ? `${who} · ${r.note}` : who;
}

/** 작성창 아래 「전송 대상」 줄 */
export function sendTarget(routes: AiRoutes | null, mode: string, files: number): string {
  const m = routes?.modes.find((x) => x.id === mode);
  const label = m?.label ?? (mode === "team" ? "팀 경로" : "내 AI · 자동 선택");
  const state = !routes ? "확인 중" : m && !m.available ? (m.reason_label || "지금 쓸 수 없음") : mode === "team" ? "팀 사용량 차감" : routes.personal.label;
  return `전송 대상 ${label} · ${state}` + (files ? ` · 자료 ${files}개` : "") + " · 팀에 공유되는 항목 없음";
}

/** 「다른 내 모델」: 지금 쓸 수 있는 내 모델 중 고른 것이 아닌 첫째 */
export function otherFamily(others: string[] | undefined, current: string): string {
  const cur = current.startsWith("mine:") ? current.slice(5) : "";
  return (others ?? []).find((f) => f !== cur) ?? "";
}

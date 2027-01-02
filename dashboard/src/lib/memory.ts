// Platform 4.85.0 · 가르친 기억을 화면에 적는 말 (ADR 085). 어디에 쓰는지 · 언제 어디서 배웠는지
import type { CopilotMemory } from "../api/client";
import { fmtNear } from "./dates";

const PAGE: Record<string, string> = { home: "현황 홈", projects: "과제 목록", urgent: "긴급 · 단기업무", calendar: "일정 및 달력", research: "리서치 · 근거 DB",
  improve: "지식 · 기준 관리", models: "내 AI 연결", rooms: "나의 워크스페이스", more: "더보기", office: "라이브 오피스", settings: "내 설정", history: "변경 이력" };

export const scopeWord = (m: Pick<CopilotMemory, "scope_project_id" | "scope_name">) => (m.scope_project_id ? `${m.scope_name || "과제"}에서만` : "모든 곳");
/** 카드에 적는 한 문장 */
export const scopeUse = (m: Pick<CopilotMemory, "scope_project_id" | "scope_name">) => `${m.scope_project_id ? scopeWord(m) : "모든 곳에서"} 씁니다.`;

/** 「12월 21일 09:10 · 칫솔 과제를 보며 한 대화」 */
export function learnedAt(m: CopilotMemory, now: number = Date.now()): string {
  if (m.origin === "legacy") return "예전 답변 형식 설정에서 옮김";
  const where = m.where_name ? `${m.where_name} 화면의 대화` : PAGE[m.where_route] ? `${PAGE[m.where_route]}의 대화` : "코파일럿 대화";
  return `${fmtNear(m.created_at, now)} · ${where}`;
}

/** 열려 있는 「내 기억」 목록에 바뀐 것을 알린다 */
export const memoryChanged = () => window.dispatchEvent(new CustomEvent("rdax:settings", { detail: "memory" }));

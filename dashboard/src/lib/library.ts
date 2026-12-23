// Platform 4.30.0 · 산출물 보관함의 이름 · 묶음 · 대표 수치 (순수 함수). 분류 규칙의 원본은 core/ops_store.py · mcp_servers/artifact_curator_server.py 다
import type { LibraryItem } from "../api/client";

/** 분류 순서. 산출물이 있는 분류만 거르기 칸에 나온다 */
const GROUP_NAME: Record<string, string> = {
  test: "테스트 리포트", circuit: "회로", firmware: "펌웨어", mechanical: "기구", planning: "기획/PPT", meeting: "회의록", other: "기타",
};
const SUB_NAME: Record<string, string> = {
  tech_research: "기술 조사", business_case: "사업성 검토", prd: "요구사항(PRD)", circuit_review: "회로 검토", firmware_review: "펌웨어 검토", mechanical_review: "기구 검토",
  wbs_plan: "일정(WBS)", exec_ppt: "보고용 PPT", thermal_test: "열 시험", rf_waveform: "RF 파형", battery_test: "배터리 시험", bom_draft: "부품표 초안", jig_design: "지그 설계",
  schematic: "회로도", meeting_note: "회의록", firmware_note: "펌웨어 메모", mechanical_design: "기구 설계", test_report: "시험 보고서", misc: "기타", other: "기타",
};
/** 서버가 보낸 이름이 먼저다. 없으면 여기 이름을 쓴다(영어 분류 값이 화면에 그대로 나오지 않게) */
export const groupName = (g: string, names?: Record<string, string>) => names?.[g] || GROUP_NAME[g] || g;
export const subName = (s?: string | null) => (s ? SUB_NAME[s] ?? s.replace(/_/g, " ") : "");

/** AI 가 쓴 산출물은 에이전트 영어 이름 대신 AX 로, 사람이 올린 것은 그 사람 이름으로 */
const AI_AUTHOR = /^(researcher|strategist|planner|(hw|fw|me) eng|pmo|ppt builder|reviewer|artifact curator)$/i;
export const authorName = (name?: string | null) => (!name ? "" : AI_AUTHOR.test(name.trim()) ? "AX" : name.trim());

export interface Shelf { item: LibraryItem; older: LibraryItem[] }
/** 한 산출물의 여러 판을 최신 판 한 줄로 모은다. 직접 올린 파일(detail)은 하나하나가 다른 산출물이다. 순서는 받은 순서(최신 먼저) 그대로 */
export function shelves(items: LibraryItem[]): Shelf[] {
  const rows: Shelf[] = [];
  const byLine = new Map<string, Shelf>();
  for (const i of items) {
    const line = i.artifact_type === "detail" ? "" : `${i.project_id}/${i.artifact_type}`;
    const row = line ? byLine.get(line) : undefined;
    if (!row) {
      const made = { item: i, older: [] };
      rows.push(made);
      if (line) byLine.set(line, made);
    } else if (i.version > row.item.version) { row.older.push(row.item); row.item = i; } else row.older.push(i);
  }
  for (const r of rows) r.older.sort((a, b) => b.version - a.version);
  return rows;
}
/** 거르기 칸: 산출물이 있는 분류만, 정해 둔 순서대로 */
export function groupCounts(rows: Shelf[]): { id: string; n: number }[] {
  const n: Record<string, number> = {};
  for (const r of rows) n[r.item.group] = (n[r.item.group] ?? 0) + 1;
  return [...new Set([...Object.keys(GROUP_NAME), ...Object.keys(n)])].filter((g) => n[g]).map((g) => ({ id: g, n: n[g] }));
}

export interface Figure { name: string; value: string }
/** 대표 수치: 경로와 묶음 값은 뺀다(core/revision_review.py 와 같은 규칙) */
export function figures(metrics: Record<string, unknown> | null | undefined, max = Infinity): Figure[] {
  return Object.entries(metrics ?? {})
    .filter(([k, v]) => !k.endsWith("_path") && (typeof v === "number" || (typeof v === "string" && v.trim() !== "")))
    .map(([k, v]) => ({ name: k.replace(/_/g, " "), value: String(v).trim() })).slice(0, max);
}

/** 본문 첫 제목이 머리에 적힌 제목과 같으면 뺀다(같은 말을 두 번 쓰지 않는다) */
export function bodyWithoutTitle(markdown: string, title: string): string {
  const norm = (s: string) => s.replace(/[\s*_`#]+/g, "").toLowerCase();
  return markdown.replace(/^\s*#\s+(.+?)\s*(?:\n+|$)/, (line, head: string) => (norm(head) === norm(title) ? "" : line));
}

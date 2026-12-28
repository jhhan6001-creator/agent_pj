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

/** 산출물 종류. 서버의 이름표(core/blackboard.py ARTIFACT_TYPE_LABELS)와 같다 */
const TYPE_NAME: Record<string, string> = {
  research: "리서치", business: "사업성", prd: "기획 (PRD)", hw: "회로", fw: "펌웨어", me: "기구", wbs: "일정 (WBS)", ppt: "PPT", detail: "세부 자료",
};
export const typeName = (t?: string | null) => (t ? TYPE_NAME[t] ?? t : "");

const NB = "\u00a0"; // 숫자와 단위가 줄 끝에서 갈라지지 않게
/** 파일 크기: 12 KB · 1.4 MB */
export const sizeText = (n: number) => (n >= 1 << 30 ? `${(n / (1 << 30)).toFixed(2)}${NB}GB` : n >= 1 << 20 ? `${(n / (1 << 20)).toFixed(1)}${NB}MB` : n >= 1024 ? `${Math.round(n / 1024).toLocaleString("ko-KR")}${NB}KB` : `${n}${NB}B`);

/** 2,000만원 · 1억 2,345만원. 만 원 아래 자리가 있으면 줄이지 않고 모두 쓴다 */
export function won(n: number): string {
  const v = Math.round(n);
  if (Math.abs(v) < 10_000 || v % 10_000) return `${v.toLocaleString("ko-KR")}원`;
  const man = Math.abs(v) / 10_000;
  const eok = Math.floor(man / 10_000);
  const rest = man % 10_000;
  return `${v < 0 ? "-" : ""}${[eok && `${eok.toLocaleString("ko-KR")}억`, rest && `${rest.toLocaleString("ko-KR")}만`].filter(Boolean).join(" ")}원`;
}

/** 엔진이 붙이는 수치 이름 → 화면에 쓰는 이름과 단위 */
const METRIC: Record<string, [name: string, unit: string]> = {
  est_proto_cost_krw: ["예상 시제품 비용", "원"], 총_주차: ["총 기간", "주"], total_weeks: ["총 기간", "주"], slide_count: ["슬라이드", "장"], 슬라이드_수: ["슬라이드", "장"],
  sim_efficiency_pct: ["모의 효율", "%"], evidence_A: ["A등급 근거", "건"], evidence_B: ["B등급 근거", "건"], evidence_C: ["C등급 근거", "건"],
};
const UNIT = /^(.+?)(?:_|\s*\()(℃|°C|%|[mk]?W|[mk]?V|[mµu]?A|[kM]?Hz|[mcnµu]?m|m?g|kg|mAh|Wh|Ω|dB|dBm|m?J\/cm²|m?W\/cm²|ms|rpm|lx|kPa|초|분|시간|일|주|개월|회|건|장|개|만원|원)\)?$/;
/** 「표면 온도_℃」 처럼 이름 뒤에 붙은 단위를 떼어 낸다 */
export function metricName(key: string): { name: string; unit: string } {
  const known = METRIC[key];
  if (known) return { name: known[0], unit: known[1] };
  const m = UNIT.exec(key.trim());
  return { name: (m ? m[1] : key).replace(/_/g, " ").trim(), unit: m ? m[2].replace("℃", "°C").replace(/^u(?=m|A)/, "µ") : "" };
}
/** 수에는 천 단위 쉼표와 단위를 붙이고, 글로 적은 값은 적힌 그대로 둔다. 우리말 단위와 % 는 붙여 쓰고 기호 단위는 한 칸 띈다(그 칸에서 줄이 갈라지지 않는다) */
export function metricText(value: unknown, unit = ""): string {
  const text = String(value ?? "").trim();
  const n = typeof value === "number" ? value : /^[-+]?\d[\d,]*(\.\d+)?$/.test(text) ? Number(text.replace(/,/g, "")) : NaN;
  if (!Number.isFinite(n)) return text.replace("℃", "°C").replace(/^([-+]?\d[\d,.]*)\s+(%|초|분|시간|일|주|개월|회|건|장|개|원)$/, "$1$2");
  if (unit === "원") return won(n);
  return `${n.toLocaleString("ko-KR", { maximumFractionDigits: 6 })}${/^[a-zµΩ°]/i.test(unit) ? "\u00a0" : ""}${unit}`;
}

export interface Figure { name: string; value: string }
/** 화면에 수치로 보이지 않는 값: 파일 경로와 그림을 만든 기록 */
const HIDDEN = /_path$|^(sim_status|sim_model_id|sim_figure_kind|schematic_status)$/;
/** 대표 수치: 경로와 묶음 값은 뺀다(core/revision_review.py 와 같은 규칙) */
export function figures(metrics: Record<string, unknown> | null | undefined, max = Infinity): Figure[] {
  return Object.entries(metrics ?? {})
    .filter(([k, v]) => !HIDDEN.test(k) && (typeof v === "number" || (typeof v === "string" && v.trim() !== "")))
    .map(([k, v]) => { const { name, unit } = metricName(k); return { name, value: metricText(v, unit) }; }).slice(0, max);
}

/** 본문 첫 제목이 머리에 적힌 제목과 같으면 뺀다(같은 말을 두 번 쓰지 않는다) */
export function bodyWithoutTitle(markdown: string, title: string): string {
  const norm = (s: string) => s.replace(/[\s*_`#]+/g, "").toLowerCase();
  return markdown.replace(/^\s*#\s+(.+?)\s*(?:\n+|$)/, (line, head: string) => (norm(head) === norm(title) ? "" : line));
}

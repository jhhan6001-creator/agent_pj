// Platform 4.30.0 · 긴급 · 단기업무를 읽기 좋게 나누는 계산 (ADR 050). 화면(components/UrgentTaskPanel.tsx)과 시험이 함께 쓴다
import type { UrgentTask, UrgentTaskItem } from "../api/client";

export type UrgentBand = "overdue" | "week" | "later" | "none" | "done";
export const URGENT_BANDS: readonly (readonly [UrgentBand, string])[] = [
  ["overdue", "지난 기한"], ["week", "이번 주"], ["later", "다음 주 이후"], ["none", "기한 없음"], ["done", "완료"],
];

const pad = (n: number) => String(n).padStart(2, "0");
/** 이번 주 일요일(YYYY-MM-DD). 일요일이면 그날 */
export function weekEnd(now: Date = new Date()): string {
  const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() + ((7 - now.getDay()) % 7));
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function bandOf(t: Pick<UrgentTask, "status" | "overdue" | "due_date">, end: string): UrgentBand {
  if (t.status === "done") return "done";
  if (t.overdue) return "overdue";
  if (!t.due_date) return "none";
  return t.due_date <= end ? "week" : "later";
}

/** 급한 묶음부터. 묶음 안은 서버 순서 그대로이고 빈 묶음은 나오지 않는다 */
export function bands(tasks: UrgentTask[], now: Date = new Date()): { id: UrgentBand; label: string; items: UrgentTask[] }[] {
  const end = weekEnd(now);
  return URGENT_BANDS.map(([id, label]) => ({ id, label, items: tasks.filter((t) => bandOf(t, end) === id) })).filter((b) => b.items.length > 0);
}

/** 누구의 일이 남았는지: 「최지안 2건, 정하은 남음」. 한 사람에 한 건이면 건수를 적지 않고, 셋을 넘으면 사람 수로 줄인다 */
export function waitingText(items: Pick<UrgentTaskItem, "status" | "assignee_name">[], max = 3): string {
  if (items.length === 0) return "할 일을 아직 나누지 않았습니다";
  const left = new Map<string, number>();
  for (const i of items) if (i.status !== "done") left.set(i.assignee_name.trim(), (left.get(i.assignee_name.trim()) ?? 0) + 1);
  if (left.size === 0) return "모두 끝났습니다";
  const nobody = left.get("") ?? 0;
  left.delete("");
  const rows = [...left].map(([name, n]) => (n > 1 ? `${name} ${n}건` : name));
  const parts = [...rows.slice(0, max), ...(nobody ? [`담당 없는 일 ${nobody}건`] : [])].join(", ");
  return `${parts}${rows.length > max ? ` 외 ${rows.length - max}명` : ""} 남음`;
}

/** 누른 자리에서 바로 바뀌도록 항목 하나의 상태를 화면에서 먼저 고친다(서버 답이 오면 그 값으로 바뀐다) */
export function withItem(t: UrgentTask, itemId: string, status: UrgentTaskItem["status"]): UrgentTask {
  const items = t.items.map((i) => (i.id === itemId ? { ...i, status, ...(status === "open" ? { done_by: "", done_at: "" } : {}) } : i));
  const done = items.filter((i) => i.status === "done").length;
  return { ...t, items, done_count: done, total_count: items.length, progress_pct: items.length ? Math.round((done / items.length) * 100) : t.progress_pct };
}

/** 취합 요약은 Slack 에도 올라가는 글이라 그림 글자와 업무 제목이 들어 있다. 화면에서는 이미 적힌 제목 줄과 그림 글자를 뺀다 */
export const digestText = (md: string) => md.replace(/\p{Extended_Pictographic}\uFE0F?[ \t]?/gu, "").replace(/^\s*#{1,3} [^\n]*취합 요약[^\n]*\n+/, "");

// 4.19.0: 「지금 할 일」 목록 만들기. 협조 요청 · 집중 TASK · 오늘 먼저 볼 일에 같은 일이 겹쳐 오면 한 번만 보여 준다.
//  서버가 정한 후보 · 권한 · 순서는 바꾸지 않는다. 승인 권한이 있는 사람에게만 판단 대기를 맨 앞에 둔다.
import type { BriefItem, CollabRequest, DeskFocusCard, MorningDesk } from "../api/client";

export type DeskRow =
  | { id: string; type: "collab"; c: CollabRequest }
  | { id: string; type: "focus"; f: DeskFocusCard }
  | { id: string; type: "brief"; b: BriefItem };

/** 집중 TASK 에서 온 종류(서버 focus_total 에 이미 들어 있다) */
const FROM_FOCUS = new Set(["gate", "urgent", "overdue", "stage_blocked", "stage", "due_today", "bottleneck", "collab_ask", "collab"]);

export function deskRows(d: Pick<MorningDesk, "focus" | "focus_total" | "collab_requests" | "assistant_brief">, canApprove: boolean): { rows: DeskRow[]; total: number } {
  const collabs = d.collab_requests ?? [];
  const asked = new Set(collabs.map((c) => c.id));
  const focus = d.focus.filter((f) => !asked.has(String(f.ref?.collab_id || "")));
  const same = (pid: string, title: string) => `${pid}|${title.trim()}`;
  const seen = new Set([...focus.map((f) => same(f.project_id, f.title)), ...collabs.map((c) => same(c.project_id, c.title))]);
  const brief = (d.assistant_brief?.items ?? []).filter((b) => !seen.has(same(b.project_id, b.title)) && !asked.has((b.highlight || "").replace(/^collab-/, "")));
  const gates = canApprove ? focus.filter((f) => f.kind === "gate") : [];
  const all: DeskRow[] = [
    ...gates.map((f): DeskRow => ({ id: f.id, type: "focus", f })),
    ...collabs.map((c): DeskRow => ({ id: `collab:${c.id}`, type: "collab", c })),
    ...focus.filter((f) => !gates.includes(f)).map((f): DeskRow => ({ id: f.id, type: "focus", f })),
    ...brief.map((b): DeskRow => ({ id: b.key, type: "brief", b })),
  ];
  const rows = [...all.filter((r) => deskGroup(r, canApprove) === "answer"), ...all.filter((r) => deskGroup(r, canApprove) !== "answer")];
  const hiddenDup = d.focus.length - focus.length;
  const total = collabs.length + Math.max(focus.length, d.focus_total - hiddenDup) + brief.filter((b) => !FROM_FOCUS.has(b.kind)).length;
  return { rows, total: Math.max(total, rows.length) };
}

export type DeskGroup = "answer" | "work" | "wait";
export const DESK_GROUP: Record<DeskGroup, string> = { answer: "내 답변 필요", work: "진행 중", wait: "상대 답변 대기" };

/** 4.20.0: 내가 답해야 다음으로 넘어가는 일(판단 대기 · 협조 요청)과 직접 하는 일을 나눈다 */
export function deskGroup(r: DeskRow, canApprove: boolean): DeskGroup {
  return r.type === "collab" || (r.type === "focus" && (r.f.kind === "collab_ask" || (r.f.kind === "gate" && canApprove))) ? "answer" : "work";
}

/** 읽는 중인 목록과 새 목록의 차이 건수. 순서만 바뀌었으면 1 */
export function rowChanges(prev: string[], next: string[]): number {
  if (prev.length === next.length && prev.every((x, i) => x === next[i])) return 0;
  const a = new Set(prev), b = new Set(next);
  return Math.max(1, next.filter((x) => !a.has(x)).length + prev.filter((x) => !b.has(x)).length);
}

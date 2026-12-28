// Platform 4.30.0 · 「오늘 할 일」(GET /api/me/daily-briefing)의 한 줄을 화면의 자리로 나눈다: 상태 글자 · 할 일 · 과제 · 날.
//  PC 카드(DailyBriefingCard)와 휴대폰 요약(MobileStatusHome)이 같은 말을 쓰고, 종류 이름과 색은 내 업무 데스크(deskKinds)와 같다
import type { BriefingAction, DailyBriefing } from "../api/client";
import type { MarkShape } from "../components/Glyphs";
import type { WordTone } from "../components/ui";
import { deskState } from "./deskKinds";
import { gateWhat } from "./gate";

const KIND: Record<string, string> = {
  P0_URGENT: "urgent", P0_OVERDUE: "overdue", P1_TODAY: "due_today", P1_GATE: "gate", P2_BOTTLENECK: "bottleneck", P3_UPCOMING: "upcoming",
};
const SHAPE: Partial<Record<WordTone, MarkShape>> = { danger: "stop", warn: "warn" };

/** 「[병목 D+3] 지그 지연」 → 「지그 지연」, 끝의 (ppt_approval) 은 사람이 읽는 말로 */
const titleOf = (l: string) => l.replace(/^\[[^\]]*\]\s*/, "").replace(/\s*\(([a-z_]+)\)$/, (_, k) => ` · ${gateWhat(k)}`);

export interface BriefLine { label: string; tone: WordTone; shape: MarkShape; title: string; /** 제목이 이미 과제명으로 시작하면 빈 글 */ project: string; day: string }
export function briefLine(a: Pick<BriefingAction, "priority" | "label" | "project" | "ref_id">, held: Pick<DailyBriefing["bottlenecks"][number], "id" | "alert">[] = []): BriefLine {
  const kind = KIND[a.priority] ?? "upcoming", title = titleOf(a.label);
  const s = deskState(kind, a.label.match(/^\[([^\]]*)\]/)?.[1], held.find((b) => String(b.id) === String(a.ref_id))?.alert, a.label.match(/\(([a-z_]+)\)$/)?.[1]);
  return {
    label: s.label, tone: s.tone === "neutral" ? "muted" : s.tone, shape: SHAPE[s.tone] ?? "idle",
    title, project: kind === "urgent" || title.startsWith(a.project) ? "" : a.project, day: s.day,
  };
}

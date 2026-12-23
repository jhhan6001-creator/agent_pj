// Platform 4.30.0 · 「오늘 할 일」(GET /api/me/daily-briefing)의 종류와 글을 사람이 읽는 말로 바꾼다.
//  PC 카드(DailyBriefingCard)와 휴대폰 요약(MobileStatusHome)이 같은 말 · 같은 색을 쓴다. 상태 색은 homeSignals.PROJ_STATUS 와 같다
import type { MarkShape } from "../components/Glyphs";
import type { WordTone } from "../components/ui";
import { dayWord } from "./dates";

export interface BriefKind { label: string; tone: WordTone; shape: MarkShape }
const KIND: Record<string, BriefKind> = {
  P0_URGENT: { label: "긴급업무", tone: "danger", shape: "stop" },
  P0_OVERDUE: { label: "지연", tone: "danger", shape: "stop" },
  P1_TODAY: { label: "오늘 마감", tone: "warn", shape: "warn" },
  P1_GATE: { label: "승인 대기", tone: "danger", shape: "stop" },
  P2_BOTTLENECK: { label: "병목", tone: "warn", shape: "warn" },
  P3_UPCOMING: { label: "예정", tone: "muted", shape: "idle" },
};
export const briefKind = (priority: string): BriefKind => KIND[priority] ?? KIND.P3_UPCOMING;

const GATE: Record<string, string> = { ppt_approval: "결과 PPT 생성 승인", escalation: "팀장 판단", approval: "승인" };
/** 「[병목 D+3] 지그 지연」 → 「지그 지연」, 끝의 (ppt_approval) 은 사람이 읽는 말로 */
export const briefTitle = (l: string) => l.replace(/^\[[^\]]*\]\s*/, "").replace(/\s*\(([a-z_]+)\)$/, (_, k) => ` · ${GATE[k] ?? "승인"}`);
/** 종류(긴급업무 · 병목)는 따로 쓰므로 날짜만 남긴다: 「[병목 D+3] …」 → 「3일째」, 「[D+2] …」 → 「2일 지남」 */
export const briefTag = (l: string) => {
  const tag = l.match(/^\[([^\]]*)\]/)?.[1] ?? "";
  return dayWord(tag.replace(/^(#긴급업무|병목)\s*/, ""), tag.startsWith("병목"));
};

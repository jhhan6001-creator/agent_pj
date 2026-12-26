// 4.19.0: 내 업무 데스크의 종류 칩 · 아이콘 · 문구 도우미. 기존 배치(MorningDesk)와 새 배치(DeskNow)가 함께 쓴다
import { IconApprove, IconMail, IconNext, IconReport, IconResearch, type AxIconType } from "../components/icons/AxIcons";
import type { MarkShape } from "../components/Glyphs";
import type { WordTone } from "../components/ui";

// 4.14.0 종류 칩(data-tone). 4.30.0 (ADR 050): 색의 뜻은 homeSignals.ts 와 같다. 사람이 풀 때까지 멈춘 일(승인 대기 · 막힘 · 병목)과 지난 기한은 danger,
//   오늘 마감은 warn, 내 단계 · 협업은 neutral. 첫 일의 광점(청록)은 「지금 볼 자리」일 뿐 상태가 아니다
export const DESK_KIND: Record<string, { label: string; tone: "danger" | "warn" | "accent" | "neutral" | "lead" }> = {
  gate: { label: "승인 대기", tone: "danger" },
  urgent: { label: "긴급", tone: "danger" },
  overdue: { label: "지연", tone: "danger" },
  stage_blocked: { label: "막힘", tone: "danger" },
  due_today: { label: "오늘 마감", tone: "warn" },
  bottleneck: { label: "병목", tone: "danger" },
  stage: { label: "내 단계", tone: "neutral" },
  collab_ask: { label: "협조 요청", tone: "lead" },
  collab: { label: "맡은 협업", tone: "neutral" },
};

export const DESK_ICON: Record<string, AxIconType> = { research: IconResearch, report: IconReport, mail: IconMail, handoff: IconApprove, open: IconNext };

/** 서버 문구(「완료 시 → …」, 3.2.0 이전 「끝내면 → …」)에서 머리말을 떼고 목적지만 남긴다 */
export function handoffTarget(text: string): string {
  return text.replace(/^(완료 시|끝내면|승인하면)\s*→\s*/, "");
}

/** 4.30.0 (ADR 050): 종류와 기한이 이미 말한 이유는 다시 적지 않는다(「지연 D+2」 아래 「기한이 지났습니다」) */
const SAID = new Set(["기한이 지났습니다", "오늘 마감", "열린 병목", "내 담당 TASK", "#긴급업무 내 담당", "승인 대기"]);
export const deskWhy = (why?: string) => (why && !SAID.has(why.trim()) ? why : "");

/** 코파일럿 제안의 이름표(서버가 정한 말) → 상태 글자. 색의 뜻은 homeSignals.ts 와 같다: 빨강 = 사람이 풀 때까지 멈춤, 호박 = 서두를 일 */
export function offerWord(badge = ""): [WordTone, MarkShape?] {
  if (/승인 대기|막힌|병목/.test(badge)) return ["danger", "stop"];
  if (/마감|긴급/.test(badge)) return ["warn", "warn"];
  if (/확인 필요/.test(badge)) return ["accent", "ok"];
  return ["muted"];
}

/** D-day 글자: 지난 기한(D+1 이상)만 danger */
export function overdueLabel(d: string) { return /^D\+[1-9]/.test(d || ""); }

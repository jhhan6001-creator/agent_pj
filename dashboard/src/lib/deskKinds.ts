// 4.19.0: 내 업무 데스크의 종류 칩 · 아이콘 · 문구 도우미. 기존 배치(MorningDesk)와 새 배치(DeskNow)가 함께 쓴다
import { IconApprove, IconMail, IconNext, IconReport, IconResearch, type AxIconType } from "../components/icons/AxIcons";
import type { MarkShape } from "../components/Glyphs";
import type { WordTone } from "../components/ui";
import { dayWord, dday } from "./dates";
import { gateWord } from "./gate";
import { knit } from "./text";

// 4.14.0 종류 칩(data-tone). 4.30.0 (ADR 050): 색의 뜻은 homeSignals.ts 와 같다. 사람이 풀 때까지 멈춘 일(승인 대기 · 막힘), 팀이 정한 긴급업무, 지난 기한은 danger,
//   오늘 마감과 병목은 warn, 내 단계 · 협업은 neutral. 첫 일의 광점(청록)은 「지금 볼 자리」일 뿐 상태가 아니다
//   데스크 · 오늘 할 일 · 휴대폰 요약이 이 표 하나를 쓴다
export const DESK_KIND: Record<string, { label: string; tone: "danger" | "warn" | "accent" | "neutral" | "lead" }> = {
  gate: { label: "승인 대기", tone: "danger" },
  urgent: { label: "긴급업무", tone: "danger" },
  overdue: { label: "지연", tone: "danger" },
  stage_blocked: { label: "막힘", tone: "danger" },
  due_today: { label: "오늘 마감", tone: "warn" },
  bottleneck: { label: "병목", tone: "warn" },
  stage: { label: "내 단계", tone: "neutral" },
  collab_ask: { label: "협조 요청", tone: "lead" },
  collab: { label: "맡은 협업", tone: "neutral" },
  revision: { label: "문서 정정", tone: "neutral" },
  risk: { label: "일정 확인", tone: "neutral" },
  upcoming: { label: "예정", tone: "neutral" },
};

/** 할 일 한 줄의 상태 글자 · 색 · 곁에 적을 날. day 는 서버 이름표 그대로(「지연 D+2」 「병목 D+5」 「#긴급업무 D-1」) 받는다.
 *  지난 기한과 다가오는 날은 그 자체가 상태라 「지연 … 2일 지남」 이 아니라 「2일 지남」 한 번만 적는다.
 *  병목은 서버의 경보를 따른다: 해소 예정일이 지났거나 팀장 개입이 필요하면(red) 빨강, 그 밖에는 이어서 일할 수 있어 호박.
 *  승인이 아니라 답을 기다리는 자리(gate)는 「답변 대기」 라고 적는다 */
export function deskState(kind: string, day = "", alert = "", gate = "") {
  const k = DESK_KIND[kind] ?? DESK_KIND.upcoming, held = kind === "bottleneck";
  const word = dayWord(day.replace(/^(#긴급업무|병목)\s*/, ""), held);
  const dated = /\d|오늘|미정/.test(word), own = (kind === "overdue" || kind === "upcoming") && /\d/.test(word);
  return { label: own ? word : kind === "gate" ? gateWord(gate) : k.label, tone: held && alert === "red" ? "danger" as const : k.tone, day: own || !dated || word === k.label ? "" : word };
}

export const DESK_ICON: Record<string, AxIconType> = { research: IconResearch, report: IconReport, mail: IconMail, handoff: IconApprove, open: IconNext };

/** 서버 문구(「완료 시 → …」 「승인하면 → …」, 3.2.0 이전 「끝내면 → …」)에서 머리말을 떼고 이어질 일만 남긴다 */
export function handoffTarget(text: string): string {
  return text.replace(/^(완료 시|끝내면|승인하면|답하면)\s*→\s*/, "");
}

/** 4.30.0 (ADR 050): 종류와 기한이 이미 말한 이유는 다시 적지 않는다(「지연 D+2」 아래 「기한이 지났습니다」) */
const SAID = new Set(["기한이 지났습니다", "오늘 마감", "열린 병목", "내 담당 TASK", "#긴급업무 내 담당"]);
export const deskWhy = (why = "") => {
  const t = why.trim().replace(/^막힘\s*—\s*/, "");
  return SAID.has(t) ? "" : knit(t);
};
/** 종류 칸이 이미 「협조 요청」 · 「맡은 협업」 · 「승인 대기」라고 말하므로 제목의 같은 말은 뗀다 */
export const deskTitle = (title = "") => knit(title.replace(/^\[(협조 요청|협업)\]\s*/, "").replace(/ (승인|답변|판단) 대기$/, ""));

/** 브리핑 이유는 기한을 앞에 붙여 온다(「지연 D+2 · 기한이 지났습니다」 「2026-12-22 마감 · 다음 단계 일정 확인」). 기한 이름표와 이유로 나눈다 */
export function briefParts(reason = ""): { day: string; why: string } {
  const [head, ...rest] = reason.trim().split(" · ");
  const why = deskWhy(rest.join(" · "));
  if (/^(병목 )?(지연 )?D[+-]\d+$|^오늘\(D-day\)$|^D-Day$|^(일정|기한) 미정$/.test(head)) return { day: head, why };
  const due = head.match(/^(\d{4}-\d{2}-\d{2}) 마감$/);
  return due ? { day: dday(due[1])!.raw, why } : { day: "", why: deskWhy(reason) };
}
/** 종류 칸이 없는 자리(기존 배치의 우선순위 목록)에서 쓰는 한 줄: 「2일 지남」 「D-2 · 마감 전 준비 상황을 확인하세요」 */
export function briefText(kind: string, reason = ""): string {
  const { day, why } = briefParts(reason);
  return [dayWord(day, kind === "bottleneck"), why].filter(Boolean).join(" · ");
}

/** 코파일럿 제안의 이름표(서버가 정한 말) → 상태 글자. 색의 뜻은 homeSignals.ts 와 같다: 빨강 = 사람이 풀 때까지 멈췄거나 날이 지남, 호박 = 서두를 일.
 *  병목 제안은 해소 예정일이 지났을 때만 빨강이다. 끝난 긴급업무의 요약 제안(#긴급업무)은 상태가 아니라 색이 없다 */
export function offerWord(badge = "", reason = ""): [WordTone, MarkShape?] {
  if (/(승인|답변) 대기|막힌|기한 지남/.test(badge) || (/병목/.test(badge) && /예정일이 지났/.test(reason))) return ["danger", "stop"];
  if (/마감|병목/.test(badge)) return ["warn", "warn"];
  if (/확인 필요/.test(badge)) return ["accent", "ok"];
  return ["muted"];
}

/** 제안의 제목과 그 아래 까닭. 내 AI가 다듬은 한마디가 있으면 까닭 자리에 쓴다. 이름표가 이미 말한 상태는 제목 끝에서 뗀다.
 *  확인 질문은 제목이 곧 까닭이라(서버가 제목을 90자에서 자른다) 온 글을 한 번만 적는다 */
export function offerText(o: { title: string; reason: string; badge?: string; speech?: string; source_layer?: string }): [string, string] {
  const why = ((o.source_layer === "L3_personal" && o.speech) || o.reason || "").trim(), title = o.title.trim();
  if (why.startsWith(title)) return [why, ""];
  return [o.badge && title.endsWith(` ${o.badge}`) ? title.slice(0, -o.badge.length - 1) : title, why];
}

/** D-day 글자: 지난 기한(「D+1」 「지연 D+1」 부터)만 danger */
export function overdueLabel(d: string) { return /^(지연\s+)?D\+[1-9]/.test(d || ""); }

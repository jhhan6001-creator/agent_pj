// Platform 4.90.0 · 펌웨어 근거 사슬과 조건표 초안을 읽는 말 (RD-AX 5.0 작업 단위 18, ADR 092, 순수 함수)
//  · 판정은 서버가 한다. 화면은 단계마다 받은 상태를 낱말로만 바꾸고, 앞 단계가 통과했다고 뒤 단계를 채우지 않는다
//  · 확인된 단계에는 표시를 붙이지 않는다. 색은 막힌 것과 확인할 것에만 쓴다(lib/bench 의 말투)
import type { FwChain, FwChainStage, FwChainState, FwDraft } from "../api/client";
import { say, type State } from "./bench";

export function stageState(s: Pick<FwChainStage, "state" | "key">): State {
  const m: Record<FwChainState, () => State> = {
    ok: () => say.plain("확인"),
    failed: () => say.stop(s.key === "lab" ? "실패 있음" : "실패"),
    waiting: () => say.care(s.key === "approve" ? "승인 대기" : "진행 중"),
    unknown: () => say.care(s.key === "lab" ? "미판정 있음" : "결과 모름"),
    none: () => say.rest("기록 없음"),
  };
  return m[s.state]();
}

/** 사슬 한 줄 요약: 기록으로 확인된 단계 수 / 전체. 이어지지 않아도 뒤 단계가 확인됐으면 따로 센다 */
export function reached(c: Pick<FwChain, "stages">): { ok: number; total: number; first: string } {
  const open = c.stages.find((s) => s.state !== "ok");
  return { ok: c.stages.filter((s) => s.state === "ok").length, total: c.stages.length, first: open ? open.name : "" };
}

/** 코파일럿이 다시 읽는 선택 대상 표시(data-ax-sel). 서버가 HEX 지문으로 사슬을 다시 찾는다 */
export const axMark = (c: Pick<FwChain, "sha256">) => `fw_hex:${c.sha256}`;

const FIELD: Record<string, string> = { input: "입력", output: "출력", action: "동작", hold_ms: "누름 시간", on_ms: "켜 둘 시간",
  after: "계속 누르면", debounce_ms: "흔들림 인정" };
export const fieldName = (f: string) => FIELD[f] ?? f;

/** 초안에서 사람이 볼 세 줄: 글에서 읽은 칸, 가정한 칸, 만들지 않은 동작 */
export function draftLines(d: Pick<FwDraft, "filled" | "assumed" | "unsupported">): { read: string[]; assumed: string[]; outside: string[] } {
  const tag = (rule: string) => (rule ? `${rule} ` : "");
  return {
    read: d.filled.map((f) => `${tag(f.rule)}${fieldName(f.field)} ${f.value} · 「${f.from}」`),
    assumed: d.assumed.map((a) => `${tag(a.rule)}${fieldName(a.field)} ${a.value}: ${a.why}`),
    outside: d.unsupported.map((u) => `「${u.text}」 ${u.why}`),
  };
}

/** 24.5 기대 동작: 0 ms 누름 → 인정 → 켜짐 → 꺼짐. 측정값이 아니라는 표시를 함께 준다 */
export function timelineText(t: FwDraft["timeline"][number]): string {
  const ms = (v: number) => `${v.toLocaleString("ko-KR")} ms`;
  const parts = [`${ms(t.press)} 누름`, `${ms(t.recognized)} 눌림 인정`];
  for (const e of t.edges ?? []) parts.push(`${ms(e.t)} ${e.level ? "켜짐" : "꺼짐"}`);
  return `${t.rule} 기대 동작: ${parts.join(" → ")}`;
}

// Platform 4.30.0 · 설계 · 검토 기준과 표준 레퍼런스 과제를 읽는 셈 (화면 없이 시험한다)
import type { Rule } from "../api/client";

/** 서버의 갈래(core/telemetry.py RULE_DOMAINS)와 화면에 놓는 차례 */
export const RULE_FIELDS = [
  { id: "general", label: "공통" }, { id: "hw", label: "회로" }, { id: "fw", label: "펌웨어" }, { id: "me", label: "기구" }, { id: "regulatory", label: "인증·규제" },
] as const;
export type RuleField = (typeof RULE_FIELDS)[number]["id"];
/** 모르는 갈래는 서버와 같이 공통으로 본다 */
export const ruleField = (domain: string): RuleField => RULE_FIELDS.find((f) => f.id === domain)?.id ?? "general";
export const ruleLabel = (domain: string) => RULE_FIELDS.find((f) => f.id === ruleField(domain))!.label;

export interface RuleShelf {
  /** 확정을 기다리는 제안 */ waiting: Rule[];
  /** 쓰고 있는 기준, 갈래별 */ groups: { id: RuleField; label: string; rules: Rule[] }[];
  /** 쓰고 있는 기준 수 */ total: number;
  /** 멈추고 보관한 기준 */ kept: Rule[];
}
export function shelveRules(rules: Rule[]): RuleShelf {
  const live = rules.filter((r) => r.status === "approved");
  return {
    waiting: rules.filter((r) => r.status === "proposed" || (r.status as string) === "pending"),
    groups: RULE_FIELDS.map((f) => ({ ...f, rules: live.filter((r) => ruleField(r.domain) === f.id) })),
    total: live.length,
    kept: rules.filter((r) => r.status === "archived"),
  };
}

/** 계획(주)과 실제로 걸린 날을 견준 말. 계획이 없으면 빈 글 */
export function againstPlan(days: number, weeks?: number): string {
  if (!weeks) return "";
  const gap = Math.round(days - weeks * 7);
  return gap === 0 ? `계획 ${weeks}주 그대로` : `계획 ${weeks}주보다 ${Math.abs(gap)}일 ${gap > 0 ? "더" : "덜"}`;
}

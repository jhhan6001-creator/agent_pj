// 4.20.0: 메일 받는 사람 칸의 순수 규칙. 저장 형식은 예전처럼 쉼표로 이은 글이다(서버 · 초안과 같은 모양).
const ADDR = /^[^\s@<>",]+@[^\s@<>",]+\.[^\s@<>",]+$/;

/** 「이름 <a@b.c>」나 「a@b.c」에서 주소만. 주소가 아니면 "" */
export function addressOf(token: string): string {
  const inner = /<([^<>]*)>\s*$/.exec(token);
  const a = (inner ? inner[1] : token).trim();
  return ADDR.test(a) ? a.toLowerCase() : "";
}

export const splitRecipients = (value: string): string[] =>
  value.split(/[,;\n]/).map((s) => s.trim()).filter(Boolean);

/** 아직 주소로 확인되지 않은 이름들 */
export const unresolved = (value: string): string[] => splitRecipients(value).filter((t) => !addressOf(t));

export type AddResult = { value: string; added: boolean; reason?: "same" | "other" };

/** 지금 칸에 한 사람을 더한다. 같은 주소가 어느 칸에든 있으면 옮기지 않고 어디에 있는지만 알린다 */
export function addRecipient(value: string, token: string, other: string): AddResult {
  const addr = addressOf(token);
  const has = (v: string) => splitRecipients(v).some((t) => (addr ? addressOf(t) === addr : t === token));
  if (has(value)) return { value, added: false, reason: "same" };
  if (has(other)) return { value, added: false, reason: "other" };
  return { value: [...splitRecipients(value), token.trim()].join(", "), added: true };
}

/** 도메인 설정이 있을 때만 판정한다. 등록 팀원은 도메인이 달라도 내부다 */
export function externalOf(addrs: string[], domains: string[], members: Set<string>): string[] {
  if (!domains.length) return [];
  return addrs.filter((a) => !members.has(a) && !domains.includes(a.slice(a.lastIndexOf("@") + 1)));
}

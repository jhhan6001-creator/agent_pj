// 4.28.0 사람을 짧게 쓰는 말 (순수 함수, node 로 바로 시험)
export const roleName = (role?: string) => (role === "lead" ? "팀장" : role === "member" ? "팀원" : role || "");

/** 동그라미에 넣을 글자. 한글 이름은 뒤 두 글자(한지호 → 지호), 영문은 머리글자. 직함이 붙어 있으면(한지호 책임) 이름만, 이메일이면 @ 앞만 본다 */
export function initials(name: string, count: 1 | 2): string {
  const words = name.trim().replace(/@.*$/, "").split(/[\s._-]+/).filter(Boolean);
  if (!words.length) return "?";
  if (/[가-힣]/.test(words[0])) {
    const full = words[0].length > 1 ? words[0] : words.slice(0, 2).join("");
    return count === 2 ? full.slice(-2) : full.slice(0, 1);
  }
  const letters = words.length > 1 ? words[0][0] + words[words.length - 1][0] : words[0].slice(0, 2);
  return letters.slice(0, count).toUpperCase();
}

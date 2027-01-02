// Platform 4.77.0 · 같은 PC 에서 계정이 바뀌면 앞 사람의 흔적을 지운다 (5.0 설계안 01 · 12장 3절 「계정 전환」, ADR 078)
//  · 서버가 주는 불투명 열쇠(account_key)로 계정이 바뀐 것을 안다. 이메일은 저장하지 않는다
//  · 바뀌면 이 기기의 개인 저장값(작업 확인 · 내일 다시 · 복귀 위치 · 읽음 표시 · 입력 중이던 칸 등)을 지우고
//    첫 화면부터 다시 연다. 열린 실시간 연결 · 응답 흐름 · 화면 메모리도 함께 끊긴다
//  · 글자 크기 · 테마 · 진동처럼 기기에 딸린 설정은 남긴다(허용 목록). 목록에 없는 새 열쇠는 기본으로 지운다
export const ACCOUNT_KEY = "rdax.account";

/** 기기 설정: 계정이 바뀌어도 남긴다. 개인 자료 · 과제 번호 · 입력값은 여기에 넣지 않는다 */
export const DEVICE_KEYS = new Set([
  "rdax.fontSize", "rdax.theme", "rdax.haptics", "rdax.deskLayout", "rdax.projectView",
  "rdax.calLayers", "rdax.copilotDock", "rdax.copilotTeaserOff", "rdax.homeTab",
]);
/** 계정마다 따로 두는 표시(예: 빠른 시작을 닫았는지). 값에 개인 자료가 없어 지우지 않는다 */
export const PER_ACCOUNT_PREFIXES = ["rdax.onboarding.v1:"];

export interface Seen { key: string; role: string; preview?: boolean }
export type SwitchAction = "none" | "remember" | "purge" | "reload";

/** 저장해 둔 앞 계정과 지금 계정을 비교한다 — 순수 함수
 *  - 처음 보는 기기: remember
 *  - 다른 계정(로그아웃 포함): purge — 개인 저장값을 지우고 첫 화면부터
 *  - 같은 계정의 역할이 바뀜(미리보기 제외): reload — 권한이 바뀐 화면을 남기지 않는다 */
export function switchAction(prev: Seen | null, next: Seen): SwitchAction {
  if (!prev || !prev.key) return next.key ? "remember" : "none";
  if (prev.key !== next.key) return "purge";
  if (!prev.preview && !next.preview && prev.role && next.role && prev.role !== next.role) return "reload";
  return prev.role === next.role && !!prev.preview === !!next.preview ? "none" : "remember";
}

/** 지울 열쇠 — 순수 함수. local: 기기 설정 · 계정별 표시만 남긴다. session: rdax.* 전부 */
export function keysToDrop(localKeys: string[], sessionKeys: string[]): { local: string[]; session: string[] } {
  const mine = (k: string) => k.startsWith("rdax.");
  return {
    local: localKeys.filter((k) => mine(k) && k !== ACCOUNT_KEY && !DEVICE_KEYS.has(k)
      && !PER_ACCOUNT_PREFIXES.some((p) => k.startsWith(p))),
    session: sessionKeys.filter(mine),
  };
}

const keysOf = (s: Storage): string[] => { const out: string[] = []; for (let i = 0; i < s.length; i++) { const k = s.key(i); if (k) out.push(k); } return out; };

export function readSeen(): Seen | null {
  try { const v = JSON.parse(localStorage.getItem(ACCOUNT_KEY) || "null"); return v && typeof v.key === "string" ? v : null; } catch { return null; }
}
export function writeSeen(s: Seen): void {
  try { if (s.key) localStorage.setItem(ACCOUNT_KEY, JSON.stringify({ key: s.key, role: s.role, preview: !!s.preview })); else localStorage.removeItem(ACCOUNT_KEY); }
  catch { /* 저장 못 하면 다음 전환 때 한 번 더 지운다 */ }
}

/** 개인 저장값을 지운다. 지운 열쇠 수를 돌려준다 */
export function purgePersonal(): number {
  try {
    const drop = keysToDrop(keysOf(localStorage), keysOf(sessionStorage));
    drop.local.forEach((k) => localStorage.removeItem(k));
    drop.session.forEach((k) => sessionStorage.removeItem(k));
    return drop.local.length + drop.session.length;
  } catch { return 0; }
}

/** 지금 계정 열쇠. 계정별 표시 열쇠를 만들 때 쓴다(없으면 빈 값) */
export const currentAccountKey = (): string => readSeen()?.key || "";
export const perAccount = (base: string): string => `${base}:${currentAccountKey() || "none"}`;

/** 로그인 응답을 받을 때마다 부른다. true 면 화면을 다시 여는 중이니 아무것도 그리지 않는다 */
export function applyAccount(next: Seen, reopen: () => void = () => window.location.replace(window.location.pathname)): boolean {
  const act = switchAction(readSeen(), next);
  if (act === "none") return false;
  if (act === "purge") purgePersonal();
  writeSeen(next);
  if (act === "purge" || act === "reload") { reopen(); return true; }
  return false;
}

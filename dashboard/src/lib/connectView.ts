// Platform 1.7.0: 모바일 AI 연결 표시 상태 — 세션 만료와 "연결된 PC 없음"을 엄격히 나눈다 (순수 함수)
//  - 응답을 못 받았으면(세션 만료 · 네트워크) 절대 "PC 없음"으로 표시하지 않는다. 서버의 PC 등록은 그대로 유지된다.
//  - 모바일 웹은 PC 등록(claim)이나 해제 API 를 부르지 않는다. 상태 조회만 한다.
import type { ConnectStatus, LocalProvider } from "../api/client";

export type ConnectKind = "loading" | "expired" | "error" | "forbidden" | "none" | "online" | "offline";
export interface ConnectView { kind: ConnectKind; label: string; host: string; online: number; total: number }

export const EXPIRED_KEEP_TEXT = "인증 세션이 만료되었습니다 (기존 PC 연결은 유지됩니다)";

export function connectView(data: ConnectStatus | null, error: string, expired: boolean): ConnectView {
  const base = { host: "", online: 0, total: 0 };
  if (expired) return { ...base, kind: "expired", label: "세션 만료 · PC 연결 유지" };
  if (error) {
    if (/권한|팀원 계정|403/.test(error)) return { ...base, kind: "forbidden", label: "개인 AI 권한 없음" };
    return { ...base, kind: "error", label: "상태 확인 실패 · PC 연결 유지" };
  }
  if (!data) return { ...base, kind: "loading", label: "확인 중" };
  const devices = data.devices ?? [];
  if (!devices.length) return { ...base, kind: "none", label: "연결된 PC 없음" };
  const main = devices.find((d) => d.id === data.route) ?? devices.find((d) => d.online) ?? devices[0];
  const online = devices.filter((d) => d.online).length;
  return {
    kind: main.online ? "online" : "offline", host: main.hostname, online, total: devices.length,
    label: `${main.hostname} ${main.online ? "온라인" : "오프라인"}`,
  };
}

type Device = ConnectStatus["devices"][number];

/** 이 PC에 로그인되어 있는가. 서버(core/ai_prefs.py logged_in_on)와 같은 규칙: 기기별 보고가 먼저, 없으면 예전 방식의 마지막 보고 */
export function loggedInOn(pc: ConnectStatus, device: Device, provider: LocalProvider): boolean {
  const last = pc.accounts?.[provider];
  return !!(device.accounts?.[provider]?.logged_in ?? device.logins?.[provider] ?? (last?.logged_in && last.device === device.id));
}

/** 4.30.0: 지금 이 PC로 쓸 수 있는 구독만 순위대로(허용 · 로그인 · 사용 켜짐). 첫째가 다음 요청을 맡고 둘째가 그다음이다.
 *  서버(core/connect_jobs.py ranked)와 같은 규칙이다: Gemini 의 남은 한도가 10% 아래면 맨 뒤로 간다.
 *  작업 계열이 맞는 구독을 먼저 쓰는 것은 요청마다 달라 여기서 말하지 않는다 */
export function usableProviders(pc: ConnectStatus | null, device: Device | undefined, order: LocalProvider[]): LocalProvider[] {
  if (!pc || !device?.online || !(pc.auto_route || pc.route === device.id)) return [];
  const low = !!device.accounts?.agy?.usage?.some((u) => u.remaining < 0.1 && /gemini/i.test(u.group));
  return order.filter((p) => pc[`${p}_allowed`] && loggedInOn(pc, device, p)).sort((a, b) => Number(a === "agy" && low) - Number(b === "agy" && low));
}

export interface UsageLimit { key: string; name: string; /** 남은 %. 초기화 시각이 지났으면 모른다(null) */ left: number | null; resetAt: string; seenAt: string }
type Usage = NonNullable<NonNullable<NonNullable<Device["accounts"]>[LocalProvider]>["usage"]>;
/** 구독의 남은 한도. Antigravity 는 여러 모델 묶음을 함께 보고하므로 Gemini 묶음만 고른다 */
export function usageLimits(provider: LocalProvider, usage: Usage | undefined, now = Date.now()): UsageLimit[] {
  const time = (at?: string) => (at && Number.isFinite(Date.parse(at)) ? at : "");
  return (usage ?? []).filter((u) => provider !== "agy" || /gemini/i.test(u.group)).map((u) => {
    const over = !!time(u.resets_at) && Date.parse(u.resets_at) <= now;
    return { key: u.group + u.window, name: u.window === "5h" ? "5시간" : "주간", left: over ? null : Math.round(u.remaining * 100),
      resetAt: over ? "" : time(u.resets_at), seenAt: time(u.observed_at) };
  });
}

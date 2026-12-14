// Platform 1.7.0: 모바일 AI 연결 표시 상태 — 세션 만료와 "연결된 PC 없음"을 엄격히 나눈다 (순수 함수)
//  - 응답을 못 받았으면(세션 만료 · 네트워크) 절대 "PC 없음"으로 표시하지 않는다. 서버의 PC 등록은 그대로 유지된다.
//  - 모바일 웹은 PC 등록(claim)이나 해제 API 를 부르지 않는다. 상태 조회만 한다.
import type { ConnectStatus } from "../api/client";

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

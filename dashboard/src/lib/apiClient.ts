// v0.91: Cloudflare Access 세션 만료 감지
//  폰에서 며칠 만에 PWA 를 다시 열면 Access 토큰이 만료되어 API 요청이
//   ① 401/403 ② 로그인 페이지(Content-Type: text/html)로 리다이렉트 ③ 다른 도메인 리다이렉트가 CORS 로 막혀 fetch 실패
//  로 돌아온다. 이때 빈 화면으로 멈추지 않도록 상단 배너 [재인증하기](window.location.reload()) 를 띄운다.
import { useEffect, useState } from "react";

export const SESSION_EXPIRED_TEXT = "인증 세션이 만료되었습니다 (기존 PC 연결은 유지됩니다)";

type Listener = (expired: boolean) => void;
let expired = false;
const listeners = new Set<Listener>();

export function markSessionExpired(): void {
  if (expired) return;
  expired = true;
  listeners.forEach((l) => l(true));
}
export function clearSessionExpired(): void {
  if (!expired) return;
  expired = false;
  listeners.forEach((l) => l(false));
}
export const isSessionExpired = () => expired;

export function useSessionExpired(): boolean {
  const [v, setV] = useState(expired);
  useEffect(() => {
    const l: Listener = (x) => setV(x);
    listeners.add(l);
    setV(expired);
    return () => { listeners.delete(l); };
  }, []);
  return v;
}

/** /api 응답이 Access 로그인 화면(만료)인지 판단. 순수 함수 — 테스트 가능. */
export function looksLikeAccessExpiry(r: {
  status: number; contentType: string; redirected: boolean; url: string; origin: string; isApi: boolean;
}): boolean {
  const html = r.contentType.toLowerCase().includes("text/html");
  if (r.redirected && r.url && !r.url.startsWith(r.origin)) return true;
  if (r.redirected && /cloudflareaccess\.com|cdn-cgi\/access/.test(r.url)) return true;
  if (r.status === 401) return true;
  if (r.status === 403 && html) return true;
  // API 는 항상 JSON 이다. 200 인데 HTML 이면 로그인 페이지가 끼어든 것
  if (r.isApi && r.status >= 200 && r.status < 400 && html) return true;
  return false;
}

/** fetch 응답 검사: 만료로 보이면 배너를 켜고 true. 정상 JSON 이면 배너를 끈다. */
export function checkSession(res: Response, url: string): boolean {
  const bad = looksLikeAccessExpiry({
    status: res.status, contentType: res.headers.get("content-type") || "", redirected: res.redirected, url: res.url,
    origin: window.location.origin, isApi: url.startsWith("/api/"),
  });
  if (bad) markSessionExpired();
  else if (res.ok) clearSessionExpired();
  return bad;
}

/** fetch 자체가 실패(TypeError)했을 때: 인터넷은 연결돼 있는데 실패하면 대개 Access 로그인 리다이렉트가 CORS 로 막힌 것 */
export function onFetchFailure(): void {
  if (typeof navigator === "undefined" || navigator.onLine !== false) markSessionExpired();
}

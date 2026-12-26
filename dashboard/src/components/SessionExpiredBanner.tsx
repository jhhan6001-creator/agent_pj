// v0.91: Cloudflare Access 세션 만료 → 빈 화면 대신 상단 배너 + [다시 로그인] (1.7.0: PC 연결은 유지된다고 명시)
// 4.30.0: 계정 안내(AccountNotice)와 같은 띠. 사람이 풀어야 하는 멈춤이라 붉은 ■ 하나로 알리고 글은 본문 색으로 읽힌다
import { IconRefresh } from "./icons/AxIcons";
import { SESSION_EXPIRED_TEXT, useSessionExpired } from "../lib/apiClient";
import { StatusMark } from "./Glyphs";

export function SessionExpiredBanner() {
  const expired = useSessionExpired();
  if (!expired) return null;
  return (
    <div role="alert" className="sticky top-0 z-sticky flex min-h-[48px] max-md:top-[calc(3rem+var(--safe-top))] items-center gap-3 border-b border-danger-icon/40 bg-danger-tint px-7 py-2 text-t4 text-fg max-md:px-4">
      <StatusMark shape="stop" className="shrink-0 text-danger-icon" />
      <span className="min-w-0 flex-1 break-keep">{SESSION_EXPIRED_TEXT}</span>
      <button type="button" className="btn-ghost touch shrink-0" onClick={() => window.location.reload()}>
        <IconRefresh className="h-4 w-4" />다시 로그인
      </button>
    </div>
  );
}

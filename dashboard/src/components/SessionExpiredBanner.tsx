// v0.91: Cloudflare Access 세션 만료 → 빈 화면 대신 상단 배너 + [다시 로그인] (1.7.0: PC 연결은 유지된다고 명시)
import { IconRefresh } from "./icons/AxIcons";
import { SESSION_EXPIRED_TEXT, useSessionExpired } from "../lib/apiClient";

export function SessionExpiredBanner() {
  const expired = useSessionExpired();
  if (!expired) return null;
  return (
    <div role="alert" className="sticky top-0 z-sticky flex min-h-[48px] max-md:top-[calc(3rem+var(--safe-top))] items-center gap-3 border-b border-danger-icon/40 bg-danger-tint px-4 py-2 text-sm text-danger">
      <span className="min-w-0 flex-1">{SESSION_EXPIRED_TEXT}</span>
      <button className="btn touch shrink-0 bg-fg-strong text-surface hover:bg-fg" onClick={() => window.location.reload()}>
        <IconRefresh className="h-4 w-4" />다시 로그인
      </button>
    </div>
  );
}

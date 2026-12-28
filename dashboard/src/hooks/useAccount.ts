// 4.29.0 내 계정 (ADR 049): 이 화면에서 한 일이 남는 이메일 · 이름 · 역할. 사이드바 · 이력 · 사람 표시가 모두 이 값을 쓴다
import { useAuth } from "../context/AuthContext";
import { canSwitchAccount } from "../lib/accessLogout";

export interface Account { name: string; /** 로그인 없이 연 화면이면 빈 값 */ email: string; role: string; /** 팀원 목록에 있는 계정 */ member: boolean; canLogout: boolean; avatarSha?: string }

export function useAccount(): Account | null {
  const { me } = useAuth();
  if (!me) return null;
  const email = me.account?.email ?? me.email ?? "";
  return {
    name: me.account?.name || me.display_name || email, email: email === "local" ? "" : email, role: me.role,
    member: me.account?.member ?? true, canLogout: canSwitchAccount(me), avatarSha: me.account?.avatar_sha,
  };
}

// v0.6: 로그인 사용자 역할과 허용된 세부 권한을 앱 전체에 제공한다.
// 권한이 false 인 탭/버튼/위젯은 화면에서 자동으로 숨긴다. (서버도 같은 권한표로 403 을 돌려주므로 이중 방어)
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, DEV_ROLE_KEY, type AuthMe, type Perm } from "../api/client";
import AccountGate, { AccountWait } from "../components/AccountGate";
import { applyAccount } from "../lib/accountScope";

interface AuthValue {
  me: AuthMe | null;
  loading: boolean;
  error: string;
  can: (perm: Perm) => boolean;
  /** 계정을 다시 묻는다. 묻지 못하면 false */
  reload: () => Promise<boolean>;
  /** 팀장이 이 PC 에서 다른 역할 화면을 미리 보기 (null = 해제) */
  setPreview: (role: string | null) => void;
}

const AuthContext = createContext<AuthValue>({
  me: null, loading: true, error: "", can: () => false, reload: async () => false, setPreview: () => undefined,
});

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<AuthMe | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  // 4.77.0 (ADR 078): 계정이 바뀌어 첫 화면부터 다시 여는 중. 앞 사람의 화면을 한순간도 그리지 않는다
  const [reopening, setReopening] = useState(false);

  const reload = useCallback(async () => {
    try {
      const m = await api.authMe();
      if (applyAccount({ key: m.account_key || "", role: m.role, preview: m.preview })) {
        setReopening(true);
        return true;
      }
      // 미리보기 헤더가 거부되면(외부 접속 등) 저장된 값을 지운다
      if (localStorage.getItem(DEV_ROLE_KEY) && !m.preview) localStorage.removeItem(DEV_ROLE_KEY);
      setMe(m);
      setError("");
      return true;
    } catch (e: any) {
      setError(e.message || String(e));
      return false;
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { reload(); }, [reload]);

  const setPreview = useCallback((role: string | null) => {
    if (role) localStorage.setItem(DEV_ROLE_KEY, role);
    else localStorage.removeItem(DEV_ROLE_KEY);
    reload();
  }, [reload]);

  const value = useMemo<AuthValue>(() => ({
    me, loading, error, reload, setPreview,
    can: (perm: Perm) => Boolean(me?.active && me.permissions?.[perm]),
  }), [me, loading, error, reload, setPreview]);

  useEffect(() => {
    if (!me) return;
    const timer = window.setInterval(reload, me.active ? 30000 : 10000);
    return () => window.clearInterval(timer);
  }, [me, reload]);

  if (loading || reopening) return <AccountWait />;
  if (me && !me.active) return <AccountGate me={me} reload={reload} />;
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export const useAuth = () => useContext(AuthContext);

/** 권한이 있을 때만 children 을 그린다. */
export function Can({ perm, children, fallback = null }: { perm: Perm; children: ReactNode; fallback?: ReactNode }) {
  const { can } = useAuth();
  return <>{can(perm) ? children : fallback}</>;
}

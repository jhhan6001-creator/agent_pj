import { EmptyAccountSuspended } from "../components/EmptyArt";
import { GuideApproval, GuideWelcome } from "../components/GuideArt";
// v0.6: 로그인 사용자 역할과 허용된 세부 권한을 앱 전체에 제공한다.
// 권한이 false 인 탭/버튼/위젯은 화면에서 자동으로 숨긴다. (서버도 같은 권한표로 403 을 돌려주므로 이중 방어)
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, DEV_ROLE_KEY, type AuthMe, type Perm } from "../api/client";
import { AUTH_ARTWORK_URL } from "../lib/tactileAssets";

interface AuthValue {
  me: AuthMe | null;
  loading: boolean;
  error: string;
  can: (perm: Perm) => boolean;
  reload: () => Promise<void>;
  /** 팀장이 이 PC 에서 다른 역할 화면을 미리 보기 (null = 해제) */
  setPreview: (role: string | null) => void;
}

const AuthContext = createContext<AuthValue>({
  me: null, loading: true, error: "", can: () => false, reload: async () => undefined, setPreview: () => undefined,
});

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<AuthMe | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const reload = useCallback(async () => {
    try {
      const m = await api.authMe();
      // 미리보기 헤더가 거부되면(외부 접속 등) 저장된 값을 지운다
      if (localStorage.getItem(DEV_ROLE_KEY) && !m.preview) localStorage.removeItem(DEV_ROLE_KEY);
      setMe(m);
      setError("");
    } catch (e: any) {
      setError(e.message || String(e));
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

  if (loading) return <div className="p-6">계정 확인 중…</div>;
  if (me && !me.active) {
    const labels: Record<string, string> = {
      unregistered: "관리자에게 가입 승인을 요청하세요.",
      pending: "가입을 요청했습니다. 관리자 승인을 기다리고 있습니다.",
      rejected: "가입 요청이 거절되었습니다. 관리자에게 문의하세요.",
      suspended: "계정이 정지되었습니다. 관리자에게 문의하세요.",
      login: "회사 계정으로 로그인하세요.",
    };
    // 1.6.1: 로그인·가입 화면 배경(auth-bg, 오른쪽 40%만 옅은 선)과 안내 일러스트. 폼은 왼쪽 60% 가운데에 둔다
    // 4.15.0 10.14: 폼 카드 light-studio · 반경 16 · e2.
    // 4.17.0 오른쪽 40%: 밝은 판 로그인 그림(auth-optical-bench-light, 장식). 왼쪽 35%가 canvas 와 이어지도록 오른쪽 기준으로 자른다. 768px 미만은 숨김
    return <main className="auth-bg grid min-h-app place-items-center p-6 text-fg-strong md:grid-cols-[60%_40%] md:py-0 md:pr-0">
      <section className="auth-card light-studio w-full max-w-md space-y-5 rounded-2xl p-7 shadow-e2">
        <img src="/brand/easytem-logo-horizontal-color.svg" alt="EASYTEM" className="h-[18px] w-auto" draggable={false} />
        {me.account_status === "pending" && <GuideApproval size={300} />}
        {["unregistered", "login"].includes(me.account_status) && <GuideWelcome size={300} />}
        {["suspended", "rejected"].includes(me.account_status) && <EmptyAccountSuspended />}
        <h1 className="text-xl font-bold">RD-AX · 계정 승인</h1>
        <p className="text-sm text-fg-muted">{me.email}</p>
        <p>{labels[me.account_status] || labels.suspended}</p>
        <div className="flex gap-2">
          {me.account_status === "unregistered" && <button className="btn-primary" onClick={async () => {
            try { await api.signup(); await reload(); }
            catch (e: any) { setError(e.message); }
          }}>가입 요청</button>}
          <button className="btn-ghost" onClick={reload}>상태 확인</button>
        </div>
        {error && <p role="alert" className="text-sm text-warn">{error}</p>}
      </section>
      <div className="auth-art hidden h-full w-full md:block" aria-hidden="true">
        <img src={AUTH_ARTWORK_URL} alt="" aria-hidden="true" loading="lazy" decoding="async" draggable={false} width={960} height={1200} />
      </div>
    </main>;
  }
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export const useAuth = () => useContext(AuthContext);

/** 권한이 있을 때만 children 을 그린다. */
export function Can({ perm, children, fallback = null }: { perm: Perm; children: ReactNode; fallback?: ReactNode }) {
  const { can } = useAuth();
  return <>{can(perm) ? children : fallback}</>;
}

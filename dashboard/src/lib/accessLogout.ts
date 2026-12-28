// Platform 4.30.1: Cloudflare Access 로그아웃 주소 하나. 이 대시보드의 로그인만 끝내고 로그인 화면으로 보낸다.
// 계정 칸(AccountCard)과 계정 확인 화면(AccountGate)이 같은 주소를 쓴다
export const ACCESS_LOGOUT = "/cdn-cgi/access/logout";

/** Cloudflare Access 를 거쳐 들어온 화면에서만 로그아웃할 곳이 있다(서버 PC에서 바로 연 화면은 없음) */
export const canSwitchAccount = (me: { cf_access_required: boolean; local: boolean }) => me.cf_access_required && !me.local;

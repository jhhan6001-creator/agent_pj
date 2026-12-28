// 내 AI 연결 상태를 읽어 말로 옮기는 곳. 연결 화면(MyAiConnectionPage)과 휴대폰 시트(AiQuickSheet)가 같은 상태를 같은 말로 적는다(4.30.0)
//  - 1.7.0: 응답을 못 받았으면(세션 만료 · 네트워크) 절대 「연결된 PC 없음」으로 표시하지 않는다. 서버의 PC 등록은 그대로 남아 있다
//  - 1.7.0: 휴대폰은 PC 등록(claim)이나 해제 API 를 부르지 않는다. 상태 조회만 한다
import { AUTO_ROUTE, SESSION_EXPIRED, type ConnectStatus, type LocalProvider } from "../api/client";
import { sentence } from "./dialogText";

export const EXPIRED_KEEP_TEXT = "인증 세션이 만료되었습니다 (기존 PC 연결은 유지됩니다)";
/** 못 읽은 까닭 뒤에 늘 붙는 말: 화면이 못 읽었을 뿐 PC 연결은 살아 있다 */
const KEEP = "PC 연결은 서버에 그대로 남아 있습니다.";
export const keepText = (why: string) => !why ? "" : !navigator.onLine ? `인터넷 연결이 끊겼습니다. ${KEEP}` : why === SESSION_EXPIRED ? EXPIRED_KEEP_TEXT : `${sentence(why)} ${KEEP}`;

type Device = ConnectStatus["devices"][number];
type Job = NonNullable<Device["job"]>;
export const SUB_NAME: Record<LocalProvider, string> = { codex: "GPT", claude: "Claude", agy: "Gemini" };
const PLAN_LABEL: Record<string, string> = {
  max: "Max", pro: "Pro", plus: "Plus", team: "Team", enterprise: "Enterprise", free: "Free", business: "Business",
  // Platform 1.10.0: Codex app-server planType (밑줄은 서버에서 하이픈으로 바꿔 저장)
  go: "Go", prolite: "Pro Lite", promax: "Pro Max", edu: "Edu", "edu-plus": "Edu Plus", "edu-pro": "Edu Pro",
  "self-serve-business-prolite": "Business", "self-serve-business-usage-based": "Business (사용량 기반)",
  "enterprise-cbp-usage-based": "Enterprise", "enterprise-cbp-automation": "Enterprise", ent26: "Enterprise",
  "hc-consumption": "Enterprise", finserv: "Enterprise", law: "Enterprise", sci: "Science", "sci-plus": "Science Plus",
};
/** 요금제 이름. Gemini 는 요금제를 보고하지 않는다 */
export const planText = (provider: LocalProvider, plan?: string) => (plan && provider !== "agy" ? `${provider === "codex" ? "ChatGPT" : "Claude"} ${PLAN_LABEL[plan] ?? plan}` : "");
/** 길의 한 자리(ConnectRoute.tsx 의 RouteStop)가 띠는 색과 모양 */
export type StopState = "done" | "busy" | "warn" | "fail" | "off";

export function olderThan(version: string, than: string) {
  const a = version.split(".").map(Number), b = than.split(".").map(Number);
  for (let i = 0; i < 3; i++) if ((a[i] || 0) !== (b[i] || 0)) return (a[i] || 0) < (b[i] || 0);
  return false;
}

/** Platform 1.10.0: 구독 연결에 쓸 내 PC. 최신 Connect 를 실행 중인 온라인 PC 만 고른다(사용 PC → 계정 PC → 첫 PC). */
export function readyDevice(pc: ConnectStatus | null, prefer?: string): Device | undefined {
  const current = (pc?.devices ?? []).filter((d) => d.version === pc?.version && d.online);
  return current.find((d) => d.id === pc?.route) ?? current.find((d) => d.id === prefer)
    ?? (pc?.route === AUTO_ROUTE ? current.find((d) => d.logins?.codex || d.logins?.claude || d.logins?.agy) : undefined) ?? current[0];
}

/** 길의 첫 자리(내 PC)에서 읽히는 것 */
export function readPc(pc: ConnectStatus) {
  const device = readyDevice(pc);
  const older = pc.devices.find((d) => d.online && olderThan(d.version, pc.version));
  const [state, word, sub]: [StopState, string, string] = device ? ["done", "켜짐", `RD-AX Connect v${device.version}`]
    : older ? ["warn", "업데이트 필요", `RD-AX Connect v${older.version} → v${pc.version}`]
    : pc.devices.length ? ["off", "꺼짐", "PC에서 RD-AX Connect를 켜면 바로 이어집니다."] : ["off", "연결 전", "처음 한 번만 프로그램을 설치하고 연결합니다."];
  const main = device ?? older ?? pc.devices[0];
  return { device, older, main, state, word, sub, name: main?.hostname ?? "내 PC" };
}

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

/** 구독 한 자리에서 읽히는 것: 어느 PC의 어떤 계정이고, 지금 무엇을 하는 중이며, 한마디로 어떤 상태인가 */
export function readProvider(pc: ConnectStatus, provider: LocalProvider) {
  const latest = pc.accounts?.[provider];
  const device = pc.devices.find((d) => d.online && d.job?.provider === provider && ["login", "check", "install"].includes(d.job.kind || ""))
    ?? readyDevice(pc, latest?.device);
  const local = device?.accounts?.[provider];
  const acct = device && local ? { ...local, device: device.id, hostname: device.hostname } : latest;
  const allowed = !!pc[`${provider}_allowed`];
  const live = (job: Device["job"]) => !!job && ["pending", "running"].includes(job.state);
  const mine = device?.job && (device.job.provider === provider || device.job.batch?.includes(provider)) ? device.job : null;
  const job = mine && ["login", "status", "install"].includes(mine.kind || "") ? mine : null;
  const checkJob = mine?.check && live(mine) ? mine : null;
  const installing = job?.kind === "install" && live(job);
  const loginWaiting = job?.kind === "login" && live(job);
  const loggedIn = !!acct?.logged_in && !!device && loggedInOn(pc, device, provider);
  const on = loggedIn && (pc.route === device!.id || pc.route === AUTO_ROUTE);
  const check = pc.checks?.[provider];
  const lastCheck = device && check && (check.device ? check.device === device.id : check.hostname === device.hostname) ? check : undefined;
  const checkFailed = !!lastCheck && !lastCheck.ok && !checkJob;
  const needsSetup = provider === "agy" && pc.agy_availability === "setup_required";
  const [state, word]: [StopState, string] = needsSetup ? ["warn", "서버 활성화 필요"]
    : !allowed ? ["off", "사용 제한"]
    : installing ? ["busy", job!.state === "pending" ? "PC 설치 승인 대기" : "설치 중"]
    : job && ["failed", "decline"].includes(job.state) && (job.kind !== "install" || !acct?.installed) ? ["warn", "확인 필요"]
    : loginWaiting ? ["busy", "로그인 중"] : checkJob ? ["busy", "응답 확인 중"]
    : checkFailed ? ["warn", "응답 확인 실패"]
    : on ? (lastCheck?.ok ? ["done", "연결됨"] : ["warn", "응답 미확인"])
    : loggedIn ? ["warn", "사용 꺼짐"]
    // 답할 PC가 없으면 로그인 여부를 말하지 않는다. 마지막 보고일 뿐이고, PC가 켜지면 로그인은 그대로 이어진다
    : !device && pc.devices.length ? ["off", readPc(pc).older ? "PC 업데이트 필요" : "PC 꺼짐"]
    : ["off", acct?.installed === false ? "설치 안 됨" : acct?.installed ? "로그인 필요" : "연결 전"];
  return { latest, device, acct, allowed, needsSetup, job, checkJob, installing, loginWaiting, loggedIn, on, lastCheck, checkFailed, state, word,
    limits: loggedIn && allowed ? usageLimits(provider, local?.usage) : [] };
}

/** PC로 보낸 요청의 이름 */
export function jobName(job: Job): string {
  const who = SUB_NAME[job.provider as LocalProvider] ?? "GPT";
  if (job.kind === "install") return `${who} 설치`;
  if (job.kind === "login") return `${who} 로그인`;
  if (job.kind === "status") return `${who} 계정 확인`;
  return job.check ? `${who} 응답 확인${job.auto ? " (로그인 후 자동)" : ""}` : `${who} 요청`;
}

/** 그 요청이 어디까지 갔는가. quota 로 끝난 것은 이어서 맡을 다른 구독이 없었던 경우다(있으면 서버가 그 구독으로 바꿔 다시 보낸다) */
export function jobSay(device: Device, job: Job): { state: StopState; word: string; more: string } {
  const say = (state: StopState, word: string, more: string) => ({ state, word, more });
  // 로그인 · 계정 확인은 PC가 바로 하고, 설치와 직접 질문은 늘 묻는다. AX 작업은 그 PC와 구독의 승인 설정을 따른다
  const byHand = job.kind === "install" || (job.kind !== "login" && job.kind !== "status" && !job.auto
    && (!job.ax || device.ax_consent === false || !!device.approval?.[job.provider as LocalProvider]));
  if (job.state === "pending") return byHand ? say("warn", "PC 승인 대기", `${device.hostname}의 RD-AX Connect 창에서 승인하세요.`)
    : say("busy", "PC 확인 대기", `${device.hostname}에서 요청을 받으면 시작합니다.`);
  if (job.state === "running") return say("busy", "실행 중", `${device.hostname}에서 처리하고 있습니다. 같은 요청을 다시 보내지 마세요.`);
  if (job.state === "complete") return say("done", "완료", "결과를 대시보드로 보냈습니다.");
  if (job.state === "withheld") return say("done", "완료", "결과는 PC에만 남겼습니다.");
  if (job.state === "decline") return say("warn", "PC에서 거절함", "실행하지 않았습니다.");
  if (job.state === "quota") return say("warn", "한도 도달", "이어서 맡을 다른 구독이 없었습니다.");
  return say("fail", "실패", sentence(job.failure || "PC의 로그인과 사용 한도를 확인하세요"));
}

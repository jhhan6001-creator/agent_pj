import { EmptyAiDisconnected, EmptyOffline } from "../components/EmptyArt";
import { Fragment, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { AlertTriangle, Check, ClipboardCopy, Cpu, Download, ExternalLink, Loader2, RefreshCw, Sparkles } from "lucide-react";
import { api, fmtAgo, type AiAuthSession, type AiConnection, type ConnectStatus, type CliProfile, type HostedEngine, type MyWorker } from "../api/client";
import { copyText } from "../components/ExternalWorkBar";
import { PageHeader, SectionHead } from "../components/ui";
import { McpConnect, PersonalKeys } from "./MyModelSettings";
import { ProviderMark } from "../components/ProviderMark";
import { StatusMark } from "../components/Glyphs";
import { GuideConnect } from "../components/GuideArt";
import { useIsMobile } from "../hooks/useIsMobile";
import { EXPIRED_KEEP_TEXT } from "../lib/connectView";
import { SESSION_EXPIRED } from "../api/client";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
const ENGINE_SHORT: Record<string, string> = { codex: "GPT (Codex)", gemini: "Gemini" };
const CARD_TITLE: Record<HostedEngine, string> = { codex: "ChatGPT / GPT", gemini: "Google Gemini" };
const CARD_SUB: Record<HostedEngine, string> = { codex: "ChatGPT Plus · Pro 구독 (Codex)", gemini: "Gemini CLI · 지원되는 기업 계정" };

export function useMyWorker(poll = 15000) {
  const [w, setW] = useState<MyWorker | null>(null);
  const load = useCallback(() => { api.myWorker().then(setW).catch(() => setW(null)); }, []);
  useEffect(() => { load(); const t = window.setInterval(load, poll); return () => window.clearInterval(t); }, [load, poll]);
  return { worker: w, reload: load, setWorker: setW };
}

function CopyLine({ text, label, toast, big = false }: { text: string; label: string; toast: Toast; big?: boolean }) {
  const [done, setDone] = useState(false);
  return (
    <div className="flex items-center gap-2 border border-line bg-ink-950 px-3 py-2">
      <code className={`mono min-w-0 flex-1 overflow-x-auto whitespace-nowrap text-zinc-100 ${big ? "text-xl font-semibold tracking-widest" : ""}`}>{text}</code>
      <button className="btn-ghost touch shrink-0 px-2 py-1 text-xs"
        onClick={async () => { if (await copyText(text)) { setDone(true); toast(`${label} 복사했습니다.`, "ok"); window.setTimeout(() => setDone(false), 1500); } }}>
        {done ? <Check className="h-3.5 w-3.5" /> : <ClipboardCopy className="h-3.5 w-3.5" />}복사
      </button>
    </div>
  );
}

function StatusBadge({ p }: { p: CliProfile }) {
  if (!p.installed) return <span className="text-xs text-zinc-400">서버 CLI 미설치</span>;
  if (p.status === "connected") return <span className="inline-flex items-center gap-1.5 text-xs text-emerald-400"><span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />연결됨</span>;
  if (p.status === "expired") return <span className="inline-flex items-center gap-1.5 text-xs text-amber-300"><span className="h-1.5 w-1.5 rounded-full bg-amber-500" />만료됨 · 재연결 필요</span>;
  return <span className="inline-flex items-center gap-1.5 text-xs text-zinc-400"><span className="h-1.5 w-1.5 rounded-full border border-zinc-500" />미연결</span>;
}

const ACTIVE = ["starting", "awaiting_user", "awaiting_code", "verifying"];

/** 서버 로그인(ChatGPT 기기 코드 · Gemini 코드 붙여넣기) 진행 상태. GPT 연결 카드와 고급 설정의 Gemini 카드가 함께 쓴다. */
function useHostedLogin(engine: HostedEngine, toast: Toast, onChanged: () => void) {
  const [sess, setSess] = useState<AiAuthSession | null>(null);
  const [busy, setBusy] = useState("");
  const [code, setCode] = useState("");
  const timer = useRef<number | null>(null);
  const stopPoll = () => { if (timer.current) { window.clearInterval(timer.current); timer.current = null; } };
  useEffect(() => () => stopPoll(), []);
  const poll = (id: string) => {
    stopPoll();
    timer.current = window.setInterval(async () => {
      try {
        const s = await api.aiAuthSession(id);
        setSess(s);
        if (!ACTIVE.includes(s.status)) {
          stopPoll();
          if (s.status === "connected") { toast(s.message || `${CARD_TITLE[engine]} 구독이 연결되었습니다.`, "ok"); setSess(null); setCode(""); }
          else if (s.status !== "cancelled") toast(s.message || "연결하지 못했습니다.", "err");
          onChanged();
        }
      } catch (e: any) { stopPoll(); toast(e.message, "err"); }
    }, 2000);
  };
  const start = async () => {
    setBusy("start");
    try {
      const s = await api.aiAuthStart(engine);
      setSess(s); setCode("");
      if (s.status === "failed") toast(s.message, "err"); else poll(s.session_id);
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(""); }
  };
  const cancel = async () => {
    if (!sess) return;
    stopPoll();
    try { await api.aiAuthCancel(sess.session_id); } catch { /* 이미 끝난 세션 */ }
    setSess(null); setCode(""); toast("연결을 취소했습니다.", "info");
  };
  const submit = async () => {
    if (!sess || !code.trim()) return;
    setBusy("submit");
    try { const s = await api.aiAuthSubmit(sess.session_id, code.trim()); setSess(s); poll(s.session_id); }
    catch (e: any) { toast(e.message, "err"); } finally { setBusy(""); }
  };
  const test = async () => {
    setBusy("test");
    try { const r = await api.aiAuthTest(engine); toast(r.message, r.ok ? "ok" : "err"); onChanged(); }
    catch (e: any) { toast(e.message, "err"); } finally { setBusy(""); }
  };
  const disconnect = async () => {
    if (!window.confirm(`${CARD_TITLE[engine]} 연결을 해제할까요? 서버에 저장된 내 로그인 정보가 삭제됩니다.`)) return;
    setBusy("off");
    try { await api.aiAuthDisconnect(engine); toast("연결을 해제하고 로그인 정보를 삭제했습니다.", "ok"); onChanged(); }
    catch (e: any) { toast(e.message, "err"); } finally { setBusy(""); }
  };
  const live = !!sess && ACTIVE.includes(sess.status);
  return { engine, sess, live, busy, code, setCode, start, cancel, submit, test, disconnect };
}
type HostedLogin = ReturnType<typeof useHostedLogin>;

/** 로그인 진행 단계 (①②③). 단계마다 한 줄 · 한 동작만 둔다. */
function HostedSteps({ h, toast }: { h: HostedLogin; toast: Toast }) {
  const sess = h.sess!;
  const Num = ({ n }: { n: number }) => <span className="mono mr-2 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-line-strong text-xs text-zinc-300">{n}</span>;
  return (
    <div className="space-y-3 rounded-md border border-line-strong bg-ink-950 p-4">
      {sess.flow === "device_poll" ? (
        <>
          <div className="flex items-center text-sm text-zinc-100"><Num n={1} />아래 1회용 코드를 복사하세요</div>
          {sess.user_code ? <CopyLine text={sess.user_code} label="1회용 코드를" toast={toast} big />
            : <div className="text-xs text-zinc-400">코드가 화면에 바로 나오지 않으면 인증 페이지 안내를 따라 주세요.</div>}
          <div className="flex items-center text-sm text-zinc-100"><Num n={2} />OpenAI 페이지에서 로그인하고 코드를 붙여 넣으세요</div>
          <a className="btn-primary touch inline-flex" href={sess.verification_url} target="_blank" rel="noopener noreferrer">
            <ExternalLink className="h-4 w-4" />OpenAI 로그인 페이지 열기</a>
          <div className="flex items-center text-sm text-zinc-300"><Num n={3} />
            <Loader2 className="mr-2 h-4 w-4 animate-spin" />{sess.status === "verifying" ? "로그인 확인 중…" : "승인되면 자동으로 연결 완료됩니다"}</div>
        </>
      ) : (
        <>
          <div className="flex items-center text-sm text-zinc-100"><Num n={1} />Google 계정으로 로그인하고 승인하세요</div>
          {sess.verification_url
            ? <a className="btn-primary touch inline-flex" href={sess.verification_url} target="_blank" rel="noopener noreferrer"><ExternalLink className="h-4 w-4" />Google 로그인 열기</a>
            : <div className="flex items-center gap-2 text-sm text-zinc-400"><Loader2 className="h-4 w-4 animate-spin" />로그인 주소를 준비하는 중…</div>}
          <div className="flex items-center text-sm text-zinc-100"><Num n={2} />화면에 나온 인증 코드를 붙여 넣으세요</div>
          <input className="input mono" autoComplete="off" inputMode="text" value={h.code} onChange={(e) => h.setCode(e.target.value)}
            placeholder="4/0Ab… 형태의 인증 코드" disabled={sess.status !== "awaiting_code"}
            onKeyDown={(e) => { if (e.key === "Enter") h.submit(); }} />
          <div className="flex items-center gap-2">
            <Num n={3} />
            <button className="btn-primary touch" disabled={sess.status !== "awaiting_code" || !h.code.trim() || !!h.busy} onClick={h.submit}>
              {sess.status === "verifying" || h.busy === "submit" ? <Loader2 className="h-4 w-4 animate-spin" /> : null}연결 완료</button>
            {sess.status === "verifying" && <span className="text-xs text-zinc-400">코드 확인 · 테스트 호출 중…</span>}
          </div>
        </>
      )}
      <div className="flex items-center gap-2 border-t border-line pt-3 text-xs text-zinc-400">
        <span>남은 시간 {Math.floor(sess.expires_in_s / 60)}분</span>
        <button className="btn-ghost touch ml-auto px-2 py-1 text-xs" onClick={h.cancel}>취소</button>
      </div>
    </div>
  );
}

/** 고급 설정 · 서버 구독(Gemini 기업 계정 등) 카드 */
function EngineCard({ p, toast, onChanged }: { p: CliProfile; toast: Toast; onChanged: () => void }) {
  const h = useHostedLogin(p.engine, toast, onChanged);
  const engine = p.engine;
  const connected = p.status === "connected";
  return (
    <div className="flex flex-col border-b border-line px-5 py-5 md:border-b-0 md:border-r md:last:border-r-0">
      <div className="flex items-start gap-3">
        <ProviderMark provider={engine} size={22} className="mt-0.5" />
        <div className="min-w-0 flex-1">
          <div className="text-lg font-semibold text-zinc-100">{CARD_TITLE[engine]}</div>
          <div className="text-xs text-zinc-400">{CARD_SUB[engine]}</div>
        </div>
        {p.allowed === false ? <span className="text-xs text-amber-300">관리자 차단</span> : <StatusBadge p={p} />}
      </div>
      {connected && !h.live && (
        <div className="mt-3 space-y-2">
          <div className="text-sm text-zinc-300">
            {p.account_hint && <span className="mono mr-2 text-zinc-200">{p.account_hint}</span>}
            최근 확인 {p.last_verified_at ? fmtAgo(p.last_verified_at) : "-"}{p.last_used_at ? ` · 마지막 사용 ${fmtAgo(p.last_used_at)}` : ""}
          </div>
          <div className="flex flex-wrap gap-2">
            <button className="btn-ghost touch" disabled={p.allowed === false || !!h.busy} onClick={h.test}>{h.busy === "test" ? <Loader2 className="h-4 w-4 animate-spin" /> : null}연결 테스트</button>
            <button className="btn-danger touch" disabled={!!h.busy} onClick={h.disconnect}>연결 해제</button>
          </div>
        </div>
      )}
      {!connected && !h.live && (
        <div className="mt-3 space-y-2">
          {p.status === "expired" && <div className="text-xs text-amber-300">구독 로그인이 만료되었습니다. 다시 연결해 주세요.</div>}
          {p.last_error && <div className="text-xs text-zinc-400" title={p.last_error}>최근 오류: {p.last_error.slice(0, 120)}</div>}
          <button className="btn-primary touch" disabled={p.allowed === false || !p.installed || !!h.busy} onClick={h.start}>
            {h.busy === "start" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ExternalLink className="h-4 w-4" />}브라우저로 연결
          </button>
          {!p.installed && <div className="text-xs text-zinc-400">서버 PC 에 {engine} CLI 가 아직 없습니다. 관리자에게 설치를 요청하세요.</div>}
        </div>
      )}
      {h.live && <div className="mt-3"><HostedSteps h={h} toast={toast} /></div>}
    </div>
  );
}

/** 내 PC(Connect) 상태. 로그인 · 확인 요청이 진행 중이면 3초, 아니면 15초마다 다시 읽는다. */
function useConnectStatus(revision: number) {
  const [data, setData] = useState<ConnectStatus | null>(null);
  const [error, setError] = useState("");
  const seq = useRef(0);
  const refresh = useCallback(async () => {
    const cur = ++seq.current;
    try { const s = await api.connectStatus(); if (cur === seq.current) { setData(s); setError(""); } }
    catch (e) { if (cur === seq.current) setError(e instanceof Error ? e.message : "PC 상태를 불러오지 못했습니다."); }
  }, []);
  const busyJob = !!data?.devices.some((d) => d.job && ["pending", "running"].includes(d.job.state));
  const fast = busyJob || !!data?.pending;
  useEffect(() => {
    refresh();
    const t = window.setInterval(refresh, fast ? 3000 : 15000);
    return () => { seq.current++; window.clearInterval(t); };
  }, [refresh, fast, revision]);
  return { data, error, refresh };
}

type Tab = "subs" | "pc" | "adv";
const TAB_KEY = "rdax.aiTab";

export default function MyAiConnectionPage({ toast }: { toast: Toast }) {
  const [revision, setRevision] = useState(0);
  const [tab, setTabState] = useState<Tab>(() => (sessionStorage.getItem(TAB_KEY) as Tab) || "subs");
  const setTab = (t: Tab) => { setTabState(t); sessionStorage.setItem(TAB_KEY, t); };
  const TABS: [Tab, string, string][] = [
    ["subs", "구독 연결", "GPT · Claude 계정 연결"],
    ["pc", "내 PC (Connect)", "등록한 PC · 직접 질문"],
    ["adv", "고급 설정", "API 키 · MCP · Gemini"],
  ];
  return (
    <div className="min-h-app">
      <PageHeader bleed title="내 AI 연결"
        desc="내 ChatGPT · Claude 구독을 연결하면 분석 · 검토 요청이 팀 API 요금 대신 내 구독으로 처리됩니다."
        right={<button className="btn-ghost" onClick={() => setRevision(v => v + 1)}><RefreshCw className="h-4 w-4" />새로고침</button>} />
      <nav className="ai-tabs flex overflow-x-auto border-b border-line bg-ink-900 px-4 max-md:px-2" role="tablist" aria-label="내 AI 연결 메뉴">
        {TABS.map(([id, title, sub]) => (
          <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)}
            className={`touch shrink-0 border-b-2 px-4 py-3 text-left transition-colors ${tab === id ? "border-brand text-zinc-100" : "border-transparent text-zinc-400 hover:text-zinc-200"}`}>
            <div className="text-base font-semibold">{title}</div>
            <div className="text-xs text-zinc-500 max-md:hidden">{sub}</div>
          </button>
        ))}
      </nav>
      {tab === "subs" && <SubscriptionHub toast={toast} revision={revision} onOpenPc={() => setTab("pc")} />}
      {tab === "pc" && <ConnectPanel toast={toast} revision={revision} />}
      {tab === "adv" && <AdvancedSettings toast={toast} revision={revision} />}
    </div>
  );
}

function AdvancedSettings({ toast, revision }: { toast: Toast; revision: number }) {
  const [c, setC] = useState<AiConnection | null>(null);
  const load = useCallback(() => { api.aiConnection().then(setC).catch(() => setC(null)); }, []);
  useEffect(() => { load(); const t = window.setInterval(load, 15000); return () => window.clearInterval(t); }, [load, revision]);

  const setEngine = async (engine: string) => {
    try { await api.putWorker({ preferred_engine: engine }); load(); toast(engine ? `기본 구독을 ${ENGINE_SHORT[engine]} 로 정했습니다.` : "기본 구독을 자동 선택으로 바꿨습니다.", "ok"); }
    catch (e: any) { toast(e.message, "err"); }
  };
  const setEnabled = async (enabled: boolean) => {
    try { await api.putWorker({ enabled }); load(); toast(enabled ? "서버 구독을 켰습니다." : "서버 구독을 껐습니다.", "ok"); }
    catch (e: any) { toast(e.message, "err"); }
  };
  const expired = (c?.profiles ?? []).filter((p) => p.status === "expired");
  const [tab, setTab] = useState<"keys" | "hosted" | "mcp">("mcp");
  const TABS: [typeof tab, string, string][] = [
    ["mcp", "내 AI 앱에서 이지템 AX 쓰기", "Codex · Claude Code · Antigravity 에 연결 (MCP)"],
    ["keys", "내 API 키로 쓰기", "요금이 내 API 계정으로 청구"],
    ["hosted", "서버 구독 세부 설정", "기본 구독 · Gemini(기업 계정) · 이전 PC 워커"],
  ];

  return (
    <>
      <div className="grid grid-cols-1 border-y border-line md:grid-cols-3" role="tablist" aria-label="고급 설정">
        {TABS.map(([id, title, sub]) => (
          <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)}
            className={`touch border-b border-line px-5 py-3 text-left transition-colors md:border-b-0 md:border-r md:last:border-r-0 ${
              tab === id ? "bg-ink-850 shadow-[inset_0_-2px_0_#01B2BA]" : "hover:bg-ink-900"}`}>
            <div className={`text-sm font-semibold ${tab === id ? "text-zinc-100" : "text-zinc-300"}`}>{title}</div>
            <div className="text-xs text-zinc-400">{sub}</div>
          </button>
        ))}
      </div>
      {tab === "keys" && <PersonalKeys toast={toast} />}
      {tab === "mcp" && <McpConnect toast={toast} />}
      {tab === "hosted" && <>
      {expired.length > 0 && (
        <div className="flex items-start gap-2 border-b border-line bg-amber-950/40 px-6 py-3 text-sm text-amber-200">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          구독 로그인이 만료되었습니다. 일부 요청은 백업 키로 처리될 수 있습니다. 다시 연결해 주세요. ({expired.map((p) => ENGINE_SHORT[p.engine]).join(" · ")})
        </div>
      )}

      <section className="border-b border-line">
        <SectionHead icon={<Sparkles className="h-4 w-4 text-zinc-400" />} title="서버에서 내 구독 쓰기 · PC를 선택하지 않은 경우"
          desc="이전 방식입니다. 기본은 ‘구독 연결’ 탭에서 내 PC로 연결하는 것이고, PC를 쓸 수 없을 때만 서버에 ChatGPT를 로그인해 두세요. 로그인 정보는 팀원별로 따로 보관하고 [연결 해제]하면 바로 지웁니다. Claude 는 약관상 서버 로그인을 하지 않습니다." />
        <div className="grid grid-cols-1 border-b border-line md:grid-cols-2">
          {(c?.profiles ?? []).map((p) => <EngineCard key={p.engine} p={p} toast={toast} onChanged={load} />)}
          {!c && <div className="px-6 py-6 text-sm text-zinc-400">불러오는 중…</div>}
        </div>
        <div className="flex flex-wrap items-center gap-x-6 gap-y-3 px-6 py-4">
          <div className="flex items-center gap-2">
            <span className="text-xs text-zinc-400">기본 구독</span>
            <div className="flex rounded-sm border border-line p-0.5">
              <button className={`seg touch ${!c?.preferred_engine ? "seg-on" : ""}`} onClick={() => setEngine("")} title="요청한 모델과 같은 회사 구독을 먼저, 없으면 연결된 구독을 씁니다">자동</button>
              {(["codex", "gemini"] as HostedEngine[]).map((e) => (
                <button key={e} className={`seg touch ${c?.preferred_engine === e ? "seg-on" : ""}`} onClick={() => setEngine(e)}>{ENGINE_SHORT[e]}</button>
              ))}
            </div>
          </div>
          <label className="flex cursor-pointer items-center gap-2 text-sm text-zinc-300">
            <input type="checkbox" checked={!!c?.enabled} onChange={(e) => setEnabled(e.target.checked)} />서버 구독 사용
          </label>
          {c && c.active_label && <span className="text-xs text-emerald-400">사용 가능: {c.active_label} 구독</span>}
          {c && !c.server_enabled && <span className="text-xs text-amber-300">서버에서 호스팅 연결이 꺼져 있습니다 (HOSTED_CLI_ENABLED=false).</span>}
        </div>
      </section>
      <LegacyWorkerPanel toast={toast} />
      </>}
    </>
  );
}

/** 고급 · 로컬 폴더 브릿지용 PC 워커 (v0.85/v0.9 eztem-worker). 평소에는 접혀 있다. */
function LegacyWorkerPanel({ toast }: { toast: Toast }) {
  const [open, setOpen] = useState(false);
  const [w, setW] = useState<MyWorker | null>(null);
  const [fresh, setFresh] = useState<{ token: string; command: string } | null>(null);
  const [label, setLabel] = useState("");
  const load = useCallback(() => { api.myWorker().then(setW).catch(() => setW(null)); }, []);
  useEffect(() => { if (open) load(); }, [open, load]);
  const issue = async () => {
    try {
      const t = await api.issueWorkerToken(label.trim() || "내 PC");
      setFresh({ token: t.token, command: t.command }); setLabel("");
      toast("워커 연결 토큰을 발급했습니다. 지금 한 번만 보입니다 — 아래 명령을 복사해 두세요.", "ok");
      load();
    } catch (e: any) { toast(e.message, "err"); }
  };
  const online = !!w?.online;
  return (
    <details className="border-b border-line" onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary className="flex cursor-pointer items-center gap-2 px-6 py-3 text-sm text-zinc-300">
        <Cpu className="h-4 w-4 text-zinc-400" />고급 · 로컬 폴더 브릿지용 PC 워커 (선택)
        <span className="ml-auto text-xs text-zinc-400">대부분의 팀원은 필요 없습니다</span>
      </summary>
      {open && (
        <div className="space-y-4 border-t border-line px-6 py-5">
          <div className="text-xs leading-relaxed text-zinc-400">
            내 PC 의 C:\Easytem_MyWork 폴더 자료를 AI 에 넘겨야 할 때만 씁니다. 위의 브라우저 연결이 있으면 그쪽이 먼저 쓰입니다.
          </div>
          <div className={`flex items-center gap-2 text-sm ${online ? "text-emerald-400" : "text-zinc-400"}`}>
            <span className={`h-2 w-2 rounded-full ${online ? "bg-emerald-500" : "border border-zinc-500"}`} />
            {online ? `PC 워커 연결됨 (${w?.active_label || "-"})` : "PC 워커 꺼짐"}
          </div>
          <ol className="list-decimal space-y-2 pl-5 text-sm leading-relaxed text-zinc-200">
            <li>Codex 또는 Gemini CLI 를 내 PC 에 설치하고 로그인합니다.
              <ul className="mt-1 space-y-0.5 text-xs text-zinc-400">
                <li><span className="text-zinc-300">GPT (Codex)</span> · npm i -g @openai/codex → codex login</li>
                <li><span className="text-zinc-300">Gemini</span> · npm i -g @google/gemini-cli → gemini 실행 후 Google 계정 로그인</li>
              </ul>
            </li>
            <li>워커 파일을 내려받아 압축을 풉니다.
              <a className="btn-ghost ml-2 inline-flex py-1 text-xs" href="/api/me/worker/download"><Download className="h-3.5 w-3.5" />eztem-worker.zip</a></li>
            <li>그 폴더에서 PowerShell 을 열고 <span className="mono text-zinc-100">python -m pip install websockets</span> 를 한 번 실행합니다.</li>
            <li>아래에서 연결 토큰을 발급하고, 나온 1줄 명령을 PowerShell 에 붙여 넣습니다.</li>
          </ol>
          <div className="flex flex-wrap items-end gap-3">
            <label className="block w-64"><span className="label">토큰 이름 (어느 PC 용인지)</span>
              <input className="input" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="예: 사무실 데스크톱" /></label>
            <button className="btn-primary" onClick={issue}>연결 토큰 발급</button>
          </div>
          {fresh ? (
            <div className="space-y-1">
              <div className="text-xs text-amber-300">새 토큰 · 지금 한 번만 표시됩니다</div>
              <CopyLine text={fresh.command} label="실행 명령을" toast={toast} />
            </div>
          ) : w && <CopyLine text={w.command} label="실행 명령을" toast={toast} />}
          {w && w.tokens.length > 0 && (
            <div className="divide-y divide-line border border-line">
              {w.tokens.map((t) => (
                <div key={t.token_id} className="drow">
                  <span className="w-56 shrink-0 truncate text-zinc-100">{t.label}</span>
                  <span className="mono w-36 shrink-0 text-zinc-400">{t.token_hint}</span>
                  <span className="min-w-0 flex-1 text-xs text-zinc-400">발급 {fmtAgo(t.created_at)} · {t.last_used_at ? `마지막 사용 ${fmtAgo(t.last_used_at)}` : "아직 사용 안 함"}</span>
                  <button className="btn-danger shrink-0 px-2 py-0.5 text-xs"
                    onClick={async () => { try { await api.revokeToken(t.token_id); toast("토큰을 폐기했습니다.", "ok"); load(); } catch (e: any) { toast(e.message, "err"); } }}>폐기</button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </details>
  );
}

function ConnectPanel({ toast, revision }: { toast: Toast; revision: number }) {
  // 1.7.0: 모바일에서는 PC 해제 · 새 연결 코드 · 사용 PC 변경을 잠근다 (상태 확인만)
  const mobile = useIsMobile();
  const [setupOpen, setSetupOpen] = useState(false);
  const { data, error, refresh } = useConnectStatus(revision);
  const [busy, setBusy] = useState(false);
  const change = async (task: () => Promise<void>) => {
    setBusy(true);
    try { await task(); refresh(); }
    catch (e) { toast(e instanceof Error ? e.message : "다시 시도하세요.", "err"); }
    finally { setBusy(false); }
  };
  const jobTitle = (j: NonNullable<ConnectStatus["devices"][number]["job"]>) => {
    const who = j.provider === "claude" ? "Claude" : "GPT";
    if (j.kind === "login") return `${who} 로그인`;
    if (j.kind === "status") return `${who} 계정 확인`;
    if (j.check) return `${who} 응답 확인`;
    return who;
  };
  return (
    <section className="space-y-5 px-6 py-6 max-md:px-3 max-md:py-4">
      <div>
        <h2 className="text-2xl font-bold text-zinc-50">내 PC · RD-AX Connect{data ? <span className="ml-2 text-base font-normal text-zinc-400">v{data.version}</span> : null}</h2>
        <p className="mt-1 text-sm text-zinc-400">Claude 구독과 PC의 GPT(Codex)는 이 프로그램으로 씁니다. 요청마다 PC에서 실행과 결과 공유를 각각 승인하고, 창을 닫아도 트레이에서 연결을 유지합니다.</p>
      </div>
      {error && !navigator.onLine && <EmptyOffline />}
      {error && <p role="alert" className="text-sm text-amber-300">{error === SESSION_EXPIRED ? EXPIRED_KEEP_TEXT : `${error} (PC 연결은 서버에 그대로 유지됩니다)`} <button className="btn-ghost" onClick={refresh}>다시 확인</button></p>}
      {mobile && data && <p className="text-xs text-zinc-400">모바일에서는 실수로 연결이 끊기지 않도록 PC 등록 해제 · 새 연결 코드 · 사용 PC 변경을 잠갔습니다. 변경은 PC 화면에서 하세요.</p>}
      {!error && !data && <p className="text-sm text-zinc-400">등록된 PC 확인 중…</p>}
      {!mobile && data?.route && !data.devices.some(d => d.id === data.route) &&
        <button className="btn-ghost" onClick={() => change(async () => { await api.routeConnect(""); })}>등록이 만료된 PC 선택 해제</button>}

      {data && !mobile && (data.devices.length === 0 || setupOpen) && (
        <div className="rounded-lg border border-line-strong bg-ink-900 p-5">
          {data.devices.length === 0 && <div className="mb-4 max-w-[220px]"><GuideConnect size={220} /></div>}
          <PairSteps data={data} toast={toast} onChanged={refresh} />
          {data.reporting && <p className="mt-4 text-xs text-zinc-400">PC의 ‘AI 상태 확인 및 공유’에서 도구별 상태를 공유할 수 있습니다.</p>}
        </div>
      )}
      {data && data.devices.length === 0 && mobile && <p className="text-sm text-zinc-400">아직 등록된 PC가 없습니다. PC 연결은 회사 PC의 대시보드에서 진행하세요.</p>}
      {data && data.devices.length === 0 && !data.server && <div className="text-center"><EmptyAiDisconnected /></div>}

      {data && data.devices.length > 0 && <div className="space-y-3" aria-live="polite">
        <div className="flex items-center">
          <h3 className="text-lg font-semibold text-zinc-100">등록한 PC</h3>
          {!mobile && data.server && <button className="btn-ghost ml-auto text-sm" onClick={() => setSetupOpen(!setupOpen)}>
            {setupOpen ? "설치 안내 접기" : data.devices.some(d => d.version !== data.version) ? "Connect 설치 파일 · PC 추가" : "PC 추가"}</button>}
        </div>
        {data.devices.map(d => <div className="space-y-3 rounded-lg border border-line-strong bg-ink-900 p-4 text-sm" key={d.id}>
          <div className="flex flex-wrap items-center gap-3">
            <StatePill s={d.online ? "done" : "off"}>{d.online ? "켜짐" : "꺼짐"}</StatePill>
            <span className="break-all text-base font-semibold text-zinc-100">{d.hostname}</span>
            <span className="text-xs text-zinc-400">v{d.version} · 마지막 확인 {fmtAgo(new Date(d.seen * 1000).toISOString())} · {new Date(d.expires * 1000).toLocaleDateString("ko-KR")} 만료</span>
            {!mobile && <button className="btn-danger ml-auto" disabled={busy} onClick={() => {
              if (window.confirm(d.hostname + "의 등록을 해제할까요? 다시 연결하려면 새 코드가 필요합니다."))
                change(async () => { await api.forgetDevice(d.id); toast("PC 등록을 해제했습니다.", "ok"); });
            }}>등록 해제</button>}
          </div>
          {!data.codex_allowed && !data.claude_allowed && <p className="text-amber-300">관리자에게 개인 AI 사용 권한을 요청하세요.</p>}
          {d.version === data.version || data.route === d.id ?
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={data.route === d.id} disabled={mobile || busy || ((!d.online || (!data.codex_allowed && !data.claude_allowed)) && data.route !== d.id)}
                onChange={e => {
                  const enabled = e.target.checked;
                  if (!enabled && !window.confirm("PC 사용을 해제하면 기존 서버 설정에 따라 API 요금이 발생할 수 있습니다. 해제할까요?")) return;
                  change(async () => { await api.routeConnect(enabled ? d.id : ""); });
                }} />
              AX 텍스트 작업에 이 PC 사용
            </label> : <p className="text-amber-300">{olderThan(d.version, "0.9.1")
              ? "이 PC의 Connect는 자동 업데이트가 동작하지 않는 버전입니다. 이번 한 번만 위 ‘Connect 설치 파일’로 다시 설치하세요. 다음부터는 트레이 메뉴 ‘업데이트 확인’으로 자동 업데이트됩니다."
              : `PC 트레이 아이콘 메뉴에서 ‘업데이트 확인’을 누르면 v${data.version}으로 자동 업데이트됩니다.`}</p>}
          {data.route === d.id && <p className="text-xs text-zinc-400">요청마다 PC에서 ‘AI 요청 확인’을 누르세요. 연결이 끊겨도 API로 자동 전환하지 않습니다.</p>}
          {d.job ? <div className="space-y-2 rounded-md border border-line p-3">
            <p className="inline-flex items-center gap-2 text-sky-300"><ProviderMark provider={d.job.provider} size={16} />{jobTitle(d.job)} · {d.job.check && d.job.state === "complete" ? "PC에서 답변을 받았습니다." : (d.job.kind === "login" || d.job.kind === "status") && d.job.state === "complete" ? "PC에서 계정을 보고했습니다." : jobLabel[d.job.state]}</p>
            {!d.job.kind || d.job.kind === "ask" || d.job.kind === "check" ? <p className="whitespace-pre-wrap break-words">{d.job.prompt}</p> : null}
            {d.job.answer && <div className="whitespace-pre-wrap break-words border-t border-line pt-3">{d.job.answer}</div>}
            {d.job.state !== "running" && (!d.job.ax || d.job.state === "pending") && <button className="btn-ghost" disabled={busy}
              onClick={() => change(async () => { await api.clearConnect(d.id, d.job!.id); })}>
              {d.job.state === "pending" ? "요청 취소" : "기록 지우기"}</button>}
          </div> : !mobile && d.online && d.version === data.version && (data.codex_allowed || data.claude_allowed) &&
            <details>
              <summary className="cursor-pointer text-xs text-zinc-400">직접 질문해 보기</summary>
              <form className="mt-3 space-y-2" onSubmit={event => {
                event.preventDefault();
                const form = event.currentTarget;
                const prompt = String(new FormData(form).get("prompt")).trim();
                const provider = (event.nativeEvent as SubmitEvent).submitter?.getAttribute("value");
                if (prompt && provider) change(async () => { await api.askConnect(d.id, prompt, provider); form.reset(); });
              }}>
                <textarea required maxLength={1000} name="prompt" aria-label={d.hostname + "에 보낼 질문"}
                  className="w-full rounded-lg border border-line bg-transparent p-3" defaultValue="2 W로 3시간 사용하면 몇 Wh인가요?" />
                <p className="text-xs text-zinc-400">사용량이 차감될 수 있습니다. PC에서 5분 안에 승인하세요.</p>
                {data.codex_allowed && <button disabled={busy} value="codex" className="btn-primary"><ProviderMark provider="gpt" size={16} />GPT에 질문</button>}
                {data.claude_allowed && <button disabled={busy} value="claude" className="btn-ghost ml-2"><ProviderMark provider="claude" size={16} />Claude에 질문</button>}
              </form>
            </details>}
        </div>)}
      </div>}
    </section>
  );
}

const jobLabel: Record<string, string> = {
  pending: "승인 대기 · PC에서 Connect의 ‘AI 요청 확인’을 누르세요.",
  running: "실행 또는 결과 공유 검토 중 · 중복 요청하지 마세요.",
  decline: "PC에서 실행을 거절했습니다.",
  withheld: "PC에서 결과를 공유하지 않았습니다.",
  quota: "GPT 한도 도달 · Claude 사용 권한을 확인하세요.",
  failed: "PC에서 실행 실패 · 로그인과 사용 한도를 확인하세요.",
  complete: "PC에서 공유한 답변",
};

function olderThan(version: string, than: string) {
  const a = version.split(".").map(Number), b = than.split(".").map(Number);
  for (let i = 0; i < 3; i++) if ((a[i] || 0) !== (b[i] || 0)) return (a[i] || 0) < (b[i] || 0);
  return false;
}

/** Connect 설치 + 1회용 연결 코드. 「내 PC」 탭과 Claude 연결 카드가 함께 쓴다. */
function PairSteps({ data, toast, onChanged }: { data: ConnectStatus; toast: Toast; onChanged: () => void }) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (!data.pending) setCode(""); }, [data.pending]);
  const run = async (task: () => Promise<void>) => {
    setBusy(true);
    try { await task(); onChanged(); } catch (e) { toast(e instanceof Error ? e.message : "다시 시도하세요.", "err"); } finally { setBusy(false); }
  };
  if (!data.server) return <p className="text-sm text-amber-300">관리자에게 HTTPS 연결 주소 설정을 요청하세요.</p>;
  return (
    <ol className="space-y-4 text-sm">
      <li className="space-y-2">
        <div className="font-semibold text-zinc-100">1. 이 PC에 RD-AX Connect 설치 <span className="font-normal text-zinc-400">(한 번만)</span></div>
        <div className="flex flex-wrap items-center gap-3">
          <a className="btn-ghost touch" href={data.setup ? "/api/me/connect/setup" : "/api/me/connect/download"}><Download className="h-4 w-4" />{data.setup ? "Windows 설치 파일" : "Windows 설치 ZIP"}</a>
          <span className="text-xs text-zinc-400">{data.setup ? "내려받은 파일을 실행하세요." : "압축을 풀고 Install.cmd를 실행하세요."} 이미 설치했다면 2번으로.</span>
        </div>
        {data.server !== "https://mcp.ziaco.dev" && <details className="max-w-lg text-xs text-zinc-400">
          <summary className="cursor-pointer">연결 서버 주소 (앱에 비어 있을 때만)</summary>
          <div className="mt-2"><CopyLine text={data.server} label="서버 주소를" toast={toast} /></div>
        </details>}
      </li>
      <li className="space-y-2">
        <div className="font-semibold text-zinc-100">2. 연결 코드를 앱에 붙여 넣고 ‘이 PC 연결’</div>
        <div className="flex flex-wrap items-center gap-3">
          <button className="btn-primary touch" disabled={busy} onClick={() => run(async () => setCode((await api.pairDevice()).code))}>
            {data.pending || code ? "새 코드 발급" : "연결 코드 발급"}</button>
          {(data.pending || code) && <button className="btn-ghost touch" disabled={busy} onClick={() => run(async () => { await api.cancelPair(); setCode(""); })}>코드 취소</button>}
        </div>
        {code && <div className="max-w-lg space-y-1">
          <CopyLine key={code} text={code} label="연결 코드를" toast={toast} big />
          <p className="text-xs text-amber-300">5분 동안 한 번만 쓸 수 있습니다. 다른 사람에게 보여 주지 마세요.</p>
        </div>}
      </li>
    </ol>
  );
}

const PLAN_LABEL: Record<string, string> = {
  max: "Max", pro: "Pro", plus: "Plus", team: "Team", enterprise: "Enterprise", free: "Free", business: "Business",
};
const planText = (brand: string, plan?: string) => (plan ? `${brand} ${PLAN_LABEL[plan] ?? plan}` : "");

/** 사용 모델 · 노력 정도. 바꾸는 즉시 저장하고 다음 요청부터 적용된다. */
function ModelPicker({ provider, pc, toast, onSaved }: { provider: "codex" | "claude"; pc: ConnectStatus | null; toast: Toast; onSaved: () => void }) {
  const opts = pc?.model_options;
  const cur = pc?.models?.[provider] ?? { model: "", effort: "" };
  const [saving, setSaving] = useState(false);
  if (!opts) return null;
  const save = async (model: string, effort: string) => {
    setSaving(true);
    try { await api.setConnectModel(provider, model, effort); toast("다음 요청부터 적용합니다.", "ok"); onSaved(); }
    catch (e: any) { toast(e.message, "err"); } finally { setSaving(false); }
  };
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      <label className="block"><span className="label">사용 모델</span>
        <select className="input touch" disabled={saving} value={cur.model} onChange={(e) => save(e.target.value, cur.effort)}>
          {opts.models[provider].map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
        </select></label>
      <label className="block"><span className="label">노력 정도 <span className="font-normal text-zinc-500">(높을수록 꼼꼼 · 느림 · 사용량 많음)</span></span>
        <select className="input touch" disabled={saving} value={cur.effort} onChange={(e) => save(cur.model, e.target.value)}>
          {opts.efforts[provider].map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
        </select></label>
    </div>
  );
}

type Pill = "done" | "busy" | "warn" | "off";
function StatePill({ s, children }: { s: Pill; children: ReactNode }) {
  const cls = {
    done: "border-emerald-500/50 bg-emerald-500/10 text-emerald-300",
    busy: "border-sky-400/40 bg-sky-400/10 text-sky-300",
    warn: "border-amber-400/40 bg-amber-400/10 text-amber-300",
    off: "border-line-strong text-zinc-400",
  }[s];
  const shape = { done: "ok", busy: "run", warn: "warn", off: "idle" }[s] as "ok" | "run" | "warn" | "idle";
  return <span className={`inline-flex shrink-0 items-center gap-1.5 rounded-full border px-3 py-1 text-sm font-medium ${cls}`}><StatusMark shape={shape} live={s === "busy"} />{children}</span>;
}

/** 연결 완료 후 계정 정보 표. 값이 없으면 줄을 숨긴다. */
function AccountInfo({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[5.5rem_1fr] gap-x-4 gap-y-2 rounded-md border border-emerald-500/25 bg-emerald-500/[0.04] p-4 text-sm">
      {rows.filter(([, v]) => v).map(([k, v]) => <Fragment key={k}><dt className="text-zinc-400">{k}</dt><dd className="min-w-0 break-all text-zinc-100">{v}</dd></Fragment>)}
    </dl>
  );
}

function CardShell({ provider, title, sub, pill, children, foot }: {
  provider: "gpt" | "claude"; title: string; sub: string; pill: ReactNode; children: ReactNode; foot?: ReactNode;
}) {
  return (
    <article className="flex min-w-0 flex-col rounded-lg border border-line-strong bg-ink-900" aria-label={title}>
      <header className="flex items-center gap-4 border-b border-line px-5 py-4">
        <ProviderMark provider={provider} size={36} />
        <div className="min-w-0 flex-1">
          <h3 className="text-xl font-bold text-zinc-50">{title}</h3>
          <div className="text-sm text-zinc-400">{sub}</div>
        </div>
        {pill}
      </header>
      <div className="flex-1 space-y-4 px-5 py-5">{children}</div>
      {foot && <footer className="flex flex-wrap items-center gap-2 border-t border-line px-5 py-3">{foot}</footer>}
    </article>
  );
}

function SectionLabel({ children }: { children: ReactNode }) {
  return <div className="text-xs font-semibold uppercase tracking-wide text-zinc-500">{children}</div>;
}

const INSTALL: Record<"codex" | "claude", string> = {
  codex: "npm i -g @openai/codex",
  claude: "irm https://claude.ai/install.ps1 | iex",
};
const PROVIDER = {
  codex: { brand: "GPT", mark: "gpt" as const, plan: "ChatGPT", cli: "Codex", sub: "ChatGPT 구독 · 내 PC의 Codex",
    how: "버튼을 누르면 여기에 OpenAI 로그인 페이지와 1회용 코드가 나옵니다. 페이지에서 로그인하고 코드를 넣으면 끝납니다.",
    need: "ChatGPT 계정 보안 설정에서 ‘Codex 기기 코드 로그인’이 켜져 있어야 합니다." },
  claude: { brand: "Claude", mark: "claude" as const, plan: "Claude", cli: "Claude Code", sub: "Claude Pro · Max 구독 · 내 PC의 Claude Code",
    how: "버튼을 누르면 여기에 Claude 로그인 페이지가 나옵니다. 로그인 후 화면에 나온 코드를 붙여 넣으면 끝납니다.",
    need: "Claude Pro · Max 구독 계정이 필요합니다." },
};
type Device = ConnectStatus["devices"][number];
type DeviceJob = NonNullable<Device["job"]>;
const Num = ({ n }: { n: number }) => <span className="mono mr-2 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-line-strong text-xs text-zinc-300">{n}</span>;
const ago = (sec: number) => fmtAgo(new Date(sec * 1000).toISOString());

/** Platform 1.10.0: 단계 머리글. 완료 · 진행 · 잠김을 숫자 원 색으로 구분한다. */
function StepHead({ n, title, desc, state }: { n: number; title: string; desc: string; state: "done" | "now" | "locked" }) {
  const ring = state === "done" ? "border-emerald-500/60 bg-emerald-500/10 text-emerald-300"
    : state === "now" ? "border-brand bg-brand/10 text-zinc-50" : "border-line-strong text-zinc-500";
  return (
    <div className="flex items-start gap-3">
      <span className={`mono inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full border text-sm font-semibold ${ring}`}>
        {state === "done" ? <Check className="h-4 w-4" /> : n}</span>
      <div className="min-w-0">
        <h3 className={`text-lg font-semibold ${state === "locked" ? "text-zinc-400" : "text-zinc-50"}`}>{title}</h3>
        <p className="text-sm text-zinc-400">{desc}</p>
      </div>
    </div>
  );
}

/** 1단계: 내 PC(RD-AX Connect). 이 단계가 끝나야 GPT · Claude 연결이 열린다. */
function PcStep({ pc, error, device, toast, reload, onOpenPc }: {
  pc: ConnectStatus | null; error: string; device?: Device; toast: Toast; reload: () => void; onOpenPc: () => void;
}) {
  const mobile = useIsMobile();
  const devices = pc?.devices ?? [];
  const older = devices.find((d) => pc && olderThan(d.version, pc.version));
  const offline = devices.find((d) => pc && d.version === pc.version && !d.online);
  const [busy, setBusy] = useState(false);
  const setRoute = async (id: string) => {
    if (!id && !window.confirm("이 PC를 AX 작업에 쓰지 않을까요? GPT · Claude 모두 멈추고, PC의 로그인은 그대로 남습니다.")) return;
    setBusy(true);
    try { await api.routeConnect(id); reload(); } catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };
  let body: ReactNode;
  if (!pc) body = <p className="text-sm text-zinc-400">{error ? (error === SESSION_EXPIRED ? EXPIRED_KEEP_TEXT : error) : "불러오는 중…"}</p>;
  else if (device) body = <div className="flex flex-wrap items-center gap-3">
    <StatePill s="done">연결 완료</StatePill>
    <span className="text-base font-semibold text-zinc-100">{device.hostname}</span>
    <span className="text-sm text-zinc-400">RD-AX Connect v{device.version} · 켜짐 · 마지막 확인 {ago(device.seen)}</span>
    <div className="ml-auto flex items-center gap-2">
      {pc.route === device.id
        ? <button className="btn-ghost touch text-sm" disabled={busy || mobile} onClick={() => setRoute("")}>AX 작업에 사용 중지</button>
        : null}
      <button className="text-sm text-zinc-400 underline-offset-2 hover:text-zinc-200 hover:underline" onClick={onOpenPc}>PC 관리</button>
    </div>
  </div>;
  else if (older) body = <div className="space-y-3 text-sm">
    <p className="text-amber-300">{older.hostname}의 RD-AX Connect가 v{older.version}입니다. v{pc.version}으로 올려야 구독을 연결할 수 있습니다.</p>
    {olderThan(older.version, "0.9.1")
      ? <ol className="list-decimal space-y-1 pl-5 text-zinc-300">
          <li>PC 작업 표시줄의 RD-AX Connect 아이콘을 오른쪽 클릭 → 종료</li>
          <li><a className="text-brand underline" href={pc.setup ? "/api/me/connect/setup" : "/api/me/connect/download"}>Connect 설치 파일 받기</a> → {pc.setup ? "실행" : "압축 풀고 Install.cmd 실행"}</li>
          <li>이번 한 번만 이렇게 설치하면 다음부터는 트레이의 ‘업데이트 확인’으로 올라갑니다.</li>
        </ol>
      : <p className="text-zinc-300">PC 작업 표시줄의 RD-AX Connect 아이콘을 오른쪽 클릭 → ‘업데이트 확인’을 누르세요. 결과가 알림으로 뜹니다.</p>}
  </div>;
  else if (offline) body = <p className="text-sm text-amber-300">{offline.hostname}의 RD-AX Connect가 꺼져 있습니다(마지막 확인 {ago(offline.seen)}). PC에서 시작 메뉴 → RD-AX Connect를 실행하세요.</p>;
  else body = mobile ? <p className="text-sm text-zinc-400">PC 연결은 회사 PC의 대시보드에서 진행하세요.</p>
    : <div className="flex flex-wrap items-start gap-6"><div className="w-[160px] shrink-0 max-md:hidden"><GuideConnect size={160} /></div>
        <div className="min-w-0 flex-1"><PairSteps data={pc} toast={toast} onChanged={reload} /></div></div>;
  return (
    <section className="space-y-4 rounded-lg border border-line-strong bg-ink-900 p-5" aria-label="1단계 내 PC 연결">
      <StepHead n={1} state={device ? "done" : "now"} title="내 PC 연결"
        desc="GPT · Claude 로그인은 내 PC의 공식 프로그램이 합니다. RD-AX Connect를 한 번 설치하고 이 PC를 연결하세요." />
      <div className="pl-11 max-md:pl-0">{body}</div>
    </section>
  );
}

/** Platform 1.10.0: GPT · Claude 같은 카드. 내 PC가 연결돼야 열리고, 로그인 → 계정 · 요금제 → 응답 확인(자동) 순서. */
function PcAiCard({ provider, pc, device, toast, reload }: {
  provider: "codex" | "claude"; pc: ConnectStatus | null; device?: Device; toast: Toast; reload: () => void;
}) {
  const P = PROVIDER[provider];
  const mobile = useIsMobile();
  const [busy, setBusy] = useState("");
  const wantRoute = useRef(false);
  const acct = pc?.accounts?.[provider];
  const allowed = provider === "codex" ? pc?.codex_allowed : pc?.claude_allowed;
  const locked = !device;
  const mine = device?.job && device.job.provider === provider ? device.job : null;
  const job = mine && (mine.kind === "login" || mine.kind === "status") ? mine : null;
  const checking = mine && (mine.kind === "check" || mine.check) && ["pending", "running"].includes(mine.state) ? mine : null;
  const loggedIn = !!device && !!acct?.logged_in && acct.device === device.id;
  const on = loggedIn && pc?.route === device!.id;
  const waiting = !!job && job.kind === "login" && ["pending", "running"].includes(job.state);
  const otherBusy = !!device?.job && ["pending", "running"].includes(device.job.state) && !mine;
  const lastCheck = pc?.checks?.[provider];

  // 로그인이 확인되면 그 PC를 AX 작업용으로 지정 (사용자가 연결을 누른 경우만). 응답 확인은 서버가 바로 이어 붙인다.
  useEffect(() => {
    if (wantRoute.current && device && loggedIn && pc?.route !== device.id) {
      wantRoute.current = false;
      api.routeConnect(device.id).then(reload).catch((e) => toast(e.message, "err"));
    }
  }, [loggedIn, device?.id, pc?.route]);

  const act = async (kind: string, task: () => Promise<unknown>, msg?: string) => {
    setBusy(kind);
    try { await task(); if (msg) toast(msg, "info"); reload(); } catch (e: any) { toast(e.message, "err"); } finally { setBusy(""); }
  };
  const connect = () => device && act("login", async () => {
    wantRoute.current = true;
    if (loggedIn) {
      wantRoute.current = false;
      if (pc?.route !== device.id) await api.routeConnect(device.id);
      await api.checkConnect(device.id, provider);
      return;
    }
    await api.connectAccount(device.id, provider, "login");
  }, loggedIn ? `${P.brand} 응답을 확인합니다.` : `${P.brand} 로그인을 준비합니다. 잠시만 기다리세요.`);
  const check = () => device && act("check", () => api.checkConnect(device.id, provider), `${P.brand} 응답을 확인합니다.`);
  const refreshAcct = () => device && act("status", () => api.connectAccount(device.id, provider, "status"), `PC에서 ${P.brand} 계정을 다시 읽습니다.`);

  const pill = locked ? <StatePill s="off">PC 연결 필요</StatePill>
    : waiting ? <StatePill s="busy">로그인 중</StatePill>
    : checking ? <StatePill s="busy">응답 확인 중</StatePill>
    : on && lastCheck && !lastCheck.ok ? <StatePill s="warn">응답 실패</StatePill>
    : on ? <StatePill s="done">연결 완료</StatePill>
    : loggedIn ? <StatePill s="warn">사용 꺼짐</StatePill> : <StatePill s="off">미연결</StatePill>;

  let body: ReactNode;
  if (locked) body = <>
    <p className="text-sm leading-relaxed text-zinc-400">1단계에서 내 PC를 먼저 연결하면 열립니다.</p>
    <button className="btn-primary touch w-full justify-center py-2.5 text-base opacity-50 sm:w-auto" disabled>
      <ProviderMark provider={P.mark} size={18} />{P.brand} 연결</button>
  </>;
  else if (allowed === false) body = <p className="text-sm text-amber-300">관리자가 {P.brand} 개인 구독 사용을 제한했습니다. 관리자에게 요청하세요.</p>;
  else if (waiting) body = provider === "claude"
    ? <ClaudeCodeSteps device={device!} job={job!} toast={toast} reload={reload} onCancel={() => act("cancel", () => api.clearConnect(device!.id, job!.id))} />
    : <GptDeviceSteps device={device!} job={job!} toast={toast} onCancel={() => act("cancel", () => api.clearConnect(device!.id, job!.id))} />;
  else if (loggedIn) body = <>
    <SectionLabel>계정</SectionLabel>
    <AccountInfo rows={[
      ["계정", acct!.account ? <span className="mono">{acct!.account}</span> : `${P.cli} 로그인 확인됨`],
      ["요금제", planText(P.plan, acct!.plan) || "확인 안 됨"],
      ["연결 위치", `내 PC · ${acct!.hostname}`],
      ["최근 확인", ago(acct!.checked_at)],
      ["응답 확인", checking ? <span className="inline-flex items-center gap-2 text-sky-300"><Loader2 className="h-4 w-4 animate-spin" />확인 중… (최대 2분)</span>
        : lastCheck ? (lastCheck.ok ? <span className="text-emerald-300">답변 받음 · {ago(lastCheck.checked_at)}{lastCheck.latency_ms ? ` · ${(lastCheck.latency_ms / 1000).toFixed(1)}초` : ""}</span>
          : <span className="text-[#E94F45]">{lastCheck.detail} · {ago(lastCheck.checked_at)}</span>) : "아직 안 함"],
    ]} />
    {!on && <div className="flex flex-wrap items-center gap-3 rounded-md border border-amber-400/30 px-4 py-3 text-sm text-amber-200">
      PC에 로그인되어 있지만 AX 작업에 아직 쓰지 않습니다.
      <button className="btn-primary touch ml-auto" disabled={!!busy || mobile || otherBusy} onClick={connect}>이 PC로 {P.brand} 사용</button></div>}
    <SectionLabel>사용 설정</SectionLabel>
    <ModelPicker provider={provider} pc={pc} toast={toast} onSaved={reload} />
  </>;
  else body = <>
    <p className="text-sm leading-relaxed text-zinc-300">{P.how}</p>
    {acct && !acct.installed ? <div className="space-y-2 text-sm">
      <p className="text-amber-300">이 PC에 {P.cli}가 없습니다. PowerShell에 아래 한 줄을 붙여 넣어 설치한 뒤 다시 누르세요.{provider === "codex" ? " (Node.js가 필요합니다)" : ""}</p>
      <CopyLine text={INSTALL[provider]} label="설치 명령을" toast={toast} />
    </div> : job && job.state !== "complete" && <p className="text-sm text-amber-300">{job.state === "decline" ? "PC에서 로그인을 취소했습니다." : "로그인을 마치지 못했습니다."} 다시 눌러 주세요.</p>}
    {job?.state === "complete" && acct?.installed && !acct.logged_in && <p className="text-sm text-amber-300">로그인이 확인되지 않았습니다. 다시 눌러 주세요.</p>}
    <button className="btn-primary touch w-full justify-center py-2.5 text-base sm:w-auto" disabled={!!busy || mobile || otherBusy} onClick={connect}
      title={mobile ? "PC 화면에서 연결하세요." : otherBusy ? "PC에서 처리 중인 요청이 끝난 뒤 누르세요." : undefined}>
      {busy === "login" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ProviderMark provider={P.mark} size={18} />}{P.brand} 연결</button>
    <p className="text-xs leading-relaxed text-zinc-400">{P.need} 로그인은 내 PC의 공식 {P.cli}가 하고 비밀번호 · 토큰은 이지템 AX 서버에 저장되지 않습니다. 연결되면 응답 확인을 자동으로 한 번 합니다.</p>
  </>;

  return (
    <CardShell provider={P.mark} title={`${P.brand} 연결`} sub={P.sub} pill={pill}
      foot={!locked && allowed !== false && loggedIn && !waiting ? <>
        <button className="btn-ghost touch text-sm" disabled={!!busy || mobile || !!device?.job && ["pending", "running"].includes(device.job.state)} onClick={check}
          title="짧은 질문 1회로 실제 답변을 확인합니다(사용량 소량)">{busy === "check" ? <Loader2 className="h-4 w-4 animate-spin" /> : null}응답 다시 확인</button>
        <button className="btn-ghost touch text-sm" disabled={!!busy || !!device?.job && ["pending", "running"].includes(device.job.state)} onClick={refreshAcct}>
          {busy === "status" ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}계정 다시 읽기</button>
      </> : undefined}>
      <div className={locked ? "opacity-60" : undefined}>{body}</div>
    </CardShell>
  );
}

/** GPT 로그인 — PC의 공식 `codex login --device-auth` 가 출력한 OpenAI 주소와 1회용 코드. 입력은 OpenAI 페이지에서 한다. */
function GptDeviceSteps({ device, job, toast, onCancel }: { device: Device; job: DeviceJob; toast: Toast; onCancel: () => void }) {
  return (
    <div className="space-y-3 rounded-md border border-line-strong bg-ink-950 p-4">
      {!job.login_url || !job.device_code ? (
        <div className="flex items-center gap-2 text-sm text-zinc-300"><Loader2 className="h-4 w-4 animate-spin" />{device.hostname}에서 OpenAI 로그인 코드를 준비하는 중…</div>
      ) : (
        <>
          <div className="flex items-center text-sm text-zinc-100"><Num n={1} />OpenAI 로그인 페이지를 열고 내 ChatGPT 계정으로 로그인하세요</div>
          <a className="btn-primary touch inline-flex" href={job.login_url} target="_blank" rel="noopener noreferrer">
            <ExternalLink className="h-4 w-4" />OpenAI 로그인 페이지 열기</a>
          <div className="flex items-center text-sm text-zinc-100"><Num n={2} />페이지에 이 코드를 입력하세요</div>
          <div className="max-w-sm"><CopyLine text={job.device_code} label="로그인 코드를" toast={toast} big /></div>
          <div className="flex items-center text-sm text-zinc-300"><Num n={3} /><Loader2 className="mr-2 h-4 w-4 animate-spin" />입력을 마치면 계정이 표시되고 응답 확인까지 자동으로 이어집니다.</div>
        </>
      )}
      <div className="flex items-center gap-2 border-t border-line pt-3 text-xs text-zinc-400">
        <span>코드는 15분 동안 한 번만 쓸 수 있습니다. 다른 사람에게 보여 주지 마세요.</span>
        <button className="btn-ghost touch ml-auto px-2 py-1 text-xs" onClick={onCancel}>취소</button>
      </div>
    </div>
  );
}

/** Platform 1.9.1: Claude 로그인 ①②③. 주소는 PC의 공식 `claude auth login` 이 출력한 것,
 *  붙여 넣은 코드는 서버 메모리를 거쳐 그 CLI 의 입력으로만 들어간다(저장 · 기록 없음). */
function ClaudeCodeSteps({ device, job, toast, reload, onCancel }: {
  device: Device; job: DeviceJob; toast: Toast; reload: () => void; onCancel: () => void;
}) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    if (!code.trim()) return;
    setBusy(true);
    try { await api.claudeLoginCode(device.id, job.id, code.trim()); setCode(""); toast("코드를 PC로 보냈습니다. 확인 중입니다.", "info"); reload(); }
    catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };
  return (
    <div className="space-y-3 rounded-md border border-line-strong bg-ink-950 p-4">
      {!job.login_url ? (
        <div className="flex items-center gap-2 text-sm text-zinc-300"><Loader2 className="h-4 w-4 animate-spin" />{device.hostname}에서 Claude 로그인 주소를 준비하는 중…</div>
      ) : job.code_sent ? (
        <div className="flex items-center gap-2 text-sm text-zinc-200"><Loader2 className="h-4 w-4 animate-spin" />로그인 확인 중… 끝나면 계정이 표시되고 응답 확인까지 자동으로 이어집니다.</div>
      ) : (
        <>
          <div className="flex items-center text-sm text-zinc-100"><Num n={1} />Claude 로그인 페이지를 열고 내 Claude 계정으로 로그인하세요</div>
          <a className="btn-primary touch inline-flex" href={job.login_url} target="_blank" rel="noopener noreferrer">
            <ExternalLink className="h-4 w-4" />Claude 로그인 페이지 열기</a>
          <div className="flex items-center text-sm text-zinc-100"><Num n={2} />[Authorize] 후 화면에 나온 코드를 복사해 붙여 넣으세요</div>
          <input className="input mono" autoComplete="off" spellCheck={false} value={code} onChange={(e) => setCode(e.target.value)}
            placeholder="claude.ai 에 표시된 인증 코드" onKeyDown={(e) => { if (e.key === "Enter") submit(); }} aria-label="Claude 인증 코드" />
          <div className="flex items-center gap-2">
            <Num n={3} />
            <button className="btn-primary touch" disabled={!code.trim() || busy} onClick={submit}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}연결 완료</button>
          </div>
        </>
      )}
      <div className="flex items-center gap-2 border-t border-line pt-3 text-xs text-zinc-400">
        <span>코드는 한 번만 쓰이고 저장되지 않습니다.</span>
        <button className="btn-ghost touch ml-auto px-2 py-1 text-xs" onClick={onCancel} disabled={job.state === "running" && !!job.code_sent}>취소</button>
      </div>
    </div>
  );
}

/** Platform 1.10.0: 「구독 연결」 탭 — ① 내 PC 연결 → ② GPT · Claude 를 같은 방식으로 연결 (PC 전에는 잠김). */
function SubscriptionHub({ toast, revision, onOpenPc }: { toast: Toast; revision: number; onOpenPc: () => void }) {
  const { data: pc, error, refresh } = useConnectStatus(revision);
  const ready = (pc?.devices ?? []).filter((d) => d.version === pc?.version && d.online);
  const device = ready.find((d) => d.id === pc?.route) ?? ready.find((d) => d.id === pc?.accounts?.claude?.device || d.id === pc?.accounts?.codex?.device) ?? ready[0];
  const anyOn = !!device && pc?.route === device.id && (["codex", "claude"] as const).some((p) => pc?.accounts?.[p]?.logged_in && pc.accounts[p]!.device === device.id);
  return (
    <section className="space-y-5 px-6 py-6 max-md:px-3 max-md:py-4" aria-labelledby="sub-hub">
      <div>
        <h2 id="sub-hub" className="text-2xl font-bold text-zinc-50">내 AI 구독 연결</h2>
        <p className="mt-1 text-sm text-zinc-400">① 내 PC를 연결하고 ② GPT · Claude 구독을 같은 방법으로 연결하면, 내 요청은 팀 API 키 대신 내 구독으로 처리됩니다.</p>
      </div>
      <PcStep pc={pc} error={error} device={device} toast={toast} reload={refresh} onOpenPc={onOpenPc} />
      <section className="space-y-4 rounded-lg border border-line-strong bg-ink-900/60 p-5" aria-label="2단계 구독 연결">
        <StepHead n={2} state={!device ? "locked" : anyOn ? "done" : "now"} title="GPT · Claude 구독 연결"
          desc={device ? "쓰는 구독만 연결하면 됩니다. 연결이 끝나면 짧은 응답 확인이 자동으로 이어집니다." : "1단계를 마치면 열립니다."} />
        <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
          <PcAiCard provider="codex" pc={pc} device={device} toast={toast} reload={refresh} />
          <PcAiCard provider="claude" pc={pc} device={device} toast={toast} reload={refresh} />
        </div>
      </section>
      <div className="rounded-md border border-line bg-ink-900 px-4 py-3 text-sm leading-relaxed text-zinc-400">
        <b className="text-zinc-300">어느 구독이 먼저 쓰이나요?</b> 둘 다 연결하면 GPT가 먼저 처리하고, GPT 사용 한도에 닿으면 Claude가 이어서 처리합니다. PC가 꺼져 있으면 작업은 멈추고 팀 API로 몰래 넘기지 않습니다.
        이전 방식인 ‘서버에 ChatGPT 로그인’은 고급 설정 → 서버 구독 세부 설정에 있습니다.
      </div>
    </section>
  );
}

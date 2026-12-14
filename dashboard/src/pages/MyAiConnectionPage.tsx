import { EmptyAiDisconnected, EmptyOffline } from "../components/EmptyArt";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { AlertTriangle, Check, ClipboardCopy, Cpu, Download, ExternalLink, Loader2, RefreshCw, Sparkles } from "lucide-react";
import { api, fmtAgo, type AiAuthSession, type AiConnection, type ConnectCheck, type ConnectStatus, type CliProfile, type HostedEngine, type MyWorker } from "../api/client";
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

function EngineCard({ p, toast, onChanged }: { p: CliProfile; toast: Toast; onChanged: () => void }) {
  const [sess, setSess] = useState<AiAuthSession | null>(null);
  const [busy, setBusy] = useState("");
  const [code, setCode] = useState("");
  const timer = useRef<number | null>(null);
  const engine = p.engine;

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

  const live = sess && ACTIVE.includes(sess.status);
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

      {connected && !live && (
        <div className="mt-3 space-y-2">
          <div className="text-sm text-zinc-300">
            {p.account_hint && <span className="mono mr-2 text-zinc-200">{p.account_hint}</span>}
            최근 확인 {p.last_verified_at ? fmtAgo(p.last_verified_at) : "-"}{p.last_used_at ? ` · 마지막 사용 ${fmtAgo(p.last_used_at)}` : ""}
          </div>
          <div className="flex flex-wrap gap-2">
            <button className="btn-ghost touch" disabled={p.allowed === false || !!busy} onClick={test}>{busy === "test" ? <Loader2 className="h-4 w-4 animate-spin" /> : null}연결 테스트</button>
            <button className="btn-danger touch" disabled={!!busy} onClick={disconnect}>연결 해제</button>
          </div>
        </div>
      )}

      {!connected && !live && (
        <div className="mt-3 space-y-2">
          {p.status === "expired" && <div className="text-xs text-amber-300">구독 로그인이 만료되었습니다. 다시 연결해 주세요.</div>}
          {p.last_error && p.status !== "connected" && <div className="text-xs text-zinc-400" title={p.last_error}>최근 오류: {p.last_error.slice(0, 120)}</div>}
          <button className="btn-primary touch" disabled={p.allowed === false || !p.installed || !!busy} onClick={start}>
            {busy === "start" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ExternalLink className="h-4 w-4" />}브라우저로 연결
          </button>
          {!p.installed && <div className="text-xs text-zinc-400">서버 PC 에 {engine} CLI 가 아직 없습니다. 관리자에게 설치를 요청하세요.</div>}
          {(p.status === "expired") && p.installed && (
            <button className="btn-danger touch ml-2" disabled={!!busy} onClick={disconnect}>로그인 정보 삭제</button>
          )}
        </div>
      )}

      {live && sess && (
        <div className="mt-3 space-y-3 border border-line bg-ink-900 p-3">
          {sess.flow === "device_poll" ? (
            <>
              <div className="text-sm text-zinc-200"><span className="mono mr-1 text-zinc-400">①</span>1회용 코드를 복사하세요</div>
              {sess.user_code ? <CopyLine text={sess.user_code} label="1회용 코드를" toast={toast} big />
                : <div className="text-xs text-zinc-400">코드가 화면에 바로 나오지 않으면 인증 페이지 안내를 따라 주세요.</div>}
              <div className="text-sm text-zinc-200"><span className="mono mr-1 text-zinc-400">②</span>OpenAI 인증 페이지에서 로그인하고 코드를 입력하세요</div>
              <a className="btn-primary touch inline-flex" href={sess.verification_url} target="_blank" rel="noopener noreferrer">
                <ExternalLink className="h-4 w-4" />OpenAI 인증 페이지 열기</a>
              <div className="flex items-center gap-2 text-sm text-zinc-300"><span className="mono mr-1 text-zinc-400">③</span>
                <Loader2 className="h-4 w-4 animate-spin" />{sess.status === "verifying" ? "로그인 확인 중…" : "브라우저에서 승인을 기다리는 중…"}</div>
            </>
          ) : (
            <>
              <div className="text-sm text-zinc-200"><span className="mono mr-1 text-zinc-400">①</span>Google 계정으로 로그인하고 승인하세요</div>
              {sess.verification_url
                ? <a className="btn-primary touch inline-flex" href={sess.verification_url} target="_blank" rel="noopener noreferrer"><ExternalLink className="h-4 w-4" />Google 로그인 열기</a>
                : <div className="flex items-center gap-2 text-sm text-zinc-400"><Loader2 className="h-4 w-4 animate-spin" />로그인 주소를 준비하는 중…</div>}
              <div className="text-sm text-zinc-200"><span className="mono mr-1 text-zinc-400">②</span>화면에 나온 인증 코드를 붙여넣으세요</div>
              <input className="input mono" autoComplete="off" inputMode="text" value={code} onChange={(e) => setCode(e.target.value)}
                placeholder="4/0Ab… 형태의 인증 코드" disabled={sess.status !== "awaiting_code"}
                onKeyDown={(e) => { if (e.key === "Enter") submit(); }} />
              <div className="flex items-center gap-2">
                <span className="mono text-zinc-400">③</span>
                <button className="btn-primary touch" disabled={sess.status !== "awaiting_code" || !code.trim() || !!busy} onClick={submit}>
                  {sess.status === "verifying" || busy === "submit" ? <Loader2 className="h-4 w-4 animate-spin" /> : null}연결 완료</button>
                {sess.status === "verifying" && <span className="text-xs text-zinc-400">코드 확인 · 테스트 호출 중…</span>}
              </div>
            </>
          )}
          <div className="flex items-center gap-2 text-xs text-zinc-400">
            <span>남은 시간 {Math.floor(sess.expires_in_s / 60)}분</span>
            <button className="btn-ghost touch ml-auto px-2 py-1 text-xs" onClick={cancel}>취소</button>
          </div>
        </div>
      )}
    </div>
  );
}

export default function MyAiConnectionPage({ toast }: { toast: Toast }) {
  const [revision, setRevision] = useState(0);
  const [advanced, setAdvanced] = useState(false);
  const [pc, setPc] = useState<ConnectStatus | null>(null);
  const [setupSignal, setSetupSignal] = useState(0);
  const pcRef = useRef<HTMLDivElement>(null);
  const openPcSetup = () => { setSetupSignal((n) => n + 1); pcRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }); };
  return (
    <div className="min-h-app">
      <PageHeader bleed title="내 AI 연결"
        desc="내 ChatGPT · Claude 구독을 이지템 AX에 연결하면 분석 · 검토 요청이 API 요금 대신 내 구독으로 처리됩니다."
        right={<button className="btn-ghost" onClick={() => setRevision(v => v + 1)}><RefreshCw className="h-4 w-4" />새로고침</button>} />

      <SubscriptionHub toast={toast} revision={revision} pc={pc} onPcSetup={openPcSetup} onChanged={() => setRevision((v) => v + 1)} />

      <div ref={pcRef} className="scroll-mt-4">
        <ConnectPanel toast={toast} revision={revision} onData={setPc} setupSignal={setupSignal} />
      </div>

      <details onToggle={event => { if (event.currentTarget.open) setAdvanced(true); }}>
        <summary className="cursor-pointer px-6 py-4 text-sm text-zinc-400">고급 설정 <span className="text-zinc-500">· 개인 API 키 · 서버에서 내 구독 · 내 AI 앱 연결(MCP)</span></summary>
        {advanced && <AdvancedSettings toast={toast} revision={revision} />}
      </details>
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
          desc="PC 없이도 Slack · 대시보드 요청을 서버가 내 ChatGPT 구독으로 처리합니다. 로그인 정보는 팀원별로 따로 보관하고 [연결 해제]하면 바로 지웁니다. Claude 는 약관상 서버 로그인을 하지 않고, 위 ‘내 PC’에서 씁니다." />
        <div className="grid grid-cols-1 border-b border-line md:grid-cols-2">
          {(c?.profiles ?? []).filter((p) => p.engine !== "codex").map((p) => <EngineCard key={p.engine} p={p} toast={toast} onChanged={load} />)}
          {c && !c.profiles.some((p) => p.engine !== "codex") && <div className="px-6 py-5 text-sm text-zinc-400">ChatGPT 연결은 화면 맨 위 ‘내 AI 구독 연결’에서 합니다.</div>}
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

function ConnectPanel({ toast, revision, onData, setupSignal = 0 }: { toast: Toast; revision: number; onData?: (s: ConnectStatus) => void; setupSignal?: number }) {
  // 1.7.0: 모바일에서는 PC 해제 · 새 연결 코드 · 사용 PC 변경을 잠근다 (상태 확인만)
  const mobile = useIsMobile();
  const [setupOpen, setSetupOpen] = useState(false);
  useEffect(() => { if (setupSignal) setSetupOpen(true); }, [setupSignal]);
  const [data, setData] = useState<ConnectStatus | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [code, setCode] = useState("");
  const sequence = useRef(0);
  const refresh = useCallback(async () => {
    const current = ++sequence.current;
    try {
      const status = await api.connectStatus();
      if (current !== sequence.current) return;
      setData(status);
      onData?.(status);
      setError("");
      if (!status.pending) setCode("");
    } catch (e) {
      if (current !== sequence.current) return;
      // 1.7.0: 세션 만료 · 네트워크 오류일 때 "등록된 PC 없음"으로 보이지 않게 이전 목록을 지우지 않는다
      setCode("");
      setError(e instanceof Error ? e.message : "기기 목록을 불러오지 못했습니다.");
    }
  }, []);
  useEffect(() => {
    if (busy) return;
    refresh();
    const interval = window.setInterval(refresh, code || data?.route ? 3000 : 15000);
    return () => { sequence.current++; window.clearInterval(interval); };
  }, [busy, code, refresh, data?.route, revision]);

  const change = async (task: () => Promise<void>) => {
    setBusy(true);
    try { await task(); }
    catch (e) { toast(e instanceof Error ? e.message : "다시 시도하세요.", "err"); }
    finally { setBusy(false); }
  };
  return (
    <section className="border-b border-line">
      <SectionHead icon={<Cpu className="h-4 w-4 text-zinc-400" />}
        title={`내 PC · RD-AX Connect${data ? " v" + data.version : ""}`}
        desc="Claude 구독과 PC의 GPT 구독은 이 프로그램으로 연결합니다. PC에서 실행과 결과 공유를 각각 승인하고, 창을 닫아도 트레이에서 연결을 유지합니다." />
      <div className="space-y-3 px-6 py-4 text-sm">
        {error && !navigator.onLine && <EmptyOffline />}
        {error && <p role="alert" className="text-amber-300">{error === SESSION_EXPIRED ? EXPIRED_KEEP_TEXT : `${error} (PC 연결은 서버에 그대로 유지됩니다)`} <button className="btn-ghost" onClick={refresh}>다시 확인</button></p>}
        {mobile && data && <p className="text-xs text-zinc-400">모바일에서는 실수로 연결이 끊기지 않도록 PC 등록 해제 · 새 연결 코드 · 사용 PC 변경을 잠갔습니다. 변경은 PC 화면에서 하세요.</p>}
        {!error && !data && <p>등록된 PC 확인 중…</p>}
        {data && !data.server && <p>관리자에게 HTTPS 연결 주소 설정을 요청하세요.</p>}
        {!mobile && data?.route && !data.devices.some(d => d.id === data.route) &&
          <button className="btn-ghost" onClick={() => change(async () => { await api.routeConnect(""); })}>등록이 만료된 PC 선택 해제</button>}
        {!mobile && data?.server && data.devices.length > 0 && <button className="btn-ghost" onClick={() => setSetupOpen(!setupOpen)}>
          {setupOpen ? "설치 안내 접기" : data.devices.some(d => d.version !== data.version) ? "Connect 업데이트 · PC 추가" : "PC 추가"}
        </button>}
        {!mobile && data?.server && (!data.devices.length || setupOpen) && <>
          {data.devices.length === 0 && <div className="max-w-[260px]"><GuideConnect size={260} /></div>}
          <div className="flex flex-wrap items-center gap-3">
            <strong>1. Connect 설치</strong>
            <a className="btn-ghost" href={data.setup ? "/api/me/connect/setup" : "/api/me/connect/download"}><Download className="h-4 w-4" />{data.setup ? "Windows 설치 EXE" : "Windows 설치 ZIP"}</a>
            <span className="text-xs text-zinc-400">{data.setup ? "설치 파일을 실행하세요." : "압축을 풀고 Install.cmd를 실행하세요."} 이미 설치했다면 2단계부터 진행하세요.</span>
          </div>
          <details className="max-w-lg space-y-2 text-xs text-zinc-400" open={data.setup && data.server !== "https://mcp.ziaco.dev"}>
            <summary className="cursor-pointer">연결 서버 자동 설정 · 주소가 비어 있거나 다를 때만 확인하세요.</summary>
            <CopyLine text={data.server} label="서버 주소를" toast={toast} />
          </details>
          {/^(http:\/\/)(localhost|127\.0\.0\.1|\[::1\])/.test(data.server) &&
            <p className="text-xs text-amber-300">현재 설정은 서버 PC에서만 연결됩니다. 다른 PC에는 PUBLIC_WORKER_URL 설정이 필요합니다.</p>}
          <div className="flex flex-wrap items-center gap-3">
            <strong>2. 일회용 연결 코드</strong>
            <button className="btn-primary" disabled={busy} onClick={() => change(async () => {
              const issued = await api.pairDevice();
              setCode(issued.code);
            })}>{data.pending || code ? "새 코드 발급" : "연결 코드 발급"}</button>
            {(data.pending || code) && <button className="btn-ghost" disabled={busy} onClick={() => change(async () => {
              await api.cancelPair();
              setCode("");
            })}>코드 취소</button>}
          </div>
          {data.reporting && <p className="text-xs text-zinc-400">PC의 ‘AI 상태 확인 및 공유’에서 도구별 상태를 공유할 수 있습니다.</p>}
          {code && <div className="max-w-lg space-y-2">
            <p>앱에 코드를 붙여 넣고 ‘이 PC 연결’을 누르세요.</p>
            <CopyLine key={code} text={code} label="연결 코드를" toast={toast} />
            <p className="text-xs text-amber-300">발급 후 5분간 한 번만 유효합니다. 공유하지 마세요. 새 코드를 발급하면 이전 코드는 만료됩니다.</p>
          </div>}
        </>}
        {data && (data.devices.length === 0 ? <div className="text-zinc-400">{mobile ? "아직 등록된 PC가 없습니다. PC 연결은 회사 PC의 대시보드에서 진행하세요." : data.server ? "아직 등록된 PC가 없습니다. 위 1·2단계를 따라 연결하세요." : <div className="text-center"><EmptyAiDisconnected />아직 등록된 PC가 없습니다.</div>}</div> :
          <div className="divide-y divide-line border-t border-line" aria-live="polite">
            {data.devices.map(d => <div className="flex flex-wrap items-center gap-3 py-3" key={d.id}>
              <span className={d.online ? "text-emerald-400" : "text-zinc-400"}>{d.online ? "● 온라인" : "○ 오프라인"}</span>
              <span className="break-all">{d.hostname}</span>
              <span className="text-xs text-zinc-400">v{d.version} · 마지막 확인 {fmtAgo(new Date(d.seen * 1000).toISOString())} · {new Date(d.expires * 1000).toLocaleDateString("ko-KR")} 만료</span>
              {!mobile && <button className="btn-danger ml-auto" disabled={busy} onClick={() => {
                if (window.confirm(d.hostname + "의 등록을 해제할까요? 다시 연결하려면 새 코드가 필요합니다."))
                  change(async () => { await api.forgetDevice(d.id); toast("PC 등록을 해제했습니다.", "ok"); });
              }}>등록 해제</button>}
              {!data.codex_allowed && !data.claude_allowed && <p className="w-full text-amber-300">관리자에게 개인 AI 사용 권한을 요청하세요.</p>}
              {d.version === data.version || data.route === d.id ?
                <label className="flex w-full items-center gap-2">
                  <input type="checkbox" checked={data.route === d.id} disabled={mobile || busy || ((!d.online || (!data.codex_allowed && !data.claude_allowed)) && data.route !== d.id)}
                    onChange={e => {
                      const enabled = e.target.checked;
                      if (!enabled && !window.confirm("PC 사용을 해제하면 기존 서버 설정에 따라 API 요금이 발생할 수 있습니다. 해제할까요?")) return;
                      change(async () => { await api.routeConnect(enabled ? d.id : ""); });
                    }} />
                  AX 텍스트 작업에 이 PC 사용
                </label> : <p className="w-full text-amber-300">{olderThan(d.version, "0.8.0")
                  ? "이 PC의 Connect는 자동 업데이트 이전 버전입니다. 이번 한 번만 위 ‘Connect 업데이트’의 설치 파일로 다시 설치하세요. 다음부터는 트레이 메뉴 ‘업데이트 확인’으로 자동 업데이트됩니다."
                  : `PC 트레이 아이콘 메뉴에서 ‘업데이트 확인’을 누르면 v${data.version}으로 자동 업데이트됩니다.`}</p>}
              {data.route === d.id && <p className="w-full text-xs text-zinc-400">요청마다 PC에서 ‘AI 요청 확인’을 누르세요. 연결이 끊겨도 API로 자동 전환하지 않습니다.</p>}
              {d.job ? <div className="w-full space-y-2 rounded-lg border border-line p-3">
                <p className="inline-flex items-center gap-2 text-sky-300"><ProviderMark provider={d.job.provider} size={16} />{d.job.check ? `${d.job.provider === "claude" ? "Claude" : "GPT"} 응답 확인` : d.job.provider === "claude" ? "Claude 웹" : "GPT"} · {d.job.check && d.job.state === "complete" ? "PC에서 답변을 받았습니다." : jobLabel[d.job.state]}</p>
                <p className="whitespace-pre-wrap break-words">{d.job.prompt}</p>
                {d.job.answer && <div className="whitespace-pre-wrap break-words border-t border-line pt-3">{d.job.answer}</div>}
                {d.job.state !== "running" && (!d.job.ax || d.job.state === "pending") && <button className="btn-ghost" disabled={busy}
                  onClick={() => change(async () => { await api.clearConnect(d.id, d.job!.id); })}>
                  {d.job.state === "pending" ? "요청 취소" : "기록 지우기"}</button>}
              </div> : !mobile && d.online && d.version === data.version && (data.codex_allowed || data.claude_allowed) &&
                <details className="w-full">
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
                    {data.codex_allowed && <button disabled={busy} value="codex" className="btn-primary"><ProviderMark provider="gpt" size={16} />GPT 테스트</button>}
                    {data.claude_allowed && <button disabled={busy} value="claude" className="btn-ghost ml-2"><ProviderMark provider="claude" size={16} />Claude 웹 테스트</button>}
                  </form>
                </details>}

            </div>)}
          </div>)}
      </div>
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

/** Platform 1.8.1: 화면 맨 위 「내 AI 구독 연결」 — 이 페이지의 핵심.
 *  GPT: 서버 로그인(브라우저 연결) 또는 내 PC(Connect)의 Codex. Claude: 약관상 서버 로그인 없이 내 PC(Connect)의 Claude Code · Claude 웹.
 *  연결한 뒤 [응답 확인]으로 실제 답변을 확인한다(누를 때만 1회, 정기 실행 없음). */
function SubscriptionHub({ toast, revision, pc, onPcSetup, onChanged }: {
  toast: Toast; revision: number; pc: ConnectStatus | null; onPcSetup: () => void; onChanged: () => void;
}) {
  const mobile = useIsMobile();
  const [c, setC] = useState<AiConnection | null>(null);
  const [busy, setBusy] = useState("");
  const load = useCallback(() => { api.aiConnection().then(setC).catch(() => setC(null)); }, []);
  useEffect(() => { load(); const t = window.setInterval(load, 15000); return () => window.clearInterval(t); }, [load, revision]);

  const gptHosted = c?.profiles.find((p) => p.engine === "codex");
  const current = (pc?.devices ?? []).filter((d) => d.version === pc!.version && d.online);
  const device = current.find((d) => d.id === pc?.route) ?? current[0];
  const registered = (pc?.devices ?? []).length > 0;
  const routed = !!pc?.route && !!device && device.id === pc.route;
  const pending = device?.job?.check && ["pending", "running"].includes(device.job.state) ? device.job : null;

  const ask = async (provider: "codex" | "claude") => {
    if (!device) { onPcSetup(); return; }
    setBusy(provider);
    try { await api.checkConnect(device.id, provider); toast("PC에서 Connect의 ‘AI 요청 확인’을 눌러 승인하세요.", "info"); onChanged(); }
    catch (e: any) { toast(e.message, "err"); } finally { setBusy(""); }
  };
  const checkLine = (k: "codex" | "claude") => {
    const ch: ConnectCheck | undefined = pc?.checks?.[k];
    if (pending?.provider === k) return <span className="inline-flex items-center gap-1.5 text-sky-300"><Loader2 className="h-3.5 w-3.5 animate-spin" />{pending.state === "pending" ? "PC에서 ‘AI 요청 확인’을 눌러 승인하세요" : "PC에서 답변을 기다리는 중"}</span>;
    if (!ch) return <span className="text-zinc-400">응답 확인 전</span>;
    const when = fmtAgo(new Date(ch.checked_at * 1000).toISOString());
    return ch.ok ? <span className="inline-flex flex-wrap items-center gap-1.5 text-emerald-400"><StatusMark shape="ok" />답변 확인됨 <span className="text-xs text-zinc-400">{when} · {ch.hostname}{ch.latency_ms != null ? ` · ${(ch.latency_ms / 1000).toFixed(1)}초` : ""}</span></span>
      : <span className="inline-flex flex-wrap items-center gap-1.5 text-[#E94F45]"><StatusMark shape="stop" />{ch.detail} <span className="text-xs text-zinc-400">{when}</span></span>;
  };
  const CheckButton = ({ k }: { k: "codex" | "claude" }) => (
    <button className="btn-ghost touch" disabled={!!busy || mobile || !device || !!device.job || (k === "codex" ? !pc?.codex_allowed : !pc?.claude_allowed)}
      title={mobile ? "PC 화면에서 확인하세요." : !device ? "켜져 있는 내 PC(Connect)가 있어야 확인할 수 있습니다." : "짧은 질문 1회로 실제 답변을 확인합니다(구독 사용량 소량)."}
      onClick={() => ask(k)}>{busy === k ? <Loader2 className="h-4 w-4 animate-spin" /> : null}응답 확인</button>
  );
  const Step = ({ done, children }: { done: boolean; children: ReactNode }) => (
    <li className="flex items-start gap-2"><StatusMark shape={done ? "ok" : "idle"} className={`mt-1.5 ${done ? "text-emerald-400" : "text-zinc-500"}`} /><span className={done ? "text-zinc-300" : "text-zinc-200"}>{children}</span></li>
  );

  // 연결됨 = 서버 로그인 완료이거나 PC 응답 확인 성공. PC 경로만 준비된 상태는 「확인 필요」로 구분한다
  type Level = "on" | "ready" | "off";
  const gptOn: Level = gptHosted?.status === "connected" || (routed && pc?.checks?.codex?.ok) ? "on" : routed && pc?.codex_allowed ? "ready" : "off";
  const claudeOn: Level = routed && pc?.checks?.claude?.ok ? "on" : routed && pc?.claude_allowed ? "ready" : "off";
  const Badge = ({ on, label }: { on: Level; label: string }) => on === "on"
    ? <span className="inline-flex items-center gap-1.5 rounded-sm border border-emerald-500/40 px-2 py-0.5 text-sm text-emerald-400"><StatusMark shape="ok" />{label}</span>
    : on === "ready"
      ? <span className="inline-flex items-center gap-1.5 rounded-sm border border-amber-400/40 px-2 py-0.5 text-sm text-amber-300" title="PC 경로는 준비됐습니다. 응답 확인을 한 번 눌러 실제 답변을 확인하세요."><StatusMark shape="warn" />응답 확인 필요</span>
      : <span className="inline-flex items-center gap-1.5 rounded-sm border border-line px-2 py-0.5 text-sm text-zinc-400"><StatusMark shape="idle" />미연결</span>;

  return (
    <section className="border-b border-line" aria-labelledby="sub-hub">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 px-6 pb-2 pt-5">
        <h2 id="sub-hub" className="text-xl font-bold text-zinc-100">내 AI 구독 연결</h2>
        <span className="text-sm text-zinc-400">연결한 구독이 있으면 내 요청은 팀 API 키 대신 내 구독으로 처리됩니다.</span>
      </div>
      <div className="grid grid-cols-1 gap-px border-t border-line bg-[#1F1F23] lg:grid-cols-2">
        {/* GPT */}
        <div className="flex flex-col bg-ink-950">
          <div className="flex items-center gap-3 border-b border-line px-5 py-4">
            <ProviderMark provider="gpt" size={32} />
            <div className="min-w-0 flex-1">
              <div className="text-lg font-semibold text-zinc-100">ChatGPT · GPT</div>
              <div className="text-xs text-zinc-400">ChatGPT Plus · Pro 구독</div>
            </div>
            <Badge on={gptOn} label="연결됨" />
          </div>
          <div className="space-y-3 px-5 py-4 text-sm">
            <p className="font-semibold text-zinc-200">방법 1 · 서버에 내 ChatGPT 로그인 <span className="text-xs font-normal text-zinc-400">(PC를 켜 두지 않아도 됩니다)</span></p>
            {gptHosted ? <div className="-mx-5 border-y border-line"><EngineCard p={gptHosted} toast={toast} onChanged={load} /></div>
              : <p className="text-zinc-400">{c ? "서버에서 ChatGPT 로그인을 쓸 수 없습니다. 관리자에게 문의하거나 방법 2를 쓰세요." : "불러오는 중…"}</p>}
            <p className="pt-1 font-semibold text-zinc-200">방법 2 · 내 PC의 Codex</p>
            <ul className="space-y-1">
              <Step done={registered}>{registered ? `RD-AX Connect 등록됨${device ? ` · ${device.hostname} 켜짐` : " · PC 꺼짐"}` : <>RD-AX Connect 설치 · 등록 <button className="ml-1 text-[#01B2BA] hover:underline" onClick={onPcSetup}>내 PC 연결하기</button></>}</Step>
              <Step done={routed}>{routed ? "AX 텍스트 작업에 이 PC 사용 중" : "아래 ‘내 PC’에서 ‘AX 텍스트 작업에 이 PC 사용’ 켜기"}</Step>
            </ul>
            <div className="flex flex-wrap items-center gap-3 border-t border-line pt-3">
              <CheckButton k="codex" /><span className="min-w-0 flex-1">{checkLine("codex")}</span>
            </div>
          </div>
        </div>
        {/* Claude */}
        <div className="flex flex-col bg-ink-950">
          <div className="flex items-center gap-3 border-b border-line px-5 py-4">
            <ProviderMark provider="claude" size={32} />
            <div className="min-w-0 flex-1">
              <div className="text-lg font-semibold text-zinc-100">Claude</div>
              <div className="text-xs text-zinc-400">Claude Pro · Max 구독</div>
            </div>
            <Badge on={claudeOn} label="연결됨" />
          </div>
          <div className="space-y-3 px-5 py-4 text-sm">
            <p className="text-zinc-300">Claude 는 약관상 서버에서 로그인하지 않고 <b className="text-zinc-100">내 PC</b>에서 연결합니다. 요청마다 PC에서 승인한 뒤 Claude Code 로 바로 실행하거나 Claude 웹에서 직접 이어갑니다.</p>
            <ul className="space-y-1">
              <Step done={registered}>{registered ? `RD-AX Connect 등록됨${device ? ` · ${device.hostname} 켜짐` : " · PC 꺼짐"}` : <>RD-AX Connect 설치 · 등록 <button className="ml-1 text-[#01B2BA] hover:underline" onClick={onPcSetup}>내 PC 연결하기</button></>}</Step>
              <Step done={routed}>{routed ? "AX 텍스트 작업에 이 PC 사용 중" : "아래 ‘내 PC’에서 ‘AX 텍스트 작업에 이 PC 사용’ 켜기"}</Step>
              <Step done={!!pc?.checks?.claude?.ok}>PC에 Claude Code 설치 · 로그인 (<span className="mono">claude</span> 실행 후 /login)</Step>
            </ul>
            {pc && !pc.claude_allowed && <p className="text-amber-300">관리자가 Claude 개인 구독 사용을 제한했습니다.</p>}
            <div className="flex flex-wrap items-center gap-3 border-t border-line pt-3">
              {registered ? <CheckButton k="claude" /> : <button className="btn-primary touch" onClick={onPcSetup}>내 PC 연결하기</button>}
              <span className="min-w-0 flex-1">{checkLine("claude")}</span>
            </div>
          </div>
        </div>
      </div>
      <p className="px-6 py-3 text-xs text-zinc-400">응답 확인은 누를 때만 짧은 질문 1회를 보냅니다(구독 사용량 소량 차감, 자동 · 정기 실행 없음). 연결 순서: 기본은 GPT부터, GPT 한도에 닿으면 Claude 로 이어갑니다.</p>
    </section>
  );
}

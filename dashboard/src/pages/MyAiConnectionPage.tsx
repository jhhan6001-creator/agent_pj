import { EmptyAiDisconnected, EmptyOffline } from "../components/EmptyArt";
import { Fragment, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Check, ChevronDown, ChevronUp, GripVertical, Loader2 } from "lucide-react";
import { IconCopy, IconDevice, IconDownload, IconLock, IconOpen, IconRefresh, IconRisk } from "../components/icons/AxIcons";
import { OpticalDial } from "../components/fx";
import { api, fmtAgo, type AiAuthSession, type AiConnection, type ConnectStatus, type CliProfile, type HostedEngine, type MyWorker } from "../api/client";
import ActionButton from "../components/ActionButton";
import { copyText } from "../lib/clipboard";
import { PageTabs, pageTabPanelProps } from "../components/PageTabs";
import { SubNav } from "../components/SubNav";
import { PageHeader, SectionHead } from "../components/ui";
import { McpConnect, PersonalKeys } from "./MyModelSettings";
import { ProviderMark } from "../components/ProviderMark";
import { StatusMark, type MarkShape } from "../components/Glyphs";
import { GuideConnect } from "../components/GuideArt";
import { useIsMobile } from "../hooks/useIsMobile";
import { EXPIRED_KEEP_TEXT } from "../lib/connectView";
import { SESSION_EXPIRED, AUTO_ROUTE } from "../api/client";
import { MyDevicesPanel } from "../components/MyDevices";
import { Disclosure } from "../components/motion";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
const ENGINE_SHORT: Record<string, string> = { codex: "GPT (Codex)", gemini: "Gemini" };
const CARD_TITLE: Record<HostedEngine, string> = { codex: "ChatGPT / GPT", gemini: "Google Gemini" };
const CARD_SUB: Record<HostedEngine, string> = { codex: "ChatGPT Plus · Pro 구독 (Codex)", gemini: "Workspace · Code Assist Standard/Enterprise 전용. 개인 계정은 내 PC의 Antigravity로 연결" };

export function useMyWorker(poll = 15000) {
  const [w, setW] = useState<MyWorker | null>(null);
  const load = useCallback(() => { api.myWorker().then(setW).catch(() => setW(null)); }, []);
  useEffect(() => { load(); const t = window.setInterval(load, poll); return () => window.clearInterval(t); }, [load, poll]);
  return { worker: w, reload: load, setWorker: setW };
}

function CopyLine({ text, label, toast, big = false }: { text: string; label: string; toast: Toast; big?: boolean }) {
  return (
    <div className="flex items-center gap-2 rounded-lg bg-surface-sunken px-3 py-2">
      <code className={`mono min-w-0 flex-1 overflow-x-auto whitespace-nowrap text-fg-strong ${big ? "text-[20px] font-semibold leading-8" : ""}`}>{text}</code>
      <ActionButton className="btn-ghost touch shrink-0 px-2 py-1 text-xs" done="복사됨" icon={<IconCopy className="h-3.5 w-3.5" />}
        onAction={async () => { const ok = await copyText(text); if (!ok) toast(`${label} 복사하지 못했습니다. 직접 선택해 복사하세요.`, "err"); return ok; }}>복사</ActionButton>
    </div>
  );
}

function StatusBadge({ p }: { p: CliProfile }) {
  if (!p.installed) return <span className="text-xs text-fg-muted">서버 CLI 미설치</span>;
  if (p.status === "connected") return <span className="inline-flex items-center gap-1.5 text-xs text-ok"><span className="h-1.5 w-1.5 rounded-full bg-ok-led" />연결됨</span>;
  if (p.status === "expired") return <span className="inline-flex items-center gap-1.5 text-xs text-warn"><span className="h-1.5 w-1.5 rounded-full bg-warn-led" />만료됨 · 재연결 필요</span>;
  return <span className="inline-flex items-center gap-1.5 text-xs text-fg-muted"><span className="h-1.5 w-1.5 rounded-full border border-line-control" />미연결</span>;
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
  const Num = ({ n }: { n: number }) => <span className="num mr-2 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-surface-sunken text-xs font-semibold text-fg-secondary">{n}</span>;
  return (
    <div className="space-y-3 rounded-md border border-line-strong bg-canvas p-4">
      {sess.flow === "device_poll" ? (
        <>
          <div className="flex items-center text-sm text-fg-strong"><Num n={1} />아래 1회용 코드를 복사하세요</div>
          {sess.user_code ? <CopyLine text={sess.user_code} label="1회용 코드를" toast={toast} big />
            : <div className="text-xs text-fg-muted">코드가 화면에 바로 나오지 않으면 인증 페이지 안내를 따라 주세요.</div>}
          <div className="flex items-center text-sm text-fg-strong"><Num n={2} />OpenAI 페이지에서 로그인하고 코드를 붙여 넣으세요</div>
          <a className="btn-primary touch inline-flex" href={sess.verification_url} target="_blank" rel="noopener noreferrer">
            <IconOpen className="h-4 w-4" />OpenAI 로그인 페이지 열기</a>
          <div className="flex items-center text-sm text-fg-secondary"><Num n={3} />
            <Loader2 className="mr-2 h-4 w-4 animate-spin motion-reduce:animate-none" />{sess.status === "verifying" ? "로그인 확인 중…" : "승인되면 자동으로 연결 완료됩니다"}</div>
        </>
      ) : (
        <>
          <div className="flex items-center text-sm text-fg-strong"><Num n={1} />Google 계정으로 로그인하고 승인하세요</div>
          {sess.verification_url
            ? <a className="btn-primary touch inline-flex" href={sess.verification_url} target="_blank" rel="noopener noreferrer"><IconOpen className="h-4 w-4" />Google 로그인 열기</a>
            : <div className="flex items-center gap-2 text-sm text-fg-muted"><Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" />로그인 주소를 준비하는 중…</div>}
          <div className="flex items-center text-sm text-fg-strong"><Num n={2} />화면에 나온 인증 코드를 붙여 넣으세요</div>
          <input className="input mono" autoComplete="off" inputMode="text" value={h.code} onChange={(e) => h.setCode(e.target.value)}
            placeholder="4/0Ab… 형태의 인증 코드" disabled={sess.status !== "awaiting_code"}
            onKeyDown={(e) => { if (e.key === "Enter") h.submit(); }} />
          <div className="flex items-center gap-2">
            <Num n={3} />
            <button className="btn-primary touch" disabled={sess.status !== "awaiting_code" || !h.code.trim() || !!h.busy} onClick={h.submit}>
              {sess.status === "verifying" || h.busy === "submit" ? <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" /> : null}연결 완료</button>
            {sess.status === "verifying" && <span className="text-xs text-fg-muted">코드 확인 · 테스트 호출 중…</span>}
          </div>
        </>
      )}
      <div className="flex items-center gap-2 border-t border-line pt-3 text-xs text-fg-muted">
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
          <div className="text-lg font-semibold text-fg-strong">{CARD_TITLE[engine]}</div>
          <div className="text-xs text-fg-muted">{CARD_SUB[engine]}</div>
        </div>
        {p.allowed === false ? <span className="text-xs text-warn">관리자 차단</span> : <StatusBadge p={p} />}
      </div>
      {connected && !h.live && (
        <div className="mt-3 space-y-2">
          <div className="text-sm text-fg-secondary">
            {p.account_hint && <span className="mono mr-2 text-fg">{p.account_hint}</span>}
            최근 확인 {p.last_verified_at ? fmtAgo(p.last_verified_at) : "-"}{p.last_used_at ? ` · 마지막 사용 ${fmtAgo(p.last_used_at)}` : ""}
          </div>
          <div className="flex flex-wrap gap-2">
            <button className="btn-ghost touch" disabled={p.allowed === false || !!h.busy} onClick={h.test}>{h.busy === "test" ? <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" /> : null}연결 테스트</button>
            <button className="btn-danger touch" disabled={!!h.busy} onClick={h.disconnect}>연결 해제</button>
          </div>
        </div>
      )}
      {!connected && !h.live && (
        <div className="mt-3 space-y-2">
          {p.status === "expired" && <div className="text-xs text-warn">구독 로그인이 만료되었습니다. 다시 연결해 주세요.</div>}
          {p.last_error && <div className="text-xs text-fg-muted" title={p.last_error}>최근 오류: {p.last_error.slice(0, 120)}</div>}
          <button className="btn-primary touch" disabled={p.allowed === false || !p.installed || !!h.busy} onClick={h.start}>
            {h.busy === "start" ? <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" /> : <IconOpen className="h-4 w-4" />}브라우저로 연결
          </button>
          {!p.installed && <div className="text-xs text-fg-muted">서버 PC 에 {engine} CLI 가 아직 없습니다. 관리자에게 설치를 요청하세요.</div>}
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
  const [tab, setTabState] = useState<Tab>(() => { const t = sessionStorage.getItem(TAB_KEY) as Tab; return t === "pc" || t === "adv" ? t : "subs"; });
  const setTab = (t: Tab) => { setTabState(t); sessionStorage.setItem(TAB_KEY, t); };
  const TABS: [Tab, string, string][] = [
    ["subs", "구독 연결", "① 내 PC → ② GPT · Claude · Gemini"],
    ["pc", "내 PC (Connect)", "등록한 PC · 직접 질문"],
    ["adv", "고급 설정", "API 키 · MCP · Gemini"],
  ];
  return (
    <div className="min-h-app">
      <PageHeader padded title="내 AI 연결"
        desc="개인 AI 구독(ChatGPT · Claude · Gemini)을 내 PC로 연결합니다. 회사 메일 · 서명 · 주소록은 「내 설정」에서 미리 연결합니다."
        right={<button className="btn-ghost" onClick={() => setRevision(v => v + 1)}><IconRefresh className="h-4 w-4" />새로고침</button>} />
      {/* 4.15.0 10.8: 한 줄 페이지 탭. 탭 설명은 각 탭 내용의 첫 줄로 */}
      <PageTabs label="내 AI 연결 메뉴" idBase="ai" value={tab} onChange={setTab} className="px-6 max-md:px-3"
        items={TABS.map(([id, title]) => ({ id, label: title }))} />
      <div {...pageTabPanelProps("ai", tab)} className="focus:outline-none">
        <p className="px-6 pt-4 text-t5 text-fg-muted max-md:px-3">{TABS.find(([id]) => id === tab)?.[2]}</p>
        {tab === "subs" && <SubscriptionHub toast={toast} revision={revision} onChanged={() => setRevision((v) => v + 1)} onOpenPc={() => setTab("pc")} onOpenAdv={() => setTab("adv")} />}
        {tab === "pc" && <ConnectPanel toast={toast} revision={revision} />}
        {tab === "adv" && <AdvancedSettings toast={toast} revision={revision} />}
      </div>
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
      {/* 4.15.0 10.8: 탭 안의 탭 대신 왼쪽 구역 목록(좁으면 선택 상자) */}
      <div className="flex gap-6 px-6 pt-4 max-lg:flex-col max-md:px-3">
      <SubNav label="고급 설정" value={tab} onChange={setTab} items={TABS.map(([id, title]) => ({ id, label: title }))} />
      <div className="min-w-0 flex-1">
      <p className="mb-2 text-t5 text-fg-muted">{TABS.find(([id]) => id === tab)?.[2]}</p>
      {tab === "keys" && <PersonalKeys toast={toast} />}
      {tab === "mcp" && <McpConnect toast={toast} />}
      {tab === "hosted" && <>
      {expired.length > 0 && (
        <div className="mb-3 flex items-start gap-2 rounded-lg bg-warn-tint px-4 py-3 text-sm text-warn">
          <IconRisk className="mt-0.5 h-4 w-4 shrink-0 text-warn-icon" />
          <span className="min-w-0 flex-1">구독 로그인이 만료되었습니다. 일부 요청은 백업 키로 처리될 수 있습니다. ({expired.map((p) => ENGINE_SHORT[p.engine]).join(" · ")})</span>
          <button type="button" className="btn-ghost h-8 shrink-0 px-3 text-sm" onClick={() => document.getElementById("hosted-engines")?.scrollIntoView({ block: "start" })}>다시 연결</button>
        </div>
      )}

      <section id="hosted-engines" className="border-b border-line">
        <SectionHead icon={<OpticalDial size={16} className="text-fg-muted" />} title="서버에서 내 구독 쓰기 · PC를 선택하지 않은 경우"
          desc="이전 방식입니다. 기본 연결은 ‘구독 연결’ 탭의 내 PC 연결입니다. PC를 사용하지 않을 때만 서버가 내 ChatGPT · Gemini 로그인으로 요청을 처리합니다. 로그인 정보는 팀원별로 따로 보관하고 [연결 해제]하면 바로 지웁니다. Claude 는 약관상 서버 로그인을 하지 않습니다." />
        <div className="grid grid-cols-1 border-b border-line md:grid-cols-2">
          {(c?.profiles ?? []).map((p) => <EngineCard key={p.engine} p={p} toast={toast} onChanged={load} />)}
          {c && !c.profiles.length && <div className="px-6 py-5 text-sm text-fg-muted">서버 구독을 쓸 수 없습니다.</div>}
          {!c && <div className="px-6 py-6 text-sm text-fg-muted">불러오는 중…</div>}
        </div>
        <div className="flex flex-wrap items-center gap-x-6 gap-y-3 px-6 py-4">
          <div className="flex items-center gap-2">
            <span className="text-xs text-fg-muted">기본 구독</span>
            <div className="flex rounded-md border border-line p-0.5">
              <button className={`seg touch ${!c?.preferred_engine ? "seg-on" : ""}`} onClick={() => setEngine("")} title="요청한 모델과 같은 회사 구독을 먼저, 없으면 연결된 구독을 씁니다">자동</button>
              {(["codex", "gemini"] as HostedEngine[]).map((e) => (
                <button key={e} className={`seg touch ${c?.preferred_engine === e ? "seg-on" : ""}`} onClick={() => setEngine(e)}>{ENGINE_SHORT[e]}</button>
              ))}
            </div>
          </div>
          <label className="flex cursor-pointer items-center gap-2 text-sm text-fg-secondary">
            <input type="checkbox" checked={!!c?.enabled} onChange={(e) => setEnabled(e.target.checked)} />서버 구독 사용
          </label>
          {c && c.active_label && <span className="text-xs text-ok">사용 가능: {c.active_label} 구독</span>}
          {c && !c.server_enabled && <span className="text-xs text-warn">서버에서 호스팅 연결이 꺼져 있습니다 (HOSTED_CLI_ENABLED=false).</span>}
        </div>
      </section>
      <LegacyWorkerPanel toast={toast} />
      </>}
      </div>
      </div>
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
      <summary className="flex cursor-pointer items-center gap-2 px-6 py-3 text-sm text-fg-secondary">
        <IconDevice className="h-4 w-4 text-fg-muted" />고급 · 로컬 폴더 브릿지용 PC 워커 (선택)
        <span className="ml-auto text-xs text-fg-muted">대부분의 팀원은 필요 없습니다</span>
      </summary>
      {open && (
        <div className="space-y-4 border-t border-line px-6 py-5">
          <div className="text-xs leading-relaxed text-fg-muted">
            내 PC 의 C:\Easytem_MyWork 폴더 자료를 AI 에 넘겨야 할 때만 씁니다. 위의 브라우저 연결이 있으면 그쪽이 먼저 쓰입니다.
          </div>
          <div className={`flex items-center gap-2 text-sm ${online ? "text-ok" : "text-fg-muted"}`}>
            <span className={`h-2 w-2 rounded-full ${online ? "bg-ok-led" : "border border-line-control"}`} />
            {online ? `PC 워커 연결됨 (${w?.active_label || "-"})` : "PC 워커 꺼짐"}
          </div>
          <ol className="list-decimal space-y-2 pl-5 text-sm leading-relaxed text-fg">
            <li>Codex 또는 Gemini CLI 를 내 PC 에 설치하고 로그인합니다.
              <ul className="mt-1 space-y-0.5 text-xs text-fg-muted">
                <li><span className="text-fg-secondary">GPT (Codex)</span> · npm i -g @openai/codex → codex login</li>
                <li><span className="text-fg-secondary">Gemini</span> · npm i -g @google/gemini-cli → gemini 실행 후 Google 계정 로그인</li>
              </ul>
            </li>
            <li>워커 파일을 내려받아 압축을 풉니다.
              <a className="btn-ghost ml-2 inline-flex py-1 text-xs" href="/api/me/worker/download"><IconDownload className="h-3.5 w-3.5" />eztem-worker.zip</a></li>
            <li>그 폴더에서 PowerShell 을 열고 <span className="mono text-fg-strong">python -m pip install websockets</span> 를 한 번 실행합니다.</li>
            <li>아래에서 연결 토큰을 발급하고, 나온 1줄 명령을 PowerShell 에 붙여 넣습니다.</li>
          </ol>
          <div className="flex flex-wrap items-end gap-3">
            <label className="block w-64"><span className="label">토큰 이름 (어느 PC 용인지)</span>
              <input className="input" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="예: 사무실 데스크톱" /></label>
            <button className="btn-primary" onClick={issue}>연결 토큰 발급</button>
          </div>
          {fresh ? (
            <div className="space-y-1">
              <div className="text-xs text-warn">새 토큰 · 지금 한 번만 표시됩니다</div>
              <CopyLine text={fresh.command} label="실행 명령을" toast={toast} />
            </div>
          ) : w && <CopyLine text={w.command} label="실행 명령을" toast={toast} />}
          {w && w.tokens.length > 0 && (
            <div className="divide-y divide-line border border-line">
              {w.tokens.map((t) => (
                <div key={t.token_id} className="drow">
                  <span className="w-56 shrink-0 truncate text-fg-strong">{t.label}</span>
                  <span className="mono w-36 shrink-0 text-fg-muted">{t.token_hint}</span>
                  <span className="min-w-0 flex-1 text-xs text-fg-muted">발급 {fmtAgo(t.created_at)} · {t.last_used_at ? `마지막 사용 ${fmtAgo(t.last_used_at)}` : "아직 사용 안 함"}</span>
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
    const who = j.provider === "agy" ? "Gemini" : j.provider === "claude" ? "Claude" : "GPT";
    if (j.kind === "install") return `${who} 설치`;
    if (j.kind === "login") return `${who} 로그인`;
    if (j.kind === "status") return `${who} 계정 확인`;
    if (j.check) return j.auto ? `${who} 응답 확인 (로그인 후 자동)` : `${who} 응답 확인`;
    return who;
  };
  return (
    <section className="space-y-5 px-6 py-6 max-md:px-3 max-md:py-4">
      <div>
        <h2 className="text-2xl font-bold text-fg-strong">내 PC · RD-AX Connect{data ? <span className="ml-2 text-base font-normal text-fg-muted">v{data.version}</span> : null}</h2>
        <p className="mt-1 text-sm text-fg-muted">GPT · Claude · Gemini 구독은 이 프로그램으로 씁니다. 창을 닫아도 트레이에서 연결을 유지합니다.</p>
        <ConsentNotice />
      </div>
      {error && !navigator.onLine && <EmptyOffline />}
      {error && <p role="alert" className="text-sm text-warn">{error === SESSION_EXPIRED ? EXPIRED_KEEP_TEXT : `${error} (PC 연결은 서버에 그대로 유지됩니다)`} <button className="btn-ghost" onClick={refresh}>다시 확인</button></p>}
      {mobile && data && <p className="text-xs text-fg-muted">모바일에서는 실수로 연결이 끊기지 않도록 PC 등록 해제 · 새 연결 코드 · 사용 PC 변경을 잠갔습니다. 변경은 PC 화면에서 하세요.</p>}
      {!error && !data && <p className="text-sm text-fg-muted">등록된 PC 확인 중…</p>}
      {data?.route_requires_pc && <div className="flex flex-wrap items-center gap-2 text-sm text-warn">
        <p>기존 PC의 등록이 해제되었습니다. 개인 구독으로 AX 작업을 하려면 PC를 다시 연결하세요.</p>
        {!mobile && <button className="btn-ghost" disabled={busy} onClick={() => {
          if (window.confirm("개인 PC 사용을 끄면 기존 설정에 따라 API 요금이 발생할 수 있습니다. 계속할까요?"))
            change(async () => { await api.routeConnect(""); });
        }}>개인 PC 사용 끄기</button>}
      </div>}
      {!mobile && data?.route && data.route !== AUTO_ROUTE && !data.devices.some(d => d.id === data.route) &&
        <button className="btn-ghost" onClick={() => change(async () => { await api.routeConnect(""); })}>등록이 만료된 PC 선택 해제</button>}

      {data && !mobile && (data.devices.length === 0 || setupOpen) && (
        <div className="rounded-lg border border-line-strong bg-surface p-5">
          {data.devices.length === 0 && <div className="mb-4 max-w-[220px]"><GuideConnect size={220} /></div>}
          <PairSteps data={data} toast={toast} onChanged={refresh} />
        </div>
      )}
      {data && data.devices.length === 0 && mobile && <p className="text-sm text-fg-muted">아직 등록된 PC가 없습니다. PC 연결은 회사 PC의 대시보드에서 진행하세요.</p>}
      {data && data.devices.length === 0 && !data.server && <div className="text-center"><EmptyAiDisconnected /></div>}

      {data && data.devices.length > 0 && <MyDevicesPanel data={data} mobile={mobile} busy={busy} change={change} toast={toast} />}
      {data && data.devices.length > 0 && <div className="space-y-3" aria-live="polite">
        <div className="flex items-center">
          <h3 className="text-lg font-semibold text-fg-strong">등록한 PC</h3>
          {!mobile && data.server && <button className="btn-ghost ml-auto text-sm" onClick={() => setSetupOpen(!setupOpen)}>
            {setupOpen ? "설치 안내 접기" : data.devices.some(d => d.version !== data.version) ? "Connect 설치 파일 · PC 추가" : "PC 추가"}</button>}
        </div>
        {data.devices.map(d => <div className="space-y-3 rounded-lg border border-line-strong bg-surface p-4 text-sm" key={d.id}>
          <div className="flex flex-wrap items-center gap-3">
            <StatePill s={d.online ? "done" : "off"}>{d.online ? "켜짐" : "꺼짐"}</StatePill>
            <span className="break-all text-base font-semibold text-fg-strong">{d.hostname}</span>
            <span className="text-xs text-fg-muted">v{d.version} · 마지막 확인 {fmtAgo(new Date(d.seen * 1000).toISOString())} · {new Date(d.expires * 1000).toLocaleDateString("ko-KR")} 만료</span>
            {!mobile && <button className="btn-danger ml-auto" disabled={busy} onClick={() => {
              if (window.confirm(d.hostname + "의 등록과 Connect 연결 기록을 초기화할까요? 다시 연결하려면 새 코드가 필요합니다."))
                change(async () => { await api.forgetDevice(d.id); toast("등록을 해제했습니다. 해당 PC가 서버에 접속하면 저장된 연결 정보가 초기화됩니다.", "ok"); });
            }}>등록 해제</button>}
          </div>
          {!data.codex_allowed && !data.claude_allowed && !data.agy_allowed && <p className="text-warn">관리자에게 개인 AI 사용 권한을 요청하세요.</p>}
          {data.route === AUTO_ROUTE ? <p className="text-xs text-fg-muted">자동 배정 중 · 이 PC가 켜져 있으면 AX 텍스트 작업을 나눠 맡습니다.</p>
            : d.version === data.version || data.route === d.id ?
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={data.route === d.id} disabled={mobile || busy || ((!d.online || (!data.codex_allowed && !data.claude_allowed && !data.agy_allowed)) && data.route !== d.id)}
                onChange={e => {
                  const enabled = e.target.checked;
                  if (!enabled && !window.confirm("PC 사용을 해제하면 기존 서버 설정에 따라 API 요금이 발생할 수 있습니다. 해제할까요?")) return;
                  change(async () => { await api.routeConnect(enabled ? d.id : ""); });
                }} />
              AX 텍스트 작업에 이 PC 사용
            </label> : <p className="text-warn">{olderThan(d.version, "0.8.0")
              ? "이 PC의 Connect는 자동 업데이트 이전 버전입니다. 이번 한 번만 위 ‘Connect 설치 파일’로 다시 설치하세요. 다음부터는 트레이 메뉴 ‘업데이트 확인’으로 자동 업데이트됩니다."
              : `PC 트레이 아이콘 메뉴에서 ‘업데이트 확인’을 누르면 v${data.version}으로 자동 업데이트됩니다.`}</p>}
          {data.route === d.id && <p className="text-xs text-fg-muted">자동 실행 설정은 구독 연결에서 변경할 수 있습니다. 연결이 끊겨도 API로 자동 전환하지 않습니다.</p>}
          {d.job ? <div className="space-y-2 rounded-md border border-line p-3">
            <p className="inline-flex items-center gap-2 text-run"><ProviderMark provider={d.job.provider} size={16} />{jobTitle(d.job)} · {d.job.check && d.job.state === "complete" ? "PC에서 답변을 받았습니다." : (d.job.kind === "login" || d.job.kind === "status") && d.job.state === "complete" ? "PC에서 계정을 보고했습니다." : jobLabel[d.job.state]}</p>
            {!d.job.kind || d.job.kind === "ask" || d.job.kind === "check" ? <p className="whitespace-pre-wrap break-words">{d.job.prompt}</p> : null}
            {d.job.answer && <div className="whitespace-pre-wrap break-words border-t border-line pt-3">{d.job.answer}</div>}
            {d.job.state !== "running" && (!d.job.ax || d.job.state === "pending") && <button className="btn-ghost" disabled={busy}
              onClick={() => change(async () => { await api.clearConnect(d.id, d.job!.id); })}>
              {d.job.state === "pending" ? "요청 취소" : "기록 지우기"}</button>}
          </div> : !mobile && d.online && d.version === data.version && (data.codex_allowed || data.claude_allowed || data.agy_allowed) &&
            <details>
              <summary className="cursor-pointer text-xs text-fg-muted">직접 질문해 보기</summary>
              <form className="mt-3 space-y-2" onSubmit={event => {
                event.preventDefault();
                const form = event.currentTarget;
                const prompt = String(new FormData(form).get("prompt")).trim();
                const provider = (event.nativeEvent as SubmitEvent).submitter?.getAttribute("value");
                if (prompt && provider) change(async () => { await api.askConnect(d.id, prompt, provider); form.reset(); });
              }}>
                <textarea required maxLength={1000} name="prompt" aria-label={d.hostname + "에 보낼 질문"}
                  className="w-full rounded-lg border border-line bg-transparent p-3" defaultValue="2 W로 3시간 사용하면 몇 Wh인가요?" />
                <p className="text-xs text-fg-muted">사용량이 차감될 수 있습니다. PC에서 5분 안에 승인하세요.</p>
                {data.codex_allowed && <button disabled={busy} value="codex" className="btn-primary"><ProviderMark provider="gpt" size={16} />GPT에 질문</button>}
                {data.agy_allowed && <button disabled={busy} value="agy" className="btn-ghost ml-2"><ProviderMark provider="agy" size={16} />Gemini에 질문</button>}
                {data.claude_allowed && <button disabled={busy} value="claude" className="btn-ghost ml-2"><ProviderMark provider="claude" size={16} />Claude에 질문</button>}
              </form>
            </details>}
        </div>)}
      </div>}
    </section>
  );
}

const jobLabel: Record<string, string> = {
  pending: "PC 확인 대기 · Connect가 요청을 받으면 알림이 표시됩니다.",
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
  if (!data.server) return <p className="text-sm text-warn">관리자에게 HTTPS 연결 주소 설정을 요청하세요.</p>;
  return (
    <ol className="space-y-4 text-sm">
      <li className="space-y-2">
        <div className="font-semibold text-fg-strong">1. 이 PC에 RD-AX Connect 설치 <span className="font-normal text-fg-muted">(한 번만)</span></div>
        <div className="flex flex-wrap items-center gap-3">
          <a className="btn-ghost touch" href={data.setup ? "/api/me/connect/setup" : "/api/me/connect/download"}><IconDownload className="h-4 w-4" />{data.setup ? "Windows 설치 파일" : "Windows 설치 ZIP"}</a>
          <span className="text-xs text-fg-muted">{data.setup ? "내려받은 파일을 실행하세요." : "압축을 풀고 Install.cmd를 실행하세요."} 이미 설치했다면 2번으로.</span>
        </div>
        {data.server !== "https://mcp.ziaco.dev" && <details className="max-w-lg text-xs text-fg-muted">
          <summary className="cursor-pointer">연결 서버 주소 (앱에 비어 있을 때만)</summary>
          <div className="mt-2"><CopyLine text={data.server} label="서버 주소를" toast={toast} /></div>
        </details>}
      </li>
      <li className="space-y-2">
        <div className="font-semibold text-fg-strong">2. 연결 코드를 앱에 붙여 넣고 ‘이 PC 연결’</div>
        <div className="flex flex-wrap items-center gap-3">
          <button className="btn-primary touch" disabled={busy} onClick={() => run(async () => setCode((await api.pairDevice()).code))}>
            {data.pending || code ? "새 코드 발급" : "연결 코드 발급"}</button>
          {(data.pending || code) && <button className="btn-ghost touch" disabled={busy} onClick={() => run(async () => { await api.cancelPair(); setCode(""); })}>코드 취소</button>}
        </div>
        {code && <div className="max-w-lg space-y-1">
          <CopyLine key={code} text={code} label="연결 코드를" toast={toast} big />
          <p className="text-xs text-warn">5분 동안 한 번만 쓸 수 있습니다. 다른 사람에게 보여 주지 마세요.</p>
        </div>}
      </li>
    </ol>
  );
}

const PLAN_LABEL: Record<string, string> = {
  max: "Max", pro: "Pro", plus: "Plus", team: "Team", enterprise: "Enterprise", free: "Free", business: "Business",
  // Platform 1.10.0: Codex app-server planType (밑줄은 서버에서 하이픈으로 바꿔 저장)
  go: "Go", prolite: "Pro Lite", promax: "Pro Max", edu: "Edu", "edu-plus": "Edu Plus", "edu-pro": "Edu Pro",
  "self-serve-business-prolite": "Business", "self-serve-business-usage-based": "Business (사용량 기반)",
  "enterprise-cbp-usage-based": "Enterprise", "enterprise-cbp-automation": "Enterprise", ent26: "Enterprise",
  "hc-consumption": "Enterprise", finserv: "Enterprise", law: "Enterprise", sci: "Science", "sci-plus": "Science Plus",
};
const planText = (brand: string, plan?: string) => (plan ? `${brand} ${PLAN_LABEL[plan] ?? plan}` : "");

/** 사용 모델 · 노력 정도. 바꾸는 즉시 저장하고 다음 요청부터 적용된다. */
function ModelPicker({ provider, pc, toast, onSaved }: { provider: "codex" | "claude" | "agy"; pc: ConnectStatus | null; toast: Toast; onSaved: () => void }) {
  const opts = pc?.model_options;
  const cur = pc?.models?.[provider] ?? { model: "", effort: "" };
  const [saving, setSaving] = useState(false);
  if (!opts) return null;
  // 1.17.1: 모델마다 받는 노력 정도가 다르다(PC Codex 목록). 고른 모델이 모르는 값은 감춘다.
  const allowed = (model: string) => opts.models[provider].find((o) => o.id === model)?.efforts;
  const modelEfforts = allowed(cur.model);
  const efforts = opts.efforts[provider].filter((o) => !o.id || modelEfforts == null || modelEfforts.includes(o.id));
  const fromPc = opts.source?.[provider] === "pc";
  const save = async (model: string, effort: string) => {
    const ok = allowed(model);
    if (effort && ok != null && !ok.includes(effort)) effort = "";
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
      <label className="block"><span className="label">노력 정도 <span className="font-normal text-fg-subtle">(높을수록 꼼꼼 · 느림 · 사용량 많음)</span></span>
        <select className="input touch" disabled={saving} value={cur.effort} onChange={(e) => save(cur.model, e.target.value)}>
          {efforts.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
        </select></label>
      <p className="text-sm text-fg-muted sm:col-span-2">
        {fromPc ? "연결한 PC의 공식 CLI가 보고한 모델입니다. 실제 사용 가능 여부는 구독과 사용 한도에 따라 달라질 수 있습니다."
          : "기본 목록을 표시하고 있습니다. 연결한 PC에서 ‘모델 및 계정 새로고침’을 눌러 확인하세요."}
      </p>
    </div>
  );
}

type Pill = "done" | "busy" | "warn" | "off";
function StatePill({ s, children }: { s: Pill; children: ReactNode }) {
  // 4.15.0 10.8: 상태 칩(연결됨 ok · 확인 필요 warn · 진행 run · 미연결 neutral)
  const tone = { done: "ok", busy: "run", warn: "warn", off: "neutral" }[s];
  const shape = { done: "ok", busy: "run", warn: "warn", off: "idle" }[s] as "ok" | "run" | "warn" | "idle";
  return <span className="chip shrink-0" data-tone={tone}><StatusMark shape={shape} live={s === "busy"} />{children}</span>;
}

/** 연결 완료 후 계정 정보 표. 값이 없으면 줄을 숨긴다. */
function AccountInfo({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[5.5rem_1fr] gap-x-4 gap-y-2 rounded-md border border-line px-4 py-3 text-sm">
      {rows.filter(([, v]) => v).map(([k, v]) => <Fragment key={k}><dt className="text-fg-muted">{k}</dt><dd className="min-w-0 break-all text-fg-strong">{v}</dd></Fragment>)}
    </dl>
  );
}

function CardShell({ provider, title, sub, pill, children, foot }: {
  provider: "gpt" | "claude" | "gemini"; title: string; sub: string; pill: ReactNode; children: ReactNode; foot?: ReactNode;
}) {
  return (
    <article className="flex min-w-0 flex-col rounded-lg border border-line-strong bg-surface" aria-label={title}>
      <header className="flex flex-wrap items-center gap-3 border-b border-line px-4 py-4">
        <ProviderMark provider={provider} size={36} />
        <div className="min-w-0 flex-1">
          <h3 className="text-xl font-bold text-fg-strong">{title}</h3>
          <div className="text-sm text-fg-muted">{sub}</div>
        </div>
        {pill}
      </header>
      <div className="min-w-0 flex-1 space-y-4 break-words px-4 py-5">{children}</div>
      {foot && <footer className="flex flex-wrap items-center gap-2 border-t border-line px-5 py-3">{foot}</footer>}
    </article>
  );
}

function SectionLabel({ children }: { children: ReactNode }) {
  return <div className="text-t5 font-semibold text-fg-muted">{children}</div>;
}

type Provider = "codex" | "claude" | "agy";
/** Connect 가 PC에서 실행하는 공식 명령과 같다(Connect.cs InstallSpec). 버튼이 안 될 때만 직접 붙여 넣는다. */
const INSTALL_COMMAND: Record<Provider, string> = {
  codex: "irm https://chatgpt.com/codex/install.ps1 | iex",
  claude: "irm https://claude.ai/install.ps1 | iex",
  agy: "irm https://antigravity.google/cli/install.ps1 | iex",
};
type Device = ConnectStatus["devices"][number];
type Job = NonNullable<Device["job"]>;
const BRAND: Record<Provider, { title: string; label: string; plan: string; sub: string; mark: "gpt" | "claude" | "gemini"; cli: string }> = {
  codex: { title: "GPT 연결", label: "GPT", plan: "ChatGPT", sub: "ChatGPT Plus · Pro · Business 구독 · 내 PC의 Codex", mark: "gpt", cli: "Codex" },
  agy: { title: "Gemini 연결", label: "Gemini", plan: "Google", sub: "Google AI 구독 · 내 PC의 Antigravity", mark: "gemini", cli: "Antigravity CLI" },
  claude: { title: "Claude 연결", label: "Claude", plan: "Claude", sub: "Claude Pro · Max 구독 · 내 PC의 Claude Code", mark: "claude", cli: "Claude Code" },
};
const ago = (sec: number) => fmtAgo(new Date(sec * 1000).toISOString());
const Num = ({ n, done = false }: { n: number | string; done?: boolean }) => (
  <span className={`num mr-2 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${done ? "bg-accent-solid text-fg-on-accent" : "bg-surface-sunken text-fg-secondary"}`}>
    {done ? <Check className="h-3.5 w-3.5" strokeWidth={2.5} /> : n}</span>
);

/** Platform 1.10.0: 구독 연결에 쓸 내 PC. 최신 Connect 를 실행 중인 온라인 PC 만 고른다(사용 PC → 계정 PC → 첫 PC). */
function readyDevice(pc: ConnectStatus | null, prefer?: string) {
  const current = (pc?.devices ?? []).filter((d) => d.version === pc?.version && d.online);
  return current.find((d) => d.id === pc?.route) ?? current.find((d) => d.id === prefer)
    ?? (pc?.route === AUTO_ROUTE ? current.find((d) => d.logins?.codex || d.logins?.claude || d.logins?.agy) : undefined) ?? current[0];
}

/** ① 내 PC 연결. 끝나야 ② 구독 연결 카드가 열린다. */
function PcStep({ pc, error, toast, reload, onOpenPc }: { pc: ConnectStatus | null; error: string; toast: Toast; reload: () => void; onOpenPc: () => void }) {
  const mobile = useIsMobile();
  const devices = pc?.devices ?? [];
  const device = readyDevice(pc);
  const older = devices.find((d) => d.online && pc && olderThan(d.version, pc.version));
  const [open, setOpen] = useState(false);
  let body: ReactNode;
  if (!pc) body = <p className="text-sm text-fg-muted">{error ? (error === SESSION_EXPIRED ? EXPIRED_KEEP_TEXT : error) : "불러오는 중…"}</p>;
  else if (device) body = (
    <div className="flex flex-wrap items-center gap-3 text-sm">
      <span className="text-fg"><b className="text-fg-strong">{device.hostname}</b> · RD-AX Connect v{device.version} · 켜짐</span>
      {!mobile && pc.server && <button className="btn-ghost touch ml-auto text-sm" onClick={() => setOpen(!open)}>{open ? "접기" : "다른 PC 추가"}</button>}
      <button className="text-sm text-fg-muted underline-offset-2 hover:text-fg hover:underline" onClick={onOpenPc}>PC 관리</button>
      {open && <div className="w-full pt-2"><PairSteps data={pc} toast={toast} onChanged={reload} /></div>}
    </div>);
  else if (older) body = (
    <p className="text-sm leading-relaxed text-warn">{older.hostname}의 RD-AX Connect(v{older.version})를 v{pc.version}으로 올려야 구독을 연결할 수 있습니다. {olderThan(older.version, "0.8.0")
      ? "이번 한 번만 ‘내 PC’ 탭의 설치 파일로 다시 설치하세요." : "PC 작업 표시줄의 RD-AX Connect 아이콘 → ‘업데이트 확인’을 누르세요. 결과는 Connect 창과 알림에 표시됩니다."}</p>);
  else if (devices.length) body = (
    <p className="text-sm leading-relaxed text-fg-secondary">등록한 PC({devices.map((d) => d.hostname).join(", ")})가 꺼져 있습니다. PC에서 RD-AX Connect를 켜면 바로 다음 단계로 넘어갑니다.</p>);
  else body = <>
    <p className="text-sm leading-relaxed text-fg-secondary">GPT · Claude · Gemini 구독은 모두 <b className="text-fg-strong">내 PC</b>의 공식 프로그램(Codex · Claude Code · Antigravity)으로 로그인하고 실행합니다. 처음 한 번만 PC 프로그램을 설치하고 연결하세요.</p>
    {mobile ? <p className="text-sm text-fg-muted">PC 등록은 회사 PC의 대시보드에서 진행하세요.</p> : <PairSteps data={pc} toast={toast} onChanged={reload} />}
  </>;
  return (
    <article className={`rounded-lg border bg-surface ${device ? "border-ok-icon/30" : "border-line-strong"}`} aria-label="내 PC 연결">
      <header className="flex items-center gap-3 border-b border-line px-5 py-3">
        <Num n={1} done={!!device} />
        <h3 className="text-lg font-bold text-fg-strong">내 PC 연결</h3>
        <span className="ml-auto">{device ? <StatePill s="done">연결됨</StatePill> : older ? <StatePill s="warn">업데이트 필요</StatePill>
          : devices.length ? <StatePill s="off">PC 꺼짐</StatePill> : <StatePill s="off">미연결</StatePill>}</span>
      </header>
      <div className="px-5 py-4">{body}</div>
    </article>
  );
}

/** 1.14.0: 연결 상태를 네 층으로 나눠 보여 준다. 어느 층이 끊겼는지 알아야 다음 행동이 정해진다.
 *  ① PC 켜짐 ② 계정 로그인 ③ 마지막 응답 확인 ④ 최근 AX 작업(서버가 끝난 작업을 약 5분만 보관하므로 그 안의 것만).
 *  작업이 실패해도 계정 연결이 끊겼다고 쓰지 않는다. */
type Layer = { k: string; s: "ok" | "warn" | "bad" | "off" | "busy"; v: ReactNode };
const JOB_STATE: Record<string, [Layer["s"], string]> = {
  pending: ["busy", "PC에서 승인 대기"], running: ["busy", "PC에서 실행 중"], complete: ["ok", "성공 · 결과 전송됨"],
  withheld: ["ok", "완료 · 결과는 PC에만 보관"], decline: ["warn", "PC에서 거절함"], quota: ["warn", "GPT 한도 도달 · Claude로 이어 감"],
  failed: ["bad", "실패"],
};
export function connectLayers(provider: Provider, device: Device | undefined, loggedIn: boolean, acctAt: number | undefined,
  lastCheck: { ok: boolean; detail: string; checked_at: number } | undefined, checking: boolean): Layer[] {
  const job = device?.job && device.job.provider === provider && (device.job.kind ?? "ask") === "ask" && !device.job.check ? device.job : null;
  const js = job ? JOB_STATE[job.state] ?? ["off", job.state] : null;
  const failure = (job as { failure?: string } | null)?.failure;
  return [
    { k: "내 PC", s: device ? (device.online ? "ok" : "off") : "off", v: device ? `${device.hostname} · ${device.online ? "켜짐" : "꺼짐"}` : "연결 전" },
    { k: "계정 로그인", s: loggedIn ? "ok" : "off", v: loggedIn ? `확인됨${acctAt ? ` · ${ago(acctAt)}` : ""}` : "로그인 전" },
    { k: "응답 확인", s: checking ? "busy" : lastCheck ? (lastCheck.ok ? "ok" : "bad") : "off",
      v: checking ? "확인 중" : lastCheck ? `${lastCheck.ok ? "답변 받음" : lastCheck.detail} · ${ago(lastCheck.checked_at)}` : "아직 확인 전" },
    { k: "최근 AX 작업", s: js ? js[0] : "off",
      v: js ? <>{js[1]}{job!.state === "failed" && <span className="block text-xs text-fg-muted">
        {failure ? `${failure} · ` : ""}계정 연결은 그대로입니다. PC의 RD-AX Connect 창에서 내용을 확인하고 대시보드에서 다시 요청하세요.</span>}</>
        : "최근 5분 안의 기록 없음" },
  ];
}
const LAYER_MARK: Record<Layer["s"], [MarkShape, string]> = {
  ok: ["ok", "text-ok"], busy: ["run", "text-run"], warn: ["warn", "text-warn"], bad: ["stop", "text-danger"], off: ["idle", "text-fg-subtle"],
};
function LayerList({ layers }: { layers: Layer[] }) {
  return (
    <dl className="grid grid-cols-[7.5rem_minmax(0,1fr)] gap-x-3 gap-y-2 rounded-md border border-line bg-canvas px-4 py-3 text-sm" aria-label="연결 상태 단계">
      {layers.map((l) => (
        <div key={l.k} className="contents">
          <dt className="flex items-center gap-2 text-fg-muted"><StatusMark shape={LAYER_MARK[l.s][0]} className={LAYER_MARK[l.s][1]} />{l.k}</dt>
          <dd className={l.s === "bad" ? "text-danger" : "text-fg"}>{l.v}</dd>
        </div>
      ))}
    </dl>
  );
}

/** ② GPT · Claude 같은 방식: 버튼 → 공식 로그인 페이지 → 로그인 확인 → 응답 확인(자동) → 연결 완료 */
function ConsentNotice() {
  return <p className="mt-2 text-xs leading-relaxed text-fg-muted">
    <strong className="text-fg">주의</strong> 구독을 연결하거나 이 PC 사용을 켜면 내 AX 요청을 매번 묻지 않고
    개인 GPT·Claude로 실행하고 결과를 AX에 전송하는 데 동의합니다. 개인 구독 사용량이 차감되며 공유 과제의 결과는 팀원이 볼 수 있습니다.
    Gemini는 기본적으로 매번 승인합니다. 구독별 승인 설정을 바꾸거나 연결을 해제할 수 있습니다. 설치는 반드시 PC에서 직접 승인하세요.
  </p>;
}

function ProviderCard({ provider, pc, toast, reload, legacy }: { provider: Provider; pc: ConnectStatus | null; toast: Toast; reload: () => void; legacy?: ReactNode }) {
  const mobile = useIsMobile();
  const b = BRAND[provider];
  const [busy, setBusy] = useState("");
  const latest = pc?.accounts?.[provider];
  const device = pc?.devices.find(d => d.online && d.job?.provider === provider && ["login","check","install"].includes(d.job.kind || ""))
    ?? readyDevice(pc, latest?.device);
  const local = device?.accounts?.[provider];
  const acct = device && local ? {...local, device: device.id, hostname: device.hostname} : latest;
  const allowed = pc?.[`${provider}_allowed`];
  const ask = device?.approval?.[provider] ?? provider === "agy";
  const installAllowed = pc?.install_allowed?.[provider];
  const install = () => device && act("install", () => api.installProvider(device.id, provider, mobile), "PC의 설치 요청을 확인하세요.");
  const mine = device?.job && (device.job.provider === provider || device.job.batch?.includes(provider)) ? device.job : null;
  const missing = acct?.installed === false;
  const job = mine && (mine.kind === "login" || mine.kind === "status" || mine.kind === "install") ? mine : null;
  const checkJob = mine?.check && ["pending", "running"].includes(mine.state) ? mine : null;
  const installing = !!job && job.kind === "install" && ["pending", "running"].includes(job.state);
  const loginWaiting = !!job && job.kind === "login" && ["pending", "running"].includes(job.state);
  const loggedIn = !!acct?.logged_in && !!device && acct.device === device.id;
  const on = loggedIn && (pc?.route === device!.id || pc?.route === AUTO_ROUTE);
  const check = pc?.checks?.[provider];
  const lastCheck = device && check && (check.device ? check.device === device.id : check.hostname === device.hostname)
    ? check : undefined;
  const checkFailed = !!lastCheck && !lastCheck.ok && !checkJob;
  const canRecheck = !device?.job || ((!!device.job.check || ["install","login","status"].includes(device.job.kind || "")) && !["pending", "running"].includes(device.job.state));

  const act = async (kind: string, task: () => Promise<unknown>, msg?: string) => {
    setBusy(kind);
    try { await task(); if (msg) toast(msg, "info"); reload(); } catch (e: any) { toast(e.message, "err"); } finally { setBusy(""); }
  };
  const connect = () => device && act("login", async () => {
    if (loggedIn) { await api.routeConnect(device.id); return; }
    await api.connectAccount(device.id, provider, "login");
  }, loggedIn ? `${b.label} 사용을 켰습니다.` : `${b.label} 로그인 주소를 준비합니다. 잠시만 기다리세요.`);
  const refreshAcct = () => device && act("status", () => api.connectAccount(device.id, provider, "status"), `PC에서 ${b.label} 계정을 다시 읽습니다.`);
  const recheck = () => device && act("check", () => api.checkConnect(device.id, provider), "PC의 RD-AX Connect 창에서 ‘확인 실행’을 눌러 승인하세요.");
  const stopUse = () => {
    if (!window.confirm(pc?.route === AUTO_ROUTE
      ? `내 기기 자동 배정을 끄고 AX 작업에 내 PC를 쓰지 않을까요? 각 PC의 ${b.cli} 로그인은 그대로 남습니다.`
      : `이 PC에서 AX 작업이 멈춥니다. 모든 구독에서 이 PC 사용이 꺼지고, PC의 ${b.cli} 로그인은 그대로 남습니다. 계속할까요?`)) return;
    act("off", () => api.routeConnect(""));
  };

  const needsGeminiSetup = provider === "agy" && pc?.agy_availability === "setup_required";
  const pill = !pc ? <StatePill s="off">확인 중</StatePill>
    : needsGeminiSetup ? <StatePill s="warn">서버 활성화 필요</StatePill>
    : !allowed ? <StatePill s="off">사용 제한</StatePill>
    : installing ? <StatePill s="busy">{job.state === "pending" ? "PC 설치 승인 대기" : "설치 중"}</StatePill>
    : job && ["failed", "decline"].includes(job.state) && (job.kind !== "install" || !acct?.installed) ? <StatePill s="warn">확인 필요</StatePill>
    : loginWaiting ? <StatePill s="busy">로그인 중</StatePill> : checkJob ? <StatePill s="busy">응답 확인 중</StatePill>
    : checkFailed ? <StatePill s="warn">응답 확인 실패</StatePill>
    : on ? (lastCheck?.ok ? <StatePill s="done">연결 완료</StatePill> : <StatePill s="warn">응답 미확인</StatePill>)
    : loggedIn ? <StatePill s="warn">사용 꺼짐</StatePill> : <StatePill s="off">{acct?.installed === false ? "설치 안 됨" : acct?.installed ? "로그인 필요" : "미연결"}</StatePill>;

  let body: ReactNode;
  if (!pc) body = <p className="text-sm text-fg-muted">불러오는 중…</p>;
  else if (needsGeminiSetup) body = <p className="text-sm text-warn">서버에서 Gemini 개인 구독 연결을 아직 활성화하지 않았습니다. 운영 설정이 적용되면 연결할 수 있습니다.</p>;
  else if (!allowed) body = <p className="text-sm text-warn">관리자가 {b.label} 개인 구독 사용을 제한했습니다. 관리자에게 요청하세요.</p>;
  else if (!device) body = <p className="flex items-center gap-2 text-sm text-fg-muted"><IconLock className="h-4 w-4" />① 내 PC 연결을 먼저 마치면 이 단계가 열립니다.</p>;
  else if (installing) body = <div role="status" className="space-y-2 text-sm text-run">
    <p>{job.state === "pending"
      ? <>{device.hostname} 화면에 설치 확인 창이 뜹니다(최대 15초). <b>[{job.batch?.length ? "모두 설치" : "설치"}]</b>를 한 번 누르세요.</>
      : <>{device.hostname}에서 설치하는 중입니다. 몇 분 걸릴 수 있습니다. 끝나면 로그인이 이어집니다.</>}</p>
    {job.state === "pending" && <button className="btn-ghost" onClick={() => act("cancel", () => api.clearConnect(device.id, job.id))}>취소</button>}
  </div>;
  else if (loginWaiting) body = <LoginSteps key={job!.id} provider={provider} device={device} job={job!} toast={toast} reload={reload}
    onCancel={() => act("cancel", () => api.clearConnect(device.id, job!.id))} />;
  else if (loggedIn) body = <>
    {checkJob && <p className="flex items-center gap-2 rounded-md border border-run-icon/30 bg-run-tint px-4 py-3 text-sm text-run">
      <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" />{checkJob.auto
        ? `로그인을 확인했습니다. ${device.hostname}에서 짧은 확인 질문으로 응답을 확인하는 중입니다.`
        : checkJob.state === "pending" ? "PC의 RD-AX Connect 창에서 ‘확인 실행’을 눌러 승인하세요." : "PC에서 답변을 기다리는 중입니다."}</p>}
    <LayerList layers={connectLayers(provider, device, loggedIn, acct!.checked_at, lastCheck, !!checkJob)} />
    <AccountInfo rows={[
      ["계정", acct!.account ? <span className="mono">{acct!.account}</span> : `${b.plan} 로그인 확인됨`],
      ...(provider !== "agy" ? [["요금제", planText(b.plan, acct!.plan)] as [string, ReactNode]] : []),
      ["남은 한도", local?.usage?.filter(u => provider !== "agy" || /gemini/i.test(u.group)).length ? local.usage.filter(u => provider !== "agy" || /gemini/i.test(u.group)).map(u => {
        const reset = u.resets_at ? new Date(u.resets_at) : null;
        const observed = u.observed_at ? new Date(u.observed_at) : null;
        const valid = (d: Date | null) => d && !Number.isNaN(d.getTime());
        const expired = valid(reset) && reset!.getTime() <= Date.now();
        return <div key={u.group + u.window}>{u.window === "5h" ? "5시간" : "주간"} {expired ? "갱신 필요" : `${Math.round(u.remaining * 100)}% 남음`}
          {valid(reset) && !expired && <span className="text-fg-muted"> · 초기화 {reset!.toLocaleString("ko-KR")}</span>}
          {valid(observed) && <span className="text-fg-muted"> · 확인 {observed!.toLocaleString("ko-KR")}</span>}</div>;
      }) : "미확인"],
      ["연결 위치", `내 PC · ${acct!.hostname}`],
    ]} />
    {!acct!.plan && acct!.account && provider === "codex" && <p className="text-xs text-fg-muted">요금제가 보이지 않으면 PC의 Codex를 최신 버전으로 업데이트한 뒤 ‘계정 다시 읽기’를 누르세요.</p>}
    {on && !checkJob && !lastCheck?.ok && <button className="btn-ghost touch" disabled={!!busy || mobile || !canRecheck} onClick={recheck}>
      {busy === "check" ? <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" /> : null}{checkFailed ? "다시 확인" : "응답 확인"}</button>}
    {!on && <div className="flex flex-wrap items-center gap-3 rounded-md border border-warn-icon/30 px-4 py-3 text-sm text-warn">
      PC에 로그인되어 있지만 AX 작업에 아직 쓰지 않습니다.
      <button className="btn-primary touch ml-auto" disabled={!!busy || mobile} onClick={connect}>이 PC로 {b.label} 사용</button></div>}
    {on && <div className="space-y-2 border-t border-line pt-3">
      <label className="flex items-center gap-2 text-sm text-fg-strong">
        <input type="checkbox" checked={ask} disabled={!!busy || mobile}
          onChange={() => act("approval", () => api.providerApproval(device.id, provider, !ask))} />
        {b.label} 작업 매번 승인
      </label>
      <p className="text-xs text-fg-muted">PC에서 매번 승인으로 설정하면 구독 설정과 관계없이 승인해야 합니다.</p>
      <p className="text-sm text-fg">이 PC의 AX 작업 · {device.ax_consent == null ? "기존 Connect 설정 적용 중" : device.ax_consent ? "자동 실행 및 결과 전송" : "매번 승인"}</p>
      <button className="btn-ghost touch" disabled={!!busy || mobile}
        onClick={() => act("consent", () => api.routeConnect(device.id, !device.ax_consent), "이 PC의 전체 구독 작업 설정을 변경했습니다.")}>
        {device.ax_consent ? "매번 승인으로 변경" : "자동 실행 및 결과 전송 켜기"}
      </button>
      {device.ax_consent == null && <button className="btn-ghost touch" disabled={!!busy || mobile}
        onClick={() => act("consent", () => api.routeConnect(device.id, false))}>매번 승인으로 변경</button>}
    </div>}
    <SectionLabel>기본 모델 · 추론 정도</SectionLabel>
    <ModelPicker provider={provider} pc={pc} toast={toast} onSaved={reload} />
    {provider === "codex" && <p className="text-xs text-fg-muted">Codex에서 지원하도록 설정한 옵션입니다. 연결 확인은 계정의 기본 모델과 추론 설정으로 진행합니다.</p>}
  </>;
  else body = <>
    {checkFailed && <p className="text-sm text-danger">{lastCheck.detail}</p>}
    {missing
      ? <p className="text-sm leading-relaxed text-fg-secondary"><b className="text-fg-strong">{device.hostname}</b>에 {b.cli}가 없습니다. {installAllowed
        ? "버튼을 누르고 PC에 뜨는 확인 창에서 [설치]를 누르면 설치부터 로그인까지 이어집니다."
        : "관리자가 자동 설치를 막아 두었습니다. 관리자에게 설치 허용을 요청하거나 아래 방법으로 직접 설치하세요."}</p>
      : <p className="text-sm leading-relaxed text-fg-secondary">{b.plan} 로그인 페이지에서 내 계정으로 로그인하면 <b className="text-fg-strong">{device.hostname}</b>의 공식 {b.cli}가 로그인을 마치고, 응답 확인까지 자동으로 이어집니다. 로그인 정보는 그 PC에만 저장됩니다.</p>}
    {job?.kind === "install" && !acct?.installed && <p className="text-sm text-warn">{job.state === "decline" ? "PC에서 설치를 취소했습니다. 다시 누르면 처음부터 진행합니다." : "설치를 마치지 못했습니다. 다시 눌러 보고, 계속 안 되면 아래 방법으로 직접 설치하세요."}</p>}
    {job && job.kind !== "install" && job.state !== "complete" && !missing && <p className="text-sm text-warn">{job.state === "decline" ? "PC에서 로그인을 취소했습니다." : "PC에서 로그인을 마치지 못했습니다."} 다시 눌러 주세요.</p>}
    {job?.state === "complete" && acct?.installed && !acct.logged_in && job.kind !== "install" && <p className="text-sm text-warn">로그인이 확인되지 않았습니다. 로그인 페이지에서 승인을 마친 뒤 다시 눌러 주세요.</p>}
    {(!missing || installAllowed) && <button className="btn-primary touch w-full justify-center py-2.5 text-base sm:w-auto" disabled={!!busy || mobile || !canRecheck}
      onClick={missing ? install : connect} title={mobile ? "PC 화면에서 연결하세요." : undefined}>
      {busy === "login" || busy === "install" ? <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" /> : <ProviderMark provider={b.mark} size={18} />}
      {missing ? `${b.cli} 설치하고 연결` : b.title}</button>}
    {provider === "agy" && !missing && <button className="btn-ghost touch" disabled={!!busy || !canRecheck}
      onClick={() => act("login", () => api.connectAccount(device.id, "agy", "login", true))}>다른 기기에서 Google 로그인 · 코드 입력</button>}
    {!missing && installAllowed && (job?.state === "failed" || (latest?.device === device.id && latest.method === "update_required")) && <button className="btn-ghost touch" disabled={!!busy || mobile || !canRecheck} onClick={install}>
      <IconDownload className="h-4 w-4" />{b.cli} 다시 설치</button>}
    {missing && <Disclosure key={installAllowed ? "auto" : "manual"} defaultOpen={!installAllowed} className="text-sm text-fg-muted" summary="버튼이 안 될 때 직접 설치하기">
      <div className="space-y-2 pt-2">
        <p>PC의 시작 메뉴에서 PowerShell을 열고 아래 한 줄을 붙여 넣으세요. 끝나면 ‘설치 다시 확인’을 누르세요.</p>
        <CopyLine text={INSTALL_COMMAND[provider]} label="설치 명령을" toast={toast} />
        <button className="btn-ghost touch" disabled={!!busy || mobile || !canRecheck} onClick={refreshAcct}><IconRefresh className="h-4 w-4" />설치 다시 확인</button>
      </div>
    </Disclosure>}
    {!canRecheck && !job && <p className="text-xs text-fg-muted">{["pending", "running"].includes(device.job?.state || "")
      ? "PC에서 처리 중인 다른 요청이 끝나면 연결할 수 있습니다."
      : "직전 요청 기록이 정리되면(최대 5분) 연결할 수 있습니다. 잠시 뒤 다시 누르세요."}</p>}
  </>;

  return (
    <CardShell provider={b.mark} title={b.title} sub={b.sub} pill={pill}
      foot={pc && allowed && device && loggedIn && !loginWaiting ? <>
        <button className="btn-ghost touch text-sm" disabled={!!busy || !canRecheck} onClick={refreshAcct}>{busy === "status" ? <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" /> : <IconRefresh className="h-4 w-4" />}모델 및 계정 새로고침</button>
        {on && !mobile && <button className="btn-danger touch ml-auto text-sm" disabled={!!busy} onClick={stopUse}>연결 해제</button>}
      </> : undefined}>
      {latest?.device === device?.id && latest?.method === "update_required" && <p className="text-sm text-warn">Antigravity CLI 1.5.22 이상으로 업데이트하세요.</p>}
      {body}
      {legacy}
    </CardShell>
  );
}

/** 로그인 ①②③. 주소 · 코드는 PC의 공식 CLI 가 만든 것(서버가 OpenAI · Anthropic 주소인지 확인)이다.
 *  GPT: Codex 기기 코드를 OpenAI 페이지에 입력. Claude: claude.ai 가 보여 준 코드를 여기 붙여 넣으면 PC의 CLI 로만 전달(저장 · 기록 없음). */
function LoginSteps({ provider, device, job, toast, reload, onCancel }: {
  provider: Provider; device: Device; job: Job; toast: Toast; reload: () => void; onCancel: () => void;
}) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    if (!code.trim()) return;
    setBusy(true);
    try { await api.claudeLoginCode(device.id, job.id, code.trim()); setCode(""); toast("코드를 PC로 보냈습니다. 확인 중입니다.", "info"); reload(); }
    catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };
  const ready = provider === "codex" ? !!job.login_url && !!job.user_code : !!job.login_url;
  return (
    <div className="space-y-3 rounded-md border border-line-strong bg-canvas p-4">
      {!ready ? (
        <div className="space-y-2 text-sm text-fg-secondary">
          <p className="flex items-center gap-2"><Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" />{device.hostname}에서 {BRAND[provider].plan} 로그인 {provider === "codex" ? "코드" : "주소"}를 준비하는 중…</p>
          {provider === "agy" && <p>PC 로그인은 해당 PC의 브라우저에서 마치세요. 원격 로그인은 주소가 표시되면 코드를 입력하세요.</p>}
          {provider === "codex" && <p>코드를 받을 수 없으면 Connect가 이 PC에서 Codex의 공식 브라우저 로그인을 열도록 안내합니다.</p>}
        </div>
      ) : provider === "codex" ? (
        <>
          <div className="flex items-center text-sm text-fg-strong"><Num n={1} />아래 1회용 코드를 복사하세요</div>
          <CopyLine text={job.user_code!} label="1회용 코드를" toast={toast} big />
          <div className="flex items-center text-sm text-fg-strong"><Num n={2} />OpenAI 페이지에서 ChatGPT 계정으로 로그인하고 코드를 입력하세요</div>
          <a className="btn-primary touch inline-flex" href={job.login_url} target="_blank" rel="noopener noreferrer">
            <IconOpen className="h-4 w-4" />OpenAI 로그인 페이지 열기</a>
          <div className="flex items-center text-sm text-fg-secondary"><Num n={3} /><Loader2 className="mr-2 h-4 w-4 animate-spin motion-reduce:animate-none" />승인되면 응답 확인까지 자동으로 이어집니다</div>
        </>
      ) : job.code_sent ? (
        <div className="flex items-center gap-2 text-sm text-fg"><Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" />로그인 확인 중… 끝나면 응답 확인까지 자동으로 이어집니다.</div>
      ) : (
        <>
          <div className="flex items-center text-sm text-fg-strong"><Num n={1} />{BRAND[provider].plan} 로그인 페이지에서 내 계정으로 로그인하세요</div>
          <a className="btn-primary touch inline-flex" href={job.login_url} target="_blank" rel="noopener noreferrer">
            <IconOpen className="h-4 w-4" />{BRAND[provider].plan} 로그인 페이지 열기</a>
          <div className="flex items-center text-sm text-fg-strong"><Num n={2} />[Authorize] 후 화면에 나온 코드를 복사해 붙여 넣으세요</div>
          <input className="input mono" autoComplete="off" spellCheck={false} value={code} onChange={(e) => setCode(e.target.value)}
            placeholder="공식 로그인 페이지에 표시된 인증 코드" onKeyDown={(e) => { if (e.key === "Enter") submit(); }} aria-label={BRAND[provider].label + " 인증 코드"} />
          <div className="flex items-center gap-2">
            <Num n={3} />
            <button className="btn-primary touch" disabled={!code.trim() || busy} onClick={submit}>{busy ? <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" /> : null}연결 완료</button>
          </div>
        </>
      )}
      <div className="flex items-center gap-2 border-t border-line pt-3 text-xs text-fg-muted">
        <span>코드는 한 번만 쓰이고 저장되지 않습니다.</span>
        <button className="btn-ghost touch ml-auto px-2 py-1 text-xs" onClick={onCancel} disabled={job.state === "running" && !!job.code_sent}>취소</button>
      </div>
    </div>
  );
}

/** Platform 1.10.0: 「구독 연결」 탭 — ① 내 PC 연결 → ② GPT · Claude 구독 연결(같은 방식, 응답 확인 자동). */
function SubscriptionHub({ toast, revision, onChanged, onOpenPc, onOpenAdv }: { toast: Toast; revision: number; onChanged: () => void; onOpenPc: () => void; onOpenAdv: () => void }) {
  const [c, setC] = useState<AiConnection | null>(null);
  const load = useCallback(() => { api.aiConnection().then(setC).catch(() => setC(null)); }, []);
  useEffect(() => { load(); const t = window.setInterval(load, 15000); return () => window.clearInterval(t); }, [load, revision]);
  const { data: pc, error, refresh } = useConnectStatus(revision);
  const reload = () => { load(); refresh(); };
  void onChanged;
  const readyPc = readyDevice(pc);
  const ready = !!readyPc;
  const [sorting, setSorting] = useState(false);
  const order: Provider[] = pc?.priority ?? ["codex", "claude", "agy"];
  const swap = async (from: number, to: number) => {
    if (sorting || !pc || from < 0 || from === to) return;
    const next = [...order];
    next.splice(to, 0, ...next.splice(from, 1));
    // 10.8 「Preview people affected」: 바꾸기 전에 바뀌는 실행 순서를 보인다
    if (!window.confirm(`다음 PC 요청부터 ${next.map((p, k) => `${k + 1}순위 ${BRAND[p].label}`).join(" · ")} 순서로 실행됩니다. 바꿀까요?`)) return;
    setSorting(true);
    try { await api.setPriority(next[0], next); await refresh(); toast("다음 PC 요청부터 적용합니다.", "ok"); }
    catch (e: any) { toast(e.message, "err"); } finally { setSorting(false); }
  };
  const hosted = c?.profiles.find((x) => x.engine === "codex");
  const legacy = hosted?.status === "connected" ? (
    <p className="text-xs leading-relaxed text-fg-muted">이전 방식(서버 로그인)으로 연결한 ChatGPT{hosted.account_hint ? ` (${hosted.account_hint})` : ""}가 남아 있습니다. PC를 사용하지 않을 때만 쓰이며 <button className="underline underline-offset-2 hover:text-fg" onClick={onOpenAdv}>고급 설정</button>에서 관리합니다.</p>
  ) : undefined;
  return (
    <section className="space-y-5 px-6 py-6 max-md:px-3 max-md:py-4" aria-labelledby="sub-hub">
      <div>
        <h2 id="sub-hub" className="text-2xl font-bold text-fg-strong">내 AI 구독 연결</h2>
        <p className="mt-1 text-sm text-fg-muted">① 내 PC를 연결한 뒤 ② 구독을 연결합니다. 로그인이 끝나면 응답 확인까지 자동으로 진행되고, 이후 내 요청은 팀 API 키 대신 내 구독으로 처리됩니다.</p>
        <ConsentNotice />
      </div>
      {/* 4.15.0 10.8: 지금 실제로 쓰이는 값 한 줄 */}
      <p className="rounded-lg bg-surface-sunken px-4 py-3 text-sm text-fg" aria-live="polite">
        {readyPc
          ? <>AX 작업은 지금 <b className="font-semibold text-fg-strong">{BRAND[order[0]].label}</b> · 내 PC({readyPc.hostname})로 실행됩니다{order[1] && <span className="text-fg-muted"> · 다음: {BRAND[order[1]].label}</span>}</>
          : <>지금 응답할 수 있는 내 PC가 없습니다. 내 PC를 연결하거나 켜면 실제 실행 경로가 여기에 표시됩니다.</>}
      </p>
      <PcStep pc={pc} error={error} toast={toast} reload={reload} onOpenPc={onOpenPc} />
      <div className={ready ? "" : "opacity-70"}>
        <div className="mb-3 flex items-center"><Num n={2} /><h3 className="text-lg font-bold text-fg-strong">구독 연결</h3>
          {!ready && <span className="ml-3 text-sm text-fg-muted">내 PC 연결 후 진행합니다</span>}</div>
        <SetupAll pc={pc} order={order} toast={toast} refresh={refresh} />
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2 2xl:grid-cols-3">
          {order.map((provider, i) => <div key={provider} className="min-w-0 space-y-2"
            onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); void swap(order.indexOf(e.dataTransfer.getData("application/x-rdax") as Provider), i); }}>
            {/* 4.15.0 10.8: 순위 칩 + 위 · 아래 단추. 끌기 손잡이는 정밀 포인터에서만 */}
            <div className="flex items-center gap-2">
              <span draggable={!!pc && !sorting} onDragStart={e => e.dataTransfer.setData("application/x-rdax", provider)}
                className="cursor-grab text-fg-subtle [@media(pointer:coarse)]:hidden" aria-hidden="true"><GripVertical className="h-4 w-4" /></span>
              <span className="chip" data-tone={i === 0 ? "accent" : undefined}>{i + 1}순위</span>
              <span className="text-t5 text-fg-muted">{BRAND[provider].label}</span>
              <span className="ml-auto flex gap-1">
                <button type="button" className="btn-ghost touch h-8 w-8 p-0" disabled={!pc || sorting || i === 0} onClick={() => swap(i, i - 1)} aria-label={`${BRAND[provider].label} 순위 올리기`}><ChevronUp className="h-4 w-4" /></button>
                <button type="button" className="btn-ghost touch h-8 w-8 p-0" disabled={!pc || sorting || i === order.length - 1} onClick={() => swap(i, i + 1)} aria-label={`${BRAND[provider].label} 순위 내리기`}><ChevronDown className="h-4 w-4" /></button>
              </span>
            </div>
            <ProviderCard provider={provider} pc={pc} toast={toast} reload={reload} legacy={provider === "codex" ? legacy : undefined} />
          </div>)}
        </div>
      </div>
      <div className="rounded-md border border-line bg-surface px-4 py-3 text-sm leading-relaxed text-fg-muted">
        <b className="text-fg-secondary">어느 구독이 먼저 쓰이나요?</b> 순위 버튼을 끌거나 눌러 순서를 바꾸세요. 작업에 맞는 계열을 먼저 찾고, 그 외에는 로그인된 구독을 지정 순서로 사용합니다. 한도에 도달한 구독은 5분간 건너뜁니다. 요청은 내 PC에서 처리되며 PC가 꺼져 있으면 팀 API로 몰래 넘기지 않습니다.
      </div>
    </section>
  );
}

/** 4.27.0: 없는 프로그램은 PC에서 한 번 승인받아 모두 설치하고, 이어서 구독 로그인을 하나씩 연다.
 *  한 PC만 다룬다. 한 구독이 실패하거나 취소돼도 다음 구독으로 넘어간다. */
function SetupAll({pc, order, toast, refresh}: {
  pc: ConnectStatus | null; order: Provider[]; toast: Toast; refresh: () => Promise<void>;
}) {
  const mobile = useIsMobile();
  const device = readyDevice(pc);
  const [phase, setPhase] = useState<"" | "install" | Provider>("");
  const seq = useRef(0);
  useEffect(() => () => { seq.current++; }, []);
  const missingOf = (status: ConnectStatus, d: Device) => order.filter(p =>
    status[`${p}_allowed`] && status.install_allowed?.[p] && !d.logins?.[p] && !d.accounts?.[p]?.installed);
  const loginOf = (status: ConnectStatus, d: Device) => order.filter(p =>
    status[`${p}_allowed`] && !d.logins?.[p] && d.accounts?.[p]?.installed);
  const setup = async () => {
    if (!device || !pc) return;
    const generation = ++seq.current;
    const stopped = () => seq.current !== generation;
    // 이 PC의 요청이 끝날 때까지 기다린다. 중단하면 null
    const settle = async () => {
      for (let misses = 0;;) {
        await new Promise(resolve => window.setTimeout(resolve, 2200));
        if (stopped()) return null;
        let status: ConnectStatus;
        try { status = await api.connectStatus(); misses = 0; }
        catch (e) { if (++misses >= 3) throw e; continue; }
        if (stopped()) return null;
        const target = status.devices.find(d => d.id === device.id);
        if (!target?.online) throw new Error("PC 연결이 끊겼습니다. PC의 RD-AX Connect를 확인하세요.");
        if (!target.job || !["pending", "running"].includes(target.job.state)) return { status, target };
      }
    };
    const failed: string[] = [];
    try {
      let now = { status: pc, target: device };
      if (missingOf(pc, device).length) {
        setPhase("install");
        const { id } = await api.installAllProviders(device.id);
        await refresh();
        const done = await settle();
        if (!done) return;
        if (done.target.job?.id !== id || done.target.job.state === "decline") throw new Error("설치를 취소했습니다.");
        now = done;
        failed.push(...missingOf(done.status, done.target).map(p => `${BRAND[p].cli} 설치`));
      }
      for (const provider of loginOf(now.status, now.target)) {
        setPhase(provider);
        await api.connectAccount(device.id, provider, "login");
        await refresh();
        const done = await settle();
        if (!done) return;
        if (!done.target.logins?.[provider]) failed.push(`${BRAND[provider].label} 로그인`);
      }
      if (failed.length) toast(`마치지 못한 항목: ${failed.join(", ")}. 해당 카드에서 다시 시도하세요.`, "err");
      else toast("설치와 구독 연결을 마쳤습니다.", "ok");
    } catch (e) {
      if (!stopped()) toast(e instanceof Error ? e.message : "연결 오류", "err");
    } finally {
      if (!stopped()) { setPhase(""); void refresh(); }
    }
  };
  if (!pc || !device || mobile) return null;
  const missing = missingOf(pc, device);
  const rest = loginOf(pc, device);
  if (!missing.length && !rest.length && !phase) return null;
  return <div className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-3 rounded-lg border border-line-strong bg-surface px-5 py-4">
    <div className="min-w-0 flex-1 basis-72">
      <p className="font-semibold text-fg-strong">{phase === "install" ? "PC에 설치하는 중" : phase ? `${BRAND[phase].label} 로그인 차례`
        : missing.length ? `이 PC에 없는 프로그램: ${missing.map(p => BRAND[p].cli).join(", ")}` : `아직 연결하지 않은 구독: ${rest.map(p => BRAND[p].label).join(", ")}`}</p>
      <p className="mt-1 text-sm leading-relaxed text-fg-muted" role="status">{phase === "install" ? `${device.hostname} 화면의 확인 창에서 [모두 설치]를 한 번 누르세요. 설치는 몇 분 걸릴 수 있습니다.`
        : phase ? "아래 카드의 안내대로 로그인하세요. 쓰지 않는 구독은 카드에서 취소하면 다음으로 넘어갑니다."
        : missing.length ? "PowerShell을 열 필요가 없습니다. PC에 뜨는 확인 창에서 한 번만 승인하면 모두 설치하고 로그인까지 차례로 이어집니다."
        : "구독 로그인을 하나씩 차례로 엽니다."}</p>
    </div>
    {phase ? <button className="btn-ghost touch" onClick={() => { seq.current++; setPhase(""); void refresh(); }}>다음 단계 중단</button>
      : <button className="btn-primary touch px-5 py-2.5 text-base" disabled={!!device.job && ["pending","running"].includes(device.job.state)} onClick={setup}>
        {missing.length ? <IconDownload className="h-4 w-4" /> : null}{missing.length ? "한 번에 설치하고 연결" : "차례로 연결"}</button>}
  </div>;
}

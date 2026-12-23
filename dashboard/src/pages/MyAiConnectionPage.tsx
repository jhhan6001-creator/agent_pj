import { useCallback, useEffect, useRef, useState, type DragEventHandler, type ReactNode } from "react";
import { ArrowUpDown, ChevronDown, ChevronUp, GripVertical, Loader2 } from "lucide-react";
import { IconDevice, IconDownload, IconOpen, IconRefresh, IconRisk } from "../components/icons/AxIcons";
import { api, fmtAgo, type AiAuthSession, type AiConnection, type ConnectStatus, type CliProfile, type HostedEngine, type MyWorker } from "../api/client";
import CopyBox from "../components/CopyBox";
import { SegChoice } from "../components/SegTabs";
import { Step, Steps } from "../components/Steps";
import { useArmed } from "../hooks/useArmed";
import { PageTabs, pageTabPanelProps } from "../components/PageTabs";
import { SubNav } from "../components/SubNav";
import { Dots, Empty, PageHeader, Word } from "../components/ui";
import { McpConnect, PersonalKeys } from "./MyModelSettings";
import { ProviderMark } from "../components/ProviderMark";
import { StatusMark, type MarkShape } from "../components/Glyphs";
import { GuideConnect } from "../components/GuideArt";
import { useIsMobile } from "../hooks/useIsMobile";
import { EXPIRED_KEEP_TEXT, loggedInOn, usableProviders, usageLimits } from "../lib/connectView";
import { SESSION_EXPIRED, AUTO_ROUTE, fmtDay, fmtNear } from "../api/client";
import { useFlip } from "../lib/flip";
import { LimitMeters, RouteStop, type StopState } from "../components/ConnectRoute";
import { MyDevicesPanel } from "../components/MyDevices";
import { Disclosure, SkeletonRows } from "../components/motion";
import { ask } from "../lib/ask";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
const ENGINE_SHORT: Record<string, string> = { codex: "GPT (Codex)", gemini: "Gemini" };
const CARD_TITLE: Record<HostedEngine, string> = { codex: "ChatGPT / GPT", gemini: "Google Gemini" };
const CARD_SUB: Record<HostedEngine, string> = { codex: "ChatGPT Plus · Pro 구독 (Codex)", gemini: "회사 계정(Workspace · Code Assist) 전용" };

export function useMyWorker(poll = 15000) {
  const [w, setW] = useState<MyWorker | null>(null);
  const load = useCallback(() => { api.myWorker().then(setW).catch(() => setW(null)); }, []);
  useEffect(() => { load(); const t = window.setInterval(load, poll); return () => window.clearInterval(t); }, [load, poll]);
  return { worker: w, reload: load, setWorker: setW };
}

function hostedState(p: CliProfile): [StopState, string] {
  if (p.allowed === false) return ["off", "관리자 차단"];
  if (!p.installed) return ["off", "서버 설치 전"];
  if (p.status === "connected") return ["done", "연결됨"];
  if (p.status === "expired") return ["warn", "다시 로그인 필요"];
  return ["off", "연결 전"];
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
    if (!(await ask({ title: `${CARD_TITLE[engine]} 연결을 해제할까요?`, body: "서버에 저장된 내 로그인 정보가 삭제됩니다.", ok: "연결 해제", danger: true }))) return;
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
  const checking = sess.status === "verifying";
  return (
    <div className="space-y-4">
      {sess.flow === "device_poll" ? (
        <Steps label="ChatGPT 로그인 순서">
          <Step n={1} title="아래 1회용 코드를 복사하세요">
            {sess.user_code ? <CopyBox text={sess.user_code} label="1회용 코드를" toast={toast} big />
              : <p className="part-note">코드가 화면에 바로 나오지 않으면 인증 페이지 안내를 따라 주세요.</p>}
          </Step>
          <Step n={2} title="OpenAI 페이지에서 로그인하고 코드를 붙여 넣으세요">
            <a className="btn-primary touch" href={sess.verification_url} target="_blank" rel="noopener noreferrer"><IconOpen className="h-4 w-4" />OpenAI 로그인 페이지 열기</a>
          </Step>
          <Step n={3} title={<Waiting>{checking ? "로그인 확인 중" : "승인되면 자동으로 연결됩니다"}</Waiting>} state="wait" />
        </Steps>
      ) : (
        <Steps label="Google 로그인 순서">
          <Step n={1} title="Google 계정으로 로그인하고 승인하세요">
            {sess.verification_url
              ? <a className="btn-primary touch" href={sess.verification_url} target="_blank" rel="noopener noreferrer"><IconOpen className="h-4 w-4" />Google 로그인 열기</a>
              : <p className="part-note"><Waiting>로그인 주소를 준비하는 중</Waiting></p>}
          </Step>
          <Step n={2} title="화면에 나온 인증 코드를 붙여 넣으세요">
            <form className="flex max-w-xl flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); void h.submit(); }}>
              <input className="input mono min-w-[14rem] flex-1" autoComplete="off" inputMode="text" aria-label="Google 인증 코드" value={h.code} onChange={(e) => h.setCode(e.target.value)}
                placeholder="4/0Ab… 형태의 인증 코드" disabled={sess.status !== "awaiting_code"} />
              <button type="submit" className="btn-ghost touch" disabled={sess.status !== "awaiting_code" || !h.code.trim() || !!h.busy}>
                {(checking || h.busy === "submit") && <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" />}연결 완료</button>
            </form>
            {checking && <p className="part-note" role="status">코드를 확인하고 테스트로 한 번 호출하는 중입니다.</p>}
          </Step>
        </Steps>
      )}
      <div className="flex items-center gap-3 border-t border-line pt-3">
        <p className="part-note num">남은 시간 {Math.floor(sess.expires_in_s / 60)}분</p>
        <button type="button" className="btn-quiet ml-auto" onClick={h.cancel}>취소</button>
      </div>
    </div>
  );
}

/** 고급 설정 · 서버 구독(Gemini 기업 계정 등) 한 줄. 로그인 단계는 그 줄에서 펼친다 */
function EngineRow({ p, toast, onChanged }: { p: CliProfile; toast: Toast; onChanged: () => void }) {
  const h = useHostedLogin(p.engine, toast, onChanged);
  const [want, setWant] = useState<boolean | null>(null);
  const [state, word] = hostedState(p);
  const connected = p.status === "connected";
  const open = h.live || (want ?? p.status === "expired");
  const stamp = [p.last_verified_at && `${fmtAgo(p.last_verified_at)} 확인`, p.last_used_at && `${fmtAgo(p.last_used_at)} 사용`].filter(Boolean);
  const blocked = p.allowed === false || !p.installed;
  return (
    <RouteStop id={`hosted-${p.engine}`} mark={<ProviderMark provider={p.engine} size={22} />} name={CARD_TITLE[p.engine]} rank={connected ? p.account_hint : undefined}
      sub={connected && stamp.length ? <Dots items={stamp} /> : CARD_SUB[p.engine]} state={h.live ? "busy" : state} word={h.live ? "로그인 중" : word}
      actions={h.live || blocked ? undefined : connected
        ? <button type="button" className="btn-ghost touch" disabled={!!h.busy} onClick={h.test}>{h.busy === "test" && <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" />}연결 테스트</button>
        : <button type="button" className="btn-ghost touch" disabled={!!h.busy} onClick={h.start}>{h.busy === "start" ? <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" /> : <IconOpen className="h-4 w-4" />}브라우저로 연결</button>}
      toggle={{ text: h.live ? "방법" : "설정", open, onToggle: () => setWant(!open) }}>
      {h.live ? <HostedSteps h={h} toast={toast} /> : (
        <div className="space-y-2">
          <p className="part-note">{!p.installed ? `서버 PC에 ${p.engine} CLI가 아직 없습니다. 관리자에게 설치를 요청하세요.`
            : p.status === "expired" ? "구독 로그인이 만료되었습니다. 다시 연결할 때까지 일부 요청은 백업 키로 처리될 수 있습니다."
            : connected ? CARD_SUB[p.engine] : "브라우저에서 한 번 로그인하면 서버가 내 구독으로 요청을 처리합니다."}{p.engine === "gemini" && !connected && " 개인 Google 계정은 「구독 연결」에서 내 PC의 Antigravity로 연결하세요."}</p>
          {!connected && p.status !== "expired" && p.last_error && <p className="part-note" title={p.last_error}>최근 오류: {p.last_error.slice(0, 120)}</p>}
          {connected && <button type="button" className="btn-danger" disabled={!!h.busy} onClick={h.disconnect}>연결 해제</button>}
        </div>
      )}
    </RouteStop>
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
  const mobile = useIsMobile();
  const [revision, setRevision] = useState(0);
  const [tab, setTabState] = useState<Tab>(() => { const t = sessionStorage.getItem(TAB_KEY) as Tab; return t === "pc" || t === "adv" ? t : "subs"; });
  const setTab = (t: Tab) => { setTabState(t); sessionStorage.setItem(TAB_KEY, t); };
  const TABS: { id: Tab; label: string }[] = [{ id: "subs", label: "구독 연결" }, { id: "pc", label: "내 PC (Connect)" }, { id: "adv", label: "고급 설정" }];
  return (
    <div className="min-h-app">
      <PageHeader padded title="내 AI 연결"
        desc="개인 AI 구독(ChatGPT · Claude · Gemini)을 내 PC로 연결합니다. 회사 메일 · 서명 · 주소록은 「내 설정」에서 미리 연결합니다."
        right={mobile ? undefined : <button className="btn-ghost" onClick={() => setRevision(v => v + 1)}><IconRefresh className="h-4 w-4" />새로고침</button>} />
      <PageTabs label="내 AI 연결 메뉴" idBase="ai" value={tab} onChange={setTab} className="px-7 max-md:px-4"
        items={TABS} />
      <div {...pageTabPanelProps("ai", tab)} className="focus:outline-none">
        {tab === "subs" && <SubscriptionHub toast={toast} revision={revision} onOpenPc={() => setTab("pc")} onOpenAdv={() => setTab("adv")} />}
        {tab === "pc" && <ConnectPanel toast={toast} revision={revision} />}
        {tab === "adv" && <AdvancedSettings toast={toast} revision={revision} />}
      </div>
    </div>
  );
}

function AdvancedSettings({ toast, revision }: { toast: Toast; revision: number }) {
  const [c, setC] = useState<AiConnection | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(() => { api.aiConnection().then((d) => { setC(d); setError(""); }).catch((e) => { setC(null); setError(e.message); }); }, []);
  useEffect(() => { load(); const t = window.setInterval(load, 15000); return () => window.clearInterval(t); }, [load, revision]);

  const setEngine = async (engine: string) => {
    try { await api.putWorker({ preferred_engine: engine }); load(); toast(engine ? `기본 구독을 ${ENGINE_SHORT[engine]}로 정했습니다.` : "기본 구독을 자동 선택으로 바꿨습니다.", "ok"); }
    catch (e: any) { toast(e.message, "err"); }
  };
  const setEnabled = async (enabled: boolean) => {
    try { await api.putWorker({ enabled }); load(); toast(enabled ? "서버 구독을 켰습니다." : "서버 구독을 껐습니다.", "ok"); }
    catch (e: any) { toast(e.message, "err"); }
  };
  const [tab, setTab] = useState<"keys" | "hosted" | "mcp">("mcp");
  // 4.15.0 10.8: 탭 안의 탭 대신 왼쪽 구역 목록(좁으면 선택 상자)
  const TABS: { id: typeof tab; label: string }[] = [
    { id: "mcp", label: "내 AI 앱에서 AX 쓰기" }, { id: "keys", label: "내 API 키로 쓰기" }, { id: "hosted", label: "서버에서 내 구독 쓰기" },
  ];

  return (
    <div className="flex gap-6 px-7 py-5 max-lg:flex-col max-lg:gap-4 max-md:px-4 max-md:py-4">
      <SubNav label="고급 설정" value={tab} onChange={setTab} items={TABS} />
      <div className="min-w-0 flex-1">
        {tab === "keys" && <PersonalKeys toast={toast} />}
        {tab === "mcp" && <McpConnect toast={toast} />}
        {tab === "hosted" && (
          <article className="panel" aria-labelledby="hosted-engines">
            <header className="route-head">
              <h2 id="hosted-engines" className="t-section">서버에서 내 구독 쓰기</h2>
              {c && c.enabled && c.active_label && <Word tone="accent" shape="ok">{c.active_label} 구독 사용 가능</Word>}
              <p className="route-now">내 PC를 쓰지 않을 때만 서버가 내 ChatGPT · Gemini 로그인으로 처리하는 <b>이전 방식</b>입니다. 기본은 「구독 연결」의 내 PC 연결입니다.</p>
            </header>
            {c && !c.server_enabled && <p className="flex items-start gap-2 border-t border-line px-5 py-3 text-t4 text-warn max-md:px-4">
              <IconRisk className="mt-0.5 h-4 w-4 shrink-0 text-warn-icon" />서버에서 호스팅 연결이 꺼져 있습니다 (HOSTED_CLI_ENABLED=false).</p>}
            {error && !c && <p role="alert" className="flex flex-wrap items-center gap-2 border-t border-line px-5 py-4 text-t4 text-warn max-md:px-4">{error}<button type="button" className="btn-ghost touch" onClick={load}>다시 확인</button></p>}
            {!c && !error && <SkeletonRows rows={2} cols={[2.4, 12, 8, 6]} />}
            {c && (c.profiles.length
              ? <div className="trail route" data-flat="plain"><section><ul aria-label="서버 구독">{c.profiles.map((p) => <EngineRow key={p.engine} p={p} toast={toast} onChanged={load} />)}</ul></section></div>
              : <div className="border-t border-line"><Empty art="ai" compact>서버 구독을 쓸 수 없습니다.</Empty></div>)}
            {c && c.profiles.length > 0 && (
              <div className="flex flex-wrap items-center gap-x-6 gap-y-3 border-t border-line px-5 py-3 max-md:px-4">
                <label className="flex min-h-[2.4rem] cursor-pointer items-center gap-2 text-t4 text-fg-strong">
                  <input type="checkbox" checked={c.enabled} onChange={(e) => setEnabled(e.target.checked)} />서버 구독 사용
                </label>
                <div className="flex flex-wrap items-center gap-3">
                  <span className="text-t4 text-fg-muted">먼저 쓸 구독</span>
                  <SegChoice label="먼저 쓸 구독" value={c.preferred_engine} onChange={setEngine}
                    items={[{ id: "", label: "자동", title: "요청한 모델과 같은 회사 구독을 먼저, 없으면 연결된 구독을 씁니다" }, { id: "codex", label: "GPT" }, { id: "gemini", label: "Gemini" }]} />
                </div>
              </div>
            )}
            <footer className="route-foot">
              <p className="part-note">로그인 정보는 팀원별로 따로 보관하고 연결을 해제하면 바로 지웁니다. Claude는 약관상 서버 로그인을 하지 않습니다.</p>
              <LegacyWorkerPanel toast={toast} />
            </footer>
          </article>
        )}
      </div>
    </div>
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
  const { armed, twice } = useArmed<string>();
  return (
    <details className="text-t4" onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary className="part-note py-1">로컬 폴더 브릿지용 PC 워커 (대부분의 팀원은 필요 없습니다)</summary>
      {open && (
        <div className="space-y-5 pb-2 pt-3">
          <p className="part-note">내 PC의 C:\Easytem_MyWork 폴더 자료를 AI에 넘겨야 할 때만 씁니다. 위의 브라우저 연결이 있으면 그쪽이 먼저 쓰입니다.</p>
          <Word tone={online ? "accent" : "muted"} shape={online ? "ok" : "idle"}>{online ? `PC 워커 연결됨 (${w?.active_label || "이름 없음"})` : "PC 워커 꺼짐"}</Word>
          <Steps label="PC 워커 설치 순서">
            <Step n={1} title="Codex 또는 Gemini CLI를 내 PC에 설치하고 로그인">
              <dl className="route-layers">
                <dt>GPT (Codex)</dt><dd className="mono">npm i -g @openai/codex → codex login</dd>
                <dt>Gemini</dt><dd><span className="mono">npm i -g @google/gemini-cli</span> → gemini 실행 후 Google 계정 로그인</dd>
              </dl>
            </Step>
            <Step n={2} title="워커 파일을 내려받아 압축 풀기">
              <a className="btn-ghost touch" href="/api/me/worker/download"><IconDownload className="h-4 w-4" />eztem-worker.zip</a>
            </Step>
            <Step n={3} title="그 폴더에서 PowerShell을 열고 한 번 실행">
              <CopyBox text="python -m pip install websockets" label="설치 명령을" toast={toast} />
            </Step>
            <Step n={4} title="연결 토큰을 발급하고, 나온 명령을 PowerShell에 붙여 넣기">
              <form className="flex max-w-xl flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); void issue(); }}>
                <label className="block min-w-[14rem] flex-1"><span className="label">토큰 이름 (어느 PC용인지)</span>
                  <input className="input" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="예: 사무실 데스크톱" /></label>
                <button type="submit" className="btn-ghost touch">연결 토큰 발급</button>
              </form>
              {fresh && <p className="part-note text-warn">새 토큰은 지금 한 번만 보입니다.</p>}
              {(fresh || w) && <CopyBox text={(fresh ?? w!).command} label="실행 명령을" toast={toast} />}
            </Step>
          </Steps>
          {w && w.tokens.length > 0 && (
            <ul className="divide-y divide-line border-y border-line" aria-label="발급한 토큰">
              {w.tokens.map((t) => (
                <li key={t.token_id} className="flex min-h-[3rem] flex-wrap items-center gap-x-4 gap-y-1 py-1.5">
                  <span className="min-w-0 flex-1 basis-48 break-keep text-fg-strong">{t.label} <span className="mono text-fg-muted">{t.token_hint}</span></span>
                  <span className="part-note">{fmtAgo(t.created_at)} 발급 · {t.last_used_at ? `${fmtAgo(t.last_used_at)} 마지막 사용` : "아직 사용 안 함"}</span>
                  <button type="button" className={`btn-quiet -mr-2 ${armed === t.token_id ? "is-armed" : ""}`}
                    onClick={twice(t.token_id, async () => { try { await api.revokeToken(t.token_id); toast("토큰을 폐기했습니다.", "ok"); load(); } catch (e: any) { toast(e.message, "err"); } })}>
                    {armed === t.token_id ? <span role="status">한 번 더 누르면 폐기</span> : "폐기"}</button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </details>
  );
}

function ConnectPanel({ toast, revision }: { toast: Toast; revision: number }) {
  // 1.7.0: 모바일에서는 PC 해제 · 새 연결 코드 · 사용 PC 변경을 잠근다 (상태 확인만)
  const mobile = useIsMobile();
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
  const none = !!data && !data.codex_allowed && !data.claude_allowed && !data.agy_allowed;
  /** 한 PC를 펼친 자리: 이 PC를 쓸지 · 등록 · 최근 요청이나 직접 질문 */
  const detail = (d: Device) => data && (
    <div className="route-cols">
      <section>
        <h4 className="part-h">AX 작업</h4>
        {none && <p className="part-note text-warn">관리자에게 개인 AI 사용 권한을 요청하세요.</p>}
        {data.route === AUTO_ROUTE ? <p className="part-note">자동 배정 중입니다. 이 PC가 켜져 있으면 AX 텍스트 작업을 나눠 맡습니다.</p>
          : d.version === data.version || data.route === d.id ? <>
            <label className="flex items-center gap-2 py-1 text-t4 text-fg-strong">
              <input type="checkbox" checked={data.route === d.id} disabled={mobile || busy || ((!d.online || none) && data.route !== d.id)}
                onChange={async e => {
                  const enabled = e.target.checked;
                  if (!enabled && !(await ask({ title: "AX 텍스트 작업에 이 PC를 쓰지 않을까요?", body: "기존 서버 설정에 따라 API 요금이 생길 수 있습니다.", ok: "사용 끄기", danger: true }))) return;
                  change(async () => { await api.routeConnect(enabled ? d.id : ""); });
                }} />
              AX 텍스트 작업에 이 PC 사용
            </label>
            {data.route === d.id && <p className="part-note">자동 실행 설정은 구독 연결에서 변경할 수 있습니다. 연결이 끊겨도 API로 자동 전환하지 않습니다.</p>}
          </> : <p className="part-note text-warn">{olderThan(d.version, "0.8.0")
            ? "이 PC의 Connect는 자동 업데이트 이전 버전입니다. 이번 한 번만 위 ‘PC 추가’의 설치 파일로 다시 설치하세요. 다음부터는 트레이 메뉴 ‘업데이트 확인’으로 자동 업데이트됩니다."
            : `PC 트레이 아이콘 메뉴에서 ‘업데이트 확인’을 누르면 v${data.version}으로 자동 업데이트됩니다.`}</p>}
        <div className="mt-3 flex flex-wrap items-center gap-3 border-t border-line pt-3">
          <p className="part-note">등록은 {fmtDay(new Date(d.expires * 1000).toISOString())}에 만료됩니다.</p>
          {!mobile && <button className="btn-danger ml-auto" disabled={busy} onClick={async () => {
            if (await ask({ title: `${d.hostname} 등록을 해제할까요?`, body: "Connect 연결 기록을 초기화합니다. 다시 연결하려면 새 코드가 필요합니다.", ok: "등록 해제", danger: true }))
              change(async () => { await api.forgetDevice(d.id); toast("등록을 해제했습니다. 해당 PC가 서버에 접속하면 저장된 연결 정보가 초기화됩니다.", "ok"); });
          }}>등록 해제</button>}
        </div>
      </section>
      {d.job ? <section aria-live="polite">
        <h4 className="part-h">최근 요청</h4>
        <p className="flex items-center gap-2 text-t4 text-fg-strong"><ProviderMark provider={d.job.provider} size={16} />{jobTitle(d.job)}</p>
        <p className="part-note">{d.job.check && d.job.state === "complete" ? "PC에서 답변을 받았습니다." : (d.job.kind === "login" || d.job.kind === "status") && d.job.state === "complete" ? "PC에서 계정을 보고했습니다." : jobLabel[d.job.state]}</p>
        {!d.job.kind || d.job.kind === "ask" || d.job.kind === "check" ? <p className="mt-2 whitespace-pre-wrap break-words text-t4 text-fg">{d.job.prompt}</p> : null}
        {d.job.answer && <div className="mt-2 whitespace-pre-wrap break-words border-t border-line pt-3 text-t4 text-fg">{d.job.answer}</div>}
        {d.job.state !== "running" && (!d.job.ax || d.job.state === "pending") && <button className="btn-ghost mt-3" disabled={busy}
          onClick={() => change(async () => { await api.clearConnect(d.id, d.job!.id); })}>
          {d.job.state === "pending" ? "요청 취소" : "기록 지우기"}</button>}
      </section> : !mobile && d.online && d.version === data.version && !none && <section>
        <h4 className="part-h">직접 질문해 보기</h4>
        <form className="space-y-2" onSubmit={event => {
          event.preventDefault();
          const form = event.currentTarget;
          const prompt = String(new FormData(form).get("prompt")).trim();
          const provider = (event.nativeEvent as SubmitEvent).submitter?.getAttribute("value");
          if (prompt && provider) change(async () => { await api.askConnect(d.id, prompt, provider); form.reset(); });
        }}>
          <textarea required maxLength={1000} rows={2} name="prompt" aria-label={d.hostname + "에 보낼 질문"} className="input" defaultValue="2 W로 3시간 사용하면 몇 Wh인가요?" />
          <p className="part-note">사용량이 차감될 수 있습니다. PC에서 5분 안에 승인하세요.</p>
          <div className="flex flex-wrap gap-2">
            {data.codex_allowed && <button disabled={busy} value="codex" className="btn-ghost"><ProviderMark provider="gpt" size={16} />GPT에 질문</button>}
            {data.agy_allowed && <button disabled={busy} value="agy" className="btn-ghost"><ProviderMark provider="agy" size={16} />Gemini에 질문</button>}
            {data.claude_allowed && <button disabled={busy} value="claude" className="btn-ghost"><ProviderMark provider="claude" size={16} />Claude에 질문</button>}
          </div>
        </form>
      </section>}
    </div>
  );
  return (
    <section className="space-y-4 px-7 py-5 max-md:px-4 max-md:py-4">
      {error && !navigator.onLine ? <Empty art="offline" action={<button className="btn-ghost" onClick={refresh}>다시 확인</button>}>인터넷 연결이 끊겼습니다. PC 연결은 서버에 그대로 유지됩니다.</Empty>
        : error && <p role="alert" className="flex flex-wrap items-center gap-2 text-t4 text-warn">{error === SESSION_EXPIRED ? EXPIRED_KEEP_TEXT : `${error} (PC 연결은 서버에 그대로 유지됩니다)`} <button className="btn-ghost" onClick={refresh}>다시 확인</button></p>}
      {data?.route_requires_pc && <div className="flex flex-wrap items-center gap-2 text-t4 text-warn">
        <p>기존 PC의 등록이 해제되었습니다. 개인 구독으로 AX 작업을 하려면 PC를 다시 연결하세요.</p>
        {!mobile && <button className="btn-ghost" disabled={busy} onClick={async () => {
          if (await ask({ title: "개인 PC 사용을 끌까요?", body: "기존 설정에 따라 API 요금이 생길 수 있습니다.", ok: "사용 끄기", danger: true }))
            change(async () => { await api.routeConnect(""); });
        }}>개인 PC 사용 끄기</button>}
      </div>}
      {!mobile && data?.route && data.route !== AUTO_ROUTE && !data.devices.some(d => d.id === data.route) &&
        <button className="btn-ghost" onClick={() => change(async () => { await api.routeConnect(""); })}>등록이 만료된 PC 선택 해제</button>}

      {!error && !data && <div className="panel"><SkeletonRows rows={3} cols={[2.4, 10, 14, 6]} /></div>}
      {data && data.devices.length === 0 && <article className="panel" aria-labelledby="pc-first">
        <header className="route-head"><h2 id="pc-first" className="t-section">내 PC 연결</h2>
          <p className="route-now">GPT · Claude · Gemini 구독은 PC의 RD-AX Connect로 씁니다. 창을 닫아도 트레이에서 연결을 유지합니다.</p></header>
        <div className="route-pair">
          {mobile ? <Empty art="ai">아직 등록된 PC가 없습니다. PC 연결은 회사 PC의 대시보드에서 진행하세요.</Empty>
            : !data.server ? <Empty art="ai">관리자에게 HTTPS 연결 주소 설정을 요청하세요.</Empty>
            : <><GuideConnect size={220} /><PairSteps data={data} toast={toast} onChanged={refresh} /></>}
        </div>
        <footer className="route-foot"><ConsentNotice /></footer>
      </article>}
      {data && data.devices.length > 0 && <MyDevicesPanel data={data} mobile={mobile} busy={busy} change={change} toast={toast} detail={detail}
        add={!mobile && data.server ? <PairSteps data={data} toast={toast} onChanged={refresh} /> : undefined}
        foot={<>{mobile && <p className="part-note">휴대폰에서는 실수로 연결이 끊기지 않도록 PC 등록 해제 · 새 연결 코드 · 사용 PC 변경을 잠갔습니다. 변경은 PC 화면에서 하세요.</p>}<ConsentNotice /></>} />}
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
  if (!data.server) return <p className="text-t4 text-warn">관리자에게 HTTPS 연결 주소 설정을 요청하세요.</p>;
  return (
    <Steps label="내 PC 연결 순서">
      <Step n={1} title="이 PC에 RD-AX Connect 설치" note="한 번만" state={code ? "done" : undefined}>
        <div className="flex flex-wrap items-center gap-3">
          <a className="btn-ghost touch" href={data.setup ? "/api/me/connect/setup" : "/api/me/connect/download"}><IconDownload className="h-4 w-4" />{data.setup ? "Windows 설치 파일" : "Windows 설치 ZIP"}</a>
          <p className="part-note">{data.setup ? "내려받은 파일을 실행하세요." : "압축을 풀고 Install.cmd를 실행하세요."} 이미 설치했다면 2번으로.</p>
        </div>
        {data.server !== "https://mcp.ziaco.dev" && <details className="part-note max-w-lg">
          <summary>연결 서버 주소 (앱에 비어 있을 때만)</summary>
          <div className="mt-2"><CopyBox text={data.server} label="서버 주소를" toast={toast} /></div>
        </details>}
      </Step>
      <Step n={2} title="연결 코드를 앱에 붙여 넣고 ‘이 PC 연결’" state={code ? "now" : undefined}>
        {code && <div className="max-w-lg space-y-1">
          <CopyBox key={code} text={code} label="연결 코드를" toast={toast} big primary />
          <p className="part-note text-warn">5분 동안 한 번만 쓸 수 있습니다. 다른 사람에게 보여 주지 마세요.</p>
        </div>}
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className={`${code ? "btn-ghost" : "btn-primary"} touch`} disabled={busy} onClick={() => run(async () => setCode((await api.pairDevice()).code))}>
            {data.pending || code ? "새 코드 발급" : "연결 코드 발급"}</button>
          {(data.pending || code) && <button type="button" className="btn-quiet touch" disabled={busy} onClick={() => run(async () => { await api.cancelPair(); setCode(""); })}>코드 취소</button>}
        </div>
      </Step>
    </Steps>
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
/** 기다리는 중 한 줄: 지금은 눌러야 할 것이 없다는 표시다 */
const Waiting = ({ children }: { children: ReactNode }) => (
  <span className="inline-flex items-center gap-2"><Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" aria-hidden />{children}</span>
);

/** Platform 1.10.0: 구독 연결에 쓸 내 PC. 최신 Connect 를 실행 중인 온라인 PC 만 고른다(사용 PC → 계정 PC → 첫 PC). */
function readyDevice(pc: ConnectStatus | null, prefer?: string) {
  const current = (pc?.devices ?? []).filter((d) => d.version === pc?.version && d.online);
  return current.find((d) => d.id === pc?.route) ?? current.find((d) => d.id === prefer)
    ?? (pc?.route === AUTO_ROUTE ? current.find((d) => d.logins?.codex || d.logins?.claude || d.logins?.agy) : undefined) ?? current[0];
}

/** 길의 첫 자리: 내 PC. 여기에 불이 들어와야 구독을 연결할 수 있다. 다른 구독과 함께 쓰는 실행 방식(승인)도 이 자리에서 정한다 */
function PcStop({ pc, toast, reload, onOpenPc, onPath }: { pc: ConnectStatus; toast: Toast; reload: () => void; onOpenPc: () => void; onPath: boolean }) {
  const mobile = useIsMobile();
  const devices = pc.devices;
  const device = readyDevice(pc);
  const older = devices.find((d) => d.online && olderThan(d.version, pc.version));
  const [open, setOpen] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const shown = open ?? !device; // 할 일이 있으면(아직 연결 전 · 꺼짐 · 업데이트) 열어 둔다
  const auto = pc.route === AUTO_ROUTE;
  const consent = async (automatic: boolean) => {
    if (!device) return;
    setBusy(true);
    try {
      await api.routeConnect(device.id, automatic);
      if (auto) await api.routeConnect(AUTO_ROUTE); // 실행 방식만 바꾼다. 자동 배정은 그대로 둔다
      toast("이 PC의 전체 구독 작업 설정을 변경했습니다.", "info"); reload();
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };
  const [state, word, sub]: [StopState, string, ReactNode] = device ? ["done", "켜짐", `RD-AX Connect v${device.version}`]
    : older ? ["warn", "업데이트 필요", `RD-AX Connect v${older.version} → v${pc.version}`]
    : devices.length ? ["off", "꺼짐", "PC에서 RD-AX Connect를 켜면 바로 이어집니다."] : ["off", "연결 전", "처음 한 번만 프로그램을 설치하고 연결합니다."];
  let body: ReactNode;
  if (device) body = (
    <div className="route-cols">
      <section>
        <h4 className="part-h">이 PC의 AX 작업</h4>
        <p className="part-note">{device.ax_consent == null ? "기존 Connect 설정 적용 중" : device.ax_consent ? "자동 실행 및 결과 전송" : "매번 승인"}</p>
        <div className="mt-3 flex flex-wrap gap-2">
          <button className="btn-ghost touch" disabled={busy || mobile} onClick={() => consent(!device.ax_consent)}>{device.ax_consent ? "매번 승인으로 변경" : "자동 실행 및 결과 전송 켜기"}</button>
          {device.ax_consent == null && <button className="btn-ghost touch" disabled={busy || mobile} onClick={() => consent(false)}>매번 승인으로 변경</button>}
        </div>
      </section>
      {!mobile && pc.server && <section><h4 className="part-h">다른 PC 추가</h4><PairSteps data={pc} toast={toast} onChanged={reload} /></section>}
    </div>);
  else if (older) body = (
    <p className="part-note">{older.hostname}의 RD-AX Connect(v{older.version})를 v{pc.version}으로 올려야 구독을 연결할 수 있습니다. {olderThan(older.version, "0.8.0")
      ? "이번 한 번만 ‘내 PC’ 탭의 설치 파일로 다시 설치하세요." : "PC 작업 표시줄의 RD-AX Connect 아이콘 → ‘업데이트 확인’을 누르세요. 결과는 Connect 창과 알림에 표시됩니다."}</p>);
  else if (devices.length) body = <p className="part-note">등록한 PC({devices.map((d) => d.hostname).join(", ")})가 꺼져 있습니다. PC에서 RD-AX Connect를 켜면 바로 다음 단계로 넘어갑니다.</p>;
  else body = (
    <div className="space-y-4">
      <p className="part-note max-w-[46rem]">GPT · Claude · Gemini 구독은 모두 <b className="font-semibold text-fg-strong">내 PC</b>의 공식 프로그램(Codex · Claude Code · Antigravity)으로 로그인하고 실행합니다.</p>
      {mobile ? <p className="part-note">PC 등록은 회사 PC의 대시보드에서 진행하세요.</p> : <PairSteps data={pc} toast={toast} onChanged={reload} />}
    </div>);
  return (
    <RouteStop id="route-pc" onPath={onPath} mark={<IconDevice className="h-[22px] w-[22px]" />} name={(device ?? older ?? devices[0])?.hostname ?? "내 PC"} rank={devices.length ? "내 PC" : undefined}
      sub={sub} state={state} word={word} actions={devices.length ? <button className="btn-quiet touch" onClick={onOpenPc}>PC 관리</button> : undefined}
      toggle={{ text: device ? "설정" : "방법", open: shown, onToggle: () => setOpen(!shown) }}>{body}</RouteStop>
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
    <dl className="route-layers" aria-label="연결 상태 단계">
      {layers.map((l) => (
        <div key={l.k} className="contents">
          <dt><StatusMark shape={LAYER_MARK[l.s][0]} className={LAYER_MARK[l.s][1]} />{l.k}</dt>
          <dd className={l.s === "bad" ? "text-danger" : undefined}>{l.v}</dd>
        </div>
      ))}
    </dl>
  );
}

function ConsentNotice() {
  return <p className="part-note">
    <strong className="font-semibold text-fg-strong">주의</strong> 구독을 연결하거나 이 PC 사용을 켜면 내 AX 요청을 매번 묻지 않고
    개인 GPT·Claude로 실행하고 결과를 AX에 전송하는 데 동의합니다. 개인 구독 사용량이 차감되며 공유 과제의 결과는 팀원이 볼 수 있습니다.
    Gemini는 기본적으로 매번 승인합니다. 구독별 승인 설정을 바꾸거나 연결을 해제할 수 있습니다. 설치는 반드시 PC에서 직접 승인하세요.
  </p>;
}

/** 길 위의 구독 한 자리. 버튼 → 공식 로그인 페이지 → 로그인 확인 → 응답 확인(자동) → 연결 완료. GPT · Claude · Gemini 가 같은 방식이다.
 *  로그인 · 설치처럼 지금 할 일이 생기면 저절로 펼쳐지고, 끝나면 접힌다. 설정은 「설정」을 눌러 본다 */
function ProviderStop({ provider, rank, lead, onPath, solo, pc, toast, reload, legacy, sorting }: {
  provider: Provider; rank: number; lead: boolean; onPath: boolean; /** 연결할 구독이 하나뿐이면 이 줄의 단추가 주 단추다 */ solo: boolean;
  pc: ConnectStatus; toast: Toast; reload: () => void; legacy?: ReactNode; sorting?: { handle: ReactNode; actions: ReactNode; onDragOver: DragEventHandler; onDrop: DragEventHandler };
}) {
  const mobile = useIsMobile();
  const b = BRAND[provider];
  const [busy, setBusy] = useState("");
  const latest = pc?.accounts?.[provider];
  const device = pc?.devices.find(d => d.online && d.job?.provider === provider && ["login","check","install"].includes(d.job.kind || ""))
    ?? readyDevice(pc, latest?.device);
  const local = device?.accounts?.[provider];
  const acct = device && local ? {...local, device: device.id, hostname: device.hostname} : latest;
  const allowed = pc[`${provider}_allowed`];
  const eachTime = device?.approval?.[provider] ?? provider === "agy";
  const installAllowed = pc?.install_allowed?.[provider];
  const install = () => device && act("install", () => api.installProvider(device.id, provider, mobile), "PC의 설치 요청을 확인하세요.");
  const mine = device?.job && (device.job.provider === provider || device.job.batch?.includes(provider)) ? device.job : null;
  const missing = acct?.installed === false;
  const job = mine && (mine.kind === "login" || mine.kind === "status" || mine.kind === "install") ? mine : null;
  const checkJob = mine?.check && ["pending", "running"].includes(mine.state) ? mine : null;
  const installing = !!job && job.kind === "install" && ["pending", "running"].includes(job.state);
  const loginWaiting = !!job && job.kind === "login" && ["pending", "running"].includes(job.state);
  const loggedIn = !!acct?.logged_in && !!device && loggedInOn(pc, device, provider);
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
  const stopUse = async () => {
    if (!(await ask(pc?.route === AUTO_ROUTE
      ? { title: "AX 작업에 내 PC를 쓰지 않을까요?", body: `내 기기 자동 배정이 꺼집니다. 각 PC의 ${b.cli} 로그인은 그대로 남습니다.`, ok: "사용 끄기", danger: true }
      : { title: "이 PC 사용을 끌까요?", body: `이 PC에서 AX 작업이 멈춥니다. 모든 구독에서 이 PC 사용이 꺼지고, PC의 ${b.cli} 로그인은 그대로 남습니다.`, ok: "사용 끄기", danger: true }))) return;
    act("off", () => api.routeConnect(""));
  };

  const needsGeminiSetup = provider === "agy" && pc?.agy_availability === "setup_required";
  const [state, word]: [StopState, string] = needsGeminiSetup ? ["warn", "서버 활성화 필요"]
    : !allowed ? ["off", "사용 제한"]
    : installing ? ["busy", job.state === "pending" ? "PC 설치 승인 대기" : "설치 중"]
    : job && ["failed", "decline"].includes(job.state) && (job.kind !== "install" || !acct?.installed) ? ["warn", "확인 필요"]
    : loginWaiting ? ["busy", "로그인 중"] : checkJob ? ["busy", "응답 확인 중"]
    : checkFailed ? ["warn", "응답 확인 실패"]
    : on ? (lastCheck?.ok ? ["done", "연결 완료"] : ["warn", "응답 미확인"])
    : loggedIn ? ["warn", "사용 꺼짐"] : ["off", acct?.installed === false ? "설치 안 됨" : acct?.installed ? "로그인 필요" : "미연결"];
  const limits = loggedIn ? usageLimits(provider, local?.usage) : [];
  const spin = (kind: string) => busy === kind && <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" />;
  const updateRequired = latest?.device === device?.id && latest?.method === "update_required";
  const failedJob = !!job && !loggedIn && ["failed", "decline"].includes(job.state);

  let body: ReactNode;
  if (needsGeminiSetup) body = <p className="part-note">서버에서 Gemini 개인 구독 연결을 아직 활성화하지 않았습니다. 운영 설정이 적용되면 연결할 수 있습니다.</p>;
  else if (!allowed) body = <p className="part-note">관리자가 {b.label} 개인 구독 사용을 제한했습니다. 관리자에게 요청하세요.</p>;
  else if (!device) body = <p className="part-note">내 PC를 먼저 연결하면 이 구독을 연결할 수 있습니다.</p>;
  else if (installing) body = <div role="status" className="space-y-3">
    <p className="part-note">{job.state === "pending"
      ? <>{device.hostname} 화면에 설치 확인 창이 뜹니다(최대 15초). <b className="font-semibold text-fg-strong">[{job.batch?.length ? "모두 설치" : "설치"}]</b>를 한 번 누르세요.</>
      : <>{device.hostname}에서 설치하는 중입니다. 몇 분 걸릴 수 있습니다. 끝나면 로그인이 이어집니다.</>}</p>
    {job.state === "pending" && <button className="btn-ghost touch" onClick={() => act("cancel", () => api.clearConnect(device.id, job.id))}>취소</button>}
  </div>;
  else if (loginWaiting) body = <LoginSteps key={job!.id} provider={provider} device={device} job={job!} toast={toast} reload={reload}
    onCancel={() => act("cancel", () => api.clearConnect(device.id, job!.id))} />;
  else if (loggedIn) body = (
    <div className="route-cols">
      <section>
        <h4 className="part-h">연결 상태</h4>
        <LayerList layers={[...connectLayers(provider, device, loggedIn, acct!.checked_at, lastCheck, !!checkJob),
          { k: "남은 한도", s: !limits.length ? "off" : limits.some((u) => u.left !== null && u.left <= 10) ? "warn" : "ok",
            v: !limits.length ? "미확인" : <>{limits.map((u) => <span key={u.key} className="block">{u.name} {u.left === null ? "갱신 필요" : `${u.left}% 남음`}{u.resetAt && ` · ${fmtNear(u.resetAt)} 초기화`}</span>)}
              {limits[0].seenAt && <span className="block text-fg-muted">{fmtNear(limits[0].seenAt)} 확인</span>}</> }]} />
        {!acct!.plan && acct!.account && provider === "codex" && <p className="part-note mt-3">요금제가 보이지 않으면 PC의 Codex를 최신 버전으로 업데이트한 뒤 ‘모델 및 계정 새로고침’을 누르세요.</p>}
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <button className="btn-ghost touch" disabled={!!busy || !canRecheck} onClick={refreshAcct}>{spin("status") || <IconRefresh className="h-4 w-4" />}모델 및 계정 새로고침</button>
          {on && !mobile && <button className="btn-quiet touch" disabled={!!busy} onClick={stopUse}>연결 해제</button>}
        </div>
      </section>
      <section className="space-y-3">
        <h4 className="part-h">기본 모델과 노력 정도</h4>
        <ModelPicker provider={provider} pc={pc} toast={toast} onSaved={reload} />
        {on && <div className="border-t border-line pt-3">
          <label className="flex items-center gap-2 text-t4 text-fg-strong">
            <input type="checkbox" checked={eachTime} disabled={!!busy || mobile}
              onChange={() => act("approval", () => api.providerApproval(device.id, provider, !eachTime))} />
            {b.label} 작업 매번 승인
          </label>
          <p className="part-note mt-1">PC에서 매번 승인으로 설정하면 구독 설정과 관계없이 승인해야 합니다.</p>
        </div>}
      </section>
    </div>);
  else body = (
    <div className="space-y-3">
      {checkFailed && <p className="part-note text-danger">{lastCheck.detail}</p>}
      <p className="part-note max-w-[46rem]">{missing
        ? <><b className="font-semibold text-fg-strong">{device.hostname}</b>에 {b.cli}가 없습니다. {installAllowed
          ? "버튼을 누르고 PC에 뜨는 확인 창에서 [설치]를 누르면 설치부터 로그인까지 이어집니다."
          : "관리자가 자동 설치를 막아 두었습니다. 관리자에게 설치 허용을 요청하거나 아래 방법으로 직접 설치하세요."}</>
        : <>{b.plan} 로그인 페이지에서 내 계정으로 로그인하면 <b className="font-semibold text-fg-strong">{device.hostname}</b>의 공식 {b.cli}가 로그인을 마치고, 응답 확인까지 자동으로 이어집니다. 로그인 정보는 그 PC에만 저장됩니다.</>}</p>
      {job?.kind === "install" && !acct?.installed && <p className="part-note text-warn">{job.state === "decline" ? "PC에서 설치를 취소했습니다. 다시 누르면 처음부터 진행합니다." : "설치를 마치지 못했습니다. 다시 눌러 보고, 계속 안 되면 아래 방법으로 직접 설치하세요."}</p>}
      {job && job.kind !== "install" && job.state !== "complete" && !missing && <p className="part-note text-warn">{job.state === "decline" ? "PC에서 로그인을 취소했습니다." : "PC에서 로그인을 마치지 못했습니다."} 다시 눌러 주세요.</p>}
      {job?.state === "complete" && acct?.installed && !acct.logged_in && job.kind !== "install" && <p className="part-note text-warn">로그인이 확인되지 않았습니다. 로그인 페이지에서 승인을 마친 뒤 다시 눌러 주세요.</p>}
      {((provider === "agy" && !missing) || (!missing && installAllowed && (job?.state === "failed" || updateRequired))) && <div className="flex flex-wrap gap-2">
        {provider === "agy" && !missing && <button className="btn-ghost touch" disabled={!!busy || !canRecheck}
          onClick={() => act("login", () => api.connectAccount(device.id, "agy", "login", true))}>다른 기기에서 Google 로그인 · 코드 입력</button>}
        {!missing && installAllowed && (job?.state === "failed" || updateRequired) && <button className="btn-ghost touch" disabled={!!busy || mobile || !canRecheck} onClick={install}>
          <IconDownload className="h-4 w-4" />{b.cli} 다시 설치</button>}
      </div>}
      {missing && <Disclosure key={installAllowed ? "auto" : "manual"} defaultOpen={!installAllowed} className="part-note" summary="버튼이 안 될 때 직접 설치하기">
        <div className="max-w-[46rem] space-y-2 pt-2">
          <p>PC의 시작 메뉴에서 PowerShell을 열고 아래 한 줄을 붙여 넣으세요. 끝나면 ‘설치 다시 확인’을 누르세요.</p>
          <CopyBox text={INSTALL_COMMAND[provider]} label="설치 명령을" toast={toast} />
          <button className="btn-ghost touch" disabled={!!busy || mobile || !canRecheck} onClick={refreshAcct}><IconRefresh className="h-4 w-4" />설치 다시 확인</button>
        </div>
      </Disclosure>}
      {!canRecheck && !job && <p className="part-note">{["pending", "running"].includes(device.job?.state || "")
        ? "PC에서 처리 중인 다른 요청이 끝나면 연결할 수 있습니다."
        : "직전 요청 기록이 정리되면(최대 5분) 연결할 수 있습니다. 잠시 뒤 다시 누르세요."}</p>}
    </div>);

  // 지금 할 일이 생기면 펼친다. 사람이 접고 편 것은 그 일이 바뀔 때까지 지킨다
  const must = installing || loginWaiting || failedJob || updateRequired;
  const [open, setOpen] = useState<boolean | null>(null);
  useEffect(() => { setOpen(null); }, [must]);
  const shown = !sorting && (open ?? must);
  const ready = !!device && !!allowed && !needsGeminiSetup;
  const main = solo ? "btn-primary touch" : "btn-ghost touch";
  const actions = sorting ? sorting.actions : !ready || installing || loginWaiting ? undefined
    : !loggedIn ? ((!missing || installAllowed) && !mobile && <button className={main} disabled={!!busy || !canRecheck} aria-label={missing ? `${b.cli} 설치하고 연결` : b.title}
        onClick={missing ? install : connect}>{spin("login") || spin("install")}{missing ? "설치하고 연결" : "연결"}</button>)
    : !on ? (!mobile && <button className={main} disabled={!!busy} aria-label={`이 PC로 ${b.label} 사용`} onClick={connect}>{spin("login")}이 PC로 사용</button>)
    : !checkJob && !lastCheck?.ok ? (!mobile && <button className="btn-ghost touch" disabled={!!busy || !canRecheck} onClick={recheck}>{spin("check")}{checkFailed ? "다시 확인" : "응답 확인"}</button>) : undefined;
  const checking = checkJob && (checkJob.auto ? `${device!.hostname}에서 짧은 확인 질문으로 응답을 확인하는 중입니다.`
    : checkJob.state === "pending" ? "PC의 RD-AX Connect 창에서 ‘확인 실행’을 눌러 승인하세요." : "PC에서 답변을 기다리는 중입니다.");
  const sub = checking ? <span role="status">{checking}</span>
    : checkFailed && loggedIn ? lastCheck.detail
    : loggedIn ? [acct!.account || `${b.plan} 로그인 확인됨`, provider !== "agy" && planText(b.plan, acct!.plan)].filter(Boolean).join(" · ")
    : updateRequired ? "Antigravity CLI 1.5.22 이상으로 업데이트하세요." : b.sub;
  return (
    <RouteStop id={`route-${provider}`} lead={lead} onPath={onPath} mark={<ProviderMark provider={b.mark} size={26} />} name={b.label} rank={`${rank}순위`} sub={sub} state={state} word={word}
      meters={limits.length > 0 && <LimitMeters limits={limits} />} actions={actions || undefined} handle={sorting?.handle} onDragOver={sorting?.onDragOver} onDrop={sorting?.onDrop}
      toggle={sorting ? undefined : { text: loggedIn && !loginWaiting ? "설정" : "방법", open: shown, onToggle: () => setOpen(!shown) }}>
      {body}{legacy}
    </RouteStop>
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
  const { plan, label } = BRAND[provider];
  return (
    <div className="space-y-4">
      {!ready ? (
        <div className="space-y-1">
          <p className="text-t4 text-fg-strong"><Waiting>{device.hostname}에서 {plan} 로그인 {provider === "codex" ? "코드" : "주소"}를 준비하는 중</Waiting></p>
          {provider === "agy" && <p className="part-note">PC 로그인은 해당 PC의 브라우저에서 마치세요. 원격 로그인은 주소가 표시되면 코드를 입력하세요.</p>}
          {provider === "codex" && <p className="part-note">코드를 받을 수 없으면 Connect가 이 PC에서 Codex의 공식 브라우저 로그인을 열도록 안내합니다.</p>}
        </div>
      ) : provider === "codex" ? (
        <Steps label="ChatGPT 로그인 순서">
          <Step n={1} title="아래 1회용 코드를 복사하세요"><CopyBox text={job.user_code!} label="1회용 코드를" toast={toast} big /></Step>
          <Step n={2} title="OpenAI 페이지에서 ChatGPT 계정으로 로그인하고 코드를 입력하세요">
            <a className="btn-primary touch" href={job.login_url} target="_blank" rel="noopener noreferrer"><IconOpen className="h-4 w-4" />OpenAI 로그인 페이지 열기</a>
          </Step>
          <Step n={3} title={<Waiting>승인되면 응답 확인까지 자동으로 이어집니다</Waiting>} state="wait" />
        </Steps>
      ) : job.code_sent ? (
        <p className="text-t4 text-fg-strong" role="status"><Waiting>로그인을 확인하는 중입니다. 끝나면 응답 확인까지 자동으로 이어집니다.</Waiting></p>
      ) : (
        <Steps label={`${plan} 로그인 순서`}>
          <Step n={1} title={`${plan} 로그인 페이지에서 내 계정으로 로그인하세요`}>
            <a className="btn-primary touch" href={job.login_url} target="_blank" rel="noopener noreferrer"><IconOpen className="h-4 w-4" />{plan} 로그인 페이지 열기</a>
          </Step>
          <Step n={2} title="[Authorize] 후 화면에 나온 코드를 붙여 넣으세요">
            <form className="flex max-w-xl flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
              <input className="input mono min-w-[14rem] flex-1" autoComplete="off" spellCheck={false} value={code} onChange={(e) => setCode(e.target.value)}
                placeholder="공식 로그인 페이지에 표시된 인증 코드" aria-label={`${label} 인증 코드`} />
              <button type="submit" className="btn-ghost touch" disabled={!code.trim() || busy}>{busy && <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" />}연결 완료</button>
            </form>
          </Step>
        </Steps>
      )}
      <div className="flex items-center gap-3 border-t border-line pt-3">
        <p className="part-note">코드는 한 번만 쓰이고 저장되지 않습니다.</p>
        <button type="button" className="btn-quiet ml-auto" onClick={onCancel} disabled={job.state === "running" && !!job.code_sent}>취소</button>
      </div>
    </div>
  );
}

/** 4.30.0 「구독 연결」 탭: 연결 길 하나. 내 PC → 구독을 쓰는 순서대로 → 지금 누가 요청을 맡는지 */
function SubscriptionHub({ toast, revision, onOpenPc, onOpenAdv }: { toast: Toast; revision: number; onOpenPc: () => void; onOpenAdv: () => void }) {
  const mobile = useIsMobile();
  const [c, setC] = useState<AiConnection | null>(null);
  const load = useCallback(() => { api.aiConnection().then(setC).catch(() => setC(null)); }, []);
  useEffect(() => { load(); const t = window.setInterval(load, 15000); return () => window.clearInterval(t); }, [load, revision]);
  const { data: pc, error, refresh } = useConnectStatus(revision);
  const reload = () => { load(); refresh(); };
  const readyPc = readyDevice(pc);
  const saved: Provider[] = pc?.priority ?? ["codex", "claude", "agy"];
  // 순서 바꾸기: 줄을 옮겨 보고 한 번에 저장한다. 저장하기 전에 바뀔 실행 순서를 그대로 보인다
  const [draft, setDraft] = useState<Provider[] | null>(null);
  const [saving, setSaving] = useState(false);
  const flip = useFlip<HTMLDivElement>();
  const order = draft ?? saved;
  const move = (from: number, to: number) => {
    if (!draft || from < 0 || to < 0 || to >= draft.length || from === to) return;
    const next = [...draft];
    next.splice(to, 0, ...next.splice(from, 1));
    flip.capture(); setDraft(next);
  };
  const saveOrder = async () => {
    if (!draft) return;
    setSaving(true);
    try { await api.setPriority(draft[0], draft); await refresh(); setDraft(null); toast("다음 PC 요청부터 적용합니다.", "ok"); }
    catch (e: any) { toast(e.message, "err"); } finally { setSaving(false); }
  };
  const usable = usableProviders(pc, readyPc, saved);
  const lead = draft ? undefined : usable[0];
  const hosted = c?.profiles.find((x) => x.engine === "codex");
  const legacy = hosted?.status === "connected" ? (
    <p className="part-note mt-4 border-t border-line pt-3">이전 방식(서버 로그인)으로 연결한 ChatGPT{hosted.account_hint ? ` (${hosted.account_hint})` : ""}가 남아 있습니다. PC를 사용하지 않을 때만 쓰이며 <button className="underline underline-offset-2 hover:text-fg-strong" onClick={onOpenAdv}>고급 설정</button>에서 관리합니다.</p>
  ) : undefined;
  // 연결할 구독이 둘 이상이면 차례로 이어 주는 한 단추(SetupAll), 하나면 그 줄의 단추가 이 화면의 주 단추다
  const waiting = pc && readyPc ? saved.filter((p) => pc[`${p}_allowed`] && !(p === "agy" && pc.agy_availability === "setup_required") && !loggedInOn(pc, readyPc, p)) : [];
  const now = !pc ? null : usable.length
    ? <>AX 작업은 지금 <b>{BRAND[usable[0]].label}</b> · 내 PC({readyPc!.hostname})로 실행됩니다{usable[1] && <span> · 다음: {BRAND[usable[1]].label}</span>}</>
    : !readyPc ? <>지금 응답할 수 있는 내 PC가 없습니다. 내 PC를 연결하거나 켜면 실제 실행 경로가 여기에 표시됩니다.</>
    : waiting.length < saved.length && saved.some((p) => loggedInOn(pc, readyPc, p)) ? <>PC에는 로그인되어 있지만 AX 작업에 아직 쓰지 않습니다. 쓸 구독의 줄에서 사용을 켜세요.</>
    : <>내 PC는 준비되었습니다. 구독을 하나 이상 연결하면 실제 실행 경로가 여기에 표시됩니다.</>;
  return (
    <section className="px-7 py-5 max-md:px-4 max-md:py-4" aria-labelledby="sub-hub">
      <article className="panel">
        <header className="route-head">
          <h2 id="sub-hub" className="t-section">연결 경로</h2>
          {!!pc?.devices.length && (draft
            ? <div className="flex gap-2">
                <button type="button" className="btn-ghost" disabled={saving} onClick={() => { flip.capture(); setDraft(null); }}>취소</button>
                <button type="button" className="btn-primary" disabled={saving || draft.every((p, i) => p === saved[i])} onClick={saveOrder}>{saving && <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" />}이 순서로 저장</button>
              </div>
            : <button type="button" className="btn-quiet" onClick={() => setDraft(saved)}><ArrowUpDown className="h-4 w-4" strokeWidth={1.75} />순서 바꾸기</button>)}
          {draft
            ? <p className="route-now" aria-live="polite">다음 PC 요청부터 <b>{draft.map((p, k) => `${k + 1}순위 ${BRAND[p].label}`).join(" · ")}</b> 순서로 실행됩니다.</p>
            : now && <p className="route-now" aria-live="polite">{now}</p>}
        </header>
        {error && !pc && <p role="alert" className="flex flex-wrap items-center gap-2 border-t border-line px-5 py-4 text-t4 text-warn">{error === SESSION_EXPIRED ? EXPIRED_KEEP_TEXT : error}<button className="btn-ghost touch" onClick={refresh}>다시 확인</button></p>}
        {!error && !pc && <SkeletonRows rows={4} cols={[2.4, 10, 14, 6]} />}
        {pc && !draft && waiting.length > 1 && <SetupAll pc={pc} order={saved} toast={toast} refresh={refresh} />}
        {pc && <div className="trail route" ref={flip.ref}>
          <section><ol aria-label="요청이 지나는 순서">
            <PcStop pc={pc} toast={toast} reload={reload} onOpenPc={onOpenPc} onPath={!!lead} />
            {order.map((provider, i) => (
              <ProviderStop key={provider} provider={provider} rank={i + 1} lead={provider === lead} onPath={!!lead && i < order.indexOf(lead)} solo={waiting.length === 1 && waiting[0] === provider}
                pc={pc} toast={toast} reload={reload} legacy={provider === "codex" ? legacy : undefined}
                sorting={draft ? {
                  onDragOver: (e) => e.preventDefault(),
                  onDrop: (e) => { e.preventDefault(); move(draft.indexOf(e.dataTransfer.getData("application/x-rdax") as Provider), i); },
                  handle: <span draggable={!saving} onDragStart={(e) => e.dataTransfer.setData("application/x-rdax", provider)} className="route-grip" aria-hidden="true"><GripVertical className="h-5 w-5" /></span>,
                  actions: <>
                    <button type="button" className="btn-ghost touch route-step" disabled={saving || i === 0} onClick={() => move(i, i - 1)} aria-label={`${BRAND[provider].label} 순위 올리기`}><ChevronUp className="h-4 w-4" /></button>
                    <button type="button" className="btn-ghost touch route-step" disabled={saving || i === order.length - 1} onClick={() => move(i, i + 1)} aria-label={`${BRAND[provider].label} 순위 내리기`}><ChevronDown className="h-4 w-4" /></button>
                  </>,
                } : undefined} />
            ))}
          </ol></section>
        </div>}
        {pc && <footer className="route-foot">
          {mobile && <p className="part-note">PC 등록과 구독 로그인은 PC 화면의 대시보드에서 진행하세요. 휴대폰에서는 상태와 모델을 확인합니다.</p>}
          <ConsentNotice />
          <Disclosure className="part-note" summary="어느 구독이 먼저 쓰이나요?">
            <p className="pt-1">작업에 맞는 계열을 먼저 찾고, 그 외에는 로그인된 구독을 위에서부터 차례로 사용합니다. 한도에 도달한 구독은 5분간 건너뜁니다. 요청은 내 PC에서 처리되며 PC가 꺼져 있으면 팀 API로 몰래 넘기지 않습니다.</p>
          </Disclosure>
        </footer>}
      </article>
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
      if (failed.length) toast(`마치지 못한 항목: ${failed.join(", ")}. 해당 줄에서 다시 시도하세요.`, "err");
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
  const working = !!device.job && ["pending", "running"].includes(device.job.state);
  if (!phase && (working || (!missing.length && !rest.length))) return null; // 진행 중인 일이 있으면 그 줄의 안내가 먼저다
  return <div className="route-setup">
    <div className="min-w-0 flex-1 basis-72">
      <p className="text-t4 font-semibold text-fg-strong">{phase === "install" ? "PC에 설치하는 중" : phase ? `${BRAND[phase].label} 로그인 차례`
        : missing.length ? `이 PC에 없는 프로그램: ${missing.map(p => BRAND[p].cli).join(", ")}` : `아직 연결하지 않은 구독: ${rest.map(p => BRAND[p].label).join(", ")}`}</p>
      <p className="part-note" role="status">{phase === "install" ? `${device.hostname} 화면의 확인 창에서 [모두 설치]를 한 번 누르세요. 설치는 몇 분 걸릴 수 있습니다.`
        : phase ? "아래 줄의 안내대로 로그인하세요. 쓰지 않는 구독은 취소하면 다음으로 넘어갑니다."
        : missing.length ? "PowerShell을 열 필요가 없습니다. PC에 뜨는 확인 창에서 한 번만 승인하면 모두 설치하고 로그인까지 차례로 이어집니다."
        : "구독 로그인을 하나씩 차례로 엽니다."}</p>
    </div>
    {phase ? <button className="btn-ghost touch" onClick={() => { seq.current++; setPhase(""); void refresh(); }}>다음 단계 중단</button>
      : <button className="btn-primary touch" onClick={setup}>
        {missing.length ? <IconDownload className="h-4 w-4" /> : null}{missing.length ? "한 번에 설치하고 연결" : "차례로 연결"}</button>}
  </div>;
}

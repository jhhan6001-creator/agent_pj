// 내 AI 연결 · 고급 설정 (Platform 1.8.0 에서 쉽게 다시 정리)
//  PersonalKeys : 개인 API 키(OpenAI/Gemini/OpenRouter — v0.92 부터 Anthropic 제외). 암호화 저장, 끝 4자리만 표시, [연결 테스트]
//  McpConnect   : 내 AI 앱(Codex · Claude Code · Antigravity …)에서 이지템 AX 를 쓰는 연결. 앱 고르기 → 연결 만들기 → 붙여 넣기 3단계
//  4.30.0 (ADR 050): 「구독 연결」과 같은 줄(RouteStop) · 같은 단계 모양(Steps). 이미 등록한 것이 먼저 보이고, 설정은 그 줄에서 펼친다
import { useCallback, useEffect, useState } from "react";
import { Loader2, Trash2 } from "lucide-react";
import { IconKey, IconRisk } from "../components/icons/AxIcons";
import { api, fmtAgo, type Credential, type MyLLM, type MyMCP, type Snippet } from "../api/client";
import { RouteStop, type StopState } from "../components/ConnectRoute";
import CopyBox from "../components/CopyBox";
import { Disclosure, Fold, SkeletonRows } from "../components/motion";
import { ProviderMark, providerKey } from "../components/ProviderMark";
import { SegChoice } from "../components/SegTabs";
import { Step, Steps } from "../components/Steps";
import { Dots, Empty } from "../components/ui";
import { useArmed } from "../hooks/useArmed";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

const MODEL_HINT: Record<string, string> = {
  openai: "예: gpt-5.5", gemini: "예: gemini-3.1-pro-preview", openrouter: "예: openai/gpt-5",
};
const KEY_HINT: Record<string, string> = { openai: "sk-…", gemini: "AIza…", openrouter: "sk-or-…" };
const KEY_WHERE: Record<string, string> = {
  openai: "platform.openai.com → API keys", gemini: "aistudio.google.com → Get API key", openrouter: "openrouter.ai → Keys",
};

/** 표식이 없는 곳(OpenRouter · 이름만 적힌 연결)은 열쇠 모양을 쓴다 */
const Mark = ({ provider }: { provider: string }) => (providerKey(provider) ? <ProviderMark provider={provider} size={22} /> : <IconKey className="h-[22px] w-[22px]" />);

function keyState(c: Credential): [StopState, string] {
  if (c.provider === "anthropic") return ["off", "지원 종료"];
  if (!c.is_active) return ["off", "꺼짐"];
  if (c.last_test_ok === null) return ["off", "테스트 전"];
  return c.last_test_ok ? ["done", "연결됨"] : ["fail", "연결 실패"];
}

/** 등록한 키 한 줄. 펼치면 모델 · 키 바꾸기 · 끄기 · 삭제 */
function KeyRow({ c, toast, reload }: { c: Credential; toast: Toast; reload: () => void }) {
  const [open, setOpen] = useState(false);
  const [key, setKey] = useState("");
  const [model, setModel] = useState(c.preferred_model);
  const [busy, setBusy] = useState("");
  const { armed, twice } = useArmed<"remove">();
  const gone = c.provider === "anthropic"; // v0.92 부터 개인 Claude 키는 쓰지 않는다. 지울 수만 있다
  const [state, word] = keyState(c);
  const act = async (name: string, fn: () => Promise<unknown>, ok: string) => {
    setBusy(name);
    try { await fn(); toast(ok, "ok"); reload(); return true; } catch (e: any) { toast(e.message, "err"); return false; } finally { setBusy(""); }
  };
  const test = async () => {
    setBusy("test");
    try { const r = await api.testLLM(c.provider); toast(r.message, r.ok ? "ok" : "err"); reload(); }
    catch (e: any) { toast(e.message, "err"); } finally { setBusy(""); }
  };
  const save = async () => {
    const swap = key.trim();
    const ok = await act("save", () => api.putLLM({ provider: c.provider, ...(swap ? { api_key: swap } : {}), preferred_model: model.trim() }),
      swap ? "새 키로 바꿨습니다. [연결 테스트]로 확인하세요." : "모델을 저장했습니다.");
    if (ok) setKey("");
  };
  const changed = !!key.trim() || model.trim() !== c.preferred_model;
  return (
    <RouteStop id={`key-${c.provider}`} mark={<Mark provider={c.provider} />} name={c.provider_label} rank={c.masked_key}
      sub={gone ? "개인 Claude 키는 더 이상 쓰지 않습니다. 삭제해 주세요." : <Dots items={[c.preferred_model || "역할별 기본 모델", c.last_test_at && `${fmtAgo(c.last_test_at)} 확인`]} />}
      state={state} word={word}
      actions={!gone && <button type="button" className="btn-ghost touch" disabled={!!busy || !c.is_active} onClick={test}>
        {busy === "test" && <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" />}연결 테스트</button>}
      toggle={{ text: "설정", open, onToggle: () => setOpen(!open) }}>
      <div className="space-y-4">
        {state === "fail" && c.last_error && <p className="part-note"><b className="font-semibold text-danger">최근 오류</b> {c.last_error}</p>}
        {!gone && <form className="grid max-w-3xl grid-cols-1 items-end gap-3 sm:grid-cols-[1fr_1fr_auto]" onSubmit={(e) => { e.preventDefault(); void save(); }}>
          <label className="block"><span className="label">모델 (비우면 역할별 기본)</span>
            <input className="input mono" value={model} onChange={(e) => setModel(e.target.value)} placeholder={MODEL_HINT[c.provider]} /></label>
          <label className="block"><span className="label">새 키로 바꾸기</span>
            <input className="input mono" type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder={KEY_HINT[c.provider] ?? ""} /></label>
          <button type="submit" className="btn-ghost touch" disabled={!changed || !!busy}>저장</button>
        </form>}
        <div className="-ml-2 flex flex-wrap items-center gap-1">
          {!gone && <button type="button" className="btn-quiet" disabled={!!busy}
            onClick={() => act("active", () => api.putLLM({ provider: c.provider, is_active: !c.is_active }), c.is_active ? "껐습니다. 팀 공용 키를 씁니다." : "켰습니다.")}>{c.is_active ? "잠시 끄기" : "다시 켜기"}</button>}
          <button type="button" className={`btn-quiet ${armed ? "is-armed" : ""}`} disabled={!!busy} onClick={twice("remove", () => act("remove", () => api.deleteLLM(c.provider), "삭제했습니다."))}>
            <Trash2 className="h-4 w-4" strokeWidth={1.75} />{armed ? <span role="status">한 번 더 누르면 삭제</span> : "키 삭제"}</button>
        </div>
      </div>
    </RouteStop>
  );
}

export function PersonalKeys({ toast }: { toast: Toast }) {
  const [llm, setLlm] = useState<MyLLM | null>(null);
  const [err, setErr] = useState("");
  const [form, setForm] = useState({ provider: "openai", api_key: "", preferred_model: "" });
  const [busy, setBusy] = useState(false);
  const [adding, setAdding] = useState<boolean | null>(null);
  const load = useCallback(() => { api.myLLM().then((d) => { setLlm(d); setErr(""); }).catch((e) => setErr(e.message)); }, []);
  useEffect(() => { load(); }, [load]);

  const keys = llm?.credentials ?? [];
  const free = (llm?.providers ?? []).filter((p) => !keys.some((c) => c.provider === p.id)); // 이미 등록한 곳은 그 줄에서 바꾼다
  const pick = free.find((p) => p.id === form.provider) ?? free[0];
  const open = !!free.length && (adding ?? (!!llm && !keys.length));
  const save = async () => {
    if (!pick || !form.api_key.trim()) return;
    setBusy(true);
    try {
      await api.putLLM({ provider: pick.id, api_key: form.api_key.trim(), preferred_model: form.preferred_model.trim() });
      toast("키를 암호화해 저장했습니다. [연결 테스트]로 확인하세요.", "ok");
      setForm({ ...form, api_key: "", preferred_model: "" }); setAdding(false); load();
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };

  return (
    <article className="panel" aria-labelledby="adv-keys">
      <header className="route-head">
        <h2 id="adv-keys" className="t-section">내 API 키 {keys.length > 0 && <span className="sec-n num">{keys.length}개</span>}</h2>
        {keys.length > 0 && free.length > 0 && <button type="button" className="btn-ghost" aria-expanded={open} aria-controls="adv-key-new" onClick={() => setAdding(!open)}>{open ? "닫기" : "키 추가"}</button>}
        <p className="route-now">PC를 쓰지 않는 서버 작업이 <b>내 계정 요금</b>으로 처리됩니다.{llm && <span className="num"> 오늘 ${llm.today_personal_usd.toFixed(2)} 사용</span>}</p>
      </header>
      {err && <p role="alert" className="flex flex-wrap items-center gap-2 border-t border-line px-5 py-4 text-t4 text-warn max-md:px-4">{err}<button type="button" className="btn-ghost touch" onClick={load}>다시 확인</button></p>}
      {!llm && !err && <SkeletonRows rows={2} cols={[2.4, 12, 6, 6]} />}
      {llm && !llm.vault_ok && <p className="border-t border-line px-5 py-3 text-t4 text-danger max-md:px-4">암호화 보관소를 열지 못했습니다. 관리자에게 doctor 실행을 요청하세요.</p>}

      {keys.length > 0 && <div className="trail route" data-flat="plain"><section><ul aria-label="등록한 키">
        {keys.map((c) => <KeyRow key={c.provider} c={c} toast={toast} reload={load} />)}
      </ul></section></div>}

      {pick && <Fold open={open} id="adv-key-new"><div className="route-steps">
        <Steps label="키 등록 순서">
          <Step n={1} title={free.length > 1 ? "어느 회사 키인가요?" : `${pick.label} 키 준비`}>
            {free.length > 1 && <SegChoice label="키 종류" value={pick.id} onChange={(v) => setForm({ ...form, provider: v, preferred_model: "" })} wrap
              items={free.map((p) => ({ id: p.id, label: <>{providerKey(p.id) ? <ProviderMark provider={p.id} size={16} /> : <IconKey className="h-4 w-4" />}{p.label}</> }))} />}
            {KEY_WHERE[pick.id] && <p className="part-note">키 발급 위치: {KEY_WHERE[pick.id]}</p>}
          </Step>
          <Step n={2} title="키를 붙여 넣고 등록">
            <form className="flex max-w-xl flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); void save(); }}>
              <input className="input mono min-w-[14rem] flex-1" type="password" autoComplete="off" aria-label="API 키"
                value={form.api_key} onChange={(e) => setForm({ ...form, api_key: e.target.value })} placeholder={KEY_HINT[pick.id] ?? ""} />
              <button type="submit" className="btn-primary touch" disabled={!form.api_key.trim() || busy}>{busy && <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" />}등록</button>
            </form>
            <Disclosure className="part-note" summary="모델 직접 고르기 (비우면 역할별 기본)">
              <input className="input mono mt-2 max-w-sm" aria-label="선호 모델" value={form.preferred_model} onChange={(e) => setForm({ ...form, preferred_model: e.target.value })} placeholder={MODEL_HINT[pick.id]} />
            </Disclosure>
          </Step>
          <Step n={3} title="연결 테스트"><p className="part-note">등록하면 위 목록에 줄이 생깁니다. 그 줄의 [연결 테스트]가 짧은 호출 1회로 확인합니다(소액 요금).</p></Step>
        </Steps>
      </div></Fold>}
      <footer className="route-foot"><p className="part-note">키는 암호화해 저장하고 화면에는 끝 4자리만 보입니다. 팀장을 포함해 누구도 원문을 볼 수 없습니다.</p></footer>
    </article>
  );
}

const APP_NAME: Record<string, string> = { codex: "Codex", claude_code: "Claude Code", gemini_cli: "Gemini CLI", antigravity: "Antigravity" };
const APP_NOTE: Record<string, string> = {
  codex: "파일 끝에 붙여 넣고 저장한 뒤 Codex를 다시 여세요.",
  claude_code: "명령을 한 번 실행하면 끝납니다. Claude Code를 다시 여세요.",
  gemini_cli: "설정 파일에 내용을 합쳐 저장한 뒤 Gemini CLI를 다시 여세요.",
  antigravity: "Agent 패널에서 MCP 설정 파일을 열어 내용을 합친 뒤 저장하세요.",
};
const APP_MARK: Record<string, string> = { codex: "gpt", claude_code: "claude", gemini_cli: "gemini", antigravity: "antigravity" };

export function McpConnect({ toast }: { toast: Toast }) {
  const [mcp, setMcp] = useState<MyMCP | null>(null);
  const [err, setErr] = useState("");
  const [app, setApp] = useState("codex");
  const [fresh, setFresh] = useState<{ token: string; snippets: Snippet[] } | null>(null);
  const [copied, setCopied] = useState("");
  const [busy, setBusy] = useState(false);
  const { armed, twice } = useArmed<string>();
  const load = useCallback(() => { api.myMCP().then((d) => { setMcp(d); setErr(""); }).catch((e) => setErr(e.message)); }, []);
  useEffect(() => { load(); }, [load]);

  const apps = mcp?.snippets ?? [];
  const chosen = apps.find((s) => s.client === app) ?? apps[0];
  const name = chosen ? APP_NAME[chosen.client] ?? chosen.label : "";
  const ready = fresh?.snippets.find((s) => s.client === chosen?.client);
  const pasted = !!ready && copied === ready.client;
  const issue = async () => {
    if (!chosen) return;
    setBusy(true);
    try {
      const t = await api.issueToken(chosen.label);
      setFresh({ token: t.token, snippets: t.snippets }); setCopied("");
      load();
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };
  const cut = async (id: string) => {
    try { await api.revokeToken(id); toast("연결을 끊었습니다. 그 앱은 더 이상 접속할 수 없습니다.", "ok"); load(); } catch (e: any) { toast(e.message, "err"); }
  };

  return (
    <div className="space-y-4">
      <article className="panel" aria-labelledby="adv-mcp">
        <header className="route-head">
          <h2 id="adv-mcp" className="t-section">내 AI 앱에서 AX 쓰기</h2>
          <p className="route-now">이미 쓰는 AI 앱에서 <b>“이지템 AX 과제 목록 보여줘”</b>처럼 말하면 과제 개요서 · 산출물 · 지식창고를 읽고 결과를 팀 대시보드에 올립니다. 요금은 그 앱의 내 구독에서 나갑니다.</p>
        </header>
        {err && !mcp && <p role="alert" className="flex flex-wrap items-center gap-2 border-t border-line px-5 py-4 text-t4 text-warn max-md:px-4">{err}<button type="button" className="btn-ghost touch" onClick={load}>다시 확인</button></p>}
        {!mcp && !err && <SkeletonRows rows={3} cols={[2.4, 14, 10]} />}
        {mcp && (!mcp.enabled || !mcp.public) && <p className={`flex items-start gap-2 border-t border-line px-5 py-3 text-t4 max-md:px-4 ${mcp.enabled ? "text-warn" : "text-danger"}`}>
          <IconRisk className="mt-0.5 h-4 w-4 shrink-0" />{mcp.enabled ? "외부 주소가 아직 없어 서버 PC에서만 연결됩니다(관리자 설정 PUBLIC_MCP_URL)." : "서버의 MCP 연결이 꺼져 있습니다. 관리자에게 알려 주세요."}</p>}
        {mcp && <div className="route-steps border-t border-line">
          <Steps label="앱 연결 순서">
            <Step n={1} title="쓰는 앱을 고르세요" state={ready ? "done" : "now"}>
              {!!chosen && <SegChoice label="AI 앱" value={chosen.client} onChange={setApp} wrap
                items={apps.map((s) => ({ id: s.client, title: s.label, label: <><ProviderMark provider={APP_MARK[s.client] ?? s.client} size={16} />{APP_NAME[s.client] ?? s.label}</> }))} />}
              {chosen?.client === "gemini_cli" && <p className="part-note">기업용 Google 계정에서만 됩니다. 개인 계정은 Antigravity를 쓰세요.</p>}
            </Step>
            <Step n={2} title="연결 설정 만들기" state={ready ? "done" : undefined}>
              {!ready && <button type="button" className="btn-primary touch" disabled={!mcp.enabled || !chosen || busy} onClick={issue}>
                {busy && <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" />}{name ? `${name}용 연결 만들기` : "연결 만들기"}</button>}
              <p className="part-note">{ready ? "이 화면을 떠나면 다시 볼 수 없습니다. 지금 복사하세요." : "나만 쓰는 열쇠가 들어 있습니다. 다른 사람과 공유하지 마세요."}</p>
            </Step>
            <Step n={3} title="복사해서 붙여 넣기" state={pasted ? "done" : ready ? "now" : "wait"}>
              {ready && <CopyBox key={ready.client} text={ready.snippet} where={ready.where} label={`${name} 설정을`} toast={toast} primary onCopied={() => setCopied(ready.client)} />}
              {ready && <p className="part-note">{APP_NOTE[ready.client]}{pasted && " 그다음 “이지템 AX 과제 목록 보여줘”라고 말해 보세요."}</p>}
            </Step>
          </Steps>
        </div>}
        {mcp && <footer className="route-foot">
          <Disclosure className="part-note" summary="서버 주소 · 앱이 쓸 수 있는 기능">
            <dl className="route-layers pt-2">
              <dt>서버 주소</dt><dd className="mono">{mcp.url}</dd>
              <dt>쓸 수 있는 기능</dt><dd className="mono">{mcp.tools.join(" · ")}</dd>
            </dl>
          </Disclosure>
        </footer>}
      </article>

      {mcp && <article className="panel" aria-labelledby="adv-apps">
        <header className="route-head"><h2 id="adv-apps" className="t-section">연결한 앱 {mcp.tokens.length > 0 && <span className="sec-n num">{mcp.tokens.length}개</span>}</h2></header>
        {mcp.tokens.length === 0 ? <Empty art="ai" compact>아직 연결한 앱이 없습니다. 위에서 앱을 고르고 연결을 만들어 보세요.</Empty>
          : <div className="trail route" data-flat="plain"><section><ul aria-label="연결한 앱">
            {mcp.tokens.map((t) => (
              <RouteStop key={t.token_id} id={`app-${t.token_id}`} mark={<Mark provider={t.label} />} name={t.label || "연결"} rank={t.token_hint}
                sub={<Dots items={[`${fmtAgo(t.created_at)} 만듦`, t.last_used_at ? `${fmtAgo(t.last_used_at)} 마지막 사용` : "아직 사용 안 함"]} />}
                state={t.last_used_at ? "done" : "off"} word={t.last_used_at ? "연결됨" : "사용 전"}
                actions={<button type="button" className={`btn-quiet touch ${armed === t.token_id ? "is-armed" : ""}`} onClick={twice(t.token_id, () => cut(t.token_id))}>
                  {armed === t.token_id ? <span role="status">한 번 더 누르면 끊기</span> : "연결 끊기"}</button>} />
            ))}
          </ul></section></div>}
      </article>}
    </div>
  );
}

/** 이전 호환: 두 영역을 차례로 보여 준다 */
export default function MyModelSettings({ toast }: { toast: Toast; embedded?: boolean }) {
  return <div className="space-y-4"><PersonalKeys toast={toast} /><McpConnect toast={toast} /></div>;
}

// 내 AI 연결 · 고급 설정 (Platform 1.8.0 에서 쉽게 다시 정리)
//  PersonalKeys : 개인 API 키(OpenAI/Gemini/OpenRouter — v0.92 부터 Anthropic 제외). 암호화 저장, 끝 4자리만 표시, [연결 테스트]
//  McpConnect   : 내 AI 앱(Codex · Claude Code · Antigravity …)에서 이지템 AX 를 쓰는 연결. 앱 고르기 → 연결 만들기 → 붙여 넣기 3단계
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { Check, ChevronDown, ClipboardCopy, Trash2 } from "lucide-react";
import { api, fmtAgo, type Credential, type MyLLM, type MyMCP, type Snippet } from "../api/client";
import { copyText } from "../components/ExternalWorkBar";
import { ProviderMark } from "../components/ProviderMark";
import { StatusMark } from "../components/Glyphs";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

const MODEL_HINT: Record<string, string> = {
  openai: "예: gpt-5.5", gemini: "예: gemini-3.1-pro-preview", openrouter: "예: openai/gpt-5",
};
const KEY_HINT: Record<string, string> = { openai: "sk-…", gemini: "AIza…", openrouter: "sk-or-…" };
const KEY_WHERE: Record<string, string> = {
  openai: "platform.openai.com → API keys", gemini: "aistudio.google.com → Get API key", openrouter: "openrouter.ai → Keys",
};

function Step({ n, title, children }: { n: number; title: string; children: ReactNode }) {
  return (
    <div className="flex gap-3">
      <span className="mono mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-line-strong text-xs text-zinc-300">{n}</span>
      <div className="min-w-0 flex-1 space-y-2">
        <div className="text-sm font-semibold text-zinc-100">{title}</div>
        {children}
      </div>
    </div>
  );
}

function KeyState({ c }: { c: Credential }) {
  if (c.provider === "anthropic") return <span className="text-zinc-400" title="v0.92 부터 개인 Claude 키는 쓰지 않습니다. 삭제해 주세요.">지원 종료</span>;
  if (!c.is_active) return <span className="inline-flex items-center gap-1.5 text-zinc-400"><StatusMark shape="idle" />꺼짐</span>;
  if (c.last_test_ok === null) return <span className="inline-flex items-center gap-1.5 text-zinc-400"><StatusMark shape="idle" />테스트 전</span>;
  return c.last_test_ok
    ? <span className="inline-flex items-center gap-1.5 text-emerald-400"><StatusMark shape="ok" />연결됨</span>
    : <span className="inline-flex items-center gap-1.5 text-[#E94F45]" title={c.last_error}><StatusMark shape="stop" />실패</span>;
}

export function PersonalKeys({ toast }: { toast: Toast }) {
  const [llm, setLlm] = useState<MyLLM | null>(null);
  const [err, setErr] = useState("");
  const [form, setForm] = useState({ provider: "openai", api_key: "", preferred_model: "" });
  const [modelOpen, setModelOpen] = useState(false);
  const [testing, setTesting] = useState("");

  const load = useCallback(() => { api.myLLM().then((d) => { setLlm(d); setErr(""); }).catch((e) => setErr(e.message)); }, []);
  useEffect(() => { load(); }, [load]);
  const act = async (fn: () => Promise<unknown>, ok: string) => {
    try { await fn(); toast(ok, "ok"); load(); } catch (e: any) { toast(e.message, "err"); }
  };
  const save = () => act(async () => {
    await api.putLLM({ provider: form.provider, api_key: form.api_key.trim(), preferred_model: form.preferred_model.trim() });
    setForm((f) => ({ ...f, api_key: "" }));
  }, "키를 암호화해 저장했습니다. [연결 테스트]로 확인하세요.");
  const test = async (provider: string) => {
    setTesting(provider);
    try { const r = await api.testLLM(provider); toast(r.message, r.ok ? "ok" : "err"); load(); }
    catch (e: any) { toast(e.message, "err"); } finally { setTesting(""); }
  };

  if (err) return <div className="px-6 py-6 text-sm text-zinc-400">{err}</div>;
  const existing = llm?.credentials.find((c) => c.provider === form.provider);
  return (
    <div className="space-y-5 px-6 py-5">
      <p className="max-w-2xl text-sm leading-relaxed text-zinc-300">
        내 API 키를 넣으면 PC를 쓰지 않는 서버 작업이 <strong className="text-zinc-100">내 계정 요금</strong>으로 처리됩니다.
        키는 암호화해 저장하고 화면에는 끝 4자리만 보입니다. 팀장을 포함해 누구도 원문을 볼 수 없습니다.
        {llm && <span className="mono ml-1 text-zinc-400">오늘 내 키 사용 ${llm.today_personal_usd.toFixed(2)}</span>}
      </p>
      {llm && !llm.vault_ok && <p className="text-sm text-[#E94F45]">암호화 보관소를 열지 못했습니다. 관리자에게 doctor 실행을 요청하세요.</p>}

      {(llm?.credentials ?? []).length > 0 && (
        <div className="divide-y divide-line border border-line">
          {llm!.credentials.map((c) => (
            <div key={c.provider} className="drow">
              <ProviderMark provider={c.provider} />
              <span className="w-28 shrink-0 text-zinc-100">{c.provider_label}</span>
              <span className="mono w-28 shrink-0 text-zinc-400">{c.masked_key}</span>
              <span className="w-24 shrink-0 text-sm"><KeyState c={c} /></span>
              <span className="mono min-w-0 flex-1 truncate text-xs text-zinc-400">{c.preferred_model || "역할별 기본 모델"}{c.last_test_at ? ` · ${fmtAgo(c.last_test_at)} 확인` : ""}</span>
              <button className="btn-ghost shrink-0 px-2 py-0.5 text-xs" disabled={testing === c.provider || !c.is_active || c.provider === "anthropic"}
                onClick={() => test(c.provider)}>{testing === c.provider ? "확인 중…" : "연결 테스트"}</button>
              <button className="btn-ghost shrink-0 px-2 py-0.5 text-xs" disabled={c.provider === "anthropic"}
                onClick={() => act(() => api.putLLM({ provider: c.provider, is_active: !c.is_active }), c.is_active ? "껐습니다. 팀 공용 키를 씁니다." : "켰습니다.")}>{c.is_active ? "끄기" : "켜기"}</button>
              <button className="shrink-0 rounded-sm p-1 text-zinc-400 hover:bg-ink-800 hover:text-[#E94F45]" aria-label={`${c.provider_label} 키 삭제`}
                onClick={() => act(() => api.deleteLLM(c.provider), "삭제했습니다.")}><Trash2 className="h-4 w-4" /></button>
            </div>
          ))}
        </div>
      )}

      <div className="space-y-4">
        <Step n={1} title="어느 회사 키인가요?">
          <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="키 종류">
            {(llm?.providers ?? []).map((p) => (
              <button key={p.id} role="radio" aria-checked={form.provider === p.id}
                className={`seg inline-flex items-center gap-2 border ${form.provider === p.id ? "seg-on border-line-strong" : "border-line"}`}
                onClick={() => setForm({ ...form, provider: p.id, preferred_model: "" })}>
                <ProviderMark provider={p.id} size={16} />{p.label}
              </button>
            ))}
          </div>
          {KEY_WHERE[form.provider] && <p className="text-xs text-zinc-400">키 발급 위치: {KEY_WHERE[form.provider]}</p>}
        </Step>
        <Step n={2} title={existing ? `키 바꾸기 (지금 ${existing.masked_key})` : "키 붙여 넣기"}>
          <div className="flex max-w-xl flex-wrap gap-2">
            <input className="input mono min-w-[16rem] flex-1" type="password" autoComplete="off" aria-label="API 키"
              value={form.api_key} onChange={(e) => setForm({ ...form, api_key: e.target.value })} placeholder={KEY_HINT[form.provider] ?? ""} />
            <button className="btn-primary" disabled={!existing && !form.api_key.trim()} onClick={save}>{existing ? "저장" : "등록"}</button>
          </div>
          <button className="inline-flex items-center gap-1 text-xs text-zinc-400 hover:text-zinc-200" aria-expanded={modelOpen}
            onClick={() => setModelOpen(!modelOpen)}>
            <ChevronDown className={`h-3.5 w-3.5 transition-transform ${modelOpen ? "rotate-180" : ""}`} />모델 직접 고르기 (선택 · 비우면 역할별 기본)
          </button>
          {modelOpen && <input className="input mono max-w-sm" aria-label="선호 모델" value={form.preferred_model}
            onChange={(e) => setForm({ ...form, preferred_model: e.target.value })} placeholder={MODEL_HINT[form.provider]} />}
        </Step>
        <Step n={3} title="[연결 테스트]로 확인">
          <p className="text-xs text-zinc-400">등록한 키 줄의 [연결 테스트]를 누르면 짧은 호출 1회로 확인합니다(소액 요금).</p>
        </Step>
      </div>
    </div>
  );
}

function CopyBlock({ s, toast }: { s: Snippet; toast: Toast }) {
  const [done, setDone] = useState(false);
  return (
    <div className="border border-line">
      <div className="flex items-center gap-2 border-b border-line bg-ink-900 px-3 py-2">
        <span className="min-w-0 flex-1 truncate text-xs text-zinc-400">{s.where}</span>
        <button className="btn-primary shrink-0 px-3 py-1 text-sm"
          onClick={async () => { if (await copyText(s.snippet)) { setDone(true); toast(`${s.label} 설정을 복사했습니다.`, "ok"); window.setTimeout(() => setDone(false), 1500); } }}>
          {done ? <Check className="h-4 w-4" /> : <ClipboardCopy className="h-4 w-4" />}{done ? "복사됨" : "복사"}
        </button>
      </div>
      <pre className="mono overflow-x-auto whitespace-pre bg-ink-950 px-3 py-2 text-xs text-zinc-300">{s.snippet}</pre>
    </div>
  );
}

const APP_NOTE: Record<string, string> = {
  codex: "파일 끝에 붙여 넣고 저장한 뒤 Codex 를 다시 여세요.",
  claude_code: "명령을 한 번 실행하면 끝납니다. Claude Code 를 다시 여세요.",
  gemini_cli: "기업용 Google 계정에서만 됩니다. 개인 계정은 Antigravity 를 쓰세요.",
  antigravity: "Agent 패널에서 MCP 설정 파일을 열어 내용을 합친 뒤 저장하세요.",
};
const APP_MARK: Record<string, string> = { codex: "gpt", claude_code: "claude", gemini_cli: "gemini", antigravity: "antigravity" };

export function McpConnect({ toast }: { toast: Toast }) {
  const [mcp, setMcp] = useState<MyMCP | null>(null);
  const [app, setApp] = useState("codex");
  const [fresh, setFresh] = useState<{ token: string; snippets: Snippet[] } | null>(null);
  const [more, setMore] = useState(false);
  const load = useCallback(() => { api.myMCP().then(setMcp).catch(() => undefined); }, []);
  useEffect(() => { load(); }, [load]);

  const apps = mcp?.snippets ?? [];
  const chosen = apps.find((s) => s.client === app) ?? apps[0];
  const ready = fresh?.snippets.find((s) => s.client === chosen?.client);
  const issue = async () => {
    if (!chosen) return;
    try {
      const t = await api.issueToken(chosen.label);
      setFresh({ token: t.token, snippets: t.snippets });
      toast("연결 설정을 만들었습니다. 지금 한 번만 보이니 바로 복사하세요.", "ok");
      load();
    } catch (e: any) { toast(e.message, "err"); }
  };

  if (!mcp) return <div className="px-6 py-6 text-sm text-zinc-400">불러오는 중…</div>;
  return (
    <div className="space-y-5 px-6 py-5">
      <p className="max-w-2xl text-sm leading-relaxed text-zinc-300">
        이미 쓰는 AI 앱에서 <strong className="text-zinc-100">“이지템 AX 과제 목록 보여줘”</strong>처럼 말하면 과제 개요서 · 산출물 · 지식창고를 읽고,
        결과를 팀 대시보드에 올릴 수 있습니다. 요금은 그 앱의 내 구독에서 나갑니다.
      </p>
      {!mcp.enabled && <p className="text-sm text-[#E94F45]">서버의 MCP 연결이 꺼져 있습니다. 관리자에게 알려 주세요.</p>}
      {mcp.enabled && !mcp.public && <p className="text-sm text-amber-300">외부 주소가 아직 없어 서버 PC에서만 연결됩니다(관리자 설정 PUBLIC_MCP_URL).</p>}

      <Step n={1} title="쓰는 앱을 고르세요">
        <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="AI 앱">
          {apps.map((s) => (
            <button key={s.client} role="radio" aria-checked={chosen?.client === s.client}
              className={`seg inline-flex items-center gap-2 border ${chosen?.client === s.client ? "seg-on border-line-strong" : "border-line"}`}
              onClick={() => setApp(s.client)}>
              <ProviderMark provider={APP_MARK[s.client] ?? s.client} size={16} />{s.label}
            </button>
          ))}
        </div>
        {chosen && <p className="text-xs text-zinc-400">{APP_NOTE[chosen.client]}</p>}
      </Step>
      <Step n={2} title="연결 설정 만들기">
        {ready
          ? <p className="text-sm text-emerald-400">만들었습니다. 이 화면을 떠나면 다시 볼 수 없으니 3단계에서 바로 복사하세요.</p>
          : <button className="btn-primary" disabled={!mcp.enabled || !chosen} onClick={issue}>{chosen ? `${chosen.label}용 연결 만들기` : "연결 만들기"}</button>}
        <p className="text-xs text-zinc-400">나만 쓰는 열쇠가 들어 있습니다. 다른 사람과 공유하지 마세요. 필요 없어지면 아래 목록에서 끊을 수 있습니다.</p>
      </Step>
      <Step n={3} title="복사해서 붙여 넣기">
        {ready ? <CopyBlock s={ready} toast={toast} />
          : <p className="text-xs text-zinc-400">2단계를 누르면 여기에 복사할 내용이 나옵니다.</p>}
      </Step>

      <div className="border-t border-line pt-3">
        <button className="inline-flex items-center gap-1 text-sm text-zinc-400 hover:text-zinc-200" aria-expanded={more} onClick={() => setMore(!more)}>
          <ChevronDown className={`h-4 w-4 transition-transform ${more ? "rotate-180" : ""}`} />
          연결한 앱 {mcp.tokens.length}개 · 주소 · 쓸 수 있는 기능
        </button>
        {more && <div className="mt-3 space-y-3">
          <div className="divide-y divide-line border border-line">
            {mcp.tokens.map((t) => (
              <div key={t.token_id} className="drow">
                <span className="w-48 shrink-0 truncate text-zinc-100">{t.label || "연결"}</span>
                <span className="mono w-28 shrink-0 text-zinc-400">{t.token_hint}</span>
                <span className="min-w-0 flex-1 text-xs text-zinc-400">만듦 {fmtAgo(t.created_at)} · {t.last_used_at ? `마지막 사용 ${fmtAgo(t.last_used_at)}` : "아직 사용 안 함"}</span>
                <button className="btn-danger shrink-0 px-2 py-0.5 text-xs"
                  onClick={async () => { try { await api.revokeToken(t.token_id); toast("연결을 끊었습니다. 그 앱은 더 이상 접속할 수 없습니다.", "ok"); load(); } catch (e: any) { toast(e.message, "err"); } }}>연결 끊기</button>
              </div>
            ))}
            {mcp.tokens.length === 0 && <div className="drow text-zinc-400">아직 연결한 앱이 없습니다.</div>}
          </div>
          <div className="text-xs text-zinc-400">서버 주소 <span className="mono text-zinc-300">{mcp.url}</span></div>
          <div className="text-xs text-zinc-400">쓸 수 있는 기능 <span className="mono">{mcp.tools.join(" · ")}</span></div>
        </div>}
      </div>
    </div>
  );
}

/** 이전 호환: 두 영역을 차례로 보여 준다 */
export default function MyModelSettings({ toast }: { toast: Toast; embedded?: boolean }) {
  return <><PersonalKeys toast={toast} /><McpConnect toast={toast} /></>;
}

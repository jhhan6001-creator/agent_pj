// v0.8 내 모델 설정 — 팀원 본인이 직접
//  Track A (BYOK): 개인 API 키(OpenAI/Gemini/OpenRouter — v0.92 부터 Anthropic 제외) 암호화 등록 → Slack/웹 실행 시 본인 키 우선, [연결 테스트]
//  Track B (개인 구독 ↔ 공용 HTTP MCP): 개인 MCP 토큰(X-User-Token) 발급 + 클라이언트별 설정 스니펫 원클릭 복사
import { useCallback, useEffect, useState } from "react";
import { Check, ClipboardCopy, KeyRound, Plug, Trash2 } from "lucide-react";
import { api, fmtAgo, type Credential, type MyLLM, type MyMCP, type Snippet } from "../api/client";
import { copyText } from "../components/ExternalWorkBar";

const MODEL_HINT: Record<string, string> = {
  openai: "비우면 역할별 기본 (예: gpt-5.5)",
  gemini: "비우면 역할별 기본 (예: gemini-3.1-pro-preview)", openrouter: "비우면 역할 모델을 openrouter 이름으로 (예: openai/gpt-5 · google/gemini-2.5-pro)",
};

function CredRow({ c, onTest, onToggle, onDelete, testing }: {
  c: Credential; onTest: () => void; onToggle: () => void; onDelete: () => void; testing: boolean;
}) {
  const state = c.last_test_ok === null ? <span className="text-zinc-400">미검증</span>
    : c.last_test_ok ? <span className="text-emerald-400">연결됨</span>
      : <span className="text-[#EF4444]" title={c.last_error}>실패</span>;
  return (
    <div className="drow">
      <span className="w-40 shrink-0 text-zinc-100">{c.provider_label}</span>
      <span className="mono w-36 shrink-0 text-zinc-400">{c.masked_key}</span>
      <span className="mono min-w-0 flex-1 truncate text-zinc-400">{c.preferred_model || "역할별 기본 모델"}</span>
      <span className="w-20 shrink-0 text-xs">{c.provider === "anthropic" ? <span className="text-zinc-400" title="v0.92 부터 개인 Claude 키는 쓰지 않습니다. 삭제해 주세요.">지원 종료</span> : c.is_active ? state : <span className="text-zinc-400">꺼짐</span>}</span>
      <span className="mono w-20 shrink-0 text-right text-zinc-400">{c.last_test_at ? fmtAgo(c.last_test_at).replace(" 전", "") : "-"}</span>
      <button className="btn-ghost shrink-0 px-2 py-0.5 text-xs" disabled={testing || !c.is_active || c.provider === "anthropic"} onClick={onTest}>{testing ? "확인 중…" : "연결 테스트"}</button>
      <button className="btn-ghost shrink-0 px-2 py-0.5 text-xs" disabled={c.provider === "anthropic"} onClick={onToggle}>{c.is_active ? "끄기" : "켜기"}</button>
      <button className="shrink-0 rounded-sm p-1 text-zinc-400 hover:bg-ink-800 hover:text-[#EF4444]" onClick={onDelete} aria-label="삭제"><Trash2 className="h-3.5 w-3.5" /></button>
    </div>
  );
}

function SnippetBox({ s, toast }: { s: Snippet; toast: (t: string, tone?: "info" | "ok" | "err") => void }) {
  const [done, setDone] = useState(false);
  return (
    <div className="border-b border-line last:border-0">
      <div className="drow">
        <span className="w-56 shrink-0 text-zinc-100">{s.label}</span>
        <span className="min-w-0 flex-1 truncate text-xs text-zinc-400">{s.where}</span>
        <button className="btn-ghost shrink-0 px-2 py-0.5 text-xs"
          onClick={async () => { if (await copyText(s.snippet)) { setDone(true); toast(`${s.label} 설정을 복사했습니다.`, "ok"); window.setTimeout(() => setDone(false), 1500); } }}>
          {done ? <Check className="h-3.5 w-3.5" /> : <ClipboardCopy className="h-3.5 w-3.5" />}복사
        </button>
      </div>
      <pre className="mono overflow-x-auto whitespace-pre bg-ink-950 px-4 py-2 text-xs text-zinc-400">{s.snippet}</pre>
    </div>
  );
}

export default function MyModelSettings({ toast, embedded = false }: { toast: (t: string, tone?: "info" | "ok" | "err") => void; embedded?: boolean }) {
  const [llm, setLlm] = useState<MyLLM | null>(null);
  const [mcp, setMcp] = useState<MyMCP | null>(null);
  const [err, setErr] = useState("");
  const [form, setForm] = useState({ provider: "openai", api_key: "", preferred_model: "" });
  const [testing, setTesting] = useState("");
  const [label, setLabel] = useState("");
  const [fresh, setFresh] = useState<{ token: string; snippets: Snippet[] } | null>(null);

  const load = useCallback(() => {
    api.myLLM().then((d) => { setLlm(d); setErr(""); }).catch((e) => setErr(e.message));
    api.myMCP().then(setMcp).catch(() => undefined);
  }, []);
  useEffect(() => { load(); }, [load]);

  const act = async (fn: () => Promise<unknown>, ok: string) => {
    try { await fn(); toast(ok, "ok"); load(); } catch (e: any) { toast(e.message, "err"); }
  };
  const save = () => act(async () => {
    await api.putLLM({ provider: form.provider, api_key: form.api_key.trim(), preferred_model: form.preferred_model.trim() });
    setForm((f) => ({ ...f, api_key: "" }));
  }, "개인 API 키를 암호화해 저장했습니다. [연결 테스트] 로 확인하세요.");
  const test = async (provider: string) => {
    setTesting(provider);
    try { const r = await api.testLLM(provider); toast(r.message, r.ok ? "ok" : "err"); load(); }
    catch (e: any) { toast(e.message, "err"); } finally { setTesting(""); }
  };
  const issue = () => act(async () => {
    const t = await api.issueToken(label.trim() || "내 AI 앱");
    setFresh({ token: t.token, snippets: t.snippets }); setLabel("");
  }, "개인 MCP 토큰을 발급했습니다. 지금 한 번만 보입니다 — 아래 설정을 복사해 두세요.");

  if (err) return <div className="px-6 py-8 text-xs text-zinc-400">{err}</div>;
  const existing = llm?.credentials.find((c) => c.provider === form.provider);

  return (
    <div className={embedded ? "" : "min-h-app"}>
      {!embedded && <header className="flex h-14 items-center gap-3 border-b border-line px-6">
        <h1 className="text-base font-semibold tracking-tight text-zinc-100">내 모델 설정</h1>
        <span className="truncate text-xs text-zinc-400">{llm?.display_name || llm?.email} · 내 키와 내 구독으로 이지템 AX 를 씁니다</span>
        {llm && <span className="mono ml-auto shrink-0 text-zinc-400">오늘 내 키 사용 ${llm.today_personal_usd.toFixed(2)}</span>}
      </header>}

      <section className="border-b border-line">
        <div className="sec-h"><KeyRound className="h-3.5 w-3.5" />2순위 백업 · 개인 API 키 (BYOK)</div>
        <div className="border-b border-line px-6 py-3 text-xs leading-relaxed text-zinc-400">
          내 AI 구독(GPT · Gemini)이 연결되어 있지 않거나 실패할 때, 내가 시작한 작업은 <span className="text-zinc-300">내 API 키</span>로 처리합니다 (비용은 내 계정){llm ? ` · 오늘 사용 $${llm.today_personal_usd.toFixed(2)}` : ""}. 내 키가 없거나 실패하면
          팀 공용 키로 이어서 처리합니다{llm && llm.team_fallback_limit_usd > 0 ? ` (공용 키 일일 한도 $${llm.team_fallback_limit_usd})` : ""}.
          키는 암호화해 저장하며, 화면에는 끝 4자리만 보입니다. 팀장을 포함해 누구도 원문을 볼 수 없습니다.
          {llm && !llm.vault_ok && <span className="text-[#EF4444]"> 암호화 보관소를 열지 못했습니다 — 관리자에게 doctor 실행을 요청하세요.</span>}
        </div>
        <div className="divide-y divide-line border-b border-line">
          {(llm?.credentials ?? []).map((c) => (
            <CredRow key={c.provider} c={c} testing={testing === c.provider} onTest={() => test(c.provider)}
              onToggle={() => act(() => api.putLLM({ provider: c.provider, is_active: !c.is_active }), c.is_active ? "껐습니다. 팀 공용 키를 씁니다." : "켰습니다.")}
              onDelete={() => act(() => api.deleteLLM(c.provider), "삭제했습니다.")} />
          ))}
          {llm && llm.credentials.length === 0 && <div className="drow text-zinc-400">등록된 개인 키가 없습니다. 지금은 팀 공용 키를 씁니다.</div>}
        </div>
        <div className="flex flex-wrap items-end gap-3 px-6 py-4">
          <label className="block w-48"><span className="label">Provider</span>
            <select className="input" value={form.provider} onChange={(e) => setForm({ ...form, provider: e.target.value })}>
              {(llm?.providers ?? []).map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
            </select></label>
          <label className="block min-w-[260px] flex-1"><span className="label">API 키 {existing ? `(바꿀 때만 · 지금 ${existing.masked_key})` : ""}</span>
            <input className="input mono" type="password" autoComplete="off" value={form.api_key}
              onChange={(e) => setForm({ ...form, api_key: e.target.value })} placeholder="sk-... / AIza..." /></label>
          <label className="block w-72"><span className="label">선호 모델 (선택)</span>
            <input className="input mono" value={form.preferred_model} onChange={(e) => setForm({ ...form, preferred_model: e.target.value })}
              placeholder={MODEL_HINT[form.provider]} /></label>
          <button className="btn-primary" disabled={!existing && !form.api_key.trim()} onClick={save}>{existing ? "저장" : "등록"}</button>
        </div>
      </section>

      <section className="border-b border-line">
        <div className="sec-h"><Plug className="h-3.5 w-3.5" />개인 구독 앱 ↔ 이지템 AX MCP (직접 작업용)</div>
        <div className="border-b border-line px-6 py-3 text-xs leading-relaxed text-zinc-400">
          ChatGPT Plus · Google AI Pro 구독으로 쓰는 Codex / Gemini CLI / Antigravity 에
          아래 주소를 연결하면, 내 구독 토큰으로 일하면서 과제 개요서·산출물·지식창고를 읽고 결과를 <span className="mono text-zinc-300">commit_external_work</span> 로
          팀 대시보드와 Slack 에 바로 올릴 수 있습니다.
        </div>
        <div className="drow border-b border-line">
          <span className="w-24 shrink-0 text-xs text-[#A1A1AA]">MCP 주소</span>
          <span className="mono min-w-0 flex-1 truncate text-zinc-200">{mcp?.url ?? "-"}</span>
          {mcp && !mcp.public && <span className="shrink-0 text-xs text-amber-300/80">외부 주소 미설정 (PUBLIC_MCP_URL) · 이 PC 에서만 접속</span>}
          {mcp && <button className="btn-ghost shrink-0 px-2 py-0.5 text-xs" onClick={async () => { await copyText(mcp.url); toast("주소를 복사했습니다.", "ok"); }}>복사</button>}
        </div>
        <div className="divide-y divide-line border-b border-line">
          {(mcp?.tokens ?? []).map((t) => (
            <div key={t.token_id} className="drow">
              <span className="w-48 shrink-0 truncate text-zinc-100">{t.label || "토큰"}</span>
              <span className="mono w-36 shrink-0 text-zinc-400">{t.token_hint}</span>
              <span className="min-w-0 flex-1 text-xs text-zinc-400">발급 {fmtAgo(t.created_at)} · {t.last_used_at ? `마지막 사용 ${fmtAgo(t.last_used_at)}` : "아직 사용 안 함"}</span>
              <button className="btn-danger shrink-0 px-2 py-0.5 text-xs" onClick={() => act(() => api.revokeToken(t.token_id), "토큰을 폐기했습니다. 그 앱은 더 이상 접속할 수 없습니다.")}>폐기</button>
            </div>
          ))}
          {mcp && mcp.tokens.length === 0 && <div className="drow text-zinc-400">발급된 토큰이 없습니다.</div>}
        </div>
        <div className="flex flex-wrap items-end gap-3 px-6 py-4">
          <label className="block w-64"><span className="label">토큰 이름 (어느 앱용인지)</span>
            <input className="input" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="예: 노트북 Codex" /></label>
          <button className="btn-primary" disabled={!mcp?.enabled} onClick={issue}>토큰 발급</button>
          {mcp && !mcp.enabled && <span className="text-xs text-[#EF4444]">MCP 게이트웨이가 꺼져 있습니다 (fastmcp 확인 필요).</span>}
        </div>
        {fresh && (
          <div className="border-t border-line">
            <div className="drow bg-ink-850">
              <span className="shrink-0 text-xs text-amber-300/90">새 토큰 · 지금 한 번만 표시</span>
              <span className="mono min-w-0 flex-1 truncate text-zinc-100">{fresh.token}</span>
              <button className="btn-ghost shrink-0 px-2 py-0.5 text-xs" onClick={async () => { await copyText(fresh.token); toast("토큰을 복사했습니다.", "ok"); }}>복사</button>
              <button className="btn-ghost shrink-0 px-2 py-0.5 text-xs" onClick={() => setFresh(null)}>숨기기</button>
            </div>
            {fresh.snippets.map((s) => <SnippetBox key={s.client} s={s} toast={toast} />)}
          </div>
        )}
        {!fresh && mcp && (
          <div className="border-t border-line">
            <div className="sec-h">클라이언트별 설정 (토큰 자리는 발급 후 자동으로 채워집니다)</div>
            {mcp.snippets.map((s) => <SnippetBox key={s.client} s={s} toast={toast} />)}
          </div>
        )}
        {mcp && (
          <div className="border-t border-line px-6 py-3 text-xs text-zinc-400">
            쓸 수 있는 도구: <span className="mono text-zinc-400">{mcp.tools.join(" · ")}</span>
          </div>
        )}
      </section>
    </div>
  );
}

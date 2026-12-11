// v0.85 내 AI 연결 — 1순위 eztem-worker(내 PC 의 개인 구독 CLI) · 2순위 개인 API 키(BYOK) · 3순위 팀 공용 백업 키
//  - 워커 연결 상태 · 기본 구독 엔진(Claude / Codex / Gemini) 선택 · 연결 토큰 발급 + 1줄 실행 명령 복사 · 워커 ZIP 내려받기
//  - 아래에 v0.8 개인 API 키(BYOK) · 개인 MCP 토큰 화면을 그대로 이어 붙인다
import { useCallback, useEffect, useState } from "react";
import { Check, ClipboardCopy, Cpu, Download, RefreshCw } from "lucide-react";
import { api, fmtAgo, type MyWorker } from "../api/client";
import { copyText } from "../components/ExternalWorkBar";
import { PageHeader, SectionHead } from "../components/ui";
import MyModelSettings from "./MyModelSettings";

const ENGINE_SHORT: Record<string, string> = { claude: "Claude", codex: "Codex", gemini: "Gemini" };
const INSTALL: Record<string, string> = {
  claude: "npm i -g @anthropic-ai/claude-code → 터미널에서 claude 실행 후 Claude Pro/Max 계정 로그인",
  codex: "npm i -g @openai/codex → codex login (ChatGPT Plus/Pro 계정)",
  gemini: "npm i -g @google/gemini-cli → gemini 실행 후 Google 계정 로그인",
};

export function useMyWorker(poll = 15000) {
  const [w, setW] = useState<MyWorker | null>(null);
  const load = useCallback(() => { api.myWorker().then(setW).catch(() => setW(null)); }, []);
  useEffect(() => { load(); const t = window.setInterval(load, poll); return () => window.clearInterval(t); }, [load, poll]);
  return { worker: w, reload: load, setWorker: setW };
}

function CopyLine({ text, label, toast }: { text: string; label: string; toast: (t: string, tone?: "info" | "ok" | "err") => void }) {
  const [done, setDone] = useState(false);
  return (
    <div className="flex items-center gap-2 border border-line bg-ink-950 px-3 py-2">
      <code className="mono min-w-0 flex-1 overflow-x-auto whitespace-nowrap text-zinc-100">{text}</code>
      <button className="btn-ghost shrink-0 px-2 py-1 text-xs"
        onClick={async () => { if (await copyText(text)) { setDone(true); toast(`${label} 복사했습니다.`, "ok"); window.setTimeout(() => setDone(false), 1500); } }}>
        {done ? <Check className="h-3.5 w-3.5" /> : <ClipboardCopy className="h-3.5 w-3.5" />}복사
      </button>
    </div>
  );
}

export default function MyAiConnectionPage({ toast }: { toast: (t: string, tone?: "info" | "ok" | "err") => void }) {
  const { worker: w, reload } = useMyWorker(10000);
  const [fresh, setFresh] = useState<{ token: string; command: string } | null>(null);
  const [label, setLabel] = useState("");

  const setEngine = async (engine: string) => {
    try { await api.putWorker({ preferred_engine: engine }); reload(); toast(engine ? `기본 구독을 ${ENGINE_SHORT[engine]} 로 정했습니다.` : "기본 구독을 자동 선택으로 바꿨습니다.", "ok"); }
    catch (e: any) { toast(e.message, "err"); }
  };
  const setEnabled = async (enabled: boolean) => {
    try { await api.putWorker({ enabled }); reload(); toast(enabled ? "내 AI 워커를 1순위로 씁니다." : "워커를 쓰지 않고 API 키로 처리합니다.", "ok"); }
    catch (e: any) { toast(e.message, "err"); }
  };
  const issue = async () => {
    try {
      const t = await api.issueWorkerToken(label.trim() || "내 PC");
      setFresh({ token: t.token, command: t.command }); setLabel("");
      toast("워커 연결 토큰을 발급했습니다. 지금 한 번만 보입니다 — 아래 명령을 복사해 두세요.", "ok");
      reload();
    } catch (e: any) { toast(e.message, "err"); }
  };

  const online = !!w?.online;
  return (
    <div className="min-h-screen">
      <PageHeader bleed title="내 AI 연결"
        desc="내 PC 에 로그인된 Claude · Codex · Gemini 구독으로 팀 AI 분석을 실행합니다 (추가 API 비용 0원). 워커가 꺼져 있으면 내 API 키, 그다음 팀 공용 키로 이어서 처리합니다."
        right={<button className="btn-ghost" onClick={reload}><RefreshCw className="h-4 w-4" />새로고침</button>} />

      <section className="border-b border-line">
        <SectionHead icon={<Cpu className="h-4 w-4 text-zinc-400" />} title="1순위 · 내 PC 의 AI 워커 (eztem-worker)"
          desc="작은 파이썬 프로그램이 내 PC 에서 서버로 연결만 유지합니다 (사내 방화벽 설정 불필요). 내가 Slack 이나 대시보드에서 요청한 작업이 내 구독 CLI 로 실행되고, 진행 상황은 'AI 분석 작업 현황'에 실시간으로 보입니다." />
        <div className="grid border-b border-line md:grid-cols-3">
          <div className="border-b border-line px-6 py-4 md:border-b-0 md:border-r">
            <div className="text-xs text-zinc-400">연결 상태</div>
            <div className={`mt-1 flex items-center gap-2 text-lg font-semibold ${online ? "text-emerald-400" : "text-zinc-400"}`}>
              <span className={`h-2 w-2 rounded-full ${online ? "bg-emerald-500" : "border border-zinc-500"}`} />
              {online ? `연결됨 (${w?.active_label || "-"} 구독)` : "워커 오프라인"}
            </div>
            {online && w?.connections.map((c) => (
              <div key={c.conn_id} className="mt-1 text-xs text-zinc-400">
                {c.hostname || "PC"} · 연결 {fmtAgo(c.connected_at)} · 완료 {c.done_jobs}건{c.failed_jobs ? ` · 실패 ${c.failed_jobs}건` : ""}{c.running_jobs ? ` · 실행 중 ${c.running_jobs}` : ""}
              </div>
            ))}
            {w && !w.server_enabled && <div className="mt-1 text-xs text-amber-300">서버에서 워커 라우팅이 꺼져 있습니다 (WORKER_ENABLED=false).</div>}
          </div>
          <div className="border-b border-line px-6 py-4 md:border-b-0 md:border-r">
            <div className="text-xs text-zinc-400">기본으로 쓸 구독</div>
            <div className="mt-2 flex flex-wrap gap-1">
              <button className={`seg ${!w?.preferred_engine ? "seg-on" : ""}`} onClick={() => setEngine("")} title="요청한 모델과 같은 회사 구독을 먼저 씁니다">자동</button>
              {(w?.engines_all ?? []).map((e) => {
                const has = w?.engines.includes(e.id);
                return (
                  <button key={e.id} className={`seg ${w?.preferred_engine === e.id ? "seg-on" : ""} ${online && !has ? "opacity-50" : ""}`}
                    title={online && !has ? `이 PC 에서 ${e.id} CLI 를 찾지 못했습니다` : e.label} onClick={() => setEngine(e.id)}>
                    {ENGINE_SHORT[e.id]}
                  </button>
                );
              })}
            </div>
            {online && <div className="mt-2 text-xs text-zinc-400">이 PC 에서 찾은 CLI: {w?.engines.length ? w.engines.map((e) => ENGINE_SHORT[e]).join(" · ") : "없음"}</div>}
          </div>
          <div className="px-6 py-4">
            <div className="text-xs text-zinc-400">실행 순서</div>
            <ol className="mt-1 space-y-0.5 text-sm text-zinc-200">
              {(w?.routing ?? []).map((r, i) => <li key={i}><span className="mono mr-1 text-zinc-400">{i + 1}</span>{r.replace(/^\d순위\s*/, "")}</li>)}
            </ol>
            <label className="mt-2 flex cursor-pointer items-center gap-2 text-sm text-zinc-300">
              <input type="checkbox" checked={!!w?.enabled} onChange={(e) => setEnabled(e.target.checked)} />워커를 1순위로 사용
            </label>
          </div>
        </div>

        <div className="space-y-4 px-6 py-5">
          <div>
            <div className="text-base font-semibold text-zinc-100">처음 한 번 설정 (5분)</div>
            <ol className="mt-2 list-decimal space-y-2 pl-5 text-sm leading-relaxed text-zinc-200">
              <li>쓰는 구독의 CLI 를 설치하고 로그인합니다.
                <ul className="mt-1 space-y-0.5 text-xs text-zinc-400">{Object.entries(INSTALL).map(([k, v]) => <li key={k}><span className="text-zinc-300">{ENGINE_SHORT[k]}</span> · {v}</li>)}</ul>
              </li>
              <li>워커 파일을 내려받아 원하는 폴더(예: 바탕화면\eztem-worker)에 압축을 풉니다.
                <a className="btn-ghost ml-2 inline-flex py-1 text-xs" href="/api/me/worker/download"><Download className="h-3.5 w-3.5" />eztem-worker.zip</a></li>
              <li>그 폴더에서 PowerShell 을 열고 <span className="mono text-zinc-100">python -m pip install websockets</span> 를 한 번 실행합니다.</li>
              <li>아래에서 연결 토큰을 발급하고, 나온 1줄 명령을 같은 PowerShell 에 붙여 넣습니다. <span className="text-zinc-400">(창을 닫으면 워커도 꺼집니다 · 폴더의 start_worker.bat 로도 켤 수 있습니다)</span></li>
            </ol>
          </div>
          <div>
            <div className="label">서버 주소</div>
            {w && <CopyLine text={w.server_url} label="서버 주소를" toast={toast} />}
            {w && !w.public && <div className="mt-1 text-xs text-amber-300">외부 주소가 없어 이 PC 에서만 접속됩니다. 팀장이 .env 에 PUBLIC_MCP_URL 을 넣으면 wss://mcp.&lt;도메인&gt;/ws/worker 로 바뀝니다.</div>}
          </div>
          <div className="flex flex-wrap items-end gap-3">
            <label className="block w-64"><span className="label">토큰 이름 (어느 PC 용인지)</span>
              <input className="input" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="예: 사무실 데스크톱" /></label>
            <button className="btn-primary" onClick={issue}>연결 토큰 발급</button>
          </div>
          {fresh ? (
            <div className="space-y-1">
              <div className="text-xs text-amber-300">새 토큰 · 지금 한 번만 표시됩니다</div>
              <CopyLine text={fresh.command} label="실행 명령을" toast={toast} />
              <button className="btn-ghost py-1 text-xs" onClick={() => setFresh(null)}>숨기기</button>
            </div>
          ) : w && (
            <div className="space-y-1">
              <div className="label">1줄 실행 명령 (토큰 자리는 발급 후 채워집니다)</div>
              <CopyLine text={w.command} label="실행 명령을" toast={toast} />
            </div>
          )}
          {w && w.tokens.length > 0 && (
            <div className="divide-y divide-line border border-line">
              {w.tokens.map((t) => (
                <div key={t.token_id} className="drow">
                  <span className="w-56 shrink-0 truncate text-zinc-100">{t.label}</span>
                  <span className="mono w-36 shrink-0 text-zinc-400">{t.token_hint}</span>
                  <span className="min-w-0 flex-1 text-xs text-zinc-400">발급 {fmtAgo(t.created_at)} · {t.last_used_at ? `마지막 사용 ${fmtAgo(t.last_used_at)}` : "아직 사용 안 함"}</span>
                  <button className="btn-danger shrink-0 px-2 py-0.5 text-xs"
                    onClick={async () => { try { await api.revokeToken(t.token_id); toast("토큰을 폐기했습니다. 그 PC 의 워커는 더 이상 접속할 수 없습니다.", "ok"); reload(); } catch (e: any) { toast(e.message, "err"); } }}>폐기</button>
                </div>
              ))}
            </div>
          )}
        </div>
      </section>

      <MyModelSettings toast={toast} embedded />

      <section className="border-b border-line px-6 py-4 text-xs leading-relaxed text-zinc-400">
        3순위 · 팀 공용 백업 키: 워커와 개인 키가 모두 없을 때만 씁니다{w && w.team_fallback_limit_usd > 0 ? ` (팀원 1인 일일 한도 $${w.team_fallback_limit_usd})` : ""}.
        아이디어방 요약 · 분류 같은 가벼운 백그라운드 작업은 항상 팀 공용 경량 모델로 처리합니다.
      </section>
    </div>
  );
}

import { EmptySearchResult } from "../components/EmptyArt";
import { useCallback, useEffect, useRef, useState } from "react";
import { IconRefresh } from "../components/icons/AxIcons";
import ActionButton from "../components/ActionButton";
import { api, type HostedEngine, type ProviderOverview } from "../api/client";

const tools = { codex: "GPT · Codex", gemini: "Gemini CLI", agy: "Gemini · Antigravity", claude: "Claude" };
const labels: Record<string, string> = {
  authenticated: "인증 확인", installed: "설치 확인 · 인증 미확인", unknown: "인증 확인 실패",
  not_found: "찾지 못함", connected: "연결됨", disconnected: "미연결", expired: "재인증 필요",
};
const when = (seconds: number) => new Date(seconds * 1000).toLocaleString("ko-KR");

export default function ProviderAdmin() {
  const [data, setData] = useState<ProviderOverview>();
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const seq = useRef(0);
  const load = useCallback(async (): Promise<boolean> => {
    const current = ++seq.current;
    try {
      const next = await api.providerOverview();
      if (current === seq.current) { setData(next); setError(""); }
      return true;
    } catch (e) {
      if (current === seq.current) { setData(undefined); setError(String(e)); }
      return false;
    }
  }, []);
  useEffect(() => {
    load();
    const timer = window.setInterval(load, 30000);
    return () => { seq.current++; window.clearInterval(timer); };
  }, [load]);

  async function change(email: string, provider: HostedEngine | "claude" | "agy", allowed: boolean, install?: boolean) {
    if (!window.confirm(email + " · " + tools[provider] + (install == null ? " 개인 구독 사용을 " : " PC 승인 후 설치를 ") +
      ((install ?? allowed) ? "허용할까요?" : "차단할까요? 실행 중인 작업은 계속됩니다."))) return;
    setSaving(true);
    try { await api.setSubscription(email, provider, allowed, install); await load(); }
    catch (e) { setError(String(e)); }
    finally { setSaving(false); }
  }

  const members = data?.members ?? [];
  const filtered = members.filter(m => (m.name + " " + m.email).toLowerCase().includes(query.trim().toLowerCase()));
  const devices = members.flatMap(m => m.devices);
  return <section className="space-y-4 text-sm">
    <div className="flex flex-wrap items-center gap-3">
      <h2 className="text-lg font-semibold">팀원별 AI 연결</h2>
      {data && <span className="text-fg-muted">활성 {members.length}명 · PC {devices.filter(d => d.online).length}/{devices.length}대 온라인 · 서버 구독 {data.hosted_enabled ? "켜짐" : "꺼짐"}</span>}
      <input aria-label="팀원 검색" className="input ml-auto max-w-xs" placeholder="이름 또는 이메일" value={query} onChange={e => setQuery(e.target.value)} />
      <ActionButton icon={<IconRefresh className="h-4 w-4" />} done="새로 불러왔습니다" onAction={load}>새로고침</ActionButton>
    </div>
    <p className="text-xs leading-relaxed text-fg-muted">개인 구독 권한은 Connect, 서버 구독, 기존 워커에 적용됩니다. 개인·팀 API 키와 비용 대체 규칙은 별도입니다.
      PC 상태는 팀원이 공유한 시점의 기록입니다. 요금제와 잔여 한도는 미확인입니다. 팀원의 Claude · GPT 계정 이메일과 요금제는 본인 화면에만 보이고 여기에는 나오지 않습니다.</p>
    {error && <p role="alert" className="text-warn">{error}</p>}
    {!data && !error && <p>연결 현황 확인 중…</p>}
    {data && !filtered.length && <div className="text-center"><EmptySearchResult />표시할 팀원이 없습니다.</div>}
    {filtered.map(m => <article key={m.email} className="overflow-hidden rounded-lg border border-line">
      <header className="flex flex-wrap items-center gap-3 bg-overlay/5 px-4 py-3">
        <strong>{m.name}</strong><span className="break-all text-fg-muted">{m.email}</span>
        {!m.eligible && <span className="text-warn">역할 권한 제한</span>}
        {!m.enabled && <span className="text-warn">서버 구독 우선 사용 꺼짐</span>}
        <div className="ml-auto flex flex-wrap gap-4">
          {(["codex", "claude", "agy", "gemini"] as const).map(p => <label key={p} className="flex items-center gap-2">
            <input type="checkbox" disabled={saving || !m.eligible} className="h-4 w-4 accent-accent-solid"
              checked={m.policy[p]} onChange={e => change(m.email, p, e.target.checked)} />
            {tools[p]} 허용
          </label>)}
        </div>
        <div className="ml-auto flex flex-wrap gap-4 text-xs text-fg-secondary">
          {(["codex","claude","agy"] as const).map(p => <label key={p} className="flex items-center gap-2">
            <input type="checkbox" disabled={saving || !m.eligible || !m.policy[p]} className="h-4 w-4 accent-accent-solid"
              checked={!!m.install?.[p]} onChange={e => change(m.email, p, m.policy[p], e.target.checked)} />
            {tools[p]} PC 승인 후 설치
          </label>)}
        </div>
      </header>
      <div className="space-y-3 p-4">
        <div className="flex flex-wrap gap-4 text-xs text-fg-muted"><strong>서버</strong>
          {m.hosted.map(h => <span key={h.engine}>{tools[h.engine]} · {h.installed ? labels[h.status] || "미확인" : "미설치"}
            {h.last_verified_at && " · 확인 " + new Date(h.last_verified_at).toLocaleString("ko-KR")}
            {h.last_used_at && " · 최근 성공 " + new Date(h.last_used_at).toLocaleString("ko-KR")}</span>)}
        </div>
        {!m.devices.length && <p className="text-fg-muted">등록된 PC 없음</p>}
        {m.devices.map((d, i) => <div key={i} className="space-y-2 border-t border-line pt-3">
          <div className="flex flex-wrap items-baseline gap-3">
            <strong>{d.hostname}</strong>
            <span className={d.online ? "text-ok" : "text-fg-muted"}>{d.online ? "온라인" : "오프라인"}</span>
            <span className="text-xs text-fg-muted">v{d.version} · 마지막 접속 {when(d.seen)}</span>
            {d.version !== data?.version && <span className="text-xs text-warn">업데이트 필요</span>}
            {d.last_success && <span className="text-xs">Codex 최근 성공 {when(d.last_success)}</span>}
          </div>
          <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
            {Object.entries(tools).map(([key, name]) => {
              const r = d.reports[key];
              return <div key={key} className="space-y-1 rounded bg-overlay/5 px-3 py-2 text-xs">
                <strong>{name}</strong>
                <p className={r?.status === "authenticated" ? "text-ok" : "text-fg-muted"}>{r ? labels[r.status] : "미보고"}</p>
                {r && <p className="text-fg-muted">{when(r.checked)}</p>}
              </div>;
            })}
          </div>
        </div>)}
      </div>
    </article>)}
  </section>;
}

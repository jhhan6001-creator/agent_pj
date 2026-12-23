// 관리자: 팀원별 AI 연결 현황과 허용 (AX Connect 0.4 ~)
//  4.30.0 (ADR 050): 먼저 한 줄에 한 사람씩 「누가 무엇을 쓸 수 있나」를 훑고, 줄을 열면 그 자리에서 허용 · 설치 · 서버 · PC별 확인을 본다.
//   표시는 내 AI 연결과 같다: 쓸 수 있음 = 청록 ●, 연결 전 = 빈 고리, 다시 로그인 = 호박 ▲
import { useCallback, useEffect, useRef, useState } from "react";
import { ChevronDown } from "lucide-react";
import { IconRefresh } from "../components/icons/AxIcons";
import ActionButton from "../components/ActionButton";
import { Fold } from "../components/motion";
import StatStrip from "../components/StatStrip";
import { Card, Dots, Empty, Word } from "../components/ui";
import { api, fmtNear, type HostedEngine, type LocalProvider, type ProviderOverview } from "../api/client";
import { PersonAvatar } from "../components/People";
import { useAccount } from "../hooks/useAccount";
import { ask } from "../lib/ask";

type Tool = HostedEngine | LocalProvider;
type Member = ProviderOverview["members"][number];
type Device = Member["devices"][number];
const TOOLS: { id: Tool; name: string; hosted?: boolean; local?: boolean }[] = [
  { id: "codex", name: "GPT · Codex", hosted: true, local: true }, { id: "claude", name: "Claude", local: true },
  { id: "agy", name: "Gemini · Antigravity", local: true }, { id: "gemini", name: "Gemini CLI", hosted: true },
];
const nameOf = (t: Tool) => TOOLS.find((x) => x.id === t)!.name;
/** 훑어보는 줄에서는 구독 셋으로 줄인다(제미나이는 두 도구 가운데 되는 쪽) */
const GROUPS: { name: string; tools: Tool[] }[] = [{ name: "GPT", tools: ["codex"] }, { name: "Claude", tools: ["claude"] }, { name: "Gemini", tools: ["agy", "gemini"] }];
const when = (seconds: number) => fmtNear(new Date(seconds * 1000).toISOString());

type Link = "ready" | "expired" | "none" | "blocked";
function linkOf(m: Member, t: Tool): Link {
  if (!m.eligible || !m.policy[t]) return "blocked";
  const host = m.hosted.find((h) => h.engine === t);
  if (host?.status === "connected" || m.devices.some((d) => d.reports[t]?.status === "authenticated")) return "ready";
  return host?.status === "expired" ? "expired" : "none";
}
function LinkWord({ link }: { link: Link }) {
  if (link === "ready") return <Word tone="accent" shape="ok">연결됨</Word>;
  if (link === "expired") return <Word tone="warn" shape="warn">다시 로그인</Word>;
  return <Word shape={link === "none" ? "idle" : undefined}>{link === "none" ? "연결 전" : "사용 안 함"}</Word>;
}
/** PC가 알려 온 확인 결과 */
function Report({ r }: { r?: { status: string; checked: number } }) {
  if (!r) return <Word>보고 없음</Word>;
  const word = r.status === "authenticated" ? <Word tone="accent" shape="ok">로그인됨</Word> : r.status === "installed" ? <Word shape="idle">설치만 확인</Word>
    : r.status === "not_found" ? <Word shape="idle">설치 안 됨</Word> : <Word tone="warn" shape="warn">확인 못 함</Word>;
  return <>{word}<small className="num">{when(r.checked)}</small></>;
}
function Hosted({ m, t }: { m: Member; t: Tool }) {
  const h = m.hosted.find((x) => x.engine === t);
  if (!h) return <span className="text-fg-subtle">없음</span>;
  const at = h.last_used_at || h.last_verified_at;
  return <>{!h.installed ? <Word shape="idle">설치 안 됨</Word> : <LinkWord link={h.status === "connected" ? "ready" : h.status === "expired" ? "expired" : "none"} />}
    {at && <small className="num">{fmtNear(at)} {h.last_used_at ? "응답" : "확인"}</small>}</>;
}

export default function ProviderAdmin() {
  const [data, setData] = useState<ProviderOverview>();
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [open, setOpen] = useState("");
  const mine = useAccount()?.email;
  const seq = useRef(0);
  const load = useCallback(async (): Promise<boolean> => {
    const current = ++seq.current;
    try {
      const next = await api.providerOverview();
      if (current === seq.current) { setData(next); setError(""); }
      return true;
    } catch (e: any) {
      if (current === seq.current) { setData(undefined); setError(e.message || String(e)); }
      return false;
    }
  }, []);
  useEffect(() => {
    void load();
    const timer = window.setInterval(load, 30000);
    return () => { seq.current++; window.clearInterval(timer); };
  }, [load]);

  async function change(email: string, provider: Tool, allowed: boolean, install?: boolean) {
    const on = install ?? allowed;
    if (!(await ask({ title: `${nameOf(provider)} ${install == null ? "개인 구독 사용을" : "PC 승인 후 설치를"} ${on ? "허용" : "차단"}할까요?`,
      body: on ? email : `${email}\n실행 중인 작업은 계속됩니다.`, ok: on ? "허용" : "차단", danger: !on }))) return;
    setSaving(true);
    try { await api.setSubscription(email, provider, allowed, install); await load(); }
    catch (e: any) { setError(e.message || String(e)); }
    finally { setSaving(false); }
  }

  const members = data?.members ?? [];
  const filtered = members.filter((m) => `${m.name} ${m.email}`.toLowerCase().includes(query.trim().toLowerCase()));
  const devices = members.flatMap((m) => m.devices);
  const ready = members.filter((m) => TOOLS.some((t) => linkOf(m, t.id) === "ready")).length;
  return (
    <Card title="팀원별 AI 연결" right={<>
      <input aria-label="팀원 검색" className="input w-44 text-sm" placeholder="이름 또는 이메일" value={query} onChange={(e) => setQuery(e.target.value)} />
      <ActionButton icon={<IconRefresh className="h-4 w-4" />} done="갱신됨" onAction={load}>새로 고침</ActionButton>
    </>}>
      {error && data && <p role="alert" className="border-b border-line px-5 py-2.5 text-sm text-danger max-md:px-4">{error}</p>}
      {!data ? <Empty compact art={error ? "offline" : undefined} title={error ? "연결 현황을 읽지 못했습니다" : undefined}>{error || "불러오는 중입니다."}</Empty> : <>
        <StatStrip label="팀 AI 연결" band items={[
          { key: "ready", label: "구독을 연결한 팀원", value: ready, unit: "명", note: `사용 중인 계정 ${members.length}명 가운데` },
          { key: "pc", label: "지금 켜진 PC", value: devices.filter((d) => d.online).length, unit: "대", note: `등록 ${devices.length}대 가운데` },
          { key: "host", label: "서버에서 구독 쓰기", value: data.hosted_enabled ? "켜짐" : "꺼짐" },
        ]} />
        {!filtered.length ? <Empty art="search" compact>{members.length ? "찾는 이름이나 이메일이 없습니다." : "등록된 팀원이 없습니다."}</Empty> : (
          <div className="m-table-wrap border-t border-line">
            <table className="links">
              <thead><tr><th scope="col">팀원</th>{GROUPS.map((g) => <th key={g.name} scope="col">{g.name}</th>)}<th scope="col">켜진 PC</th><th><span className="sr-only">자세히</span></th></tr></thead>
              {filtered.map((m) => (
                <tbody key={m.email} data-open={open === m.email || undefined}>
                  <tr>
                    <th scope="row"><span className="flex items-center gap-3"><PersonAvatar name={m.name} size={32} me={m.email === mine} /><span className="min-w-0">{m.name}<small>{m.email}</small>{!m.eligible && <small>개인 AI 사용 권한 없음</small>}</span></span></th>
                    {GROUPS.map((g) => {
                      const links = g.tools.map((t) => linkOf(m, t));
                      return <td key={g.name} data-label={g.name}><LinkWord link={(["ready", "expired", "none"] as Link[]).find((l) => links.includes(l)) ?? "blocked"} /></td>;
                    })}
                    <td className="num text-fg-muted" data-label="켜진 PC">{m.devices.length ? `${m.devices.filter((d) => d.online).length} / ${m.devices.length}대` : "등록 전"}</td>
                    <td><button className="btn-quiet" aria-expanded={open === m.email} aria-label={`${m.name} 연결 자세히`} onClick={() => setOpen(open === m.email ? "" : m.email)}>자세히<ChevronDown className="roster-turn h-4 w-4" aria-hidden /></button></td>
                  </tr>
                  <tr className="links-more"><td colSpan={GROUPS.length + 3}><Fold open={open === m.email} lazy><MemberDetail m={m} version={data.version} saving={saving} change={change} /></Fold></td></tr>
                </tbody>
              ))}
            </table>
          </div>
        )}
        <p className="border-t border-line px-5 py-3 text-xs leading-relaxed text-fg-muted max-md:px-4">
          허용은 Connect · 서버 구독 · 기존 워커에 함께 적용되고, API 키와 비용 규칙은 따로 정합니다. PC 상태는 그 PC가 마지막으로 알려 온 기록입니다. 팀원의 계정 이메일 · 요금제 · 남은 한도는 본인 화면에만 보입니다.
        </p>
      </>}
    </Card>
  );
}

/** 한 사람의 도구 넷 × (허용 · PC에 설치 · 서버 · PC마다). 휴대폰에서는 옆으로 밀어 본다 */
function MemberDetail({ m, version, saving, change }: { m: Member; version: string; saving: boolean; change: (email: string, t: Tool, allowed: boolean, install?: boolean) => Promise<void> }) {
  const head = (d: Device) => (
    <>{d.hostname}<small>{d.online ? <Word tone="accent" shape="ok">켜짐</Word> : <Dots items={["꺼짐", `${when(d.seen)} 마지막 접속`]} />}</small>
      <small className="num">Connect {d.version}{d.version !== version && <Word tone="warn" shape="warn" className="ml-2">업데이트 필요</Word>}</small></>
  );
  return (
    <div className="link-grid">
      <table>
        <thead><tr><th scope="col">{m.enabled ? "" : <Word>서버 구독 먼저 쓰기 꺼짐</Word>}</th><th scope="col">개인 구독 사용</th><th scope="col">PC에 설치</th><th scope="col">서버</th>{m.devices.map((d, i) => <th key={i} scope="col">{head(d)}</th>)}</tr></thead>
        <tbody>
          {TOOLS.map((t) => (
            <tr key={t.id}>
              <th scope="row">{t.name}</th>
              <td><button role="switch" aria-checked={m.policy[t.id]} aria-label={`${m.name} ${t.name} 개인 구독 사용 허용`} disabled={saving || !m.eligible} className="switch" onClick={() => void change(m.email, t.id, !m.policy[t.id])}><span className="switch-thumb" aria-hidden /></button></td>
              <td>{t.local ? <button role="switch" aria-checked={!!m.install?.[t.id as LocalProvider]} aria-label={`${m.name} ${t.name} PC 승인 후 설치 허용`} title="그 PC에서 승인하면 공식 프로그램을 설치합니다" disabled={saving || !m.eligible || !m.policy[t.id]}
                className="switch" onClick={() => void change(m.email, t.id, m.policy[t.id], !m.install?.[t.id as LocalProvider])}><span className="switch-thumb" aria-hidden /></button> : <span className="text-fg-subtle">없음</span>}</td>
              <td><Hosted m={m} t={t.id} /></td>
              {m.devices.map((d, i) => <td key={i}><Report r={d.reports[t.id]} />{t.id === "codex" && d.last_success && <small className="num">{when(d.last_success)} 응답</small>}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
      {!m.devices.length && <p className="cell-note">등록한 PC가 없습니다. 팀원이 「내 AI 연결」에서 Connect를 설치하면 여기에 PC가 나타납니다.</p>}
    </div>
  );
}

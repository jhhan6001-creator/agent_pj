// 탭 4: AX 두뇌 & 비용 관제 — 경험 규칙 승격함 + 3-Tier RAG 문서 + 모델별/일별 비용 차트
import { useCallback, useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { BookOpen, Check, CircleDollarSign, Database, Lightbulb, Plus, Trash2, X } from "lucide-react";
import { api, fmtTime, fmtUsd, type Costs, type Project, type RagDoc, type Rule } from "../api/client";
import { Card, Empty } from "../components/ui";

interface Props {
  tick: number;
  projects: Project[];
  toast: (t: string, tone?: "info" | "ok" | "err") => void;
}

// 제공사 색상: 고정 순서(검증된 다크 팔레트 1~3번 슬롯). 제공사 → 색이 바뀌지 않는다.
const PROVIDERS = [
  { key: "claude", label: "Claude", color: "#338ced" },
  { key: "gemini", label: "Gemini", color: "#e76624" },
  { key: "openai", label: "OpenAI", color: "#00a888" },
] as const;
const SURFACE = "#0f172a";
const DOMAINS = ["general", "hw", "fw", "me", "regulatory"];
const DOMAIN_LABEL: Record<string, string> = { general: "공통", hw: "HW", fw: "FW", me: "기구(ME)", regulatory: "규제" };
const TIER_LABEL: Record<string, string> = { company: "Company (전사)", project: "Project (과제)", domain: "Domain (기술)" };

function ChartTooltip({ active, payload, label, unit }: any) {
  if (!active || !payload?.length) return null;
  const total = payload.reduce((s: number, p: any) => s + (Number(p.value) || 0), 0);
  return (
    <div className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-200 shadow-lg">
      <div className="mb-1 font-semibold">{label}</div>
      {payload.map((p: any) => (
        <div key={p.dataKey} className="flex items-center gap-2">
          <span className="h-2 w-2 rounded-sm" style={{ background: p.color }} />
          <span className="text-slate-400">{p.name}</span>
          <span className="ml-auto pl-4 font-mono">{unit === "usd" ? fmtUsd(p.value) : Number(p.value).toLocaleString()}</span>
        </div>
      ))}
      <div className="mt-1 border-t border-slate-700 pt-1 text-right font-mono">
        합계 {unit === "usd" ? fmtUsd(total) : total.toLocaleString()}
      </div>
    </div>
  );
}

export default function BrainAndCost({ tick, projects, toast }: Props) {
  const [rules, setRules] = useState<Rule[]>([]);
  const [docs, setDocs] = useState<RagDoc[] | null>(null);
  const [docErr, setDocErr] = useState("");
  const [costs, setCosts] = useState<Costs | null>(null);
  const [days, setDays] = useState(30);
  const [tier, setTier] = useState("all");
  const [newRule, setNewRule] = useState({ domain: "general", text: "", project: "" });

  const loadRules = useCallback(() => api.rules().then(setRules).catch(() => undefined), []);
  const loadDocs = useCallback(() => {
    api.ragDocs().then((d) => { setDocs(d); setDocErr(""); }).catch((e) => setDocErr(e.message));
  }, []);
  useEffect(() => { loadRules(); }, [loadRules, tick]);
  useEffect(() => { loadDocs(); }, [loadDocs]);
  useEffect(() => { api.costs(days).then(setCosts).catch(() => setCosts(null)); }, [days, tick]);

  const pending = rules.filter((r) => r.status === "pending");
  const approved = rules.filter((r) => r.status === "approved");

  const act = async (fn: () => Promise<unknown>, ok: string) => {
    try {
      await fn();
      toast(ok, "ok");
      loadRules();
    } catch (e: any) {
      toast(e.message, "err");
    }
  };

  const addRule = async () => {
    if (!newRule.text.trim()) return;
    await act(() => api.addRule(newRule.domain, newRule.text.trim(), newRule.project), "승격 대기함에 등록했습니다.");
    setNewRule({ ...newRule, text: "" });
  };

  const delDoc = async (d: RagDoc) => {
    if (!window.confirm(`'${d.source_file}' (${d.tier}) 를 지식창고에서 삭제할까요? 되돌릴 수 없습니다.`)) return;
    try {
      const r: any = await api.ragDelete(d);
      toast(`${d.source_file} 삭제 (${r.deleted_chunks ?? 0}개 청크)`, "ok");
      loadDocs();
    } catch (e: any) {
      toast(`삭제 실패: ${e.message}`, "err");
    }
  };

  const daily: Record<string, any>[] = useMemo(() => (costs?.daily ?? []).map((d) => ({ ...d, day: String(d.day).slice(5) })), [costs]);
  const presentProviders = PROVIDERS.filter((p) => daily.some((d) => (d[`${p.key}_tokens`] ?? 0) > 0));
  const shownDocs = (docs ?? []).filter((d) => tier === "all" || d.tier === tier);
  const projName = (id: string) => projects.find((p) => p.project_id === id)?.project_name ?? id;

  return (
    <div className="space-y-5">
      <div className="grid gap-5 xl:grid-cols-2">
        <Card title={`경험 규칙 승격함 (대기 ${pending.length})`} icon={<Lightbulb className="h-4 w-4 text-amber-300" />}>
          <div className="space-y-3 p-4">
            <div className="grid grid-cols-[120px_1fr_auto] gap-2">
              <select className="input" value={newRule.domain} onChange={(e) => setNewRule({ ...newRule, domain: e.target.value })}>
                {DOMAINS.map((d) => <option key={d} value={d}>{DOMAIN_LABEL[d]}</option>)}
              </select>
              <input className="input" placeholder="예: RF 전극 표면 온도는 42℃ 를 넘기지 않는다" value={newRule.text}
                onChange={(e) => setNewRule({ ...newRule, text: e.target.value })} onKeyDown={(e) => e.key === "Enter" && addRule()} />
              <button className="btn-ghost" onClick={addRule} disabled={!newRule.text.trim()}><Plus className="h-4 w-4" />제안</button>
            </div>
            {pending.length === 0 ? (
              <div className="rounded-lg border border-dashed border-slate-700 py-6 text-center text-sm text-slate-500">
                승격 대기 중인 규칙이 없습니다. 팀장 Antigravity 의 rd_blackboard.propose_learned_rule 로도 올라옵니다.
              </div>
            ) : pending.map((r) => (
              <div key={r.rule_id} className="rounded-lg border border-amber-700/40 bg-amber-950/20 p-3">
                <div className="flex items-start gap-2">
                  <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[11px] text-slate-300">{DOMAIN_LABEL[r.domain] ?? r.domain}</span>
                  <div className="flex-1 text-sm text-slate-100">{r.rule_text}</div>
                </div>
                <div className="mt-2 flex items-center gap-2 text-xs text-slate-500">
                  <span>{r.source_project_id ? `출처: ${projName(r.source_project_id)} · ` : ""}{fmtTime(r.created_at)}</span>
                  <div className="ml-auto flex gap-2">
                    <button className="btn-ok py-1 text-xs" onClick={() => act(() => api.approveRule(r.rule_id), "팀 영구 규칙으로 승격했습니다. 다음 실행부터 모든 에이전트에 주입됩니다.")}>
                      <Check className="h-3.5 w-3.5" />팀 영구 규칙으로 승격
                    </button>
                    <button className="btn-danger py-1 text-xs" onClick={() => act(() => api.rejectRule(r.rule_id), "규칙을 거절(보관)했습니다.")}>
                      <X className="h-3.5 w-3.5" />거절
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </Card>

        <Card title={`팀 영구 규칙 (${approved.length})`} icon={<BookOpen className="h-4 w-4 text-emerald-400" />}
          right={<span className="text-xs font-normal text-slate-500">에이전트·리뷰어 시스템 프롬프트에 자동 주입</span>}>
          {approved.length === 0 ? <Empty>아직 승격된 규칙이 없습니다.</Empty> : (
            <ul className="max-h-[420px] divide-y divide-slate-800 overflow-y-auto">
              {approved.map((r) => (
                <li key={r.rule_id} className="flex items-start gap-2 px-4 py-2.5 text-sm">
                  <span className="rounded bg-emerald-950 px-1.5 py-0.5 text-[11px] text-emerald-300">{DOMAIN_LABEL[r.domain] ?? r.domain}</span>
                  <span className="flex-1 text-slate-200">{r.rule_text}</span>
                  <button className="text-slate-500 hover:text-rose-400" title="보관(비활성)"
                    onClick={() => act(() => api.rejectRule(r.rule_id), "규칙을 보관했습니다. 더 이상 주입되지 않습니다.")}>
                    <X className="h-4 w-4" />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <Card title="3-Tier RAG 지식창고" icon={<Database className="h-4 w-4 text-sky-400" />}
        right={
          <div className="flex gap-1">
            {["all", "company", "project", "domain"].map((t) => (
              <button key={t} onClick={() => setTier(t)}
                className={`rounded px-2 py-0.5 text-xs font-normal ${tier === t ? "bg-sky-700 text-white" : "text-slate-400 hover:bg-slate-800"}`}>
                {t === "all" ? "전체" : TIER_LABEL[t].split(" ")[0]}
              </button>
            ))}
          </div>
        }>
        {docErr ? <Empty>지식창고 조회 실패: {docErr}</Empty> : docs === null ? <Empty>불러오는 중…</Empty> : shownDocs.length === 0 ? (
          <Empty>등록된 문서가 없습니다. Slack 에 PDF/PPTX 를 첨부하거나 scripts/ingest_company_kb.py 로 등록하세요.</Empty>
        ) : (
          <div className="max-h-96 overflow-y-auto">
            <table className="w-full">
              <thead className="sticky top-0 bg-slate-900">
                <tr><th className="th">Tier</th><th className="th">문서</th><th className="th">과제</th><th className="th">도메인</th>
                  <th className="th text-right">페이지</th><th className="th text-right">청크</th><th className="th" /></tr>
              </thead>
              <tbody>
                {shownDocs.map((d) => (
                  <tr key={`${d.tier}|${d.project_id}|${d.domain}|${d.source_file}`} className="border-t border-slate-800">
                    <td className="td text-xs">{TIER_LABEL[d.tier] ?? d.tier}</td>
                    <td className="td">{d.source_file}</td>
                    <td className="td text-xs text-slate-400">{d.project_id === "GLOBAL" ? "공용" : projName(d.project_id)}</td>
                    <td className="td text-xs">{d.domain}</td>
                    <td className="td text-right font-mono text-xs">{d.pages}</td>
                    <td className="td text-right font-mono text-xs">{d.chunks}</td>
                    <td className="td text-right">
                      <button className="text-slate-500 hover:text-rose-400" title="삭제" onClick={() => delDoc(d)}><Trash2 className="h-4 w-4" /></button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card title="LLM 비용 관제" icon={<CircleDollarSign className="h-4 w-4 text-sky-400" />}
        right={
          <div className="flex items-center gap-3 text-xs font-normal">
            <span className="text-slate-400">기간 합계 <span className="font-mono text-slate-100">{fmtUsd(costs?.total_cost_usd ?? 0)}</span></span>
            <select className="input w-24 py-0.5 text-xs" value={days} onChange={(e) => setDays(Number(e.target.value))}>
              {[7, 30, 90].map((d) => <option key={d} value={d}>{d}일</option>)}
            </select>
          </div>
        }>
        {daily.length === 0 ? <Empty>아직 LLM 호출 기록이 없습니다.</Empty> : (
          <div className="grid gap-4 p-4 xl:grid-cols-2">
            <div>
              <div className="mb-2 text-xs font-medium text-slate-400">일별 비용 (USD, 제공사별)</div>
              <div className="h-64">
                <ResponsiveContainer>
                  <BarChart data={daily} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
                    <CartesianGrid stroke="#1e293b" vertical={false} />
                    <XAxis dataKey="day" tick={{ fill: "#94a3b8", fontSize: 11 }} axisLine={{ stroke: "#334155" }} tickLine={false} />
                    <YAxis tick={{ fill: "#94a3b8", fontSize: 11 }} axisLine={false} tickLine={false} tickFormatter={(v) => `$${v}`} width={52} />
                    <Tooltip content={<ChartTooltip unit="usd" />} cursor={{ fill: "rgba(148,163,184,0.08)" }} />
                    <Legend wrapperStyle={{ fontSize: 12 }} formatter={(v) => <span style={{ color: "#cbd5e1" }}>{v}</span>} />
                    {presentProviders.map((p, i) => (
                      <Bar key={p.key} dataKey={p.key} name={p.label} stackId="cost" fill={p.color} stroke={SURFACE} strokeWidth={2}
                        maxBarSize={36} radius={i === presentProviders.length - 1 ? [4, 4, 0, 0] : 0} />
                    ))}
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
            <div>
              <div className="mb-2 text-xs font-medium text-slate-400">일별 토큰 (입력+출력, 제공사별)</div>
              <div className="h-64">
                <ResponsiveContainer>
                  <BarChart data={daily} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
                    <CartesianGrid stroke="#1e293b" vertical={false} />
                    <XAxis dataKey="day" tick={{ fill: "#94a3b8", fontSize: 11 }} axisLine={{ stroke: "#334155" }} tickLine={false} />
                    <YAxis tick={{ fill: "#94a3b8", fontSize: 11 }} axisLine={false} tickLine={false} width={60}
                      tickFormatter={(v) => (v >= 1000 ? `${Math.round(v / 1000)}k` : String(v))} />
                    <Tooltip content={<ChartTooltip unit="tokens" />} cursor={{ fill: "rgba(148,163,184,0.08)" }} />
                    <Legend wrapperStyle={{ fontSize: 12 }} formatter={(v) => <span style={{ color: "#cbd5e1" }}>{v}</span>} />
                    {presentProviders.map((p, i) => (
                      <Bar key={p.key} dataKey={`${p.key}_tokens`} name={p.label} stackId="tok" fill={p.color} stroke={SURFACE} strokeWidth={2}
                        maxBarSize={36} radius={i === presentProviders.length - 1 ? [4, 4, 0, 0] : 0} />
                    ))}
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
            <div>
              <div className="mb-2 text-xs font-medium text-slate-400">모델별</div>
              <table className="w-full">
                <thead><tr><th className="th">모델</th><th className="th text-right">호출</th><th className="th text-right">입력</th><th className="th text-right">출력</th><th className="th text-right">비용</th></tr></thead>
                <tbody>
                  {(costs?.by_model ?? []).map((r) => (
                    <tr key={r.key} className="border-t border-slate-800">
                      <td className="td text-xs">{r.key}</td>
                      <td className="td text-right font-mono text-xs">{r.calls}</td>
                      <td className="td text-right font-mono text-xs">{r.input_tokens.toLocaleString()}</td>
                      <td className="td text-right font-mono text-xs">{r.output_tokens.toLocaleString()}</td>
                      <td className="td text-right font-mono text-xs">{fmtUsd(r.cost_usd)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div>
              <div className="mb-2 text-xs font-medium text-slate-400">과제별</div>
              <table className="w-full">
                <thead><tr><th className="th">과제</th><th className="th text-right">호출</th><th className="th text-right">토큰</th><th className="th text-right">비용</th></tr></thead>
                <tbody>
                  {(costs?.by_project ?? []).map((r) => (
                    <tr key={r.key} className="border-t border-slate-800">
                      <td className="td text-xs">{projName(r.key)}</td>
                      <td className="td text-right font-mono text-xs">{r.calls}</td>
                      <td className="td text-right font-mono text-xs">{(r.input_tokens + r.output_tokens).toLocaleString()}</td>
                      <td className="td text-right font-mono text-xs">{fmtUsd(r.cost_usd)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="mt-2 text-[11px] text-slate-500">
                비용은 core/telemetry.py 의 모델별 단가표로 계산한 추정치입니다. 모의(--mock) 실행은 0달러로 기록됩니다.
                PPT Vision QA·문서 파싱(MCP 서버 내부 호출) 토큰은 포함되지 않습니다.
              </p>
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}

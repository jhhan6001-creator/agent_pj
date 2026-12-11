// 관리자 모드: LLM 비용 · 토큰 관제 (v0.6: 'AX 두뇌' 탭에서 관리자 모드로 이동)
import { useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { CircleDollarSign } from "lucide-react";
import { api, fmtUsd, type Costs, type Project } from "../api/client";
import { Card, Empty } from "./ui";

// 제공사 색상: 고정 순서(검증된 다크 팔레트 1~3번 슬롯). 제공사 → 색이 바뀌지 않는다.
const PROVIDERS = [
  { key: "claude", label: "Claude", color: "#338ced" },
  { key: "gemini", label: "Gemini", color: "#e76624" },
  { key: "openai", label: "OpenAI", color: "#00a888" },
] as const;
const SURFACE = "#0f172a";

function ChartTooltip({ active, payload, label, unit }: any) {
  if (!active || !payload?.length) return null;
  const total = payload.reduce((s: number, p: any) => s + (Number(p.value) || 0), 0);
  return (
    <div className="rounded-none border border-line-strong bg-ink-850 px-3 py-2 text-xs text-zinc-200 shadow-lg">
      <div className="mb-1 font-semibold">{label}</div>
      {payload.map((p: any) => (
        <div key={p.dataKey} className="flex items-center gap-2">
          <span className="h-2 w-2 rounded-sm" style={{ background: p.color }} />
          <span className="text-zinc-400">{p.name}</span>
          <span className="ml-auto pl-4 font-mono">{unit === "usd" ? fmtUsd(p.value) : Number(p.value).toLocaleString()}</span>
        </div>
      ))}
      <div className="mt-1 border-t border-line-strong pt-1 text-right font-mono">
        합계 {unit === "usd" ? fmtUsd(total) : total.toLocaleString()}
      </div>
    </div>
  );
}

export default function CostPanel({ tick, projects }: { tick: number; projects: Project[] }) {
  const [costs, setCosts] = useState<Costs | null>(null);
  const [days, setDays] = useState(30);
  useEffect(() => { api.costs(days).then(setCosts).catch(() => setCosts(null)); }, [days, tick]);
  const daily: Record<string, any>[] = useMemo(() => (costs?.daily ?? []).map((d) => ({ ...d, day: String(d.day).slice(5) })), [costs]);
  const presentProviders = PROVIDERS.filter((p) => daily.some((d) => (d[`${p.key}_tokens`] ?? 0) > 0));
  const projName = (id: string) => projects.find((p) => p.project_id === id)?.project_name ?? id;
  return (
    <Card title="LLM 비용 관제" icon={<CircleDollarSign className="h-4 w-4 text-zinc-400" />}
      right={
        <div className="flex items-center gap-3 text-xs font-normal">
          <span className="text-zinc-400">기간 합계 <span className="font-mono text-zinc-100">{fmtUsd(costs?.total_cost_usd ?? 0)}</span></span>
          <select className="input w-24 py-0.5 text-xs" value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {[7, 30, 90].map((d) => <option key={d} value={d}>{d}일</option>)}
          </select>
        </div>
      }>
      {daily.length === 0 ? <Empty>아직 LLM 호출 기록이 없습니다.</Empty> : (
        <div className="grid gap-4 p-4 xl:grid-cols-2">
          <div>
            <div className="mb-2 text-xs font-medium text-zinc-400">일별 비용 (USD, 제공사별)</div>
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
            <div className="mb-2 text-xs font-medium text-zinc-400">일별 토큰 (입력+출력, 제공사별)</div>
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
            <div className="mb-2 text-xs font-medium text-zinc-400">모델별</div>
            <table className="w-full">
              <thead><tr><th className="th">모델</th><th className="th text-right">호출</th><th className="th text-right">입력</th><th className="th text-right">출력</th><th className="th text-right">비용</th></tr></thead>
              <tbody>
                {(costs?.by_model ?? []).map((r) => (
                  <tr key={r.key} className="border-t border-line">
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
            <div className="mb-2 text-xs font-medium text-zinc-400">과제별</div>
            <table className="w-full">
              <thead><tr><th className="th">과제</th><th className="th text-right">호출</th><th className="th text-right">토큰</th><th className="th text-right">비용</th></tr></thead>
              <tbody>
                {(costs?.by_project ?? []).map((r) => (
                  <tr key={r.key} className="border-t border-line">
                    <td className="td text-xs">{projName(r.key)}</td>
                    <td className="td text-right font-mono text-xs">{r.calls}</td>
                    <td className="td text-right font-mono text-xs">{(r.input_tokens + r.output_tokens).toLocaleString()}</td>
                    <td className="td text-right font-mono text-xs">{fmtUsd(r.cost_usd)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {(costs?.by_payer ?? []).length > 0 && (
              <>
                <div className="mb-2 mt-4 text-xs font-medium text-zinc-400">누구 키로 냈나 (팀 키 / 개인 키)</div>
                <table className="w-full">
                  <thead><tr><th className="th">청구</th><th className="th text-right">호출</th><th className="th text-right">토큰</th><th className="th text-right">비용</th></tr></thead>
                  <tbody>
                    {(costs?.by_payer ?? []).map((r) => (
                      <tr key={r.billed_to} className="border-t border-line">
                        <td className="td text-xs">{r.billed_to === "team" ? "팀 공용 키" : r.billed_to}</td>
                        <td className="td text-right font-mono text-xs">{r.calls}</td>
                        <td className="td text-right font-mono text-xs">{r.tokens.toLocaleString()}</td>
                        <td className="td text-right font-mono text-xs">{fmtUsd(r.cost_usd)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}
            <p className="mt-2 text-[11px] text-zinc-500">
              비용은 core/telemetry.py 의 모델별 단가표로 계산한 추정치입니다. 모의(--mock) 실행은 0달러로 기록됩니다.
              PPT Vision QA·문서 파싱(MCP 서버 내부 호출) 토큰은 포함되지 않습니다.
            </p>
          </div>
        </div>
      )}
    </Card>
  );
}

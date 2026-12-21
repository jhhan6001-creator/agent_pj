// 관리자 모드: LLM 비용 · 토큰 관제 (v0.6: 'AX 두뇌' 탭에서 관리자 모드로 이동)
import { useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { CircleDollarSign } from "lucide-react";
import { api, fmtUsd, type Costs, type Project } from "../api/client";
import { Card, Empty } from "./ui";
import { ChartTable } from "./ChartTable";

// 제공사 색상: 고정 순서(검증된 다크 팔레트 1~3번 슬롯). 제공사 → 색이 바뀌지 않는다.
const PROVIDERS = [
  { key: "claude", label: "Claude", color: "var(--chart-1)" },
  { key: "gemini", label: "Gemini", color: "var(--chart-2)" },
  { key: "openai", label: "OpenAI", color: "var(--chart-3)" },
] as const;
// 1.6.2 (R10): 헤어라인 톤 — 막대 사이 간격은 패널 바탕(ink-850), 격자·축은 공통 회색, 글자는 텍스트 색(계열 색 금지)
// 제공사 3색은 dataviz 기준 팔레트 1~3번(어두운 화면용)으로, #141417 바탕에서 모든 쌍 검증 통과(CVD ΔE 12.8, 일반 19.4)
// 4.12.3: 테마 변수(design-tokens.css --chart-*). 눈금은 Pretendard + tabular-nums(9.12)
const SURFACE = "rgb(var(--c-surface))";
const GRID = "var(--chart-grid)";
const AXIS = "var(--chart-axis)";
const TICK = { fill: "var(--chart-tick)", fontSize: 14, fontVariantNumeric: "tabular-nums" };
// 4.13.0 M-15: 차트는 자라나는 애니메이션 없이 바로 그린다
const ANIM = { isAnimationActive: false } as const;
/** 축 최댓값을 1·2·4·8·10×10^n 으로 올려 눈금이 0·¼·½·¾·1 로 떨어지게 한다 ($1.95 같은 눈금 방지) */
const niceMax = (max: number) => {
  if (!(max > 0)) return 1;
  const p = 10 ** Math.floor(Math.log10(max));
  return ([1, 2, 4, 8, 10].find((m) => m * p >= max) ?? 10) * p;
};
const fmtAxisUsd = (v: number) => `$${Number.isInteger(v) ? v : v.toFixed(v < 1 ? 2 : 1)}`;

function ChartTooltip({ active, payload, label, unit }: any) {
  if (!active || !payload?.length) return null;
  const total = payload.reduce((s: number, p: any) => s + (Number(p.value) || 0), 0);
  return (
    <div className="rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm text-fg">
      <div className="mb-1 font-semibold">{label}</div>
      {payload.map((p: any) => (
        <div key={p.dataKey} className="flex items-center gap-2">
          <span className="h-2.5 w-2.5" style={{ background: p.color }} />
          <span className="text-fg-muted">{p.name}</span>
          <span className="num ml-auto pl-4">{unit === "usd" ? fmtUsd(p.value) : Number(p.value).toLocaleString()}</span>
        </div>
      ))}
      <div className="num mt-1 border-t border-line-strong pt-1 text-right font-semibold">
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
  const projName = (id: string) => projects.find((p) => p.project_id === id)?.project_name ?? "제목 미정 과제";
  return (
    <Card title="LLM 비용 관제" icon={<CircleDollarSign className="h-4 w-4 text-fg-muted" />}
      right={
        <div className="flex items-center gap-3 text-xs font-normal">
          <span className="text-fg-muted">기간 합계 <span className="num font-semibold text-fg-strong">{fmtUsd(costs?.total_cost_usd ?? 0)}</span></span>
          <select className="input w-24 py-0.5 text-xs" value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {[7, 30, 90].map((d) => <option key={d} value={d}>{d}일</option>)}
          </select>
        </div>
      }>
      {daily.length === 0 ? <Empty>아직 LLM 호출 기록이 없습니다.</Empty> : (
        <div className="grid gap-4 p-4 xl:grid-cols-2">
          <div>
            <div className="mb-2 text-sm font-medium text-fg-secondary">일별 비용 · USD · 일별 · 제공사별</div>
            <div className="h-64">
              <ResponsiveContainer>
                <BarChart data={daily} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
                  <CartesianGrid stroke={GRID} vertical={false} />
                  <XAxis dataKey="day" tick={TICK} axisLine={{ stroke: AXIS }} tickLine={false} />
                  <YAxis tick={TICK} axisLine={false} tickLine={false} tickFormatter={fmtAxisUsd} width={56} domain={[0, niceMax]} tickCount={5} />
                  <Tooltip content={<ChartTooltip unit="usd" />} cursor={{ fill: "rgb(var(--c-overlay) / 0.04)" }} />
                  <Legend iconType="square" iconSize={10} wrapperStyle={{ fontSize: 14 }} formatter={(v) => <span style={{ color: "rgb(var(--c-fg-secondary))" }}>{v}</span>} />
                  {presentProviders.map((p, i) => (
                    <Bar key={p.key} dataKey={p.key} name={p.label} stackId="cost" fill={p.color} stroke={SURFACE} strokeWidth={2}
                      maxBarSize={36} {...ANIM} radius={i === presentProviders.length - 1 ? [4, 4, 0, 0] : 0} />
                  ))}
                </BarChart>
              </ResponsiveContainer>
            </div>
            <ChartTable caption="일별 비용 (USD, 제공사별)" rows={daily}
              cols={[{ key: "day", label: "날짜" }, ...presentProviders.map((p) => ({ key: p.key, label: `${p.label} (USD)`, fmt: fmtUsd, num: true }))]} />
          </div>
          <div>
            <div className="mb-2 text-sm font-medium text-fg-secondary">일별 토큰 · 입력+출력 · 일별 · 제공사별</div>
            <div className="h-64">
              <ResponsiveContainer>
                <BarChart data={daily} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
                  <CartesianGrid stroke={GRID} vertical={false} />
                  <XAxis dataKey="day" tick={TICK} axisLine={{ stroke: AXIS }} tickLine={false} />
                  <YAxis tick={TICK} axisLine={false} tickLine={false} width={60} domain={[0, niceMax]} tickCount={5}
                    tickFormatter={(v) => (v >= 1000 ? `${Math.round(v / 1000)}k` : String(v))} />
                  <Tooltip content={<ChartTooltip unit="tokens" />} cursor={{ fill: "rgb(var(--c-overlay) / 0.04)" }} />
                  <Legend iconType="square" iconSize={10} wrapperStyle={{ fontSize: 14 }} formatter={(v) => <span style={{ color: "rgb(var(--c-fg-secondary))" }}>{v}</span>} />
                  {presentProviders.map((p, i) => (
                    <Bar key={p.key} dataKey={`${p.key}_tokens`} name={p.label} stackId="tok" fill={p.color} stroke={SURFACE} strokeWidth={2}
                      maxBarSize={36} {...ANIM} radius={i === presentProviders.length - 1 ? [4, 4, 0, 0] : 0} />
                  ))}
                </BarChart>
              </ResponsiveContainer>
            </div>
            <ChartTable caption="일별 토큰 (제공사별)" rows={daily}
              cols={[{ key: "day", label: "날짜" }, ...presentProviders.map((p) => ({ key: `${p.key}_tokens`, label: `${p.label} 토큰`, fmt: (v: number) => Number(v).toLocaleString(), num: true }))]} />
          </div>
          <div>
            <div className="mb-2 text-sm font-medium text-fg-secondary">모델별</div>
            <div className="overflow-x-auto"><table className="w-full min-w-[28rem]">
              <thead><tr><th className="th sticky left-0 bg-surface">모델</th><th className="th th-num">호출</th><th className="th th-num">입력</th><th className="th th-num">출력</th><th className="th th-num">비용</th></tr></thead>
              <tbody>
                {(costs?.by_model ?? []).map((r) => (
                  <tr key={r.key} className="border-t border-line">
                    <td className="td sticky left-0 bg-surface text-sm">{r.key}</td>
                    <td className="td td-num num text-sm text-fg">{r.calls}</td>
                    <td className="td td-num num text-sm text-fg">{r.input_tokens.toLocaleString()}</td>
                    <td className="td td-num num text-sm text-fg">{r.output_tokens.toLocaleString()}</td>
                    <td className="td td-num num text-sm text-fg">{fmtUsd(r.cost_usd)}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot><tr className="border-t border-line-strong font-semibold text-fg-strong">
                <th scope="row" className="td sticky left-0 bg-surface text-left text-sm">합계</th>
                <td className="td td-num num text-sm">{(costs?.by_model ?? []).reduce((a, r) => a + r.calls, 0)}</td>
                <td className="td td-num num text-sm">{(costs?.by_model ?? []).reduce((a, r) => a + r.input_tokens, 0).toLocaleString()}</td>
                <td className="td td-num num text-sm">{(costs?.by_model ?? []).reduce((a, r) => a + r.output_tokens, 0).toLocaleString()}</td>
                <td className="td td-num num text-sm">{fmtUsd((costs?.by_model ?? []).reduce((a, r) => a + r.cost_usd, 0))}</td>
              </tr></tfoot>
            </table></div>
          </div>
          <div>
            <div className="mb-2 text-sm font-medium text-fg-secondary">과제별</div>
            <div className="overflow-x-auto"><table className="w-full min-w-[28rem]">
              <thead><tr><th className="th sticky left-0 bg-surface">과제</th><th className="th th-num">호출</th><th className="th th-num">토큰</th><th className="th th-num">비용</th></tr></thead>
              <tbody>
                {(costs?.by_project ?? []).map((r) => (
                  <tr key={r.key} className="border-t border-line">
                    <td className="td sticky left-0 bg-surface text-sm">{projName(r.key)}</td>
                    <td className="td td-num num text-sm text-fg">{r.calls}</td>
                    <td className="td td-num num text-sm text-fg">{(r.input_tokens + r.output_tokens).toLocaleString()}</td>
                    <td className="td td-num num text-sm text-fg">{fmtUsd(r.cost_usd)}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot><tr className="border-t border-line-strong font-semibold text-fg-strong">
                <th scope="row" className="td sticky left-0 bg-surface text-left text-sm">합계</th>
                <td className="td td-num num text-sm">{(costs?.by_project ?? []).reduce((a, r) => a + r.calls, 0)}</td>
                <td className="td td-num num text-sm">{(costs?.by_project ?? []).reduce((a, r) => a + r.input_tokens + r.output_tokens, 0).toLocaleString()}</td>
                <td className="td td-num num text-sm">{fmtUsd((costs?.by_project ?? []).reduce((a, r) => a + r.cost_usd, 0))}</td>
              </tr></tfoot>
            </table></div>
            {(costs?.by_payer ?? []).length > 0 && (
              <>
                <div className="mb-2 mt-4 text-sm font-medium text-fg-secondary">누구 키로 냈나 (팀 키 / 개인 키)</div>
                <div className="overflow-x-auto"><table className="w-full min-w-[28rem]">
                  <thead><tr><th className="th sticky left-0 bg-surface">청구</th><th className="th th-num">호출</th><th className="th th-num">토큰</th><th className="th th-num">비용</th></tr></thead>
                  <tbody>
                    {(costs?.by_payer ?? []).map((r) => (
                      <tr key={r.billed_to} className="border-t border-line">
                        <td className="td sticky left-0 bg-surface text-sm">{r.billed_to === "team" ? "팀 공용 키" : r.billed_to}</td>
                        <td className="td td-num num text-sm text-fg">{r.calls}</td>
                        <td className="td td-num num text-sm text-fg">{r.tokens.toLocaleString()}</td>
                        <td className="td td-num num text-sm text-fg">{fmtUsd(r.cost_usd)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table></div>
              </>
            )}
            <p className="readable mt-2 text-xs text-fg-muted">
              비용은 core/telemetry.py 의 모델별 단가표로 계산한 추정치입니다. 모의(--mock) 실행은 0달러로 기록됩니다.
              PPT Vision QA·문서 파싱(MCP 서버 내부 호출) 토큰은 포함되지 않습니다.
            </p>
          </div>
        </div>
      )}
    </Card>
  );
}

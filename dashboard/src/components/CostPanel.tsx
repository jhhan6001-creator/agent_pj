// 관리자 모드: LLM 비용 · 토큰 (v0.6: 'AX 두뇌' 탭에서 관리자 모드로 이동)
//  4.30.0 (ADR 050): 숫자 띠 → 같은 날짜 자를 쓰는 두 그림(비용 · 토큰) → 어디에 썼나 표 셋.
//   표의 막대는 모두 「기간 합계에서 차지하는 몫」이라 표가 달라도 길이를 서로 견줄 수 있다
import { useEffect, useMemo, useState, type CSSProperties } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, fmtDay, fmtUsd, type Costs, type Project } from "../api/client";
import ChartTip from "./ChartTip";
import { ChartTable } from "./ChartTable";
import { SegChoice } from "./SegTabs";
import StatStrip from "./StatStrip";
import { useTeamPeople } from "./People";
import { Card, Empty } from "./ui";

// 제공사 색: 고정 순서. 제공사 → 색이 바뀌지 않는다. dataviz 검증기 `--mode light --pairs all` 통과(대비 경고는 범례 · 표로 보완)
const PROVIDERS = [
  { key: "claude", label: "Claude", color: "var(--chart-1)" },
  { key: "gemini", label: "Gemini", color: "var(--chart-2)" },
  { key: "openai", label: "OpenAI", color: "var(--chart-3)" },
] as const;
const SURFACE = "rgb(var(--c-surface))"; // 쌓은 막대 사이 2px 은 바탕색 선으로 벌린다
const TICK = { fill: "var(--chart-tick)", fontSize: 13, fontVariantNumeric: "tabular-nums" };
const CURSOR = { fill: "rgb(var(--c-overlay) / 0.04)" };
/** 축 최댓값을 1·2·4·8·10×10^n 으로 올려 눈금이 0·¼·½·¾·1 로 떨어지게 한다 ($1.95 같은 눈금 방지) */
const niceMax = (max: number) => {
  if (!(max > 0)) return 1;
  const p = 10 ** Math.floor(Math.log10(max));
  return ([1, 2, 4, 8, 10].find((m) => m * p >= max) ?? 10) * p;
};
const axisUsd = (v: number) => `$${Number.isInteger(v) ? v : v.toFixed(v < 1 ? 2 : 1)}`;
const short = (n: number) => (n >= 1e6 ? `${(n / 1e6).toFixed(n >= 1e7 ? 0 : 1)}M` : n >= 1e3 ? `${Math.round(n / 1e3)}K` : String(n));
const count = (n: number) => n.toLocaleString();
const sum = <T,>(rows: T[], pick: (r: T) => number) => rows.reduce((a, r) => a + (pick(r) || 0), 0);

type Daily = Record<string, any>;
/** 날짜 자를 함께 쓰는 막대 그림 하나. 손을 대면 두 그림이 같은 날을 함께 가리킨다 */
function DayBars({ rows, unit, axis }: { rows: Daily[]; unit: "usd" | "tokens"; axis: boolean }) {
  const shown = PROVIDERS.filter((p) => rows.some((d) => (d[`${p.key}_tokens`] ?? 0) > 0));
  const usd = unit === "usd";
  return (
    <div className={axis ? "h-52" : "h-44"}>
      <ResponsiveContainer>
        <BarChart data={rows} syncId="llm-cost" barCategoryGap="28%" margin={{ top: 6, right: 4, left: 0, bottom: 0 }}>
          <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
          <XAxis dataKey="day" hide={!axis} tick={TICK} axisLine={{ stroke: "var(--chart-axis)" }} tickLine={false} minTickGap={28} />
          <YAxis tick={TICK} axisLine={false} tickLine={false} width={52} domain={[0, niceMax]} tickCount={3} tickFormatter={usd ? axisUsd : short} />
          <Tooltip content={<ChartTip fmt={usd ? fmtUsd : count} total />} cursor={CURSOR} />
          {shown.map((p, i) => (
            <Bar key={p.key} dataKey={usd ? p.key : `${p.key}_tokens`} name={p.label} stackId="s" fill={p.color} stroke={SURFACE} strokeWidth={rows.length > 45 ? 0 : 1.5}
              maxBarSize={22} isAnimationActive={false} radius={i === shown.length - 1 ? [3, 3, 0, 0] : 0} />
          ))}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

interface SpendRow { key: string; name: string; cost: number; calls: number; input?: number; output?: number; tokens: number }
/** 어디에 썼나: 이름 | 몫 막대 | 비용 | 호출 | 토큰. 휴대폰에서는 호출 · 토큰이 이름 아래로 들어간다 */
function SpendTable({ head, rows, total }: { head: string; rows: SpendRow[]; total: number }) {
  if (!rows.length) return null;
  const detail = (r: SpendRow) => (r.input === undefined ? short(r.tokens) : `입력 ${short(r.input)} · 출력 ${short(r.output ?? 0)}`);
  return (
    <table className="spend">
      <thead><tr><th scope="col">{head}</th><th scope="col" colSpan={2}>비용</th><th scope="col" data-tucked>호출</th><th scope="col" data-tucked>토큰</th></tr></thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.key}>
            <th scope="row">{r.name}<small className="num" data-tuck>호출 {count(r.calls)}회 · {detail(r)}</small></th>
            <td><span className="bar" aria-hidden>{r.cost > 0 && <i style={{ "--v": total ? r.cost / total : 0 } as CSSProperties} />}</span></td>
            <td className="num"><b>{fmtUsd(r.cost)}</b></td><td className="num" data-tucked>{count(r.calls)}회</td><td className="num" data-tucked>{detail(r)}</td>
          </tr>
        ))}
      </tbody>
      <tfoot><tr><th scope="row">합계</th><td /><td className="num"><b>{fmtUsd(sum(rows, (r) => r.cost))}</b></td><td className="num" data-tucked>{count(sum(rows, (r) => r.calls))}회</td>
        <td className="num" data-tucked>{short(sum(rows, (r) => r.tokens))}</td></tr></tfoot>
    </table>
  );
}

export default function CostPanel({ tick, projects }: { tick: number; projects: Project[] }) {
  const [costs, setCosts] = useState<Costs | null>(null);
  const [failed, setFailed] = useState(false);
  const [days, setDays] = useState("30");
  useEffect(() => { api.costs(Number(days)).then((c) => { setCosts(c); setFailed(false); }).catch(() => setFailed(true)); }, [days, tick]);
  const daily: Daily[] = useMemo(() => (costs?.daily ?? []).map((d) => ({ ...d, day: fmtDay(String(d.day)) })), [costs]);
  const shown = PROVIDERS.filter((p) => daily.some((d) => (d[`${p.key}_tokens`] ?? 0) > 0));
  const people = useTeamPeople(true);
  const payerName = (email: string) => people.find((p) => p.email === email)?.name ?? email;
  const projName = (id: string) => projects.find((p) => p.project_id === id)?.project_name ?? "제목 미정 과제";
  const models = costs?.by_model ?? [], payers = costs?.by_payer ?? [];
  const total = costs?.total_cost_usd ?? 0;
  return (
    <Card title="API 비용 · 토큰" right={<SegChoice label="기간" size="sm" value={days} onChange={setDays} items={["7", "30", "90"].map((d) => ({ id: d, label: `${d}일` }))} />}>
      {!costs ? <Empty compact art={failed ? "offline" : undefined}>{failed ? "비용 기록을 읽지 못했습니다. 기간을 다시 고르면 한 번 더 읽습니다." : "불러오는 중입니다."}</Empty>
        : daily.length === 0 ? <Empty art="done" compact>이 기간에는 LLM 호출 기록이 없습니다.</Empty> : (
        <>
          <StatStrip label={`최근 ${days}일 비용과 호출`} band items={[
            { key: "total", label: `최근 ${days}일 비용`, value: fmtUsd(total) },
            { key: "today", label: "오늘", value: fmtUsd(costs.today_cost_usd) },
            { key: "calls", label: "호출", value: sum(models, (m) => m.calls), unit: "회" },
            { key: "tokens", label: "토큰", value: short(sum(models, (m) => m.input_tokens + m.output_tokens)), title: `입력 ${count(sum(models, (m) => m.input_tokens))} · 출력 ${count(sum(models, (m) => m.output_tokens))}` },
          ]} />
          <div className="border-t border-line px-5 pb-4 pt-4 max-md:px-4">
            <h3 className="cell-h">날짜별 비용<span className="legend">{shown.map((p) => <span key={p.key}><i className="key" style={{ backgroundColor: p.color }} aria-hidden />{p.label}</span>)}</span></h3>
            <DayBars rows={daily} unit="usd" axis={false} />
            <h3 className="cell-h mt-4">날짜별 토큰<span>입력과 출력을 더한 값</span></h3>
            <DayBars rows={daily} unit="tokens" axis />
          </div>
          <ChartTable caption="날짜별 비용과 토큰 (제공사별)" rows={daily} cols={[{ key: "day", label: "날짜" },
            ...shown.map((p) => ({ key: p.key as string, label: `${p.label} 비용`, fmt: fmtUsd, num: true })),
            ...shown.map((p) => ({ key: `${p.key}_tokens`, label: `${p.label} 토큰`, fmt: (v: number) => count(Number(v)), num: true }))]} />
          <SpendTable head="모델" total={total} rows={models.map((r) => ({ key: r.key, name: r.key, cost: r.cost_usd, calls: r.calls, input: r.input_tokens, output: r.output_tokens, tokens: r.input_tokens + r.output_tokens }))} />
          <SpendTable head="과제" total={total} rows={(costs.by_project ?? []).map((r) => ({ key: r.key, name: projName(r.key), cost: r.cost_usd, calls: r.calls, input: r.input_tokens, output: r.output_tokens, tokens: r.input_tokens + r.output_tokens }))} />
          <SpendTable head="비용을 낸 키" total={total} rows={payers.map((r) => ({ key: r.billed_to, name: r.billed_to === "team" ? "팀 공용 키" : `${payerName(r.billed_to)} 개인 키`, cost: r.cost_usd, calls: r.calls, tokens: r.tokens }))} />
          <p className="border-t border-line px-5 py-3 text-xs leading-relaxed text-fg-muted max-md:px-4">
            비용은 <code>core/telemetry.py</code> 의 모델별 단가로 계산한 추정치입니다. 모의(--mock) 실행은 0달러로 적고, PPT 화면 검수와 문서 읽기(MCP 서버 안의 호출)에 쓴 토큰은 들어 있지 않습니다.
          </p>
        </>
      )}
    </Card>
  );
}

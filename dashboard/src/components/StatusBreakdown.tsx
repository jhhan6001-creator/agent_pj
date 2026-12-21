// Platform 1.14.0 현황 홈 「상태별 정식 과제」 — 공통 기준선(0)에서 시작하는 가로 막대 + 막대 끝 숫자 직접 표기
//  - 왼쪽 상태 이름은 버튼이다: 누르면 아래 표가 그 상태로 걸러지고, 다시 누르거나 「전체 보기」로 풀린다(키보드 · 터치 동일).
//  - 막대도 눌러서 거를 수 있다. 막대 수와 표의 행 수는 같은 함수(projectStatus)로 센다.
//  - 0건은 막대 없이 "0"을 쓰고, 아직 못 불러온 상태는 막대 자리를 비워 "불러오는 중"으로 구분한다.
//  - 1.15.0: 고른 상태는 단추와 막대에 같은 Teal 선(.pick · 막대 외곽선)과 체크 표시를 붙인다. 막대는 다시 그리지 않고 색 · 선만 바뀐다.
//    막대 두께를 14px로 줄이고 고르지 않은 막대는 60% 불투명으로 둬서, 위의 「지금 확인할 항목」보다 눈에 덜 띄게 했다.
import { Bar, BarChart, Cell, LabelList, ReferenceLine, ResponsiveContainer, XAxis, YAxis } from "recharts";
import type { ProjStatus } from "../lib/homeSignals";
import { Check } from "lucide-react";
import { StatusMark, type MarkShape } from "./Glyphs";

const ROW = 40;

export default function StatusBreakdown({ rows, total, loaded, filter, onFilter }: {
  rows: { key: ProjStatus; label: string; count: number; shape: MarkShape; mark: string; color: string }[];
  total: number; loaded: boolean; filter: ProjStatus | ""; onFilter: (k: ProjStatus | "", from?: HTMLElement | null) => void;
}) {
  const max = Math.max(1, ...rows.map((r) => r.count));
  const summary = loaded
    ? rows.filter((r) => r.count).map((r) => `${r.label} ${r.count}건`).join(", ") || "정식 과제 없음"
    : "불러오는 중";
  return (
    <div className="grid max-w-3xl grid-cols-[minmax(10rem,13rem)_minmax(0,1fr)] gap-x-3 px-4 py-3 max-md:grid-cols-[minmax(8.5rem,10rem)_minmax(0,1fr)]">
      <p className="sr-only">상태별 정식 과제 {total}건: {summary}</p>
      <ul aria-label="상태로 표 거르기" className="m-0 p-0">
        {rows.map((r) => {
          const on = filter === r.key;
          return (
            <li key={r.key} style={{ height: ROW }} className="flex items-center">
              <button aria-pressed={on} data-status={r.key} onClick={(e) => onFilter(on ? "" : r.key, e.currentTarget)}
                className={`pick flex min-h-[2.25rem] w-full items-center gap-2 rounded-md px-2 text-left text-sm ${on ? "bg-surface-subtle text-fg-strong" : "text-fg-secondary hover:bg-surface"}`}>
                <StatusMark shape={r.shape} className={r.mark} />
                <span className="min-w-0 flex-1 truncate">{r.label}</span>
                {on && <Check aria-hidden className="h-3.5 w-3.5 shrink-0 text-accent-icon" />}
                <span className="sr-only">{loaded ? `${r.count}건` : "불러오는 중"}{on ? ", 거르는 중" : ""}</span>
              </button>
            </li>
          );
        })}
      </ul>
      <div style={{ height: rows.length * ROW }} aria-hidden className="min-w-0">
        {loaded && (
          <ResponsiveContainer width="100%" height="100%">
            <BarChart accessibilityLayer={false} data={rows} layout="vertical" margin={{ top: 0, right: 36, bottom: 0, left: 0 }} barCategoryGap={13}>
              <XAxis type="number" domain={[0, max]} hide allowDecimals={false} />
              <YAxis type="category" dataKey="label" hide />
              <ReferenceLine x={0} stroke="var(--chart-baseline)" strokeWidth={1} />
              <Bar dataKey="count" isAnimationActive={false} radius={[0, 2, 2, 0]} cursor="pointer" minPointSize={0} maxBarSize={14}
                onClick={(d: any) => d?.key && onFilter(filter === d.key ? "" : d.key, document.querySelector<HTMLElement>(`[data-status="${d.key}"]`))}>
                {rows.map((r) => <Cell key={r.key} fill={r.color} fillOpacity={!filter ? 0.6 : filter === r.key ? 0.9 : 0.2}
                  stroke={filter === r.key ? "var(--color-focus)" : "none"} strokeWidth={filter === r.key ? 2 : 0} />)}
                <LabelList dataKey="count" position="right" offset={8} className="num" fill="rgb(var(--c-fg))" fontSize={13} />
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        )}
      </div>
    </div>
  );
}

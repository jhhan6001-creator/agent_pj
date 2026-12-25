// Platform 4.30.0 · 과제 목표와 산출물의 추정값을 한 기준선에 맞춘다 (순수 함수, ADR 050).
//  돈 · 주 · 온도처럼 단위가 다른 목표도 「목표의 몇 배인가」(추정 ÷ 목표, 서버의 ratio)로 바꾸면 목표가 모든 줄에서 같은 자리에 선다.
import type { DiffRow, SpecDiff } from "../api/client";
import { metricName, metricText, won } from "./library";

export interface Estimate { key: string; type: string; text: string; ratio: number | null; status: DiffRow["status"]; note: string }
export interface Goal { key: string; name: string; target: string; /** 목표가 수라서 기준선에 올릴 수 있다 */ scale: boolean; estimates: Estimate[] }

/** 시제품 예산 → 시연 목표 → 성공 KPI(적어 둔 차례, 글로 적은 기준은 맨 뒤: 기준선이 끊기지 않게). 추정이 아직 없는 목표도 줄로 남긴다 */
export function goals({ charter: c, rows }: Pick<SpecDiff, "charter" | "rows">): Goal[] {
  const list: (Omit<Goal, "estimates"> & { label: string; unit: string })[] = [];
  if (c.proto_budget_krw) list.push({ key: "budget", label: "시제품 예산(원)", name: "시제품 예산", target: won(c.proto_budget_krw), unit: "원", scale: true });
  if (c.target_demo_weeks) list.push({ key: "weeks", label: "시연 목표(주)", name: "시연 목표", target: `${c.target_demo_weeks}주`, unit: "주", scale: true });
  for (const [k, v] of Object.entries(c.success_kpis ?? {})) {
    const { name, unit } = metricName(k);
    list.push({ key: `kpi-${k}`, label: `KPI: ${k}`, name, target: metricText(v, unit), unit, scale: Number.isFinite(typeof v === "number" ? v : parseFloat(String(v).replace(/,/g, ""))) && /^[-+]?\d/.test(String(v).trim()) });
  }
  return [...list.filter((g) => g.scale), ...list.filter((g) => !g.scale)].map(({ label, unit, ...g }) => ({
    ...g,
    estimates: rows.filter((r) => r.target_label === label).map((r) => ({
      key: `${r.artifact_type}-${r.metric}`, type: r.artifact_type, text: metricText(r.estimate, unit), ratio: r.ratio ?? null, status: r.status, note: r.note,
    })),
  }));
}

/** 성공 KPI 를 고치는 줄: 「표면 온도_℃: 41」 을 이름 · 값 · 단위로 나눈다. 단위를 떼어 낼 수 없는 이름은 통째로 둔다(다시 합쳐도 같은 이름이 되게) */
export interface KpiRow { name: string; value: string; unit: string }
export const kpiRows = (kpis: Record<string, unknown> | null | undefined): KpiRow[] => Object.entries(kpis ?? {}).map(([key, v]) => {
  const at = key.lastIndexOf("_");
  return at > 0 && metricName(key).unit ? { name: key.slice(0, at), value: String(v), unit: key.slice(at + 1) } : { name: key, value: String(v), unit: "" };
});
export function kpiRecord(rows: KpiRow[]): Record<string, string | number> {
  return Object.fromEntries(rows.filter((r) => r.name.trim()).map(({ name, value, unit }) => {
    const v = value.trim();
    return [unit.trim() ? `${name.trim()}_${unit.trim()}` : name.trim(), v !== "" && !isNaN(Number(v)) ? Number(v) : v];
  }));
}

/** 눈금 끝이 목표의 몇 배인가. 모든 줄이 같은 값을 쓰므로 목표선이 한 줄로 이어진다. 2.5배를 넘는 추정은 끝에 붙는다 */
export const axisSpan = (top: number) => Math.min(2.5, Math.max(1.5, top * 1.06));
export const goalSpan = (list: Goal[]) => axisSpan(Math.max(0, ...list.flatMap((g) => g.estimates.map((e) => e.ratio ?? 0))));

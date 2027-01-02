// Platform 4.99.0 · 판정 기준 칸(공차 합 · 최소 거리 · 출처 · 좌표계 확인). 정밀 검사(ADR 099)와 조립 경로(ADR 101)가 같이 쓴다
import type { ChangeEvent } from "react";
import type { RulesBody } from "../../api/solids";

export const emptyRules: RulesBody = { tolerance_mm: "", tolerance_source: "", min_clear_mm: "", min_source: "", frame_ok: false };

export function Rules({ rules, set, locked, minLabel = "최소 거리 (mm)", frameText = "고른 솔리드를 모두 같은 조립 좌표계 · 기준면에서 적었습니다" }: {
  rules: RulesBody; set: (r: RulesBody) => void; locked: boolean; minLabel?: string; frameText?: string }) {
  const f = (k: keyof RulesBody) => (e: ChangeEvent<HTMLInputElement>) => set({ ...rules, [k]: k === "frame_ok" ? e.target.checked : e.target.value });
  return (
    <fieldset className="rig-form sc-rules" disabled={locked}>
      <legend className="label">판정 기준</legend>
      <label><span className="label">공차 합 (mm)</span><input className="input num" inputMode="decimal" value={rules.tolerance_mm} onChange={f("tolerance_mm")} placeholder="없으면 명목까지만" /></label>
      <label><span className="label">공차 출처</span><input className="input" maxLength={200} value={rules.tolerance_source} onChange={f("tolerance_source")} /></label>
      <label><span className="label">{minLabel}</span><input className="input num" inputMode="decimal" value={rules.min_clear_mm} onChange={f("min_clear_mm")} /></label>
      <label><span className="label">기준 출처</span><input className="input" maxLength={200} value={rules.min_source} onChange={f("min_source")} /></label>
      <label className="wide pl-check"><input type="checkbox" checked={rules.frame_ok} onChange={f("frame_ok")} />
        <span>{frameText}</span></label>
    </fieldset>
  );
}


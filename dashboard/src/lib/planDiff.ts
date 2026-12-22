// Platform 4.20.0 · 확정 판본과 지금 계획의 차이. 담당 · 기한 · 선행 단계만 값을 나란히 보이고 나머지는 이름만 알린다
export interface DiffStage {
  stage_id?: string; title?: string; goal?: string; stage_deliverable?: string; handoff_criteria?: string;
  owner_discipline?: string; owner_email?: string; owner_name?: string; due_date?: string;
}
export interface StageDiff { key: string; title: string; change: "added" | "removed" | "changed"; rows: { label: string; before: string; after: string }[]; others: string[] }

const OTHERS: [keyof DiffStage, string][] = [["title", "단계 이름"], ["goal", "목표"], ["stage_deliverable", "산출물"], ["handoff_criteria", "완료 기준"], ["owner_discipline", "담당 직군"]];
const s = (v: unknown) => String(v ?? "").trim();
const owner = (x: DiffStage, names: Record<string, string>) => {
  const mail = s(x.owner_email).toLowerCase();
  return mail ? s(x.owner_name) || names[mail] || mail.split("@")[0] : "담당 없음";
};

/** 4.20.0 전에 확정한 판본에는 단계 번호표(stage_id)가 없어 이름이 같은 단계끼리 맞춘다. 같은 이름이 둘이면 맞추지 않는다 */
export function planDiff(before: DiffStage[], after: DiffStage[], names: Record<string, string> = {}): { rows: StageDiff[]; byTitle: boolean } {
  const byTitle = before.some((x) => !x.stage_id);
  const one = (list: DiffStage[], t: string) => { const m = list.filter((x) => s(x.title) === t); return m.length === 1 ? m[0] : undefined; };
  const pair = new Map<DiffStage, DiffStage>();
  for (const cur of after) {
    const old = byTitle ? (one(after, s(cur.title)) ? one(before, s(cur.title)) : undefined) : before.find((x) => x.stage_id === cur.stage_id);
    if (old) pair.set(cur, old);
  }
  const matched = new Set(pair.values());
  const rows: StageDiff[] = [];
  after.forEach((cur, i) => {
    const old = pair.get(cur);
    const prev = after[i - 1];
    if (!old) {
      rows.push({ key: cur.stage_id || `n${i}`, title: s(cur.title), change: "added", others: [], rows: [
        { label: "담당", before: "", after: owner(cur, names) }, { label: "기한", before: "", after: s(cur.due_date) || "기한 없음" },
        { label: "선행 단계", before: "", after: prev ? s(prev.title) : "첫 단계" }] });
      return;
    }
    const oldPrev = before[before.indexOf(old) - 1];
    const r: StageDiff["rows"] = [];
    if (s(old.owner_email).toLowerCase() !== s(cur.owner_email).toLowerCase()) r.push({ label: "담당", before: owner(old, names), after: owner(cur, names) });
    if (s(old.due_date) !== s(cur.due_date)) r.push({ label: "기한", before: s(old.due_date) || "기한 없음", after: s(cur.due_date) || "기한 없음" });
    // 앞 단계의 이름만 바뀐 것은 순서 변경이 아니다
    if ((prev ? pair.get(prev) : undefined) !== oldPrev || !prev !== !oldPrev) r.push({ label: "선행 단계", before: oldPrev ? s(oldPrev.title) : "첫 단계", after: prev ? s(prev.title) : "첫 단계" });
    const others = OTHERS.filter(([k]) => s(old[k]) !== s(cur[k])).map(([, l]) => l);
    if (r.length || others.length) rows.push({ key: cur.stage_id || `c${i}`, title: s(cur.title), change: "changed", rows: r, others });
  });
  before.forEach((old, i) => {
    if (!matched.has(old)) rows.push({ key: old.stage_id || `r${i}`, title: s(old.title), change: "removed", others: [], rows: [
      { label: "담당", before: owner(old, names), after: "" }, { label: "기한", before: s(old.due_date) || "기한 없음", after: "" }] });
  });
  return { rows, byTitle };
}

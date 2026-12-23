// Platform 4.20.0 · 계획 검토 「달라진 단계만」: 고른 확정 판본과 지금 계획의 담당 · 기한 · 선행 단계 비교(읽기 전용)
import { useEffect, useMemo, useState } from "react";
import { api, type PlanStage } from "../api/client";
import { planDiff, type DiffStage } from "../lib/planDiff";
import { dateText } from "../lib/when";
import { Word } from "./ui";

// 달라졌다는 것은 문제가 아니다: 새 단계만 청록으로, 빠진 단계는 흐리게 적는다(빨강 · 호박은 멈춤 · 확인에만 쓴다)
const TONE = { added: "accent", removed: "muted", changed: "neutral" } as const;
const NAME = { added: "새 단계", removed: "빠진 단계", changed: "달라짐" };
/** 기한은 저장된 날짜(2026-12-24)로 오므로 읽는 말로 바꾼다. 「기한 없음」 같은 글은 그대로 둔다 */
const said = (label: string, v: string) => (label === "기한" ? dateText(v) : v) || "없음";

export default function PlanDiffList({ projectId, version, stages, people }: {
  projectId: string; version: number; stages: PlanStage[]; people: { email: string; name: string }[];
}) {
  const [old, setOld] = useState<DiffStage[] | null>(null);
  const [err, setErr] = useState("");
  const [again, setAgain] = useState(0);
  useEffect(() => {
    let live = true;
    setOld(null); setErr("");
    api.planRevision(projectId, version).then((r) => { if (live) setOld(r.plan.stages); }).catch((e) => { if (live) setErr(e.message); });
    return () => { live = false; };
  }, [projectId, version, again]);
  const d = useMemo(() => old && planDiff(old, stages, Object.fromEntries(people.map((p) => [p.email.toLowerCase(), p.name]))), [old, stages, people]);

  if (err) return <p role="alert" className="text-t4 text-danger">{err} <button type="button" className="btn-ghost ml-2" onClick={() => setAgain(again + 1)}>다시 불러오기</button></p>;
  if (!d) return <p role="status" className="text-t4 text-fg-muted">v{version} 계획을 불러오는 중입니다.</p>;
  return (
    <section aria-label={`v${version} 대비 달라진 단계`} data-plan-diff>
      {!d.rows.length && <p className="text-t4 text-fg-secondary">v{version}과 달라진 단계가 없습니다.</p>}
      <ul className="plan-diff">
        {d.rows.map((r) => (
          <li key={r.key}>
            <p className="plan-name"><b className="trail-title">{r.title}</b><Word tone={TONE[r.change]}>{NAME[r.change]}</Word></p>
            {r.rows.length > 0 && (
              <table>
                <thead><tr><th scope="col">항목</th><th scope="col">v{version}</th><th scope="col">지금</th></tr></thead>
                <tbody>{r.rows.map((x) => (
                  <tr key={x.label}><th scope="row">{x.label}</th><td>{said(x.label, x.before)}</td><td>{said(x.label, x.after)}</td></tr>
                ))}</tbody>
              </table>
            )}
            {r.others.length > 0 && <p className="plan-sub">{r.rows.length ? "그 밖에 " : ""}{r.others.join(", ")} 내용이 달라졌습니다.</p>}
          </li>
        ))}
      </ul>
      {d.byTitle && d.rows.length > 0 && <p className="plan-sub mt-2">이 판본은 단계 이름으로 맞춰 비교했습니다. 이름을 고친 단계는 새 단계와 빠진 단계로 나뉘어 보일 수 있습니다.</p>}
    </section>
  );
}

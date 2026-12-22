// Platform 4.20.0 · 계획 검토 「달라진 단계만」: 고른 확정 판본과 지금 계획의 담당 · 기한 · 선행 단계 비교(읽기 전용)
import { useEffect, useMemo, useState } from "react";
import { api, type PlanStage } from "../api/client";
import { planDiff, type DiffStage } from "../lib/planDiff";

const TONE = { added: "accent", removed: "danger", changed: "warn" } as const;
const NAME = { added: "새 단계", removed: "빠진 단계", changed: "달라짐" };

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

  if (err) return <p role="alert" className="text-sm text-danger">{err} <button type="button" className="btn-ghost ml-2" onClick={() => setAgain(again + 1)}>다시 불러오기</button></p>;
  if (!d) return <p role="status" className="text-sm text-fg-muted">v{version} 계획을 불러오는 중입니다.</p>;
  return (
    <section aria-label={`v${version} 대비 달라진 단계`} data-plan-diff>
      {!d.rows.length && <p className="text-sm text-fg-secondary">v{version}과 달라진 단계가 없습니다.</p>}
      <ul className="divide-y divide-line">
        {d.rows.map((r) => (
          <li key={r.key} className="py-3 first:pt-0">
            <p className="flex flex-wrap items-center gap-2 font-semibold text-fg-strong">{r.title}<span className="chip" data-tone={TONE[r.change]}>{NAME[r.change]}</span></p>
            {r.rows.length > 0 && (
              <table className="mt-1.5 w-full table-fixed text-left text-sm">
                <thead className="text-fg-muted"><tr><th scope="col" className="w-24 font-medium">항목</th><th scope="col" className="font-medium">v{version}</th><th scope="col" className="font-medium">지금</th></tr></thead>
                <tbody>{r.rows.map((x) => (
                  <tr key={x.label} className="align-top"><th scope="row" className="py-1 font-normal text-fg-muted">{x.label}</th>
                    <td className="break-words py-1 pr-3 text-fg-secondary">{x.before || "없음"}</td>
                    <td className="break-words py-1 font-semibold text-fg-strong">{x.after || "없음"}</td></tr>
                ))}</tbody>
              </table>
            )}
            {r.others.length > 0 && <p className="mt-1 text-sm text-fg-muted">{r.rows.length ? "그 밖에 " : ""}{r.others.join(", ")} 내용이 달라졌습니다.</p>}
          </li>
        ))}
      </ul>
      {d.byTitle && d.rows.length > 0 && <p className="mt-2 break-keep text-sm text-fg-muted">이 판본은 단계 이름으로 맞춰 비교했습니다. 이름을 고친 단계는 새 단계와 빠진 단계로 나뉘어 보일 수 있습니다.</p>}
    </section>
  );
}

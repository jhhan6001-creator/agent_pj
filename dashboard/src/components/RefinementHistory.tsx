import { useState } from "react";
import { api, type Artifact, type RefinementLog } from "../api/client";

const reasons: Record<string, string> = {
  converged: "주요 지적 해결", max_rounds: "회차 한도", budget: "검토 예산 소진",
  no_progress: "개선 정체", two_strike: "같은 문제 반복", needs_human: "담당자 확인 필요",
};

export function RefinementHistory({ project, item }: { project: string; item: Artifact }) {
  const [log, setLog] = useState<RefinementLog>();
  const [error, setError] = useState(false);
  return <div className="not-prose mb-3 space-y-2 text-sm text-zinc-300">
    {item.same_family_review && <p className="text-amber-300">같은 계열 검토(신뢰 낮음)</p>}
    {!!item.assumptions?.length && <details>
      <summary className="cursor-pointer">가정 장부 · {item.assumptions.length}건</summary>
      {item.assumptions.map((a, idx) => <div key={idx} className="my-2 border-l border-line pl-3">
        {a.statement} {a.value} {a.unit}
        <div className="text-xs text-zinc-400">{a.source === "estimate" ? "추정 · 확인 필요" : a.source}
          {" · 신뢰도 "}{a.confidence} · {a.owner || "담당 미정"}</div>
      </div>)}
    </details>}
    {item.refinement_enabled && <details onToggle={e => {
      if (e.currentTarget.open) {
        setError(false);
        api.refinement(project, item.artifact_id).then(setLog).catch(() => setError(true));
      }
    }}>
      <summary className="cursor-pointer">다듬기 기록</summary>
      {error ? "기록을 불러오지 못했습니다." : !log ? "불러오는 중…" :
        <div className="my-2 space-y-2">
          <p>내 오늘 사용량 {log.used} / {log.limit}회</p>
          {!log.rounds.length && <p>검토 기록이 없습니다.</p>}
          {log.rounds.map((r, idx) => <section key={idx} className="rounded-lg border border-line p-3">
            <strong>{r.round_no}회 · {reasons[r.stop_reason] || "수정 요청"}</strong>
            {r.verifier.map(v => <div key={v.verifier} className="text-xs text-zinc-400">
              {v.verifier} · {v.status} {v.reason}
              {v.findings.map((f, n) => <p key={n}>{f.detail}</p>)}
            </div>)}
            {r.issues.map(i => <div className="mt-2" key={i.issue_id}>
              <p>{i.severity} · {i.claim}</p>
              <p className="text-xs text-zinc-400">수정안 · {i.fix}</p>
              {r.responses.filter(x => x.issue_id === i.issue_id).map(x =>
                <p key={x.issue_id}>응답 · {x.action} {x.rebuttal}</p>)}
              {r.rulings.filter(x => x.issue_id === i.issue_id).map(x =>
                <p key={x.issue_id}>판정 · {x.ruling} {x.reason}</p>)}
            </div>)}
          </section>)}
        </div>}
    </details>}
  </div>;
}

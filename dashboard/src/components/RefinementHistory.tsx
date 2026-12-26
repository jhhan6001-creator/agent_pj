// 산출물이 기대는 가정과 AX 가 스스로 고쳐 본 기록. 4.30.0: 읽는 칸 맨 위에 접어 두고 필요할 때 하나씩 편다(ADR 050)
import { api, type Artifact } from "../api/client";
import useLoad from "../hooks/useLoad";
import LoadState from "./LoadState";
import { Disclosure } from "./motion";
import { Dots, Word } from "./ui";

const REASON: Record<string, string> = {
  converged: "주요 지적 해결", max_rounds: "정한 횟수까지 고침", budget: "검토 예산 소진", no_progress: "더 나아지지 않아 멈춤", two_strike: "같은 문제 반복", needs_human: "담당자 확인 필요",
};

export function RefinementHistory({ project, item }: { project: string; item: Artifact }) {
  const assumed = item.assumptions ?? [];
  if (!item.same_family_review && !assumed.length && !item.refinement_enabled) return null;
  return (
    <div className="reader-notes">
      {item.same_family_review && <p><Word tone="warn" shape="warn">신뢰 낮음</Word> 만든 모델과 같은 계열의 모델이 검토했습니다.</p>}
      {assumed.length > 0 && (
        <Disclosure summary={<>확인할 가정 <span className="num">{assumed.length}건</span></>}>
          <dl className="facts pb-2 pl-5">
            {assumed.map((a, i) => (
              <div key={i}><dt>{a.statement}</dt>
                <dd>{a.value} {a.unit} <span className="text-fg-muted"><Dots items={[a.source === "estimate" ? "추정값" : a.source, a.confidence && `신뢰도 ${a.confidence}`, a.owner || "담당 미정"]} /></span></dd></div>
            ))}
          </dl>
        </Disclosure>
      )}
      {item.refinement_enabled && <Disclosure lazy summary="AX가 고쳐 본 기록"><Rounds project={project} id={item.artifact_id} /></Disclosure>}
    </div>
  );
}

/** 펼칠 때 불러온다 */
function Rounds({ project, id }: { project: string; id: string }) {
  const { data: log, lost, load } = useLoad(() => api.refinement(project, id), [project, id]);
  if (!log) return <LoadState what="고쳐 본 기록을" lost={lost} retry={load} rows={2} cols={[4, 16]} />;
  return (
    <div className="pb-3 pl-5">
      <p className="num text-fg-muted">{log.rounds.length ? `${log.rounds.length}번 고쳤습니다. ` : "아직 고친 기록이 없습니다. "}오늘 내 사용량 {log.used} / {log.limit}회</p>
      <ol className="rounds">
        {log.rounds.map((r, i) => (
          <li key={i}>
            <b className="num">{r.round_no}회</b> <span>{REASON[r.stop_reason] || "보완 요청"}</span>
            {r.verifier.map((v) => <p key={v.verifier}>{v.verifier} {v.status} {v.reason}{v.findings.map((f, n) => <span key={n} className="block">{f.detail}</span>)}</p>)}
            {r.issues.map((x) => (
              <dl key={x.issue_id} className="facts">
                <div><dt>지적</dt><dd>{x.claim} <span className="text-fg-muted">{x.severity}</span></dd></div>
                <div><dt>고칠 방법</dt><dd>{x.fix}</dd></div>
                {r.responses.filter((y) => y.issue_id === x.issue_id).map((y, n) => <div key={`a${n}`}><dt>답</dt><dd>{y.action} {y.rebuttal}</dd></div>)}
                {r.rulings.filter((y) => y.issue_id === x.issue_id).map((y, n) => <div key={`r${n}`}><dt>판정</dt><dd>{y.ruling} {y.reason}</dd></div>)}
              </dl>
            ))}
          </li>
        ))}
      </ol>
    </div>
  );
}

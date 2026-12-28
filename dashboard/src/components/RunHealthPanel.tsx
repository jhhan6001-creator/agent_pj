// Platform 4.20.0 · 작업 GPS 안의 「멈춘 실행」 안내: 실패 직군 → 원인 → 남은 결과 → 가능한 다음 행동
//  판정(손상 여부 · 재시도 가능 여부 · 남은 결과)은 서버가 한다. 화면은 받은 값만 그린다.
// Platform 4.30.0 (ADR 050): 탈 난 것만 표시를 단다. 멀쩡히 남은 결과에는 「검증 통과」 칩을 붙이지 않는다.
import { useState } from "react";
import { type RunHealth } from "../api/client";
import { agentLabel, agentWords } from "../lib/aiActivity";
import { Disclosure } from "./motion";
import { Word } from "./ui";
import PlanPreviewDialog from "./PlanPreviewDialog";

const SOURCE: Record<string, string> = {
  recorded: "이 실행에 저장된 지시입니다.",
  thread: "과제 대화에 남은 지시입니다. 이 실행의 지시가 맞는지 확인해 주세요.",
  "": "남아 있는 원문을 찾지 못했습니다. 새 계획을 만들 때 지시를 다시 적어 주세요.",
};

export default function RunHealthPanel({ projectId, health, canRun, quiet = false, onOpenFiles, onStarted, toast }: {
  projectId: string; health?: RunHealth; canRun: boolean; /** 같은 화면에 더 앞선 단추가 있다(계획 탭의 「프로세스 확정」) */ quiet?: boolean; onOpenFiles?: () => void; onStarted: () => void;
  toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const [preview, setPreview] = useState(false);
  if (!health || (!health.damaged && !health.failed.length)) return null;
  const { failed, preserved, damaged, request } = health;
  return (
    <div className="halt" data-run-health={damaged ? "damaged" : "failed"}>
      {failed.map((f) => <p key={f.task_id || f.agent_id}><Word tone="danger" shape="stop">{agentLabel(f.agent_id) || f.label} 실패</Word>{f.reason && <span>{f.reason}</span>}</p>)}
      {health.retry_blocked && <p><b>{health.retry_blocked}</b></p>}
      {preserved.length > 0 && (
        <div className="halt-left"><h3>남아 있는 결과</h3>
          <ul>{preserved.map((p) => <li key={p.task_id}><span>{agentWords(p.label)}</span>{p.title && <span>{p.title}</span>}{p.needs_check && <Word tone="warn" shape="warn">원문 대조 필요</Word>}</li>)}</ul>
          {onOpenFiles && <button type="button" className="btn-quiet" onClick={onOpenFiles}>결과 보기</button>}</div>
      )}
      {damaged && request && (
        <Disclosure summary="입력 원문 확인">
          <div className="halt-source"><p>{SOURCE[request.source] ?? SOURCE[""]}</p>{request.text && <blockquote>{request.text}</blockquote>}</div>
        </Disclosure>
      )}
      {!canRun && (health.can_preview || health.can_retry) && <p>AI 작업을 맡길 수 있는 팀원이 다시 실행하면 이어집니다.</p>}
      {canRun && health.can_preview && <button type="button" className={quiet ? "btn-ghost" : "btn-primary"} onClick={() => setPreview(true)}>새 계획 미리보기</button>}
      {preview && <PlanPreviewDialog projectId={projectId} health={health} sourceNote={SOURCE[request?.source ?? ""]}
        onClose={() => setPreview(false)} onStarted={onStarted} toast={toast} />}
    </div>
  );
}


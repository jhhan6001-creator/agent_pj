// Platform 4.20.0 · 작업 GPS 안의 「멈춘 실행」 안내: 실패 직군 → 원인 → 남은 결과 → 가능한 다음 행동
//  판정(손상 여부 · 재시도 가능 여부 · 남은 결과)은 서버가 한다. 화면은 받은 값만 그린다.
import { useState } from "react";
import { type RunHealth } from "../api/client";
import { Disclosure } from "./motion";
import PlanPreviewDialog from "./PlanPreviewDialog";

const SOURCE: Record<string, string> = {
  recorded: "이 실행에 저장된 지시입니다.",
  thread: "과제 대화에 남은 지시입니다. 이 실행의 지시가 맞는지 확인해 주세요.",
  "": "남아 있는 원문을 찾지 못했습니다. 새 계획을 만들 때 지시를 다시 적어 주세요.",
};

export default function RunHealthPanel({ projectId, health, canRun, onOpenFiles, onStarted, toast }: {
  projectId: string; health?: RunHealth; canRun: boolean; onOpenFiles?: () => void; onStarted: () => void;
  toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const [preview, setPreview] = useState(false);
  if (!health || (!health.damaged && !health.failed.length)) return null;
  const { failed, preserved, damaged, request } = health;
  return (
    <div className="space-y-2" data-run-health={damaged ? "damaged" : "failed"}>
      {failed.map((f) => (
        <p key={f.task_id || f.agent_id} className="break-keep">
          <span className="font-semibold text-danger">{f.label} 실패</span>
          {f.reason && <span className="text-fg-secondary"> · {f.reason}</span>}
        </p>
      ))}
      {preserved.length > 0 && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <span className="text-t5 text-fg-muted">남아 있는 결과</span>
          {preserved.map((p) => (
            <span key={p.task_id} className="inline-flex max-w-full items-center gap-1.5">
              <span className="truncate" title={p.title || undefined}>{p.label}{p.title ? ` · ${p.title}` : ""}</span>
              <span className="chip shrink-0" data-tone={p.needs_check ? "warn" : "ok"}>{p.needs_check ? "통과 · 원문 대조 필요" : "검증 통과"}</span>
            </span>
          ))}
          {onOpenFiles && <button type="button" className="btn-ghost py-1 text-xs" onClick={onOpenFiles}>결과 보기</button>}
        </div>
      )}
      {health.retry_blocked && <p className="break-keep font-medium text-fg-strong">{health.retry_blocked}</p>}
      {damaged && request && (
        <Disclosure summary="입력 원문 확인">
          <div className="rounded-lg border border-line bg-surface-subtle p-3">
            <p className="text-t5 text-fg-muted">{SOURCE[request.source] ?? SOURCE[""]}</p>
            {request.text && <p className="mt-1 whitespace-pre-wrap break-words text-fg">{request.text}</p>}
          </div>
        </Disclosure>
      )}
      {canRun && health.can_preview && <button type="button" className="btn-primary" onClick={() => setPreview(true)}>새 계획 미리보기</button>}
      {preview && <PlanPreviewDialog projectId={projectId} health={health} sourceNote={SOURCE[request?.source ?? ""]}
        onClose={() => setPreview(false)} onStarted={onStarted} toast={toast} />}
    </div>
  );
}


// Platform 4.20.0 · 새 계획 미리보기: 입력 원문 확인 → 실행 위치 · 비용 확인 → 계획만 새로 세우기 → 확인한 계획으로 실행
//  손상된 계획은 이어 쓰지 않는다. 이전에 통과한 결과를 새 계획의 완료로 넣지도 않는다.
import { useEffect, useRef, useState } from "react";
import { Loader2, X } from "lucide-react";
import { api, type PlanPreview, type RunHealth, type RunRoute } from "../api/client";
import { useDialogFocus } from "../hooks/useDialogFocus";
import { useModalPresence } from "../lib/motion";

export default function PlanPreviewDialog({ projectId, health, sourceNote, onClose: closeNow, onStarted, toast }: {
  projectId: string; health: RunHealth; sourceNote: string; onClose: () => void; onStarted: () => void;
  toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const { state: presence, close: onClose } = useModalPresence(closeNow);
  const box = useRef<HTMLDivElement>(null);
  useDialogFocus(box, { onEscape: onClose });
  const [text, setText] = useState(health.request?.text ?? "");
  const [p, setP] = useState<PlanPreview | null>(null);
  const [route, setRoute] = useState<RunRoute | undefined>(health.route);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const running = p?.status === "running";

  useEffect(() => {
    if (!p || p.status !== "running") return;
    let live = true;
    const t = window.setInterval(() => {
      api.planPreview(projectId, p.preview_id).then((r) => { if (live) { setP(r); setErr(""); } })
        .catch((e) => { if (live) setErr(e.message); });
    }, 2000);
    return () => { live = false; window.clearInterval(t); };
  }, [p?.preview_id, p?.status, projectId]); // eslint-disable-line react-hooks/exhaustive-deps

  const make = async () => {
    setBusy(true); setErr("");
    try {
      const r = await api.previewPlan(projectId, health.run_id, text.trim());
      setRoute(r.route);
      setP({ preview_id: r.preview_id, run_id: health.run_id, status: "running", message: "" });
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  const run = async () => {
    if (!p) return;
    setBusy(true); setErr("");
    try {
      await api.runPlanPreview(projectId, p.preview_id);
      toast("확인한 새 계획으로 실행을 시작했습니다.", "ok");
      onStarted();
      onClose();
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  const steps = p?.steps ?? [];

  return (
    <div className="scrim fixed inset-0 z-modal flex items-end justify-center bg-scrim/70 md:items-center md:p-6" data-state={presence}
      onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={box} role="dialog" aria-modal="true" aria-labelledby="plan-preview-h" data-state={presence}
        className="flex max-h-[92dvh] w-full flex-col overflow-hidden rounded-t-2xl border border-line-strong bg-surface shadow-e4 md:max-w-2xl md:rounded-2xl">
        <div className="flex items-center gap-2 border-b border-line px-4 py-3">
          <h2 id="plan-preview-h" className="min-w-0 flex-1 text-t3 text-fg-strong">새 계획 미리보기</h2>
          <button type="button" className="press inline-flex h-9 w-9 items-center justify-center rounded-lg hover:bg-surface-hover pointer-coarse-44" aria-label="닫기" onClick={onClose}><X className="h-4 w-4" aria-hidden /></button>
        </div>
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4 text-sm">
          {p?.status === "ready" ? (
            <>
              {p.summary && <p className="break-keep text-t4 font-semibold text-fg-strong">{p.summary}</p>}
              {steps.length ? (
                <ol className="divide-y divide-line">
                  {steps.map((s, i) => (
                    <li key={s.task_id} className="py-2.5">
                      <p className="font-semibold text-fg-strong"><span className="num">{i + 1}</span>. {s.label}
                        {s.after.length > 0 && <span className="font-normal text-fg-muted"> · {s.after.join(", ")} 다음</span>}</p>
                      <p className="mt-0.5 whitespace-pre-wrap break-words text-fg-secondary">{s.instruction}</p>
                    </li>
                  ))}
                </ol>
              ) : <p className="whitespace-pre-wrap break-words">{p.answer || "실행할 단계가 없는 계획입니다."}</p>}
              <p className="break-keep text-fg-muted">실행하면 모든 단계를 새로 시작합니다. 이전에 통과한 결과는 세부 산출물에 그대로 남습니다.</p>
            </>
          ) : (
            <>
              <label className="block">
                <span className="label">입력 원문</span>
                <textarea className="input min-h-[9rem]" value={text} disabled={running} data-autofocus onChange={(e) => setText(e.target.value)} />
                <span className="mt-1 block break-keep text-t5 text-fg-muted">{sourceNote}</span>
              </label>
              {p?.status === "failed" && <p role="alert" className="break-keep text-danger">새 계획을 만들지 못했습니다. {p.message}</p>}
              {running && <p role="status" className="flex items-center gap-2 text-fg-secondary"><Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" aria-hidden />계획을 세우는 중입니다. 직군 작업은 아직 시작하지 않습니다.</p>}
            </>
          )}
          {route && (
            <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 border-t border-line pt-3">
              <dt className="text-fg-muted">실행 위치</dt><dd>{route.where}</dd>
              <dt className="text-fg-muted">비용</dt><dd className="break-keep">{route.billing}</dd>
            </dl>
          )}
          {err && <p role="alert" className="break-keep text-danger">{err}</p>}
        </div>
        <div className="flex flex-wrap justify-end gap-2 border-t border-line px-4 py-3">
          {p?.status === "ready" ? (
            <>
              <button type="button" className="btn-ghost" disabled={busy} onClick={() => { setP(null); setErr(""); }}>원문 고치기</button>
              {steps.length > 0 && <button type="button" className="btn-primary" disabled={busy} onClick={run}>이 계획으로 실행</button>}
            </>
          ) : (
            <>
              <button type="button" className="btn-ghost" onClick={onClose}>닫기</button>
              <button type="button" className="btn-primary" disabled={busy || running || !text.trim()} onClick={make}>계획만 새로 만들기</button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

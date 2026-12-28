// Platform 4.20.0 · 새 계획 미리보기: 입력 원문 확인 → 실행 위치 · 비용 확인 → 계획만 새로 세우기 → 확인한 계획으로 실행
//  손상된 계획은 이어 쓰지 않는다. 이전에 통과한 결과를 새 계획의 완료로 넣지도 않는다.
import { useEffect, useState } from "react";
import { api, type PlanPreview, type RunHealth, type RunRoute } from "../api/client";
import AiPulseBanner from "./AiPulseBanner";
import { SheetDialog, useSheet } from "./SheetDialog";
import { Word } from "./ui";

export default function PlanPreviewDialog({ projectId, health, sourceNote, onClose, onStarted, toast }: {
  projectId: string; health: RunHealth; sourceNote: string; onClose: () => void; onStarted: () => void;
  toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const sheet = useSheet(onClose);
  const [text, setText] = useState(health.request?.text ?? "");
  const [p, setP] = useState<PlanPreview | null>(null);
  const [route, setRoute] = useState<RunRoute | undefined>(health.route);
  const [busy, setBusy] = useState(false);
  const [since, setSince] = useState(0);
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
      setSince(Date.now());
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
      sheet.close();
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  const steps = p?.steps ?? [];

  const ready = p?.status === "ready";
  return (
    <SheetDialog sheet={sheet} title="새 계획 미리보기" width={680} locked={busy}
      note={ready && steps.length > 0 ? "모든 단계를 새로 시작합니다. 이전에 통과한 결과는 세부 산출물에 그대로 남습니다" : undefined} footer={ready ? <>
        <button type="button" className="btn-ghost" disabled={busy} onClick={() => { setP(null); setErr(""); }}>원문 고치기</button>
        {steps.length > 0 && <button type="button" className="btn-primary" disabled={busy} onClick={() => void run()}>이 계획으로 실행</button>}
      </> : <>
        <button type="button" className="btn-ghost" disabled={busy} onClick={sheet.close}>닫기</button>
        <button type="button" className="btn-primary" disabled={busy || running || !text.trim()} onClick={() => void make()}>계획만 새로 만들기</button>
      </>}>
      {ready ? (
        <>
          {p?.summary && <p className="win-say win-top"><b>{p.summary}</b></p>}
          {steps.length ? (
            <div className="trail plan-course"><section aria-label="새 계획의 단계"><ol>
              {steps.map((s, i) => (
                <li key={s.task_id} className="stop"><span className="trail-dot" aria-hidden /><div className="trail-row">
                  <p className="plan-name"><span className="plan-seq num">{i + 1}</span><span className="trail-title">{s.label}</span>
                    {!!s.after?.length && <span className="plan-sub">{s.after.join(", ")} 다음</span>}</p>
                  <p className="plan-sub whitespace-pre-wrap break-words">{s.instruction}</p></div></li>
              ))}
            </ol></section></div>
          ) : <p className="win-say win-top whitespace-pre-wrap break-words">{p?.answer || "실행할 단계가 없는 계획입니다."}</p>}
        </>
      ) : (
        <>
          {running && <AiPulseBanner className="plan-ai" since={since} title="계획을 세우고 있습니다" detail="직군 작업은 아직 시작하지 않습니다." />}
          <div className="win-form">
            <label className="wide"><span className="label">입력 원문</span>
              <textarea className="input min-h-[9rem]" value={text} disabled={running} data-autofocus onChange={(e) => setText(e.target.value)} />
              <span className="win-say mt-1.5 block">{sourceNote}</span></label>
            {p?.status === "failed" && <p role="alert" className="wide"><Word tone="danger" shape="stop">새 계획을 만들지 못했습니다</Word> {p.message}</p>}
          </div>
        </>
      )}
      {(route || err) && <div className="win-foot">
        {route && <dl className="facts">
          <div><dt>실행 위치</dt><dd>{route.where}</dd></div>
          <div><dt>비용</dt><dd>{route.billing}</dd></div>
        </dl>}
        {err && <p role="alert"><Word tone="danger" shape="stop">{err}</Word></p>}
      </div>}
    </SheetDialog>
  );
}

// Platform 3.1.0 · RD-AX 3.0 Phase 2: 새 과제 킥오프 — 최종 산출물 계약부터
//   필수: ① 과제명 · 목적 ② 최종 산출물 구분(유형 · 무형) + 구체 최종 산출물명. 선택: ③ 희망 완료일 · 참고 자료.
//   만들면 바로 AI(요청자 개인 구독 우선)가 맞춤 단계 3~7개를 짜고, 단계가 하나씩 화면에 나타난다.
//   끝나면 과제 작업실 「과제 계획」 탭이 열리고, 팀이 고치고 의견을 단 뒤 승인 권한자가 확정한다.
import { useRef, useState } from "react";
import { X } from "lucide-react";
import { OpticalPrism } from "./fx";
import { api, type DeliverableKind, type PlanStageInput } from "../api/client";
import { useDialogFocus } from "../hooks/useDialogFocus";
import { useModalPresence } from "../lib/motion";

export default function NewProjectKickoffModal({ onClose: closeNow, onCreated, toast }: {
  onClose: () => void; onCreated: (projectId: string) => void; toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const { state: presence, close: onClose } = useModalPresence(closeNow); // 4.13.0 M-06: 닫힘 전환 180ms
  const [name, setName] = useState("");
  const [purpose, setPurpose] = useState("");
  const [kind, setKind] = useState<DeliverableKind>("tangible");
  const [deliverable, setDeliverable] = useState("");
  const [target, setTarget] = useState("");
  const [refs, setRefs] = useState("");
  const [phase, setPhase] = useState<"form" | "creating" | "drafting">("form");
  const [stages, setStages] = useState<PlanStageInput[]>([]);
  const [status, setStatus] = useState("");
  const dialogRef = useRef<HTMLDivElement>(null);
  useDialogFocus(dialogRef, { onEscape: phase === "form" ? onClose : undefined });
  const ready = name.trim() && deliverable.trim();

  const start = async () => {
    setPhase("creating");
    let pid = "";
    try {
      const r = await api.kickoff({ name: name.trim(), purpose: purpose.trim(), deliverable_kind: kind, final_deliverable: deliverable.trim(),
        target_date: target, references: refs.trim() });
      pid = r.project_id;
    } catch (e: any) { toast(e.message, "err"); setPhase("form"); return; }
    setPhase("drafting");
    try {
      await api.planDraft(pid, { purpose: purpose.trim(), references: refs.trim(), target_date: target }, (e) => {
        if (e.event === "status") setStatus(e.data.message);
        else if (e.event === "stage") setStages((cur) => [...cur, e.data.stage]);
        else if (e.event === "done") toast(e.data.mode === "llm" ? "AI가 맞춤 단계 초안을 만들었습니다. 팀과 고친 뒤 확정하세요."
          : "AI를 쓸 수 없어 트랙 기준 초안을 만들었습니다. 이 과제에 맞게 고쳐 주세요.", "ok");
        else if (e.event === "error") toast(`과제는 만들었습니다. 단계 초안은 「과제 계획」 탭에서 다시 만들 수 있습니다. (${e.data.message})`, "err");
      });
    } catch (e: any) {
      toast(`과제는 만들었습니다. 단계 초안은 「과제 계획」 탭에서 다시 만들 수 있습니다. (${e.message})`, "err");
    }
    onCreated(pid);
  };

  return (
    <div data-state={presence} className="scrim fixed inset-0 z-modal flex items-center justify-center bg-scrim/60 p-4 sm:p-6"
      onMouseDown={(e) => { if (e.target === e.currentTarget && phase === "form") onClose(); }}>
      <div ref={dialogRef} role="dialog" aria-modal="true" aria-label="새 과제 킥오프"
        data-state={presence} className="modal flex max-h-[calc(100dvh-2rem)] w-[600px] max-w-full flex-col overflow-hidden rounded-2xl border border-line bg-surface-raised">
        <div className="flex h-14 shrink-0 items-center border-b border-line px-5">
          <span className="t-card">새 과제 킥오프</span>
          {phase === "form" && <button className="ml-auto rounded-lg p-1.5 text-fg-muted hover:bg-overlay/[0.06]" onClick={onClose} aria-label="닫기"><X className="h-4 w-4" /></button>}
        </div>
        {phase === "form" ? (
          <>
            <div className="min-h-0 flex-1 space-y-3.5 overflow-y-auto px-5 py-4">
              <label className="block"><span className="label">① 과제명</span>
                <input autoFocus className="input" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} placeholder="예: GaN 기반 RF 발진 모듈 소형화" /></label>
              <label className="block"><span className="label">과제 목적</span>
                <textarea className="input h-20" maxLength={2000} value={purpose} onChange={(e) => setPurpose(e.target.value)} placeholder="왜 지금 이 과제를 하는지, 무엇을 확인하려는지" /></label>
              <fieldset className="space-y-2">
                <legend className="label">② 최종 산출물</legend>
                <div className="grid grid-cols-2 gap-2" role="radiogroup" aria-label="최종 산출물 구분">
                  {([["tangible", "유형 산출물", "보드 · 시제품 · 지그 · 시편"], ["intangible", "무형 산출물", "보고서 · 특허 · 사양서 · 분석"]] as const).map(([k, label, ex]) => (
                    <label key={k} className={`cursor-pointer rounded-xl border px-3 py-2.5 text-sm transition-colors ${kind === k ? "border-accent-line/60 bg-brand/[0.08] text-fg-strong" : "border-line text-fg-secondary hover:border-line-strong"}`}>
                      <input type="radio" name="kickoff-kind" className="sr-only" checked={kind === k} onChange={() => setKind(k)} />
                      <span className="block font-medium">{label}</span><span className="block text-xs text-fg-muted">{ex}</span>
                    </label>
                  ))}
                </div>
                <input className="input" maxLength={300} value={deliverable} onChange={(e) => setDeliverable(e.target.value)} aria-label="구체적인 최종 산출물"
                  placeholder={kind === "tangible" ? "예: 효율 85% 이상 GaN 발진 보드 2매 + 측정 리포트" : "예: 선행 특허 회피 설계안 보고서 (청구항 대비표 포함)"} />
              </fieldset>
              <div className="grid gap-3 sm:grid-cols-[12rem_minmax(0,1fr)]">
                <label className="block"><span className="label">③ 희망 완료일 (선택)</span>
                  <input type="date" className="input" value={target} onChange={(e) => setTarget(e.target.value)} /></label>
                <label className="block"><span className="label">참고 자료 (선택)</span>
                  <input className="input" maxLength={4000} value={refs} onChange={(e) => setRefs(e.target.value)} placeholder="관련 문헌 · 이전 과제 · 링크 메모" /></label>
              </div>
              <p className="text-xs text-fg-muted">만들면 AI가 최종 산출물에서 거꾸로 맞춤 단계 3~7개와 단계별 산출물 · 담당 직군 · 완료 기준 · 일정 초안을 짭니다. 확정 전까지 팀이 자유롭게 고칩니다.</p>
            </div>
            <div className="flex shrink-0 justify-end gap-2 border-t border-line px-5 py-3">
              <button className="btn-ghost" onClick={onClose}>취소</button>
              <button className="btn-primary" disabled={!ready} onClick={start}><OpticalPrism size={16} />과제 만들고 계획 초안 받기</button>
            </div>
          </>
        ) : (
          <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-5 py-5" aria-live="polite">
            <div className="text-sm text-fg-secondary">{phase === "creating" ? "과제를 만드는 중입니다." : status || "맞춤 단계를 짜는 중입니다."}</div>
            <ol className="space-y-2">
              {stages.map((s, i) => (
                <li key={i} className="dialog-in rounded-xl border border-line bg-surface px-3.5 py-2.5 text-sm">
                  <div className="font-medium text-fg-strong"><span className="num mr-1.5 text-fg-muted">{i + 1}</span>{s.title}</div>
                  <div className="mt-0.5 text-xs text-fg-muted">{[s.stage_deliverable, s.due_date].filter(Boolean).join(" · ")}</div>
                </li>
              ))}
            </ol>
          </div>
        )}
      </div>
    </div>
  );
}

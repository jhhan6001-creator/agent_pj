// Platform 3.1.0 · RD-AX 3.0 Phase 2: 새 과제 — 최종 산출물 계약부터
//   필수: 과제 이름과 최종 산출물(유형 · 무형 + 구체적인 이름). 선택: 목적 · 희망 완료일 · 참고 자료.
//   만들면 바로 AI(요청자 개인 구독 우선)가 맞춤 단계 3~7개를 짜고, 단계가 하나씩 화면에 나타난다.
//   끝나면 과제 작업실 「과제 계획」 탭이 열리고, 팀이 고치고 의견을 단 뒤 승인 권한자가 확정한다.
// 4.30.0 (ADR 050): 짜는 동안 최종 산출물이 길의 끝에 먼저 서고 단계가 그 앞에 하나씩 놓인다. 계획 판과 같은 모양이다.
import { useState } from "react";
import { OpticalPrism } from "./fx";
import { IconStage } from "./icons/AxIcons";
import { api, type DeliverableKind, type PlanStageInput } from "../api/client";
import AiPulseBanner from "./AiPulseBanner";
import { SegChoice } from "./SegTabs";
import { SheetDialog, useSheet } from "./SheetDialog";

const KINDS: Record<DeliverableKind, { label: string; what: string; example: string }> = {
  tangible: { label: "유형 산출물", what: "보드, 시제품, 지그, 시편처럼 손에 잡히는 것", example: "예: 효율 85% 이상 GaN 발진 보드 2매와 측정 리포트" },
  intangible: { label: "무형 산출물", what: "보고서, 특허, 사양서, 분석처럼 글로 남는 것", example: "예: 선행 특허 회피 설계안 보고서 (청구항 대비표 포함)" },
};

export default function NewProjectKickoffModal({ onClose, onCreated, toast }: {
  onClose: () => void; onCreated: (projectId: string) => void; toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const sheet = useSheet(onClose);
  const [name, setName] = useState("");
  const [purpose, setPurpose] = useState("");
  const [kind, setKind] = useState<DeliverableKind>("tangible");
  const [deliverable, setDeliverable] = useState("");
  const [target, setTarget] = useState("");
  const [refs, setRefs] = useState("");
  const [phase, setPhase] = useState<"form" | "creating" | "drafting">("form");
  const [stages, setStages] = useState<PlanStageInput[]>([]);
  const [status, setStatus] = useState("");
  const [since, setSince] = useState(0);
  const form = phase === "form";
  const ready = !!name.trim() && !!deliverable.trim();

  const start = async () => {
    setPhase("creating"); setSince(Date.now());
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
    <SheetDialog sheet={sheet} title="새 과제" kicker={form ? undefined : name.trim()} width={620} locked={!form}
      note={form ? "AI가 단계 초안을 짜고, 확정하기 전까지 팀이 자유롭게 고칩니다" : undefined} footer={form && <>
        <button type="button" className="btn-ghost" onClick={sheet.close}>취소</button>
        <button type="button" className="btn-primary" disabled={!ready} onClick={() => void start()}><OpticalPrism size={16} />만들고 계획 초안 받기</button>
      </>}>
      {form ? (
        <div className="win-form">
          <label className="wide"><span className="label">과제 이름</span>
            <input data-autofocus className="input" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} placeholder="예: GaN 기반 RF 발진 모듈 소형화" /></label>
          <label className="wide"><span className="label">목적<span>선택</span></span>
            <textarea className="input h-20" maxLength={2000} value={purpose} onChange={(e) => setPurpose(e.target.value)} placeholder="왜 지금 하는지, 무엇을 확인하려는지" /></label>
          <div className="wide">
            <label className="label" htmlFor="kickoff-final">최종 산출물</label>
            <div className="mb-2 flex flex-wrap items-center gap-x-3 gap-y-1">
              <SegChoice size="sm" label="최종 산출물 구분" value={kind} onChange={setKind}
                items={(Object.keys(KINDS) as DeliverableKind[]).map((k) => ({ id: k, label: KINDS[k].label }))} />
              <p>{KINDS[kind].what}</p>
            </div>
            <input id="kickoff-final" className="input" maxLength={300} value={deliverable} onChange={(e) => setDeliverable(e.target.value)} placeholder={KINDS[kind].example} />
          </div>
          <label><span className="label">희망 완료일<span>선택</span></span>
            <input type="date" className="input" value={target} onChange={(e) => setTarget(e.target.value)} /></label>
          <label><span className="label">참고 자료<span>선택</span></span>
            <input className="input" maxLength={4000} value={refs} onChange={(e) => setRefs(e.target.value)} placeholder="문헌, 이전 과제, 링크" /></label>
        </div>
      ) : (
        <>
          <AiPulseBanner className="plan-ai" since={since} title={phase === "creating" ? "과제를 만들고 있습니다" : "최종 산출물에 맞춘 단계를 짜고 있습니다"} live={status}
            detail={stages.length ? `${stages.length}개 단계를 받았습니다. 계속 정리하는 중입니다.` : "내 PC AI는 몇 분 걸릴 수 있습니다."} />
          <div className="trail plan-course"><section aria-label="받은 단계"><ol>
            {stages.map((s, i) => (
              <li key={i} className="stop dialog-in"><span className="trail-dot" aria-hidden /><div className="trail-row">
                <p className="plan-name"><span className="plan-seq num">{i + 1}</span><span className="trail-title">{s.title}</span></p>
                {s.stage_deliverable && <p className="plan-sub">산출물 {s.stage_deliverable}</p>}</div></li>
            ))}
            <li className="stop" data-goal><span className="plan-flag" aria-hidden><IconStage size={18} /></span><div className="trail-row">
              <div className="plan-goal"><div className="min-w-0"><p className="trail-title">{deliverable.trim()}</p><p className="plan-sub">최종 산출물</p></div></div></div></li>
          </ol></section></div>
        </>
      )}
    </SheetDialog>
  );
}

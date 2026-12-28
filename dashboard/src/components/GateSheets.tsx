// Platform 4.30.0 · 휴대폰에서 멈춘 과제를 잇는 시트 둘 (ADR 050): 「보완 요청」과 「질문에 답하기」.
//  현황 · 판단함 · 과제 화면이 같은 시트를 쓴다. 보내지 못하면 적은 글을 그대로 두고 이유를 알린다
import { useEffect, useState } from "react";
import { api } from "../api/client";
import { gateText } from "../lib/gate";
import MobileBottomSheet, { MemoSheet } from "./MobileBottomSheet";

interface Props {
  /** 멈춘 과제. 비우면 닫힌다 */ project: { project_id: string; project_name: string } | null;
  onClose: () => void; onSent: () => unknown; toast: (t: string, tone?: "info" | "ok" | "err") => void; nested?: boolean;
}

export function ReviseSheet({ project, onClose, onSent, toast, nested }: Props) {
  const send = async (text: string) => {
    if (!project) return;
    try { await api.revise(project.project_id, text); toast("보완 요청을 보냈습니다. AX가 다시 작업합니다.", "ok"); onClose(); void onSent(); }
    catch (e: any) { toast(e.message, "err"); }
  };
  return <MemoSheet open={!!project} onClose={onClose} nested={nested} title="보완 요청" kicker={project?.project_name}
    placeholder="보완할 점을 적어 주세요. 예: 예산을 1,500만원으로 줄여서 다시" submitLabel="보완 요청 보내기" onSubmit={send} />;
}

/** AX가 다음 단계에 필요한 조건을 물었을 때. 무엇을 적으면 되는지는 과제 대화가 알려 준다. 답할 권한이 없으면 무엇을 물었는지만 보여 준다 */
export function AnswerSheet({ project, onClose, onSent, toast, nested, readOnly }: Props & { readOnly?: boolean }) {
  const [hint, setHint] = useState("");
  const pid = project?.project_id;
  useEffect(() => {
    if (!pid) return;
    let live = true;
    setHint("");
    api.projectDialog(pid, 1).then((d) => { if (live) setHint(d.awaiting?.hint ?? ""); }).catch(() => undefined); // 못 읽으면 아래의 일반 설명으로 둔다
    return () => { live = false; };
  }, [pid]);
  const send = async (text: string) => {
    if (!pid) return;
    try { await api.command(pid, text); toast("답을 보냈습니다. AX가 이어서 진행합니다.", "ok"); onClose(); void onSent(); }
    catch (e: any) { toast(e.message, "err"); }
  };
  const frame = { open: !!project, onClose, nested, kicker: project?.project_name };
  const say = <p className="break-keep text-t4 text-fg-secondary">{hint || gateText("stage_input")}</p>;
  if (readOnly) return (
    <MobileBottomSheet {...frame} title="AX가 물은 것">
      <div className="space-y-3 px-4 pb-6 pt-4">{say}<p className="part-note">AI 작업을 맡길 수 있는 팀원이 답하면 이어집니다.</p></div>
    </MobileBottomSheet>
  );
  return <MemoSheet {...frame} title="질문에 답하기" extra={say} placeholder="답을 적어 주세요" submitLabel="답 보내기" onSubmit={send} />;
}

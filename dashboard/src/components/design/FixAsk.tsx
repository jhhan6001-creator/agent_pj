// Platform 4.73.0 (COL-01, ADR 074): 설계함에서 지금 보는 두 판본 · 자리를 담당자에게 보완 요청으로 보낸다.
//  보기 상태를 공유 보기로 남기고 그 열쇠를 협조 요청에 붙인다. 서버가 두 판본 지문을 요청에 적어 완료를 그 조합에 한정한다.
//  받는 사람은 팀원 목록에서 직접 고른다(동명이인은 주소로 구분). 응답을 못 받아 다시 눌러도 같은 내용이면 한 건만 만든다.
import { useRef, useState } from "react";
import { Send } from "lucide-react";
import { api, type DesignViewState } from "../../api/client";
import { OwnerSelect, useTeamPeople } from "../People";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

const newId = () => (typeof crypto.randomUUID === "function" ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`);

export default function FixAsk({ projectId, pairId, where, view, onClose, toast }: {
  projectId: string; pairId: string;
  /** 사람이 읽을 대상 (예: PCB B-03 · 하우징 H-02 · J2) */
  where: string;
  /** 지금 화면의 보기 상태 */
  view: () => DesignViewState;
  onClose: () => void; toast: Toast;
}) {
  const people = useTeamPeople(true);
  const [v, setV] = useState({ assignee_email: "", title: "", due_date: "" });
  const [busy, setBusy] = useState(false);
  const attempt = useRef({ key: "", id: "", token: "" });
  const send = async () => {
    const key = JSON.stringify([pairId, v]);
    if (attempt.current.key !== key) attempt.current = { key, id: newId(), token: "" };
    setBusy(true);
    try {
      if (!attempt.current.token) attempt.current.token = (await api.shareDesignView(projectId, pairId, view())).token;
      const r = await api.createCollab(projectId, { ...v, title: v.title.trim(), request_id: attempt.current.id, view_token: attempt.current.token,
        description: `설계함 ${where} 에서 보완 요청` });
      attempt.current = { key: "", id: "", token: "" };
      toast(r.repeated ? "앞서 보낸 보완 요청이 이미 저장되어 있습니다." : `${r.assignee_name}님에게 ${where} 보완 요청을 보냈습니다.`, "ok");
      onClose();
    } catch (e) { toast((e as Error).message, "err"); } finally { setBusy(false); }
  };
  return (
    <div className="plan-form">
      <p className="text-t4 text-fg-muted">대상 {where}. 완료는 이 두 판본에만 해당합니다.</p>
      <label><span className="label">받을 팀원</span><OwnerSelect value={v.assignee_email} people={people} label="보완 요청 받을 팀원" onChange={(e) => setV({ ...v, assignee_email: e })} /></label>
      <label><span className="label">부탁할 일</span><input className="input" value={v.title} maxLength={160} onChange={(e) => setV({ ...v, title: e.target.value })} placeholder="예: J2 개구 위치 수정안 검토" /></label>
      <label><span className="label">기한</span><input type="date" className="input" value={v.due_date} onChange={(e) => setV({ ...v, due_date: e.target.value })} /></label>
      <div className="plan-form-end">
        <button type="button" className="btn-quiet" onClick={onClose}>닫기</button>
        <button type="button" className="btn-primary" disabled={busy || !v.title.trim() || !v.assignee_email} onClick={() => void send()}><Send className="h-4 w-4" />보완 요청</button>
      </div>
    </div>
  );
}

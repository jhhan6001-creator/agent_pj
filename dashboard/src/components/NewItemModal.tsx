// Platform 4.30.0 · 일정 등록 창 (ADR 050). 달력에서 고른 날짜와, 팀 전체 현황의 「작은 마일스톤」이 같은 창을 연다
import { useState } from "react";
import { api, pickLabel, type Project } from "../api/client";
import { dateText } from "../lib/when";
import { IconBottleneck } from "./icons/AxIcons";
import { OwnerSelect, useTeamPeople } from "./People";
import { SegChoice } from "./SegTabs";
import { SheetDialog, useSheet } from "./SheetDialog";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

export default function NewItemModal({ date, pid: pid0, projects, onClose, onDone, onBottleneck, toast }: {
  date: string; pid: string; projects: Project[]; onClose: () => void; onDone: () => void; onBottleneck?: () => void; toast: Toast;
}) {
  const sheet = useSheet(onClose);
  const [kind, setKind] = useState<"milestone" | "meeting">("milestone");
  const [title, setTitle] = useState("");
  const [pid, setPid] = useState(pid0);
  const [due, setDue] = useState(date);
  const [owner, setOwner] = useState("");
  const [busy, setBusy] = useState(false);
  const people = useTeamPeople(true);
  const save = async () => {
    setBusy(true);
    try { await api.createItem({ item_type: kind, title: title.trim(), project_id: pid, due_date: due, owner_email: owner }); toast(`${dateText(due)}에 등록했습니다.`, "ok"); onDone(); }
    catch (e: any) { toast(e.message, "err"); setBusy(false); }
  };
  return (
    <SheetDialog sheet={sheet} title={due ? `${dateText(due)}에 등록` : "일정 등록"} width={520} locked={busy} footer={<>
      <button type="button" className="btn-ghost" disabled={busy} onClick={sheet.close}>취소</button>
      <button type="button" className="btn-primary" disabled={!title.trim() || !due || busy} onClick={() => void save()}>{busy ? "등록 중" : "등록"}</button>
    </>}>
      <div className="win-form">
        <div className="wide flex flex-wrap items-center justify-between gap-2">
          <SegChoice label="일정 종류" value={kind} onChange={setKind} items={[{ id: "milestone", label: "마일스톤" }, { id: "meeting", label: "미팅 · 리뷰" }]} />
          {onBottleneck && <button type="button" className="btn-quiet" onClick={onBottleneck}><IconBottleneck className="h-4 w-4" />병목 보고로 바꾸기</button>}
        </div>
        <label className="wide"><span className="label">제목</span>
          <input data-autofocus className="input" value={title} onChange={(e) => setTitle(e.target.value)}
            placeholder={kind === "milestone" ? "예: 1차 목업 조립 완료" : "예: 기구 · 회로 인터페이스 협의"} /></label>
        <label className="wide"><span className="label">과제</span>
          <select className="input" value={pid} onChange={(e) => setPid(e.target.value)}>
            <option value="">공통 일정 (과제 없음)</option>
            {projects.map((p) => <option key={p.project_id} value={p.project_id}>{pickLabel(p, projects)}</option>)}
          </select></label>
        <label><span className="label">날짜</span>
          <input type="date" className="input" value={due} onChange={(e) => setDue(e.target.value)} /></label>
        <label><span className="label">담당자</span>
          <OwnerSelect value={owner} onChange={setOwner} people={people} /></label>
      </div>
    </SheetDialog>
  );
}

// Engine 4.14.0 · 작업안 열기: 첫 기준은 보드와 판본을 적고, 그다음부터는 승인한 기준판에서 이어 간다
import { useState, type FormEvent } from "react";
import { api, type BaselineBrief, type BaselineCard } from "../../api/client";
import { SegChoice } from "../SegTabs";

export default function OpenForm({ projectId, from, onDone, onError }: {
  projectId: string; /** 바탕이 될 승인본. 없으면 첫 기준 */ from?: BaselineBrief; onDone: (c: BaselineCard) => void; onError: (m: string) => void;
}) {
  const [mode, setMode] = useState<"same" | "next">("same");
  const [board, setBoard] = useState(from?.board ?? "");
  const [rev, setRev] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const next = !from || mode === "next";
  const send = async (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    try { onDone(await api.openBaseline(projectId, { board, board_rev: next ? rev : "", from_id: from?.id ?? "", reason })); }
    catch (x) { onError((x as Error).message); } finally { setBusy(false); }
  };
  return (
    <form className="rig-form" onSubmit={send} aria-label="작업안 열기">
      {from && <div className="wide"><SegChoice label="어느 판본의 작업안인지" value={mode} onChange={setMode}
        items={[{ id: "same", label: `${from.board_rev} 안에서 바꾸기` }, { id: "next", label: "새 보드 판본 만들기" }]} /></div>}
      {!from && <label><span className="label">보드 이름</span><input className="input" value={board} maxLength={60} onChange={(e) => setBoard(e.target.value)} placeholder="예: 제어 보드" /></label>}
      {next && <label><span className="label">보드 판본</span><input className="input" value={rev} maxLength={20} onChange={(e) => setRev(e.target.value)} placeholder={from ? "예: B판" : "예: A판"} /></label>}
      <label className={next ? "" : "wide"}><span className="label">{from ? "바꾸는 이유" : "메모"}</span>
        <input className="input" value={reason} maxLength={300} onChange={(e) => setReason(e.target.value)} placeholder={from ? "예: J2를 케이스 개구에 맞춰 옮김" : "적지 않아도 됩니다"} /></label>
      <div className="wide goal-end"><small>{from ? "항목과 관계를 옮겨 옵니다. 승인은 옮기지 않습니다" : "항목을 넣고 승인하면 팀이 함께 쓰는 기준이 됩니다"}</small>
        <button type="submit" className="btn-primary" disabled={busy || !board.trim() || (next ? !rev.trim() : !reason.trim())}>{busy ? "여는 중" : "작업안 열기"}</button></div>
    </form>
  );
}

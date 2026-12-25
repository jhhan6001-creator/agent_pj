// Platform 4.30.0 · 설계 파일 올리기 (ADR 050). 같은 보드의 상대 파일이 있으면 서버가 바로 짝지어 검사한다
import { useId, useState, type FormEvent } from "react";
import { api, type DesignFile, type DesignPairDetail } from "../../api/client";
import FilePick from "../FilePick";
import { SegChoice } from "../SegTabs";

export default function DesignUpload({ projectId, boards, kind: first, board: here, onDone, onError }: {
  projectId: string; boards: string[]; kind: "pcb" | "mech"; board: string; onDone: (r: { file: DesignFile; pair: DesignPairDetail | null }) => void; onError: (m: string) => void;
}) {
  const [kind, setKind] = useState(first);
  const [board, setBoard] = useState(here);
  const [revision, setRevision] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const list = useId();
  const send = async (e: FormEvent) => {
    e.preventDefault();
    if (!file || busy) return;
    setBusy(true);
    try { onDone(await api.uploadDesignFile(projectId, file, kind, board, revision)); setFile(null); setRevision(""); }
    catch (x) { onError((x as Error).message); } finally { setBusy(false); }
  };
  return (
    <form className="bench-form" onSubmit={send} aria-label="설계 파일 올리기">
      <div><span className="label">파일 종류</span><SegChoice label="파일 종류" value={kind} onChange={setKind} items={[{ id: "pcb", label: "PCB" }, { id: "mech", label: "하우징 · 기구" }]} /></div>
      <label><span className="label">보드 이름</span><input className="input" value={board} onChange={(e) => setBoard(e.target.value)} placeholder="예: 제어 보드 B" list={list} />
        <datalist id={list}>{boards.map((b) => <option key={b} value={b} />)}</datalist></label>
      <label><span className="label">판본 이름</span><input className="input" value={revision} onChange={(e) => setRevision(e.target.value)} placeholder="비워 두면 자동으로 붙습니다" /></label>
      <div className="wide"><FilePick label="도면 파일" accept=".dxf,.step,.stp" file={file} onPick={setFile} disabled={busy} hint="외곽과 홀이 담긴 DXF, 또는 STEP을 끌어다 놓으세요" /></div>
      <div className="wide goal-end"><small>같은 내용을 다시 올리면 기존 판본을 엽니다</small><button type="submit" className="btn-primary" disabled={!file || busy}>{busy ? "올리는 중" : "올리고 겹쳐 보기"}</button></div>
    </form>
  );
}

// Platform 4.30.0 · 펌웨어의 새 판본 만들기 (ADR 046 · 050): 프로젝트 zip 을 올리거나, 지금 판본에 변경안을 적용한다
import { useState, type FormEvent } from "react";
import { api, type FwSource } from "../../api/client";
import FilePick from "../FilePick";
import { SegChoice } from "../SegTabs";

const SAMPLE = '{"path": "User/main.c", "base_sha256": "…", "hunks": […], "requirement_ids": […], "tests": […], "assumptions": […]}';

export default function FwSourceForm({ projectId, board, base, onDone, onError }: {
  projectId: string; board: string; /** 변경안의 기준이 될 판본 */ base?: FwSource; onDone: (s: FwSource) => void; onError: (m: string) => void;
}) {
  const [how, setHow] = useState<"zip" | "change">("zip");
  const [file, setFile] = useState<File | null>(null);
  const [revision, setRevision] = useState("");
  const [raw, setRaw] = useState("");
  const [busy, setBusy] = useState(false);
  const change = how === "change" && base;
  const send = async (e: FormEvent) => {
    e.preventDefault();
    if (busy || (change ? !raw.trim() : !file)) return;
    setBusy(true);
    try { onDone(change ? await api.applyFwChange(projectId, base.id, raw) : await api.uploadFwSource(projectId, file!, board, revision)); }
    catch (x) { onError((x as Error).message); } finally { setBusy(false); }
  };
  return (
    <form className="bench-form" onSubmit={send} aria-label="소스 올리기">
      {base && <div className="wide"><span className="label">만드는 방법</span><SegChoice label="만드는 방법" value={how} onChange={setHow} items={[{ id: "zip", label: "프로젝트 zip" }, { id: "change", label: "변경안 적용" }]} /></div>}
      {change ? (
        <label className="wide"><span className="label">변경안 (Codex 응답)</span><textarea className="input mono" rows={6} value={raw} onChange={(e) => setRaw(e.target.value)} placeholder={SAMPLE} spellCheck={false} /></label>
      ) : <>
        <label><span className="label">판본 이름</span><input className="input" value={revision} onChange={(e) => setRevision(e.target.value)} placeholder="비워 두면 자동으로 붙습니다" /></label>
        <div className="wide"><FilePick label="프로젝트 zip" accept=".zip" file={file} onPick={setFile} disabled={busy} hint="User 폴더가 든 zip을 끌어다 놓으세요. tests/test_*.c가 있으면 PC 시험도 합니다" /></div>
      </>}
      <div className="wide goal-end"><small>{change ? `${base.revision}을 기준으로 새 판본을 만듭니다. 기준 해시가 지금 파일과 다르면 적용하지 않고, ${base.revision}은 그대로 남습니다.` : "같은 내용을 다시 올리면 기존 판본을 엽니다"}</small>
        <button type="submit" className="btn-primary" disabled={busy || (change ? !raw.trim() : !file)}>{change ? (busy ? "적용하는 중" : "새 판본으로 적용") : busy ? "올리는 중" : "소스 올리기"}</button></div>
    </form>
  );
}

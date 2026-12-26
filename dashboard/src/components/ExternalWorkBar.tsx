// v0.8 웹 구독 팀원 폴백 — [요약 복사] / [AX에 결과 가져오기]
// MCP 를 못 쓰는 웹 UI(일반 ChatGPT 웹 등)만 쓰는 팀원용. 결과는 Blackboard 산출물 + 대시보드 + Slack 에 반영된다.
import { useState } from "react";
import { IconBring, IconCopy } from "./icons/AxIcons";
import { api } from "../api/client";
import ActionButton from "./ActionButton";
import { copyText } from "../lib/clipboard";
import { typeName } from "../lib/library";
import { useAuth } from "../context/AuthContext";
import { SheetDialog, useSheet } from "./SheetDialog";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
const STAGES = [["research", "리서치"], ["business", "사업 · 시장"], ["prd", "기획"], ["hw", "회로"], ["fw", "펌웨어"],
  ["me", "기구"], ["wbs", "일정"], ["detail", "그 밖의 자료"]];
const BLANK = { stage: "research", title: "", content: "", client: "ChatGPT 웹", slack: true };

export default function ExternalWorkBar({ projectId, toast, onCommitted }: { projectId: string; toast: Toast; onCommitted: () => void }) {
  const { can } = useAuth();
  const [open, setOpen] = useState(false);
  const [f, setF] = useState(BLANK); // 닫았다 다시 열어도 붙여넣은 글이 남는다. 등록하면 비운다

  // 1.11.0: 외부 채팅 바로가기 버튼은 없앴다. 아이디어방은 내 AI(개인 구독)로 앱 안에서 정리 · 제안서를 쓴다.
  const copy = async () => {
    try {
      const { markdown } = await api.contextPack(projectId);
      if (!(await copyText(markdown))) throw new Error("복사할 수 없습니다. 클립보드 권한을 확인하세요.");
    } catch (e: any) { toast(e.message, "err"); return false; }
  };

  return (
    <>
      <div className="flex flex-wrap items-center gap-1">
        <ActionButton className="btn-quiet" onAction={copy} done="복사됨" icon={<IconCopy className="h-4 w-4" />}
          title="개요서, 과제 목표, 최신 산출물 요약, 검증 근거를 한 번에 복사">요약 복사</ActionButton>
        {can("commit_external_work") && <button type="button" className="btn-quiet" onClick={() => setOpen(true)}><IconBring className="h-4 w-4" />AX에 결과 가져오기</button>}
      </div>
      {open && <BringDialog projectId={projectId} f={f} setF={setF} toast={toast} onClose={() => setOpen(false)} onDone={onCommitted} />}
    </>
  );
}

function BringDialog({ projectId, f, setF, toast, onClose, onDone }: {
  projectId: string; f: typeof BLANK; setF: (v: typeof BLANK) => void; toast: Toast; onClose: () => void; onDone: () => void;
}) {
  const sheet = useSheet(onClose);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      const r = await api.externalCommit(projectId, { stage: f.stage, title: f.title, content_md: f.content, post_to_slack: f.slack, client: f.client });
      toast(`${typeName(r.artifact_type) || "결과"} v${r.version ?? 1}로 등록했습니다.${r.slack ? " Slack에도 알렸습니다." : ""}`, "ok");
      setF({ ...f, title: "", content: "" }); onDone(); sheet.close();
    } catch (e: any) { toast(e.message, "err"); setBusy(false); }
  };
  return (
    <SheetDialog sheet={sheet} title="AX에 결과 가져오기" width={720} locked={busy} note="이 과제의 산출물로 남고, 직군별 AX가 다음 작업에 참고합니다" footer={<>
      <button type="button" className="btn-ghost" disabled={busy} onClick={sheet.close}>취소</button>
      <button type="button" className="btn-primary" disabled={busy || !f.title.trim() || !f.content.trim()} onClick={() => void save()}>{busy ? "등록 중" : "등록"}</button>
    </>}>
      <div className="win-form">
        <label className="wide"><span className="label">제목</span>
          <input data-autofocus className="input" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} placeholder="예: GaN 게이트 드라이버 후보 비교" /></label>
        <label><span className="label">단계</span>
          <select className="input" value={f.stage} onChange={(e) => setF({ ...f, stage: e.target.value })}>
            {STAGES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select></label>
        <label><span className="label">사용한 AI</span>
          <input className="input" value={f.client} onChange={(e) => setF({ ...f, client: e.target.value })} /></label>
        <label className="wide"><span className="label">결과<span>받은 글을 그대로 붙여넣기</span></span>
          <textarea className="input h-72" value={f.content} onChange={(e) => setF({ ...f, content: e.target.value })} /></label>
        <label className="wide flex items-center gap-2.5"><input type="checkbox" checked={f.slack} onChange={(e) => setF({ ...f, slack: e.target.checked })} />
          <span className="text-sm text-fg">Slack 과제 채널에도 알리기</span></label>
      </div>
    </SheetDialog>
  );
}

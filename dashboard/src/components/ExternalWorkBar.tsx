// v0.8 웹 구독 팀원 폴백 — [요약 복사] / [외부 작업 결과 붙여넣기 & 커밋]
// MCP 를 못 쓰는 웹 UI(일반 ChatGPT 웹 등)만 쓰는 팀원용. 결과는 Blackboard 산출물 + 대시보드 + Slack 에 반영된다.
import { useRef, useState } from "react";
import { ClipboardCopy, Upload, X } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { useDialogFocus } from "../hooks/useDialogFocus";
import { usePresence } from "../lib/motion";

const STAGES = [["research", "리서치"], ["business", "사업·시장"], ["prd", "기획(PRD)"], ["hw", "회로(HW)"], ["fw", "펌웨어(FW)"],
  ["me", "기구(ME)"], ["wbs", "일정(WBS)"], ["detail", "기타"]];

export async function copyText(text: string) {
  try { await navigator.clipboard.writeText(text); return true; } catch {
    const ta = document.createElement("textarea");
    ta.value = text; document.body.appendChild(ta); ta.select();
    const ok = document.execCommand("copy"); ta.remove(); return ok;
  }
}

export default function ExternalWorkBar({ projectId, toast, onCommitted }: {
  projectId: string; toast: (t: string, tone?: "info" | "ok" | "err") => void; onCommitted: () => void;
}) {
  const { can } = useAuth();
  const [open, setOpen] = useState(false);
  const { mounted, state: presence } = usePresence(open, 180); // 4.13.0 M-06: 닫힘 전환 180ms
  const [busy, setBusy] = useState(false);
  const dialogRef = useRef<HTMLDivElement>(null);
  useDialogFocus(dialogRef, { enabled: open, onEscape: () => { if (!busy) setOpen(false); } });
  const [f, setF] = useState({ stage: "research", title: "", content: "", client: "ChatGPT 웹", slack: true });

  // 1.11.0: 외부 채팅 바로가기 버튼은 없앴다. 아이디어방은 내 AI(개인 구독)로 앱 안에서 정리 · 제안서를 쓴다.
  const copy = async () => {
    try {
      const { markdown } = await api.contextPack(projectId);
      if (!(await copyText(markdown))) throw new Error("복사할 수 없습니다. 클립보드 권한을 확인하세요.");
      toast("과제 요약을 복사했습니다.", "ok");
    } catch (e: any) { toast(e.message, "err"); }
  };
  const commit = async () => {
    setBusy(true);
    try {
      const r = await api.externalCommit(projectId, { stage: f.stage, title: f.title, content_md: f.content, post_to_slack: f.slack, client: f.client });
      toast(`커밋했습니다 (${r.artifact_type} v${r.version}${r.slack ? " · Slack 알림" : ""}).`, "ok");
      setOpen(false); setF((x) => ({ ...x, title: "", content: "" })); onCommitted();
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };

  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <button className="btn-ghost px-2.5 py-1 text-xs" onClick={copy} title="개요서 · 헌장 · 최신 산출물 요약 · 검증 근거를 마크다운으로 복사">
          <ClipboardCopy className="h-3.5 w-3.5" />요약 복사
        </button>
        {can("commit_external_work") && (
          <button className="btn-ghost px-2.5 py-1 text-xs" onClick={() => setOpen(true)}>
            <Upload className="h-3.5 w-3.5" />AX에 결과 가져오기
          </button>
        )}
      </div>
      {mounted && (
        <div data-state={presence} className="scrim fixed inset-0 z-modal flex items-center justify-center bg-scrim/60 p-6">
          <div ref={dialogRef} role="dialog" aria-modal="true" aria-label="외부 작업 결과 커밋" data-state={presence} className="modal flex max-h-[90vh] w-[720px] max-w-full flex-col border border-line-inspect bg-surface">
            <div className="flex h-12 items-center border-b border-line px-5">
              <span className="text-xs font-medium text-fg-strong">AX에 결과 가져오기</span>
              <button className="ml-auto rounded-md p-1 text-fg-muted hover:bg-surface-subtle" onClick={() => setOpen(false)} aria-label="닫기"><X className="h-4 w-4" /></button>
            </div>
            <div className="grid grid-cols-3 gap-3 overflow-y-auto px-5 py-4">
              <label className="col-span-2 block"><span className="label">제목</span>
                <input className="input" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} placeholder="예: GaN 게이트 드라이버 후보 비교" /></label>
              <label className="block"><span className="label">단계</span>
                <select className="input" value={f.stage} onChange={(e) => setF({ ...f, stage: e.target.value })}>
                  {STAGES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </select></label>
              <label className="col-span-3 block"><span className="label">결과 (마크다운 그대로 붙여넣기)</span>
                <textarea className="input mono h-72" value={f.content} onChange={(e) => setF({ ...f, content: e.target.value })} /></label>
              <label className="block"><span className="label">사용한 AI</span>
                <input className="input" value={f.client} onChange={(e) => setF({ ...f, client: e.target.value })} /></label>
              <label className="col-span-2 flex items-end gap-2 pb-1.5 text-xs text-fg-secondary">
                <input type="checkbox" checked={f.slack} onChange={(e) => setF({ ...f, slack: e.target.checked })} /> Slack 과제 채널에도 알림
              </label>
            </div>
            <div className="flex items-center gap-2 border-t border-line px-5 py-3">
              <span className="text-xs text-fg-muted">커밋하면 이 과제의 산출물(작성자: 나)로 등록되고 다른 에이전트가 참고합니다.</span>
              <button className="btn-ghost ml-auto" onClick={() => setOpen(false)}>취소</button>
              <button className="btn-primary" disabled={busy || !f.title.trim() || !f.content.trim()} onClick={commit}>커밋</button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

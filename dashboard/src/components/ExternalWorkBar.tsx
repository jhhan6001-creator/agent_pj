// v0.8 웹 구독 팀원 폴백 — [요약 복사] / [외부 작업 결과 붙여넣기 & 커밋]
// MCP 를 못 쓰는 웹 UI(일반 ChatGPT 웹 등)만 쓰는 팀원용. 결과는 Blackboard 산출물 + 대시보드 + Slack 에 반영된다.
import { useState } from "react";
import { ClipboardCopy, Upload, X } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";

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
  const [busy, setBusy] = useState(false);
  const [f, setF] = useState({ stage: "research", title: "", content: "", client: "ChatGPT 웹", slack: true });

  const copy = async (app?: "ChatGPT" | "Claude") => {
    const tab = app ? window.open("about:blank", "_blank") : null;
    if (tab) tab.opener = null;
    try {
      const { markdown } = await api.contextPack(projectId);
      if (!(await copyText(markdown))) throw new Error("복사할 수 없습니다. 클립보드 권한을 확인하세요.");
      if (app && tab) {
        tab.location.replace(app === "Claude" ? "https://claude.ai/new" : "https://chatgpt.com/");
        setF(x => ({ ...x, client: app + " 웹" }));
      }
      toast(app && !tab ? "복사했습니다. 팝업이 차단돼 직접 채팅을 열어 주세요." : "과제 요약을 복사했습니다. 채팅창에 붙여 넣고 검토 후 보내세요.", "ok");
    } catch (e: any) { tab?.close(); toast(e.message, "err"); }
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
        {(["ChatGPT", "Claude"] as const).map(app =>
          <button key={app} className="btn-ghost px-2.5 py-1 text-xs" onClick={() => copy(app)}
            title="과제 요약을 클립보드에 복사하고 새 탭에서 열기">{app}로 이어가기</button>)}
        <button className="btn-ghost px-2.5 py-1 text-xs" onClick={() => copy()} title="개요서 · 헌장 · 최신 산출물 요약 · 검증 근거를 마크다운으로 복사">
          <ClipboardCopy className="h-3.5 w-3.5" />요약 복사
        </button>
        {can("commit_external_work") && (
          <button className="btn-ghost px-2.5 py-1 text-xs" onClick={() => setOpen(true)}>
            <Upload className="h-3.5 w-3.5" />AX에 결과 가져오기
          </button>
        )}
      </div>
      {open && (
        <div className="overlay-in fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-6">
          <div role="dialog" aria-label="외부 작업 결과 커밋" className="modal-in flex max-h-[90vh] w-[720px] max-w-full flex-col border border-line-inspect bg-ink-900">
            <div className="flex h-12 items-center border-b border-line px-5">
              <span className="text-xs font-medium text-zinc-100">AX에 결과 가져오기</span>
              <button className="ml-auto rounded-sm p-1 text-zinc-400 hover:bg-ink-800" onClick={() => setOpen(false)} aria-label="닫기"><X className="h-4 w-4" /></button>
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
              <label className="col-span-2 flex items-end gap-2 pb-1.5 text-xs text-zinc-300">
                <input type="checkbox" checked={f.slack} onChange={(e) => setF({ ...f, slack: e.target.checked })} /> Slack 과제 채널에도 알림
              </label>
            </div>
            <div className="flex items-center gap-2 border-t border-line px-5 py-3">
              <span className="text-xs text-zinc-400">커밋하면 이 과제의 산출물(작성자: 나)로 등록되고 다른 에이전트가 참고합니다.</span>
              <button className="btn-ghost ml-auto" onClick={() => setOpen(false)}>취소</button>
              <button className="btn-primary" disabled={busy || !f.title.trim() || !f.content.trim()} onClick={commit}>커밋</button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

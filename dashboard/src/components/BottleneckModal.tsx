// v0.85 병목·지연 사유 보고 및 해소 모달
//  - 보고: 자연어 한 줄 붙여넣기 → [자동 채우기] (분류 · 관련 부서·업체 · 해소 예정일) → 확인 후 등록
//  - 해소: 해소 메모 입력 → [병목 해소 처리]  /  [팀장 개입 요청]
import { useEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import { IconBring } from "./icons/AxIcons";
import { api, dayWord, type BnCategory, type Bottleneck, type Project, projectLabel } from "../api/client";
import { StatusMark } from "./Glyphs";
import { useDialogFocus } from "../hooks/useDialogFocus";
import { useModalPresence } from "../lib/motion";

export const BN_CATEGORIES: { id: BnCategory; label: string; hint: string }[] = [
  { id: "cross_team", label: "타 부서 협조", hint: "예: 기구개발팀 도면 전달 지연" },
  { id: "vendor", label: "외주·업체 회신", hint: "예: 외주 PCB 업체 견적 회신 대기" },
  { id: "parts", label: "부품·시편 수급", hint: "예: 샘플·시편 입고 지연" },
  { id: "internal", label: "내부 기술 이슈", hint: "예: 발열 원인 분석 중" },
  { id: "approval", label: "의사결정 대기", hint: "예: 발주 결재 대기" },
];

const today = () => new Date().toLocaleDateString("sv-SE");

export default function BottleneckModal({ projects, initial, onClose: closeNow, onSaved, toast }: {
  projects: Project[];
  initial?: Partial<Bottleneck> & { mode?: "create" | "resolve" };
  onClose: () => void;
  onSaved: (b: Bottleneck) => void;
  toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const { state: presence, close: onClose } = useModalPresence(closeNow); // 4.13.0 M-06: 닫힘 전환 180ms
  const resolving = initial?.mode === "resolve" && initial.id;
  const editing = !!initial?.id && !resolving;
  const [raw, setRaw] = useState("");
  const [busy, setBusy] = useState(false);
  const dialogRef = useRef<HTMLDivElement>(null);
  useDialogFocus(dialogRef);
  const [note, setNote] = useState("");
  const [f, setF] = useState({
    project_id: initial?.project_id ?? "", title: initial?.title ?? "", category: (initial?.category ?? "cross_team") as BnCategory,
    counterparty: initial?.counterparty ?? "", impact_summary: initial?.impact_summary ?? "",
    expected_resolve_date: initial?.expected_resolve_date ?? "", reported_at: (initial?.reported_date ?? initial?.reported_at ?? today()).slice(0, 10),
  });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const autofill = async () => {
    if (!raw.trim()) return;
    try {
      const p = await api.parseBottleneck(raw.trim());
      setF((x) => ({ ...x, title: p.title, category: p.category, counterparty: p.counterparty || x.counterparty,
        impact_summary: p.impact_summary || x.impact_summary, expected_resolve_date: p.expected_resolve_date || x.expected_resolve_date }));
    } catch (e: any) { toast(e.message, "err"); }
  };
  const save = async () => {
    setBusy(true);
    try {
      const b = editing
        ? await api.updateBottleneck(initial!.id!, { ...f, reported_at: undefined } as Partial<Bottleneck>)
        : await api.createBottleneck(f as Partial<Bottleneck>);
      toast(editing ? "병목 내용을 고쳤습니다." : "병목·지연을 등록했습니다. 과제 채널에도 알립니다.", "ok");
      onSaved(b);
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };
  const resolve = async () => {
    setBusy(true);
    try { const b = await api.resolveBottleneck(initial!.id!, note.trim()); toast("병목 해소 처리했습니다.", "ok"); onSaved(b); }
    catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };
  const escalate = async () => {
    setBusy(true);
    try { const b = await api.updateBottleneck(initial!.id!, { status: "escalated" }); toast("팀장 개입을 요청했습니다.", "ok"); onSaved(b); }
    catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };
  const active = projects.filter((p) => p.lifecycle_stage !== "ARCHIVED");

  return (
    <div data-state={presence} className="scrim fixed inset-0 z-modal flex items-center justify-center bg-scrim/60 p-6" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={dialogRef} role="dialog" aria-modal="true" aria-label="병목·지연 보고" data-state={presence} className="modal w-[600px] max-w-full border border-line-inspect bg-surface">
        <div className="flex min-h-[3.2rem] items-center border-b border-line px-5">
          <div>
            <div className="text-base font-semibold text-fg-strong">{resolving ? "병목 해소 처리" : editing ? "병목·지연 수정" : "병목·지연 보고"}</div>
            <div className="text-xs text-fg-muted">{resolving ? initial?.title : "타 부서 협조 · 외주 회신 · 부품 수급 지연처럼 일정이 밀리는 이유를 남깁니다."}</div>
          </div>
          <button className="ml-auto rounded-md p-1 text-fg-muted hover:bg-surface-subtle" onClick={onClose} aria-label="닫기"><X className="h-4 w-4" /></button>
        </div>
        {resolving ? (
          <div className="space-y-3 px-5 py-4">
            <div className="text-sm text-fg-secondary">
              {initial?.category_label} · {initial?.counterparty || "관련 부서 미지정"} · <span className="num">{dayWord(initial?.d_label ?? "", true)}</span>
              {initial?.expected_resolve_date && <> · 해소 예정 <span className="mono">{initial.expected_resolve_date}</span></>}
            </div>
            <label className="block"><span className="label">해소 메모 (선택)</span>
              <textarea autoFocus className="input h-24" value={note} onChange={(e) => setNote(e.target.value)} placeholder="예: 12/16 도면 수령, 조립 재개" /></label>
          </div>
        ) : (
          <div className="space-y-3 px-5 py-4">
            {!editing && (
              <div>
                <span className="label">한 줄로 붙여넣기 (선택) → 자동 채우기</span>
                <div className="flex gap-2">
                  <input className="input" value={raw} onChange={(e) => setRaw(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") autofill(); }}
                    placeholder="예: 기구개발팀 도면 전달 지연으로 목업 조립이 다음 주 화요일까지 밀릴 예정" />
                  <button className="btn-ghost shrink-0" disabled={!raw.trim()} onClick={autofill}><IconBring className="h-4 w-4" />자동 채우기</button>
                </div>
              </div>
            )}
            <div className="grid grid-cols-2 gap-3">
              <label className="col-span-2 block"><span className="label">과제</span>
                <select className="input" value={f.project_id} onChange={(e) => setF({ ...f, project_id: e.target.value })}>
                  <option value="">과제 선택</option>
                  {active.map((p) => <option key={p.project_id} value={p.project_id}>{projectLabel(p)}</option>)}
                </select></label>
              <label className="col-span-2 block"><span className="label">무엇이 막혔나요</span>
                <input className="input" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} placeholder="예: 타팀 기구설계 도면 전달 지연" /></label>
              <label className="block"><span className="label">분류</span>
                <select className="input" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value as BnCategory })}>
                  {BN_CATEGORIES.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
                </select></label>
              <label className="block"><span className="label">관련 부서·업체</span>
                <input className="input" value={f.counterparty} onChange={(e) => setF({ ...f, counterparty: e.target.value })} placeholder="예: 기구개발팀 / OO전자" /></label>
              <label className="block"><span className="label">최초 보고일 (D+N 기준)</span>
                <input type="date" className="input" value={f.reported_at} disabled={editing} onChange={(e) => setF({ ...f, reported_at: e.target.value })} /></label>
              <label className="block"><span className="label">해소 예정일</span>
                <input type="date" className="input" value={f.expected_resolve_date} onChange={(e) => setF({ ...f, expected_resolve_date: e.target.value })} /></label>
              <label className="col-span-2 block"><span className="label">영향 범위</span>
                <input className="input" value={f.impact_summary} onChange={(e) => setF({ ...f, impact_summary: e.target.value })} placeholder="예: 1차 프로토타입 조립 일정 5일 순연 예상" /></label>
            </div>
            <div className="text-xs text-fg-muted">{BN_CATEGORIES.find((c) => c.id === f.category)?.hint} · Slack 과제 채널에서 <span className="mono text-fg-secondary">@봇 병목 보고: …</span> 로도 등록할 수 있습니다.</div>
          </div>
        )}
        <div className="flex items-center justify-end gap-2 border-t border-line px-5 py-3">
          {resolving && initial?.status !== "escalated" && <button className="btn-danger mr-auto" disabled={busy} onClick={escalate}>팀장 개입 요청</button>}
          <button className="btn-ghost" onClick={onClose}>취소</button>
          {resolving
            ? <button className="btn-primary" disabled={busy} onClick={resolve}>병목 해소 처리</button>
            : <button className="btn-primary" disabled={busy || !f.title.trim() || !f.project_id} onClick={save}>{editing ? "저장" : "등록"}</button>}
        </div>
      </div>
    </div>
  );
}

/** 상태 점 6px (앰버 = 진행 중 3일 이상 · 레드 = 팀장 개입 필요 / 예정일 초과) */
// 1.6.1 (R6): 색만이 아니라 모양으로도 — ■ 팀장 개입·예정일 초과 · ▲ 3일 이상 · ○ 막 보고됨
export function BnDot({ alert }: { alert: string }) {
  if (alert === "red") return <StatusMark shape="stop" className="text-danger" title="팀장 개입 필요 또는 예정일 초과" />;
  if (alert === "amber") return <StatusMark shape="warn" className="text-warn" title="3일 이상 지연" />;
  return <StatusMark shape="idle" className="text-fg-subtle" title="보고됨" />;
}

// v0.8 아이디어방 → 정식 프로젝트 발의 모달
// 1) core/intake_brief.py 가 대화·첨부 PDF/PPT 로 초안 작성 (과제명 · EZT-26-XX · 추천 트랙 · 필요성/배경/문헌 근거 · 기술·재료 · 일정)
// 2) 팀장이 확인·수정 → [정식 과제 확정 및 Flow 시작] → lifecycle_stage=ACTIVE + 선택 트랙 파이프라인 착수
import { useEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import { api, type Brief, type PromoteDraft } from "../api/client";
import { useDialogFocus } from "../hooks/useDialogFocus";
import { useModalPresence } from "../lib/motion";
import { TactileIcon } from "./fx/TactileIcon";
import { trackAssetKey } from "../lib/tactileAssets";

const list = (v?: string[]) => (v ?? []).join(", ");
const split = (v: string) => v.split(/[,\n]/).map((x) => x.trim()).filter(Boolean);
const evText = (b: Brief) => (b.evidence ?? []).map((e) => (e.source ? `${e.point} — ${e.source}` : e.point)).join("\n");
const parseEv = (v: string) => v.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => {
  const [point, ...rest] = l.split(" — ");
  return { point: point.trim(), source: rest.join(" — ").trim() };
});

function Field({ label, children, wide = false }: { label: string; children: React.ReactNode; wide?: boolean }) {
  return (
    <label className={`block ${wide ? "col-span-2" : ""}`}>
      <span className="mb-1 block text-xs font-medium text-fg-muted">{label}</span>
      {children}
    </label>
  );
}

export default function PromoteModal({ projectId, onClose: closeNow, toast, onDone }: {
  projectId: string; onClose: () => void; toast: (t: string, tone?: "info" | "ok" | "err") => void; onDone: () => void;
}) {
  const { state: presence, close: onClose } = useModalPresence(closeNow); // 4.13.0 M-06: 닫힘 전환 180ms
  const [d, setD] = useState<PromoteDraft | null>(null);
  const [busy, setBusy] = useState(false);
  const dialogRef = useRef<HTMLDivElement>(null);
  useDialogFocus(dialogRef);
  const [f, setF] = useState({ title: "", code: "", track: "", necessity: "", background: "", evidence: "", tech: "",
    materials: "", weeks: 8, research: true });

  const fill = (x: PromoteDraft) => {
    setD(x);
    const b = x.brief || {};
    setF({ title: b.title || x.project_name, code: x.suggested_code, track: x.recommended_track, necessity: b.necessity || "",
      background: b.background || "", evidence: evText(b), tech: list(b.core_technologies), materials: list(b.materials_parts),
      weeks: b.total_weeks || 8, research: true });
  };
  useEffect(() => { api.promoteDraft(projectId).then(fill).catch((e) => toast(e.message, "err")); }, [projectId, toast]);
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === "Escape" && !busy) onClose(); };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [busy, onClose]);

  const draft = async () => {
    setBusy(true);
    try { fill(await api.generateDraft(projectId)); toast("발의 초안을 만들었습니다. 확인 후 고쳐 주세요.", "ok"); }
    catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };
  const submit = async () => {
    setBusy(true);
    try {
      await api.promoteWith(projectId, {
        track_type: f.track, run_research: f.research, project_code: f.code.trim().toUpperCase(),
        brief_updates: { title: f.title, necessity: f.necessity, background: f.background, evidence: parseEv(f.evidence),
          core_technologies: split(f.tech), materials_parts: split(f.materials), total_weeks: Number(f.weeks) || 8 },
      });
      toast(`정식 과제 ${f.code} 확정. ${f.research ? "심층리서치부터 Flow 를 시작합니다." : ""}`, "ok");
      onDone();
      onClose();
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
    setF((x) => ({ ...x, [k]: k === "research" ? (e.target as HTMLInputElement).checked : e.target.value }));
  const track = d?.tracks.find((t) => t.track_type === f.track);

  return (
    <div data-state={presence} className="scrim fixed inset-0 z-modal flex items-center justify-center bg-scrim/60 p-6" onMouseDown={(e) => { if (e.target === e.currentTarget && !busy) onClose(); }}>
      <div ref={dialogRef} role="dialog" aria-modal="true" aria-label="정식 프로젝트 등록" data-state={presence} className="modal flex max-h-[90vh] w-[760px] max-w-full flex-col border border-line-inspect bg-surface">
        <div className="flex h-12 shrink-0 items-center gap-2 border-b border-line px-5">
          <span className="text-xs font-medium text-fg-muted">Register</span>
          <span className="text-base font-semibold text-fg-strong">아이디어방 → 정식 프로젝트 등록</span>
          <button className="ml-auto rounded-md p-1 text-fg-muted hover:bg-surface-subtle" onClick={onClose} disabled={busy} aria-label="닫기"><X className="h-4 w-4" /></button>
        </div>
        {!d ? <div className="px-5 py-8 text-fg-muted">불러오는 중…</div> : (
          <div className="min-h-0 flex-1 overflow-y-auto">
            {!d.has_brief && (
              <div className="flex items-center gap-3 border-b border-line bg-surface px-5 py-3">
                <span className="flex-1 text-xs text-fg-secondary">아직 초안이 없습니다. 아이디어방의 대화와 첨부 PDF/PPT 를 분석해 초안을 자동으로 작성합니다 (30초~1분).</span>
                <button className="btn-primary shrink-0" disabled={busy} onClick={draft}>{busy ? "작성 중…" : "초안 자동 작성"}</button>
              </div>
            )}
            {d.has_brief && (
              <div className="flex items-center gap-3 border-b border-line px-5 py-2 text-xs text-fg-muted">
                AI 초안 · {d.brief.updated_at ? new Date(d.brief.updated_at).toLocaleString("ko-KR") : ""}
                <button className="btn-ghost ml-auto px-2 py-1 text-xs" disabled={busy} onClick={draft}>{busy ? "작성 중…" : "대화 반영해 다시 작성"}</button>
              </div>
            )}
            <div className="grid grid-cols-2 gap-4 px-5 py-4">
              <Field label="과제명" wide><input className="input" value={f.title} onChange={set("title")} /></Field>
              <Field label="정식 과제 코드"><input className="input mono" value={f.code} onChange={set("code")} placeholder="EZT-26-01" /></Field>
              {/* 4.17.0 트랙 선택 카드: 3D 아이콘(40px, 장식) + 이름. 같은 name 의 단일 선택이라 방향키로 옮긴다 */}
              <fieldset className="col-span-2">
                <legend className="mb-1 block text-xs font-medium text-fg-muted">트랙</legend>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
                  {d.tracks.map((t) => {
                    const on = f.track === t.track_type;
                    const art = trackAssetKey(t.track_type, t.name);
                    return (
                      <label key={t.track_type}
                        className={`press-card flex min-h-[44px] cursor-pointer flex-col items-start gap-1.5 rounded-xl border px-3 py-2.5 text-sm has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-accent-line ${
                          on ? "border-accent-line bg-accent-softer text-fg-strong" : "border-line bg-surface text-fg-secondary hover:border-line-strong"}`}>
                        <input type="radio" name="promote-track" className="sr-only" value={t.track_type} checked={on}
                          onChange={() => setF((x) => ({ ...x, track: t.track_type }))} />
                        {art && <TactileIcon key={on ? "on" : "off"} track={art} size={40} className={on ? "tactile-pick" : ""} />}
                        <span className="font-medium leading-snug">{t.name}</span>
                        {t.track_type === d.recommended_track && <span className="chip" data-tone="accent">추천</span>}
                      </label>
                    );
                  })}
                </div>
              </fieldset>
              {track && <div className="col-span-2 -mt-2 text-xs text-fg-muted">단계: {track.stages.map((s) => s.label).join(" → ")} · 제외: {track.excluded_label}</div>}
              <Field label="필요성" wide><textarea className="input h-20" value={f.necessity} onChange={set("necessity")} /></Field>
              <Field label="배경 · 기존 기술의 한계" wide><textarea className="input h-16" value={f.background} onChange={set("background")} /></Field>
              <Field label="문헌적 근거 (한 줄에 하나 · '내용 — 출처')" wide><textarea className="input mono h-24" value={f.evidence} onChange={set("evidence")} /></Field>
              <Field label="필요 기술 (쉼표)"><input className="input" value={f.tech} onChange={set("tech")} /></Field>
              <Field label="재료 · 부품 (쉼표)"><input className="input" value={f.materials} onChange={set("materials")} /></Field>
              <Field label="개략 일정 (주)"><input className="input mono w-28" type="number" min={1} value={f.weeks} onChange={set("weeks")} /></Field>
              <label className="flex items-end gap-2 pb-1.5 text-xs text-fg-secondary">
                <input type="checkbox" checked={f.research} onChange={set("research")} /> 확정 즉시 심층리서치(Flow) 시작
              </label>
            </div>
          </div>
        )}
        <div className="flex shrink-0 items-center gap-2 border-t border-line px-5 py-3">
          <span className="text-xs text-fg-muted">확정하면 정식 과제로 바뀌고 제안서 · 자유의견이 리서치 · 전문 에이전트에 넘어갑니다.</span>
          <button className="btn-ghost ml-auto" onClick={onClose} disabled={busy}>취소</button>
          <button className="btn-primary" disabled={busy || !d || !f.track || !f.title.trim()} onClick={submit}>정식 프로젝트 등록 및 Flow 시작</button>
        </div>
      </div>
    </div>
  );
}

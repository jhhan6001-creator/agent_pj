// Platform 1.7.0 [캐릭터 꾸미기] — PC 는 모달, 모바일은 바텀 시트
//  1) 전체 테마 프리셋 4종  2) 에이전트별 색 · 소품 · 표시 별명  3) 개인 아바타(PNG·JPG·GIF·SVG ≤512KB → 64×64 PNG)
//  저장하면 내 계정(이메일)에만 적용되고 PC·모바일 어디서 접속해도 같게 보인다. 다른 팀원 화면은 바뀌지 않는다.
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { IconUpload } from "./icons/AxIcons";
import type { AgentLook, OfficePreset, UiPrefs } from "../api/client";
import { useUiPrefs } from "../hooks/useUiPrefs";
import MobileBottomSheet from "./MobileBottomSheet";
import Character from "./office/Character";
import { ACCESSORY_LABEL, OFFICE_AGENTS, PALETTE, PRESET_LABEL, lookOf, toAvatar } from "./office/agents";
import { useDialogFocus } from "../hooks/useDialogFocus";
import { usePresence } from "../lib/motion";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
const PRESETS: OfficePreset[] = ["minimal", "pixel", "mascot", "geometric"];

function Body({ draft, setDraft, toast }: { draft: UiPrefs; setDraft: (p: UiPrefs) => void; toast: Toast }) {
  const [agent, setAgent] = useState(OFFICE_AGENTS[0].id);
  const meta = OFFICE_AGENTS.find((a) => a.id === agent)!;
  const cur: AgentLook = draft.agents[agent] ?? {};
  const look = lookOf(meta, cur);
  const patch = (p: Partial<AgentLook>) => {
    const next: AgentLook = { ...cur, ...p };
    (Object.keys(next) as (keyof AgentLook)[]).forEach((k) => { if (!next[k]) delete next[k]; });
    setDraft({ ...draft, agents: { ...draft.agents, [agent]: next } });
  };
  const upload = async (f?: File) => {
    if (!f) return;
    try { patch({ avatar: await toAvatar(f) }); } catch (e: any) { toast(e.message, "err"); }
  };
  return (
    <div className="space-y-5 px-5 py-4 max-md:px-4">
      <fieldset>
        <legend className="label">1. 전체 테마</legend>
        <div className="grid grid-cols-4 gap-2 max-md:grid-cols-2">
          {PRESETS.map((p) => (
            <button key={p} onClick={() => setDraft({ ...draft, preset: p })} aria-pressed={draft.preset === p}
              className={`touch flex flex-col items-center gap-1 rounded-md border px-2 py-2 text-xs transition-colors ${
                draft.preset === p ? "border-accent-line text-fg-strong" : "border-line text-fg-muted hover:border-line-strong"}`}>
              <svg viewBox="-40 -48 80 54" width={80} height={54} aria-hidden>
                {[-22, 0, 22].map((dx, i) => {
                  const m = OFFICE_AGENTS[[3, 4, 7][i]];
                  const l = lookOf(m, draft.agents[m.id]);
                  return <g key={dx} transform={`translate(${dx},0)`}><Character meta={m} preset={p} {...l} state="working" uid={`pv-${p}-${i}`} /></g>;
                })}
              </svg>
              {PRESET_LABEL[p]}
            </button>
          ))}
        </div>
      </fieldset>

      <fieldset>
        <legend className="label">2. 에이전트별 설정</legend>
        <div className="no-scrollbar flex gap-1 overflow-x-auto pb-1" role="tablist" aria-label="에이전트 선택">
          {OFFICE_AGENTS.map((a) => (
            <button key={a.id} role="tab" aria-selected={agent === a.id} onClick={() => setAgent(a.id)}
              className={`touch flex shrink-0 flex-col items-center rounded-md border px-1.5 pt-1 text-xs ${
                agent === a.id ? "border-accent-line text-fg-strong" : "border-line text-fg-muted"}`}>
              <svg viewBox="-18 -46 36 50" width={30} height={42} aria-hidden>
                <Character meta={a} preset={draft.preset} {...lookOf(a, draft.agents[a.id])} state="working" uid={`tab-${a.id}`} />
              </svg>
              <span className="pb-1">{draft.agents[a.id]?.nickname || a.label}</span>
            </button>
          ))}
        </div>
        <div className="mt-3 grid gap-4 md:grid-cols-[120px_1fr]">
          <div className="flex items-center justify-center border border-line bg-surface py-3 max-md:hidden">
            <svg viewBox="-24 -50 48 56" width={96} height={112} aria-label={`${meta.label} 미리보기`}>
              <Character meta={meta} preset={draft.preset} {...look} state="working" uid="big" />
            </svg>
          </div>
          <div className="space-y-3">
            <div>
              <div className="mb-1 text-xs text-fg-muted">색</div>
              <div className="flex flex-wrap gap-1.5">
                {PALETTE.map((c) => (
                  <button key={c} onClick={() => patch({ color: c === meta.color ? "" : c })} aria-label={`색 ${c}`} aria-pressed={look.color === c}
                    className={`h-8 w-8 rounded-md border ${look.color === c ? "border-fg-strong" : "border-line"}`} style={{ background: c }} />
                ))}
              </div>
            </div>
            <div>
              <div className="mb-1 text-xs text-fg-muted">소품</div>
              <div className="flex flex-wrap gap-1.5">
                {Object.entries(ACCESSORY_LABEL).map(([k, label]) => (
                  <button key={k || "none"} onClick={() => patch({ accessory: k })} aria-pressed={look.accessory === k}
                    className={`touch rounded-md border px-2.5 py-1 text-sm ${look.accessory === k ? "border-accent-line text-fg-strong" : "border-line text-fg-muted"}`}>{label}</button>
                ))}
              </div>
            </div>
            <label className="block"><span className="mb-1 block text-xs text-fg-muted">표시 별명 (선택 · 12자)</span>
              <input className="input" maxLength={12} value={cur.nickname ?? ""} placeholder={meta.label}
                onChange={(e) => patch({ nickname: e.target.value })} /></label>
            <div>
              <div className="mb-1 text-xs text-fg-muted">내 이미지 (512KB 이하)</div>
              <div className="flex flex-wrap items-center gap-2">
                <label className="btn-ghost touch cursor-pointer"><IconUpload className="h-4 w-4" />이미지 선택
                  <input type="file" className="sr-only" accept="image/png,image/jpeg,image/gif,image/svg+xml,image/webp"
                    onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ""; }} /></label>
                {cur.avatar && <button className="btn-ghost touch" onClick={() => patch({ avatar: "" })}>이미지 지우기</button>}
              </div>
            </div>
          </div>
        </div>
      </fieldset>
      <p className="text-xs text-fg-muted">내 화면에만 적용</p>
    </div>
  );
}

export default function CharacterCustomizer({ open, onClose, mobile, toast }: { open: boolean; onClose: () => void; mobile: boolean; toast: Toast }) {
  const { prefs, save } = useUiPrefs();
  const [draft, setDraft] = useState<UiPrefs>(prefs);
  const [busy, setBusy] = useState(false);
  const dialogRef = useRef<HTMLDivElement>(null);
  const { mounted, state: presence } = usePresence(open, 180); // 4.13.0 M-06: 닫힘 전환 180ms
  useDialogFocus(dialogRef, { enabled: open && !mobile, onEscape: () => { if (!busy) onClose(); } });
  useEffect(() => { if (open) setDraft(prefs); }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const submit = async () => {
    setBusy(true);
    try { await save(draft); toast("캐릭터 설정을 저장했습니다.", "ok"); onClose(); }
    catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };
  const footer = (
    <div className="flex gap-2 max-md:grid max-md:grid-cols-3">
      <button className="btn-ghost justify-center md:mr-auto" onClick={() => setDraft({ ...draft, preset: "minimal", agents: {} })}>기본값</button>
      <button className="btn-ghost justify-center" onClick={onClose}>취소</button>
      <button className="btn-primary justify-center" disabled={busy} onClick={submit}>저장</button>
    </div>
  );
  if (mobile) {
    return <MobileBottomSheet open={open} onClose={onClose} title="캐릭터 꾸미기" snap footer={footer}>
      {open && <Body draft={draft} setDraft={setDraft} toast={toast} />}
    </MobileBottomSheet>;
  }
  if (!mounted) return null;
  // 사무실 캐릭터 층(z-index)과 섞이지 않도록 body 바로 아래에 띄운다
  return createPortal(
    <div data-state={presence} className="scrim fixed inset-0 z-modal flex items-center justify-center bg-scrim/60 p-6" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={dialogRef} role="dialog" aria-modal="true" aria-label="캐릭터 꾸미기" data-state={presence} className="modal flex max-h-[90vh] w-[760px] max-w-full flex-col border border-line-inspect bg-surface">
        <div className="flex h-12 shrink-0 items-center border-b border-line px-5">
          <span className="text-base font-semibold text-fg-strong">캐릭터 꾸미기</span>
          <button className="ml-auto rounded-md p-1 text-fg-muted hover:bg-surface-subtle" onClick={onClose} aria-label="닫기"><X className="h-4 w-4" /></button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto"><Body draft={draft} setDraft={setDraft} toast={toast} /></div>
        <div className="shrink-0 border-t border-line px-5 py-3">{footer}</div>
      </div>
    </div>,
    document.body,
  );
}

// Platform 1.7.0 [캐릭터 꾸미기] — PC 는 가운데 창, 휴대폰은 아래 시트
//  1) 전체 테마 프리셋 4종  2) 에이전트별 색 · 소품 · 표시 별명  3) 개인 아바타(PNG·JPG·GIF·SVG ≤512KB → 64×64 PNG)
//  저장하면 내 계정(이메일)에만 적용되고 PC·모바일 어디서 접속해도 같게 보인다. 다른 팀원 화면은 바뀌지 않는다.
import { useState, type Dispatch, type SetStateAction } from "react";
import { Check } from "lucide-react";
import { IconUpload } from "./icons/AxIcons";
import type { AgentLook, OfficePreset, UiPrefs } from "../api/client";
import { useUiPrefs } from "../hooks/useUiPrefs";
import Character from "./office/Character";
import { hasSprite } from "./office/sprites";
import { ACCESSORY_LABEL, OFFICE_AGENTS, PALETTE, PRESET_LABEL, lookOf, toAvatar, toBodyImage } from "./office/agents";
import { SegChoice } from "./SegTabs";
import { SheetDialog, useSheet } from "./SheetDialog";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
const PRESETS: OfficePreset[] = ["minimal", "pixel", "mascot", "geometric"];

function Body({ draft, setDraft, toast, uploading, setUploading }: {
  draft: UiPrefs; setDraft: Dispatch<SetStateAction<UiPrefs>>; toast: Toast;
  uploading: boolean; setUploading: (value: boolean) => void;
}) {
  const [agent, setAgent] = useState(OFFICE_AGENTS[0].id);
  const meta = OFFICE_AGENTS.find((a) => a.id === agent)!;
  const cur: AgentLook = draft.agents[agent] ?? {};
  const look = lookOf(meta, cur);
  const [pose, setPose] = useState<"idle" | "working" | "review" | "error">("working");
  const canStudio = draft.preset === "minimal" && hasSprite(agent) && !cur.avatar && !cur.bodyImage;
  const isStudio = canStudio && !look.classic;
  const patch = (p: Partial<AgentLook>) => {
    setDraft(previous => {
      const next: AgentLook = { ...previous.agents[agent], ...p };
      (Object.keys(next) as (keyof AgentLook)[]).forEach(k => { if (!next[k] && k !== "classic") delete next[k]; });
      return { ...previous, agents: { ...previous.agents, [agent]: next } };
    });
  };
  const upload = async (f: File | undefined, fullBody = false) => {
    if (!f || uploading) return;
    setUploading(true);
    try {
      if (fullBody) patch({ bodyImage: await toBodyImage(f) });
      else patch({ avatar: await toAvatar(f), bodyImage: "" });
    } catch (error) {
      toast(error instanceof Error ? error.message : "그림을 읽을 수 없습니다.", "err");
    } finally {
      setUploading(false);
    }
  };
  return (
    <div className="win-form">
      <fieldset className="wide">
        <legend className="label">전체 모양</legend>
        <div className="pick-cards" data-center>
          {PRESETS.map((p) => (
            <label key={p} className="pick-card press-card" data-on={draft.preset === p || undefined}>
              <input type="radio" name="office-preset" className="sr-only" checked={draft.preset === p} onChange={() => setDraft({ ...draft, preset: p })} />
              <svg viewBox="-40 -48 80 54" width={96} height={65} aria-hidden>
                {[-22, 0, 22].map((dx, i) => {
                  const m = OFFICE_AGENTS[[3, 4, 7][i]];
                  const l = lookOf(m, draft.agents[m.id]);
                  return <g key={dx} transform={`translate(${dx},0)`}><Character meta={m} preset={p} {...l} state="working" uid={`pv-${p}-${i}`} /></g>;
                })}
              </svg>
              <b>{PRESET_LABEL[p]}</b>
            </label>
          ))}
        </div>
      </fieldset>

      <fieldset className="wide">
        <legend className="label">한 명씩 바꾸기</legend>
        <div className="look-agents" role="radiogroup" aria-label="바꿀 에이전트">
          {OFFICE_AGENTS.map((a) => (
            <label key={a.id} data-on={agent === a.id || undefined}>
              <input type="radio" name="office-agent" className="sr-only" checked={agent === a.id} onChange={() => setAgent(a.id)} />
              <svg viewBox="-18 -46 36 50" width={30} height={42} aria-hidden>
                <Character meta={a} preset={draft.preset} {...lookOf(a, draft.agents[a.id])} state="working" uid={`tab-${a.id}`} />
              </svg>
              <span>{draft.agents[a.id]?.nickname || a.label}</span>
            </label>
          ))}
        </div>
        <div className="look">
          <div className="look-stage">
            <svg viewBox="-24 -50 48 56" width={120} height={140} role="img" aria-label={`${meta.label} 미리보기`}>
              <Character meta={meta} preset={draft.preset} {...look} state={pose} uid="big" big />
            </svg>
            <SegChoice size="sm" wrap label="포즈 미리보기" value={pose}
              items={[{ id: "idle", label: "대기" }, { id: "working", label: "작업" }, { id: "review", label: "검토" }, { id: "error", label: "오류" }]}
              onChange={key => setPose(key as typeof pose)} />
          </div>
          <div className="look-form">
            <div>
              <span className="label">캐릭터 외형</span>
              <div className="flex flex-wrap items-center gap-2">
                <label className="btn-ghost touch cursor-pointer focus-within:outline focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-accent">
                  <IconUpload className="h-4 w-4" />전신 이미지 선택
                  <input type="file" disabled={uploading} className="sr-only" accept="image/png,image/jpeg,image/webp"
                    onChange={e => { void upload(e.target.files?.[0], true); e.target.value = ""; }} />
                </label>
                {cur.bodyImage && <button type="button" className="btn-quiet" onClick={() => patch({ bodyImage: "" })}>전신 이미지 빼기</button>}
                {canStudio &&
                  <button type="button" className="btn-quiet" onClick={() => patch({ classic: !look.classic })}>{look.classic ? "Blender 캐릭터 적용" : "기존 캐릭터 적용"}</button>}
              </div>
              <small>2MB 이하 이미지 · 발밑을 기준으로 전체 그림을 맞춥니다.</small>
            </div>
            <fieldset disabled={!!cur.bodyImage}>
            <div role="radiogroup" aria-label="색"><span className="label">색</span>
              <div className="flex flex-wrap gap-2">
                {PALETTE.map((c, i) => (
                  <label key={c} className="look-dot" data-on={look.color === c || undefined} style={{ backgroundColor: c }}>
                    <input type="radio" name="office-color" className="sr-only" checked={look.color === c} aria-label={`색 ${i + 1}`} onChange={() => patch({ color: c === meta.color ? "" : c })} />
                    {look.color === c && <Check className="h-4 w-4" aria-hidden />}
                  </label>
                ))}
              </div>
            </div>
            </fieldset>
            <fieldset disabled={!!cur.bodyImage || isStudio}>
              <span className="label">소품{isStudio && <span>기존 캐릭터에서 고를 수 있습니다</span>}</span>
              <SegChoice size="sm" wrap label="소품" value={(!isStudio && look.accessory) || "none"} onChange={(k) => patch({ accessory: k === "none" ? "" : k })}
                items={Object.entries(ACCESSORY_LABEL).map(([k, label]) => ({ id: k || "none", label }))} />
            </fieldset>
            <label><span className="label">별명<span>선택, 12자까지</span></span>
              <input className="input" maxLength={12} value={cur.nickname ?? ""} placeholder={meta.label} onChange={(e) => patch({ nickname: e.target.value })} /></label>
            <div><span className="label">얼굴 이미지<span>선택, 512KB까지</span></span>
              <div className="flex flex-wrap items-center gap-1">
                <label className="btn-ghost touch cursor-pointer focus-within:outline focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-accent"><IconUpload className="h-4 w-4" />그림 고르기
                  <input type="file" disabled={uploading} className="sr-only" accept="image/png,image/jpeg,image/gif,image/svg+xml,image/webp"
                    onChange={(e) => { void upload(e.target.files?.[0]); e.target.value = ""; }} /></label>
                {cur.avatar && <button type="button" className="btn-quiet" onClick={() => patch({ avatar: "" })}>그림 빼기</button>}
              </div></div>
          </div>
        </div>
      </fieldset>
    </div>
  );
}

export default function CharacterCustomizer(p: { open: boolean; onClose: () => void; toast: Toast }) {
  return p.open ? <Customizer onClose={p.onClose} toast={p.toast} /> : null;
}

function Customizer({ onClose, toast }: { onClose: () => void; toast: Toast }) {
  const sheet = useSheet(onClose);
  const { prefs, save } = useUiPrefs();
  const [draft, setDraft] = useState<UiPrefs>(prefs);
  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState(false);
  const submit = async () => {
    setBusy(true);
    try { await save(draft); toast("캐릭터 설정을 저장했습니다.", "ok"); sheet.close(); }
    catch (e: any) { toast(e.message, "err"); setBusy(false); }
  };
  return (
    <SheetDialog sheet={sheet} title="캐릭터 꾸미기" width={760} locked={busy} note="내 화면에서만 바뀝니다" footer={<>
      <button type="button" className="btn-quiet" disabled={busy} onClick={() => setDraft({ ...draft, preset: "minimal", agents: {} })}>처음 모양으로</button>
      <button type="button" className="btn-ghost" disabled={busy} onClick={sheet.close}>취소</button>
      <button type="button" className="btn-primary" disabled={busy || uploading} onClick={() => void submit()}>{busy ? "저장 중" : "저장"}</button>
    </>}>
      <Body draft={draft} setDraft={setDraft} toast={toast} uploading={uploading} setUploading={setUploading} />
    </SheetDialog>
  );
}

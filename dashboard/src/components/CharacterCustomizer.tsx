// [캐릭터 꾸미기] — PC 는 가운데 창, 휴대폰은 아래 시트. 에이전트마다 색과 별명을 바꾼다
//  저장하면 내 계정(이메일)에만 적용되고 PC·모바일 어디서 접속해도 같게 보인다. 다른 팀원 화면은 바뀌지 않는다.
//  4.58.0 (ADR 060): 모습은 Blender 캐릭터 한 가지라 테마 · 소품 · 그림 올리기를 없앴다. 예전에 저장한 값은 지우지 않고 그대로 되돌려 저장한다
import { useState, type Dispatch, type SetStateAction } from "react";
import { Check } from "lucide-react";
import type { AgentLook, UiPrefs } from "../api/client";
import { useUiPrefs } from "../hooks/useUiPrefs";
import Character from "./office/Character";
import { OFFICE_AGENTS, PALETTE, lookOf, type OfficeState } from "./office/agents";
import { SegChoice } from "./SegTabs";
import { SheetDialog, useSheet } from "./SheetDialog";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

const without = (look: AgentLook, ...keys: (keyof AgentLook)[]) => { const next = { ...look }; keys.forEach((k) => delete next[k]); return next; };

function Body({ draft, setDraft }: { draft: UiPrefs; setDraft: Dispatch<SetStateAction<UiPrefs>> }) {
  const [agent, setAgent] = useState(OFFICE_AGENTS[0].id);
  const [pose, setPose] = useState<OfficeState>("working");
  const meta = OFFICE_AGENTS.find((a) => a.id === agent)!;
  const cur: AgentLook = draft.agents[agent] ?? {};
  const look = lookOf(meta, cur);
  /** 빈 값이면 그 항목을 뺀다(= 기본값) */
  const set = (key: keyof AgentLook, value: string) => setDraft((prev) => {
    const old = prev.agents[agent] ?? {};
    return { ...prev, agents: { ...prev.agents, [agent]: value ? { ...old, [key]: value } : without(old, key) } };
  });
  return (
    <div className="win-form">
      <fieldset className="wide">
        <legend className="label">에이전트</legend>
        <div className="look-agents" role="radiogroup" aria-label="바꿀 에이전트">
          {OFFICE_AGENTS.map((a) => (
            <label key={a.id} data-on={agent === a.id || undefined}>
              <input type="radio" name="office-agent" className="sr-only" checked={agent === a.id} onChange={() => setAgent(a.id)} />
              <svg viewBox="-18 -46 36 50" width={30} height={42} aria-hidden>
                <Character meta={a} color={lookOf(a, draft.agents[a.id]).color} state="idle" uid={`tab-${a.id}`} />
              </svg>
              <span>{draft.agents[a.id]?.nickname || a.label}</span>
            </label>
          ))}
        </div>
        <div className="look">
          <div className="look-stage">
            <svg viewBox="-24 -50 48 56" width={120} height={140} role="img" aria-label={`${meta.label} 미리보기`}>
              <Character meta={meta} color={look.color} state={pose} uid="big" big />
            </svg>
            <SegChoice size="sm" wrap label="포즈 미리보기" value={pose}
              items={[{ id: "idle", label: "대기" }, { id: "working", label: "작업" }, { id: "review", label: "검토" }, { id: "error", label: "오류" }]}
              onChange={(key) => setPose(key as OfficeState)} />
          </div>
          <div className="look-form">
            <div role="radiogroup" aria-label="색"><span className="label">색</span>
              <div className="flex flex-wrap gap-2">
                {PALETTE.map((c, i) => (
                  <label key={c} className="look-dot" data-on={look.color === c || undefined} style={{ backgroundColor: c }}>
                    <input type="radio" name="office-color" className="sr-only" checked={look.color === c} aria-label={`색 ${i + 1}`} onChange={() => set("color", c === meta.color ? "" : c)} />
                    {look.color === c && <Check className="h-4 w-4" aria-hidden />}
                  </label>
                ))}
              </div>
            </div>
            <label><span className="label">별명<span>선택, 12자까지</span></span>
              <input className="input" maxLength={12} value={cur.nickname ?? ""} placeholder={meta.label} onChange={(e) => set("nickname", e.target.value)} /></label>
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
  const submit = async () => {
    setBusy(true);
    try { await save(draft); toast("캐릭터 설정을 저장했습니다.", "ok"); sheet.close(); }
    catch (e: any) { toast(e.message, "err"); setBusy(false); }
  };
  return (
    <SheetDialog sheet={sheet} title="캐릭터 꾸미기" width={760} locked={busy} note="내 화면에서만 바뀝니다" footer={<>
      <button type="button" className="btn-quiet" disabled={busy} onClick={() => setDraft({ ...draft, agents: Object.fromEntries(Object.entries(draft.agents).map(([id, look]) => [id, without(look, "color", "nickname")])) })}>처음 색으로</button>
      <button type="button" className="btn-ghost" disabled={busy} onClick={sheet.close}>취소</button>
      <button type="button" className="btn-primary" disabled={busy} onClick={() => void submit()}>{busy ? "저장 중" : "저장"}</button>
    </>}>
      <Body draft={draft} setDraft={setDraft} />
    </SheetDialog>
  );
}

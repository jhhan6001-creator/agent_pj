// Platform 4.30.0 · 판본 띠 (ADR 050): 회로 · 설계함 · 펌웨어 빌드가 함께 쓰는 「어느 판본을 보고 있나」
//  새것이 왼쪽. 판본마다 붙은 표시가 그 판본의 결과라서, 열어 보지 않아도 어느 판본에서 걸렸는지 보인다(괜찮은 판본에는 표시가 없다).
//  오래된 판본은 고르기 한 칸에 모으고, 고른 판본을 누가 언제 올렸는지는 띠 끝에 적는다.
//  제안서처럼 띠가 필요 없는 곳은 고르는 칸(VersionPick)만 쓴다.
import type { ReactNode } from "react";
import type { State } from "../lib/bench";
import { StatusMark } from "./Glyphs";
import { SegChoice } from "./SegTabs";
import { Word } from "./ui";

export interface VersionItem { id: string; name: string; state?: State | null }

/** 표시는 색과 모양으로, 낭독기에는 글자로 */
const Mark = ({ state }: { state?: State | null }) => (state ? (
  <>
    {state.shape && <span className="word" data-tone={state.tone}><StatusMark shape={state.shape} /></span>}
    <span className="sr-only">{state.text}</span>
  </>
) : null);

interface PickProps {
  label: string; items: VersionItem[]; value: string; onChange: (id: string) => void; max?: number;
  /** 띠에 늘어선 것을 부르는 말 */ noun?: string; /** 이름이 긴 띠(실행 시각)는 휴대폰에서 고르기 한 칸으로 모은다 */ compact?: boolean;
}

/** 판본 고르기: 새것 몇 개는 바로 누르고, 나머지는 고르기 한 칸에 모은다 */
export function VersionPick({ label, items, value, onChange, max = 5, noun = "판본", compact = false }: PickProps) {
  const shown = compact && items.length > 1 ? [] : items.slice(0, max), older = items.slice(shown.length);
  const old = older.some((i) => i.id === value);
  return (
    <div className="versions-pick">
      {items.length === 1 ? (
        <span className="versions-one"><b className="num">{items[0].name}</b>{items[0].state?.shape && <Word tone={items[0].state.tone} shape={items[0].state.shape}>{items[0].state.text}</Word>}</span>
      ) : shown.length > 0 && (
        <SegChoice size="sm" label={noun === label ? label : `${label} ${noun}`} value={value} onChange={onChange}
          items={shown.map((i) => ({ id: i.id, label: <span className="num">{i.name}</span>, badge: <Mark state={i.state} />, title: i.state?.text }))} />
      )}
      {older.length > 0 && (
        <select className="input versions-old" aria-label={!shown.length ? label : noun === label ? `이전 ${noun}` : `${label} 이전 ${noun}`} data-on={old || undefined} value={old ? value : ""} onChange={(e) => onChange(e.target.value)}>
          {shown.length > 0 && <option value="" disabled>이전 {noun} {older.length}개</option>}
          {older.map((i) => <option key={i.id} value={i.id}>{i.name}{i.state?.text ? ` (${i.state.text})` : ""}</option>)}
        </select>
      )}
    </div>
  );
}

export default function VersionStrip({ note, busy = false, ...pick }: PickProps & { /** 고른 판본: 누가 · 언제 · 얼마나 */ note?: ReactNode; busy?: boolean }) {
  return (
    <div className="versions" aria-busy={busy || undefined}>
      <span className="versions-name">{pick.label}</span>
      <VersionPick {...pick} />
      {note && pick.items.some((i) => i.id === pick.value) && <div className="shelf-meta versions-note">{note}</div>}
    </div>
  );
}

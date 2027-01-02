// Platform 4.30.0 · 맞춤 검사 목록 (ADR 050): 홀의 편차와 외곽의 간격을 「기준의 몇 배」로 바꿔 한 기준선에 세운다(과제 목표와 같은 읽는 법)
//  벗어난 곳이 먼저, 기준 안에 든 곳은 한 줄로 접는다. 줄을 누르면 도면이 그 자리로 가고, 남거나 모자란 만큼이 줄 아래에 펼쳐진다.
import { useState, type CSSProperties } from "react";
import { ChevronDown } from "lucide-react";
import type { DesignItem } from "../../api/client";
import { fitNote, fitRatio, fitText, isCheck, isGap, pointName, pointSize, sourceText, spotKey, spotState } from "../../lib/bench";
import { axisSpan } from "../../lib/goals";
import { knit } from "../../lib/text";
import { StatusMark } from "../Glyphs";
import { Fold } from "../motion";
import { Word } from "../ui";

const RANK: Record<string, number> = { fail: 0, undetermined: 1, pass: 2, na: 3 };

export default function FitList({ items, picked, onPick }: { items: DesignItem[]; picked: string; onPick: (key: string) => void }) {
  const [more, setMore] = useState<boolean | null>(null);
  const checks = items.filter(isCheck).map((it) => ({ it, ratio: fitRatio(it) }))
    .sort((a, b) => RANK[a.it.status] - RANK[b.it.status] || (a.it.status === "fail" ? (b.ratio ?? 0) - (a.ratio ?? 0) : a.it.no - b.it.no));
  const rest = items.filter((it) => !isCheck(it) && it.status !== "pass");
  const span = axisSpan(Math.max(0, ...checks.map((c) => c.ratio ?? 0)));
  const ruled = checks.some((c) => c.ratio !== null);
  const loud = checks.filter((c) => c.it.status !== "pass"), fine = checks.filter((c) => c.it.status === "pass");
  const open = more ?? (!loud.length || fine.some((c) => spotKey(c.it) === picked));
  const row = ({ it, ratio }: (typeof checks)[number]) => <FitRow key={it.id} it={it} ratio={ratio} span={span} ruled={ruled} on={spotKey(it) === picked} onPick={() => onPick(spotKey(it))} />;
  return (
    <div className="fits" style={{ "--goal": `${100 / span}%` } as CSSProperties}>
      {ruled && <div className="fit-axis" aria-hidden><span className="goal-bar"><em>기준</em></span></div>}
      {loud.length > 0 && <ul>{loud.map(row)}</ul>}
      {fine.length > 0 && loud.length > 0 && (
        <button type="button" className="fit-more" aria-expanded={open} onClick={() => setMore(!open)}>기준 안에 든 {fine.length}곳<ChevronDown className="roster-turn h-4 w-4" aria-hidden /></button>
      )}
      {fine.length > 0 && <Fold open={open} lazy><ul>{fine.map(row)}</ul></Fold>}
      {rest.length > 0 && (
        <ul className="fit-rest">{rest.map((it) => <li key={it.id}><Word tone="warn" shape="warn" wrap>{it.title}</Word><p>{knit(it.detail)}</p></li>)}</ul>
      )}
    </div>
  );
}

function FitRow({ it, ratio, span, ruled, on, onPick }: { it: DesignItem; ratio: number | null; span: number; ruled: boolean; on: boolean; onPick: () => void }) {
  const s = spotState(it), text = fitText(it);
  return (
    <li className="fit" data-on={on || undefined} data-status={it.status}>
      <button type="button" aria-expanded={on} onClick={onPick}>
        <span className="fit-name"><b>{pointName(it.title)}</b><small>{isGap(it) ? "공차를 뺀 값" : pointSize(it.title)}</small></span>
        {ruled && (
          <span className="goal-bar" data-side={ratio !== null && ratio > 1 ? "over" : undefined} style={{ "--to": `${ratio === null ? 0 : (Math.min(ratio, span) / span) * 100}%` } as CSSProperties} aria-hidden>
            {ratio !== null && <><i /><i /></>}
          </span>
        )}
        <span className="fit-value num"><b data-tone={s.shape && s.tone}>{s.shape && <StatusMark shape={s.shape} />}{text?.value ?? "값 없음"}</b><small>{text?.rule || s.text}</small></span>
        <span className="sr-only">{s.text}</span>
      </button>
      <Fold open={on} lazy><p className="fit-note">{fitNote(it)}</p>{it.source && <p className="fit-note num">{sourceText(it.source)}</p>}</Fold>
    </li>
  );
}

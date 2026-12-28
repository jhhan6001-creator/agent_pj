// Platform 4.30.0 · 도면을 겹치기 전에 사람이 정할 것 (ADR 050). 무대가 놓일 자리에서 묻고, 답하면 그 자리에 도면이 겹쳐진다.
//  글로 고르게 하지 않는다: 단위는 하우징과 나란한 실제 크기로, 방향은 놓인 모습으로 보고 고른다.
import { useState, type ReactNode } from "react";
import type { DesignAlignCandidate, DesignFile, DesignResult } from "../../api/client";
import { turnText } from "../../lib/bench";
import { MiniPlan } from "./PlaneStage";

export function StageAsk({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return <div className="stage-ask"><h3>{title}</h3>{children}{action && <div className="stage-ask-end">{action}</div>}</div>;
}

const size = (s: [number, number]) => `${s[0].toLocaleString("ko-KR")} × ${s[1].toLocaleString("ko-KR")} mm`;

/** 단위가 없는 도면: mm 로 본 크기와 inch 로 본 크기를 상대 도면 곁에 같은 비율로 그린다 */
export function UnitsAsk({ file, other, onPick }: { file: DesignFile; other?: DesignFile; onPick: (units: "mm" | "inch") => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const as = file.summary.size_if, beside = other?.summary.size_mm ?? null;
  if (!as) return null;
  const pick = (u: "mm" | "inch") => { setBusy(true); void onPick(u).finally(() => setBusy(false)); };
  return (
    <StageAsk title={`${file.kind_label} ${file.revision} 도면에 단위가 적혀 있지 않습니다`}>
      <p>{beside && other ? `${other.kind_label} ${other.revision}(${size(beside)}) 곁에 놓아 보았습니다. 맞는 크기를 골라 주세요.` : "맞는 크기를 골라 주세요."}</p>
      <div className="stage-picks">
        {(["mm", "inch"] as const).map((u) => (
          <button key={u} type="button" disabled={busy} onClick={() => pick(u)}>
            <SizeGuess own={as[u]} other={beside} />
            <b>{u}</b><small className="num">{size(as[u])}</small>
          </button>
        ))}
      </div>
    </StageAsk>
  );
}
function SizeGuess({ own, other }: { own: [number, number]; other: [number, number] | null }) {
  const W = Math.max(own[0], other?.[0] ?? 0), H = Math.max(own[1], other?.[1] ?? 0), m = Math.max(W, H) * 0.06;
  const box = ([w, h]: [number, number], cls: string) => <rect className={cls} x={-w / 2} y={-h / 2} width={w} height={h} rx={Math.min(w, h) * 0.05} />;
  return <svg viewBox={`${-W / 2 - m} ${-H / 2 - m} ${W + 2 * m} ${H + 2 * m}`} className="plane-mini" aria-hidden>{box(own, "plane-pcb")}{other && box(other, "plane-wall")}</svg>;
}

/** 홀이 대칭이라 여러 방향이 똑같이 맞을 때: 하우징에 놓인 모습 네 가지에서 고른다 */
export function TurnAsk({ result, onPick }: { result: DesignResult; onPick: (c: DesignAlignCandidate) => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const list = result.alignment?.candidates ?? [];
  return (
    <StageAsk title="PCB가 어느 방향으로 들어가나요?">
      <p>홀 배치가 대칭이라 {list.length}가지 방향이 똑같이 맞습니다. 채운 점은 1번 홀입니다.</p>
      <div className="stage-picks">
        {list.map((c) => (
          <button key={c.index} type="button" disabled={busy} onClick={() => { setBusy(true); void onPick(c).finally(() => setBusy(false)); }}>
            <MiniPlan geometry={result.geometry} align={c} /><b>{turnText(c)}</b>
          </button>
        ))}
      </div>
    </StageAsk>
  );
}

// Platform 4.59.0 라이브 오피스 이펙트 층 (ADR 061). 캐릭터 그림은 건드리지 않고 그 위아래에 얹는다.
//  일을 시작하면 발밑의 고리, 통과하면 축하, 같은 과제를 이어받으면 서류가 날아가고, 오류 · 대기는 머리 위 표시로 남는다.
//  장면을 보고 있는 동안 바뀐 것에만 한 번 나온다. 움직임 줄이기면 오류 · 대기 표시만 멈춘 그림으로 보인다
import { memo, useEffect, useRef, useState, type CSSProperties } from "react";
import FxArt from "../fx/FxArt";
import type { AgentLive } from "./agents";
import { isWaiting, officeShots } from "./fxRules";

type At = [number, number];
interface Shot { key: number; kind: "start" | "done" | "handoff"; at: At; from?: At }
const WALK_MS = 900; // useAct 와 같은 이동 시간. 도착한 자리에서 터진다
const LIFE_MS = 3200;
const place = ([x, y]: At): CSSProperties => ({ transform: `translate3d(calc(${x.toFixed(1)} * var(--u)), calc(${y.toFixed(1)} * var(--u)), 0)` });

/** 오류 표시. 말풍선의 꼬리와 겹치지 않게 머리 옆에 둔다. 보고 있는 동안 생긴 것만 한 번 움직이고 그대로 남는다 */
function Mark({ at, fresh }: { at: At; fresh: boolean }) {
  const [play] = useState(fresh);
  return <div className="office-agent" style={place(at)}><FxArt name={play ? "fx_error" : "fx_error_still"} after="fx_error_still" className="office-fx-error" /></div>;
}

export default memo(function OfficeFx({ live, positions, ready, on, now }: {
  live: Record<string, AgentLive>; positions: Record<string, At>; /** 첫 기록을 다 읽었다 */ ready: boolean; /** 장면이 보이고 움직여도 된다 */ on: boolean; now: number;
}) {
  const last = useRef<{ live: Record<string, AgentLive>; positions: Record<string, At> } | null>(null);
  const seq = useRef(0);
  const [shots, setShots] = useState<Shot[]>([]);
  const timers = useRef(new Set<number>());
  useEffect(() => () => { timers.current.forEach((t) => window.clearTimeout(t)); timers.current.clear(); }, []);

  useEffect(() => {
    const p = last.current;
    last.current = ready ? { live, positions } : null;
    if (!p || !ready || !on || p.live === live) return;
    const later = (ms: number, run: () => void) => { const t = window.setTimeout(() => { timers.current.delete(t); run(); }, ms); timers.current.add(t); };
    for (const s of officeShots(p.live, live)) {
      const shot: Shot = { key: ++seq.current, kind: s.kind, at: positions[s.id], from: s.kind === "handoff" ? p.positions[s.from] : undefined };
      later(s.kind === "handoff" ? 0 : WALK_MS, () => setShots((l) => [...l, shot]));
      later(WALK_MS + LIFE_MS, () => setShots((l) => l.filter((x) => x.key !== shot.key))); // 화면 밖에서 멈춰 끝을 못 알려도 치운다
    }
  }, [live, positions, ready, on]);

  const gone = (key: number) => setShots((l) => l.filter((x) => x.key !== key));
  return (
    <>
      <div className="office-fx" data-layer="floor" aria-hidden>
        {shots.filter((s) => s.kind === "start").map((s) => <div key={s.key} className="office-agent" style={place(s.at)}><FxArt name="fx_start" className="office-fx-start" onEnd={() => gone(s.key)} /></div>)}
      </div>
      <div className="office-fx" aria-hidden>
        {Object.values(live).map((l) => l.state === "error"
          ? <Mark key={`e${l.id}`} at={positions[l.id]} fresh={on && !!last.current} />
          : isWaiting(l, now) && <div key={`w${l.id}`} className="office-agent" style={place(positions[l.id])}><FxArt name="fx_wait" className="office-fx-mark" /></div>)}
        {shots.map((s) => s.kind === "done"
          ? <div key={s.key} className="office-agent" style={place(s.at)}><FxArt name="fx_done" className="office-fx-done" onEnd={() => gone(s.key)} /></div>
          : s.kind === "handoff" && s.from && <div key={s.key} className="office-fx-fly" onAnimationEnd={(e) => { if (e.target === e.currentTarget) gone(s.key); }}
              style={{ "--x0": s.from[0].toFixed(1), "--y0": s.from[1].toFixed(1), "--x1": s.at[0].toFixed(1), "--y1": s.at[1].toFixed(1) } as CSSProperties}>
              <span><FxArt name="fx_handoff" className="office-fx-doc" /></span></div>)}
      </div>
    </>
  );
});

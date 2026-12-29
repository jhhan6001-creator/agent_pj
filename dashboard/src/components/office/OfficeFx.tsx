// Platform 4.59.0 라이브 오피스 이펙트 층 (ADR 061). 캐릭터 그림은 건드리지 않고 그 위아래에 얹는다.
//  일을 시작하면 발밑의 고리, 통과하면 축하, 같은 과제를 이어받으면 서류가 날아가고, 오류 · 대기는 머리 위 표시로 남는다.
//  장면을 보고 있는 동안 바뀐 것에만 한 번 나온다. 움직임 줄이기면 오류 · 대기 표시만 멈춘 그림으로 보인다
//  4.60.0 (ADR 062): 캐릭터가 걷고 자리를 옮기므로 모두 진행표를 따른다. 고리는 일할 자리에 닿은 순간, 축하는 돌아와 기뻐하는 순간에 터지고,
//   머리 위 표시는 함께 걷고, 서류는 걷는 사람의 손으로 날아간다
import { memo, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import FxArt from "../fx/FxArt";
import type { AgentLive } from "./agents";
import type { Crew } from "./crew";
import type { Spot } from "./floor";
import { handoffs, isWaiting } from "./fxRules";
import { standAt, useView, useWalk } from "./useCrew";

/** 끝 신호가 오지 않아도 치우는 시간 */
const LIFE_MS = 3200;

/** 캐릭터를 따라다니는 자리. 걷고 있으면 함께 걷는다 */
function Follow({ crew, id, children }: { crew: Crew; id: string; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null), view = useView(crew, id);
  useWalk(ref, view);
  return <div ref={ref} className="office-agent" style={{ transform: standAt(view.seat) }}>{children}</div>;
}

/** 보고 있는 동안 수가 늘면 그 번호를 돌려주고, 끝나면 비운다 */
function useOnce(count: number, on: boolean): [number, () => void] {
  const last = useRef(count), [shot, setShot] = useState(0);
  useEffect(() => {
    const grew = count > last.current;
    last.current = count;
    if (!on) { setShot(0); return; }
    if (!grew) return;
    setShot(count);
    const t = window.setTimeout(() => setShot((n) => (n === count ? 0 : n)), LIFE_MS);
    return () => window.clearTimeout(t);
  }, [count, on]);
  return [shot, () => setShot(0)];
}

function StartRing({ crew, id, on }: { crew: Crew; id: string; on: boolean }) {
  const [shot, end] = useOnce(useView(crew, id).begun, on);
  return shot ? <Follow crew={crew} id={id}><FxArt key={shot} name="fx_start" className="office-fx-start" onEnd={end} /></Follow> : null;
}
function Cheer({ crew, id, on }: { crew: Crew; id: string; on: boolean }) {
  const [shot, end] = useOnce(useView(crew, id).cheer, on);
  return shot ? <Follow crew={crew} id={id}><FxArt key={shot} name="fx_done" className="office-fx-done" onEnd={end} /></Follow> : null;
}

/** 오류 표시. 말풍선의 꼬리와 겹치지 않게 머리 옆에 둔다. 보고 있는 동안 생긴 것만 한 번 움직이고 그대로 남는다 */
function ErrorMark({ fresh }: { fresh: boolean }) {
  const [play] = useState(fresh);
  return <FxArt name={play ? "fx_error" : "fx_error_still"} after="fx_error_still" className="office-fx-error" />;
}

/** 넘긴 사람의 자리에서 받을 사람의 지금 자리로 날아가는 서류. 받을 사람이 걷기 시작해도 따라간다 */
function Flight({ crew, from, id, onEnd }: { crew: Crew; from: string; id: string; onEnd: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const [x0, y0]: Spot = crew.spot(from), t0 = performance.now();
    const css = getComputedStyle(el).getPropertyValue("--dur-handoff").trim(), ms = (parseFloat(css) || 1.1) * (css.endsWith("ms") ? 1 : 1000);
    let raf = 0;
    const step = () => {
      const k = Math.min(1, (performance.now() - t0) / ms), [x1, y1] = crew.spot(id);
      el.style.transform = `translate3d(calc(${(x0 + (x1 - x0) * k).toFixed(1)} * var(--u)), calc(${(y0 + (y1 - y0) * k).toFixed(1)} * var(--u)), 0)`;
      if (k < 1) raf = requestAnimationFrame(step); else onEnd();
    };
    step();
    return () => cancelAnimationFrame(raf);
  }, []);
  return <div ref={ref} className="office-fx-fly"><span><FxArt name="fx_handoff" className="office-fx-doc" /></span></div>;
}

export default memo(function OfficeFx({ live, crew, ready, on, now }: {
  live: Record<string, AgentLive>; crew: Crew; /** 첫 기록을 다 읽었다 */ ready: boolean; /** 장면이 보이고 움직여도 된다 */ on: boolean; now: number;
}) {
  const last = useRef<Record<string, AgentLive> | null>(null), seq = useRef(0);
  const [papers, setPapers] = useState<{ key: number; from: string; id: string }[]>([]);
  useEffect(() => {
    const prev = last.current;
    last.current = ready ? live : null;
    if (!on) { setPapers([]); return; }
    if (!prev || !ready || prev === live) return;
    const next = handoffs(prev, live).map((h) => ({ key: ++seq.current, ...h }));
    if (next.length) setPapers((l) => [...l, ...next]);
  }, [live, ready, on]);

  const all = Object.values(live);
  return (
    <>
      <div className="office-fx" data-layer="floor" aria-hidden>{all.map((l) => <StartRing key={l.id} crew={crew} id={l.id} on={on} />)}</div>
      <div className="office-fx" aria-hidden>
        {all.map((l) => l.state === "error" ? <Follow key={`e${l.id}`} crew={crew} id={l.id}><ErrorMark fresh={on && !!last.current} /></Follow>
          : isWaiting(l, now) && <Follow key={`w${l.id}`} crew={crew} id={l.id}><FxArt name="fx_wait" className="office-fx-mark" /></Follow>)}
        {all.map((l) => <Cheer key={l.id} crew={crew} id={l.id} on={on} />)}
        {papers.map((p) => <Flight key={p.key} crew={crew} from={p.from} id={p.id} onEnd={() => setPapers((l) => l.filter((x) => x.key !== p.key))} />)}
      </div>
    </>
  );
});

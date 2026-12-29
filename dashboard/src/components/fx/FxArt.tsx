// Platform 4.59.0 AI 동작 이펙트 한 자리 (ADR 061). 이름만 바꿔 주면 그림을 다 받은 뒤 넘어간다.
//  · 되풀이는 실제 실행 상태가 있을 때만 부르는 쪽이 켠다. 한 번 하는 동작은 끝나면 after 로 넘어가거나 마지막 칸에 멈춘다
//  · 실행 → 끝남은 한 바퀴를 마저 돌고 넘어가 이음새가 보이지 않는다. 화면 밖 · 숨긴 탭에서는 멈춘다
//  · 움직임 줄이기면 멈춘 그림만 쓴다. 그림을 못 읽으면 fallback(예전 선 그림)을 보인다
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { useOffscreenPause } from "../../hooks/useOffscreenPause";
import { useReducedMotion } from "../../lib/motion";
import { readyImage } from "../../lib/recolor";
import { clipOf, NEXT, quietOf, sizeOf, srcOf, waitsForLoop, type FxName } from "./fxClips";

const LOOP_MAX = 1500; // 되풀이 한 바퀴(가장 긴 것 1.34초)보다 길다. 화면 밖에서 멈춰 있어도 이만큼만 기다린다

export default function FxArt({ name, after, className = "", fallback = null, onEnd }: {
  name: FxName; /** 한 번 하는 동작이 끝난 뒤의 모습 */ after?: FxName; className?: string; fallback?: ReactNode; /** 한 번 하는 동작이 끝났다 */ onEnd?: () => void;
}) {
  const reduced = useReducedMotion();
  const want = reduced ? quietOf(name, after) : name;
  const [shown, setShown] = useState<FxName | null>(null);
  const [lost, setLost] = useState(false);
  const now = useRef<FxName | null>(null);
  const next = useRef<(() => void) | null>(null); // 한 바퀴가 끝나기를 기다리는 다음 모습
  const pause = useOffscreenPause<HTMLSpanElement>();
  const show = (n: FxName) => { next.current = null; now.current = n; setShown(n); };

  useEffect(() => {
    let on = true, timer = 0;
    next.current = null;
    readyImage(srcOf(want)).then(() => {
      if (!on) return;
      setLost(false);
      if (reduced || !now.current || !waitsForLoop(now.current, want)) return show(want);
      next.current = () => show(want);
      timer = window.setTimeout(() => next.current?.(), LOOP_MAX);
    }, () => { if (on) setLost(true); });
    const ahead = reduced ? undefined : after ?? NEXT[want];
    if (ahead) void readyImage(srcOf(ahead)).catch(() => undefined);
    return () => { on = false; window.clearTimeout(timer); };
  }, [want, after, reduced]);

  if (lost) return <>{fallback}</>;
  const c = shown && clipOf(shown), [w, h] = sizeOf(shown ?? want);
  const ended = () => {
    if (after && shown === name) void readyImage(srcOf(after)).then(() => { if (now.current === name) show(after); }, () => undefined);
    onEnd?.();
  };
  return (
    <span ref={pause} className={`fx-art ${className}`} style={{ aspectRatio: `${w} / ${h}` }} data-fx={shown ?? undefined} aria-hidden>
      {shown && (c
        ? <img key={shown} className="fx-strip" src={srcOf(shown)} alt="" data-once={!c.loop || undefined} data-still={reduced || undefined}
            style={{ "--n": c.n, "--fps": c.fps } as CSSProperties} onAnimationIteration={() => next.current?.()} onAnimationEnd={ended} />
        : <img key={shown} className="fx-still" src={srcOf(shown)} alt="" />)}
    </span>
  );
}

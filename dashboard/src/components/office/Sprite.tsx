// Platform 4.58.0 Blender 캐릭터 한 명을 오피스 그림판 좌표(발끝 (0,0), 폭 38.4, 높이 48)에 그린다.
//  · 움직일 때는 동작 띠를 CSS steps 로 넘기고, 쉬거나 움직임 줄이기면 정지 그림 한 장만 받는다
//  · 다음 그림을 다 받을 때까지 지금 그림을 그대로 둔다(자세가 바뀔 때 깜빡이거나 색이 풀려 보이지 않는다)
//  · 4.60.0 (ADR 062): 이어지는 동작(soft)은 지금 되풀이가 한 바퀴를 마칠 때 바꾸고, 그 밖에는 앞 그림 위로 짧게 떠오른다
//  · 띠를 못 읽으면 정지 그림을, 그것도 안 되면 잠시 뒤 한 번 더 읽는다. 그래도 안 되면 아무것도 그리지 않는다
import { useEffect, useRef, useState, type CSSProperties } from "react";
import { readyImage } from "../../lib/recolor";
import { CELL_H, CELL_W, CLIPS, stillOf, stripOf, type Clip } from "./sprites";

interface Shown { key: string; href: string; flip: boolean; /** 띠면 그 동작, 정지 그림이면 빈 값 */ strip?: Clip; once?: boolean; fps?: number; seq: number }
/** 다시 읽기까지 · 앞 그림을 거두기까지(--dur-hover 보다 조금 길다) */
const RETRY_MS = 1500, FADE_MS = 200;

function Frame({ s, onEnd, onTurn }: { s: Shown; onEnd?: () => void; onTurn?: () => void }) {
  const c = s.strip && CLIPS[s.strip];
  return (
    <g transform={s.flip ? "scale(-1,1)" : undefined}>
      <svg x={-19.2} y={-45} width={38.4} height={48} viewBox={`0 0 ${CELL_W} ${CELL_H}`} overflow="hidden">
        {c
          ? <image className="office-sprite" data-once={s.once || undefined} href={s.href} width={CELL_W * c.frames} height={CELL_H}
              style={{ "--n": c.frames, "--fps": s.fps ?? c.fps } as CSSProperties} onAnimationEnd={onEnd} onAnimationIteration={onTurn} />
          : <image href={s.href} width={CELL_W} height={CELL_H} />}
      </svg>
    </g>
  );
}

export default function Sprite({ id, clip, color, moving, once = false, flip = false, fps, soft = false, seq = 0, big = false, onEnd }: {
  id: string; clip: Clip; /** 빈 값 = 원본 색 */ color: string; moving: boolean; /** 한 번만 재생하고 onEnd */ once?: boolean;
  flip?: boolean; fps?: number; soft?: boolean; seq?: number; big?: boolean; onEnd?: (seq: number) => void;
}) {
  // 무엇을 그릴지가 바뀌면 key 가 바뀐다. 한 번짜리는 같은 동작이라도 번호가 다르면 처음부터 다시 한다
  const key = `${id}|${moving ? `${clip}.${once ? seq : "run"}` : stillOf(id, clip, big).src}|${flip}|${color}`;
  const [now, setNow] = useState<{ cur: Shown; old?: Shown } | null>(null);
  /** 되풀이가 끝나기를 기다리는 다음 그림 */
  const waiting = useRef<Shown | null>(null);
  useEffect(() => {
    let on = true, timer = 0;
    waiting.current = null;
    const still = () => { const p = stillOf(id, clip, big); return readyImage(p.src, color, p.tint, p.sx).then((href): Shown => ({ key, href, flip, seq })); };
    const strip = () => { const p = stripOf(id, clip); return readyImage(p.src, color, p.tint).then((href): Shown => ({ key, href, flip, strip: clip, once, fps, seq })); };
    const show = (next: Shown) => setNow((n) => {
      if (n && soft && n.cur.strip && !n.cur.once) { waiting.current = next; return n; } // onTurn 이 바꾼다
      return n && !soft && next.strip && n.cur.key !== next.key ? { cur: next, old: n.cur } : { cur: next };
    });
    const read = (again: boolean) => {
      (moving ? strip().catch(still) : still()).then((next) => { if (on) show(next); }, () => {
        if (!on) return;
        if (again) timer = window.setTimeout(() => read(false), RETRY_MS);
        else setNow(null);
      });
    };
    read(true);
    return () => { on = false; window.clearTimeout(timer); };
  }, [key]);
  const fading = now?.old && now.cur;
  useEffect(() => {
    if (!fading) return;
    const t = window.setTimeout(() => setNow((n) => (n?.cur === fading ? { cur: fading } : n)), FADE_MS);
    return () => window.clearTimeout(t);
  }, [fading]);
  if (!now) return null;
  const { cur, old } = now;
  return (
    <>
      {/* 앞 그림은 열쇠가 그대로라 보던 칸에서 이어진다 */}
      {(old ? [old, cur] : [cur]).map((s) => (
        <g key={s.key} className={old && s === cur ? "office-sprite-in" : undefined}>
          <Frame s={s} onEnd={s === cur ? () => { if (s.once && s.key === key) onEnd?.(s.seq); } : undefined}
            onTurn={s === cur ? () => { const next = waiting.current; if (next) { waiting.current = null; setNow({ cur: next }); } } : undefined} />
        </g>
      ))}
    </>
  );
}

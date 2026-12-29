// Platform 4.58.0 Blender 캐릭터 한 명을 오피스 그림판 좌표(발끝 (0,0), 폭 38.4, 높이 48)에 그린다.
//  · 움직일 때는 동작 띠를 CSS steps 로 넘기고, 쉬거나 움직임 줄이기면 정지 그림 한 장만 받는다
//  · 다음 그림을 다 받을 때까지 지금 그림을 그대로 둔다(자세가 바뀔 때 깜빡이거나 색이 풀려 보이지 않는다)
//  · 띠를 못 읽으면 정지 그림을, 그것도 안 되면 잠시 뒤 한 번 더 읽는다. 그래도 안 되면 아무것도 그리지 않는다
import { useEffect, useState, type CSSProperties } from "react";
import { readyImage } from "../../lib/recolor";
import { CELL_H, CELL_W, CLIPS, stillOf, stripOf, type Clip } from "./sprites";

interface Shown { key: string; href: string; flip: boolean; /** 띠면 그 동작, 정지 그림이면 빈 값 */ strip?: Clip; once?: boolean }
const RETRY_MS = 1500;

export default function Sprite({ id, clip, color, moving, once = false, flip = false, big = false, onEnd }: {
  id: string; clip: Clip; /** 빈 값 = 원본 색 */ color: string; moving: boolean; /** 한 번만 재생하고 onEnd */ once?: boolean;
  flip?: boolean; big?: boolean; onEnd?: () => void;
}) {
  // 무엇을 그릴지가 바뀌면 key 가 바뀐다
  const key = `${id}|${moving ? `${clip}.${once ? "once" : "run"}` : stillOf(id, clip, big).src}|${color}`;
  const [shown, setShown] = useState<Shown | null>(null);
  useEffect(() => {
    let on = true, timer = 0;
    const still = () => { const p = stillOf(id, clip, big); return readyImage(p.src, color, p.tint, p.sx).then((href): Shown => ({ key, href, flip })); };
    const strip = () => { const p = stripOf(id, clip); return readyImage(p.src, color, p.tint).then((href): Shown => ({ key, href, flip, strip: clip, once })); };
    const read = (again: boolean) => {
      (moving ? strip().catch(still) : still()).then((next) => { if (on) setShown(next); }, () => {
        if (!on) return;
        if (again) timer = window.setTimeout(() => read(false), RETRY_MS);
        else setShown(null);
      });
    };
    read(true);
    return () => { on = false; window.clearTimeout(timer); };
  }, [key, flip]);
  if (!shown) return null;
  const c = shown.strip && CLIPS[shown.strip];
  return (
    <g transform={shown.flip ? "scale(-1,1)" : undefined}>
      <svg x={-19.2} y={-45} width={38.4} height={48} viewBox={`0 0 ${CELL_W} ${CELL_H}`} overflow="hidden">
        {c
          ? <image key={shown.key} className="office-sprite" data-once={shown.once || undefined} href={shown.href} width={CELL_W * c.frames} height={CELL_H}
              style={{ "--n": c.frames, "--fps": c.fps } as CSSProperties} onAnimationEnd={() => { if (shown.key === key) onEnd?.(); }} />
          : <image key="still" href={shown.href} width={CELL_W} height={CELL_H} />}
      </svg>
    </g>
  );
}

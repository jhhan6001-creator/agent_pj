// Platform 4.58.0 라이브 오피스 캐릭터가 지금 할 동작을 고른다 (ADR 060)
//  1) 자리가 바뀌면 옮겨 가는 동안(--dur-walk) 그 방향으로 걷는다
//  2) 도착하면 완료 · 오류는 한 번만 보인다. 완료는 실제로 통과했을 때뿐이고, 오류는 마지막 모습으로 멈춘다
//  3) 그 밖에는 상태대로: 작업 · 검토는 되풀이, 대기는 멈춤(가끔 한 명씩만 한 번 움직인다)
//  움직임 줄이기면 아무것도 하지 않고 정지 그림만 남는다
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { useReducedMotion } from "../../lib/motion";
import { readyImage } from "../../lib/recolor";
import type { Act } from "./Character";
import type { OfficeState } from "./agents";
import { clipOf, stripOf, walkOf, type Clip } from "./sprites";

/** 자리 옮김에 걸리는 시간. design-tokens.css 의 --dur-walk 와 같다 */
const WALK_MS = 900;
/** 그림을 못 받는 등으로 끝 신호가 오지 않을 때 한 번짜리 동작을 거두는 시간 */
const SHOT_MAX = 5000;
const BUSY = new Set<OfficeState>(["working", "review", "research"]);

export function useAct({ state, passed, x, y, stir }: {
  state: OfficeState; /** 방금 통과한 실행인지 */ passed: boolean; x: number; y: number; /** 대기 중 한 번 움직이라는 신호(값이 바뀔 때) */ stir: number;
}): { act: Act; /** 완료 물결을 새로 그릴 번호 */ cheer: number; onEnd: () => void } {
  const reduced = useReducedMotion();
  const prev = useRef({ state, x, y, stir });
  const [walk, setWalk] = useState<{ clip: Clip; flip: boolean } | null>(null);
  const [shot, setShot] = useState<Clip | null>(null);
  const [cheer, setCheer] = useState(0);
  const next = useRef<Clip | null>(null);

  useLayoutEffect(() => {
    const p = prev.current;
    prev.current = { state, x, y, stir };
    const moved = Math.abs(p.x - x) + Math.abs(p.y - y) > 1;
    if (p.state !== state) {
      next.current = state === "error" ? "error" : state === "idle" && passed && BUSY.has(p.state) ? "done" : null;
      setShot(null);
    } else if (p.stir !== stir && stir && state === "idle" && !moved) setShot((s) => s ?? "idle");
    if (moved && !reduced) setWalk(walkOf(x - p.x, y - p.y));
    else if (p.state !== state) arrive();
  }, [state, passed, x, y, stir, reduced]);

  function arrive() {
    const clip = next.current;
    next.current = null;
    if (!clip) return;
    setShot(clip);
    if (clip === "done") setCheer((k) => k + 1);
  }
  useEffect(() => {
    if (!walk) return;
    const t = window.setTimeout(() => { setWalk(null); arrive(); }, WALK_MS);
    return () => window.clearTimeout(t);
  }, [walk]);
  const onEnd = useCallback(() => setShot(null), []);
  useEffect(() => {
    if (!shot) return;
    const t = window.setTimeout(onEnd, SHOT_MAX);
    return () => window.clearTimeout(t);
  }, [shot, onEnd]);

  const act: Act = reduced ? { clip: clipOf(state), moving: false }
    : walk ? { ...walk, moving: true }
    : shot ? { clip: shot, moving: true, once: true }
    : { clip: clipOf(state), moving: BUSY.has(state) };
  return { act, cheer, onEnd };
}

/** 쉬는 캐릭터가 여럿이어도 6 ~ 12초에 한 명만 한 번 움직인다. 화면이 보이지 않으면 멈춘다 */
export function useStir(idle: string[], on: boolean): { id: string; n: number } {
  const [turn, setTurn] = useState({ id: "", n: 0 });
  const ids = idle.join(",");
  useEffect(() => {
    if (!on || !ids) return;
    let t = 0;
    const list = ids.split(",");
    const wait = () => { t = window.setTimeout(() => {
      setTurn((cur) => { const others = list.filter((id) => id !== cur.id); const pool = others.length ? others : list; return { id: pool[Math.floor(Math.random() * pool.length)], n: cur.n + 1 }; });
      wait();
    }, 6000 + Math.random() * 6000); };
    wait();
    return () => window.clearTimeout(t);
  }, [ids, on]);
  return turn;
}

/** 일이 시작되면 걷기 · 완료 띠를 미리 받아, 옮겨 갈 때 미끄러져 보이지 않게 한다 */
export function useWarmStrips(looks: { id: string; color: string }[], on: boolean) {
  const key = looks.map((l) => `${l.id}:${l.color}`).join(",");
  useEffect(() => {
    if (!on || !key) return;
    let live = true;
    void (async () => {
      for (const item of key.split(",")) {
        const [id, color] = item.split(":");
        for (const clip of ["walkf", "walkb", "done"] as Clip[]) {
          if (!live) return;
          const p = stripOf(id, clip);
          await readyImage(p.src, color, p.tint).catch(() => "");
        }
      }
    })();
    return () => { live = false; };
  }, [key, on]);
}

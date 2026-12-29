// Platform 4.60.0 진행표(crew.ts)를 화면에 잇는다: 실행 상태를 알리고, 사람마다 자기 동작만 다시 그리고, 걸음을 합성 레이어에서 움직인다
import { useEffect, useLayoutEffect, useMemo, useState, useSyncExternalStore, type RefObject } from "react";
import { readyImage } from "../../lib/recolor";
import { Crew, type Member, type View } from "./crew";
import { iso, type Spot } from "./floor";
import { stripOf, type Clip } from "./sprites";

const warm = (id: string, color: string, clips: Clip[]) =>
  Promise.all(clips.map((c) => { const p = stripOf(id, c); return readyImage(p.src, color, p.tint).catch(() => ""); }));

/** 데이터 절약 중이거나 사양이 낮은 기기에서는 숨쉬기 · 눈 깜빡임 · 이동만 한다 */
function isCalm() {
  const n = navigator as Navigator & { connection?: { saveData?: boolean }; deviceMemory?: number };
  return !!n.connection?.saveData || (n.deviceMemory ?? 8) <= 2 || (n.hardwareConcurrency || 8) <= 2;
}

export function useCrew(members: Member[], colors: Record<string, string>, alive: boolean): { crew: Crew; seats: Record<string, Spot> } {
  const tint = useMemo(() => ({ now: colors }), []);
  tint.now = colors;
  const [crew] = useState(() => new Crew(members, { load: (id, clips) => warm(id, tint.now[id], clips) }));
  const calm = useMemo(isCalm, []);
  useEffect(() => { crew.sync(members, { alive, calm }); }, [crew, members, alive, calm]);
  useEffect(() => () => crew.stop(), [crew]);
  // 누가 일을 시작하면 나머지 사람의 걸음 · 완료 그림도 하나씩 미리 받는다
  const busy = alive && members.some((m) => m.state !== "idle"), key = JSON.stringify(colors);
  useEffect(() => {
    if (!busy) return;
    let on = true;
    void (async () => { for (const [id, color] of Object.entries(JSON.parse(key) as Record<string, string>)) if (on) await warm(id, color, ["runf", "runb", "done"]); })();
    return () => { on = false; };
  }, [busy, key]);
  return { crew, seats: useSyncExternalStore(useMemo(() => (fn: () => void) => crew.subscribe("*", fn), [crew]), crew.places) };
}

export const useView = (crew: Crew, id: string): View =>
  useSyncExternalStore(useMemo(() => (fn: () => void) => crew.subscribe(id, fn), [crew, id]), () => crew.view(id));

/** 그림판 한 자리로 옮기는 스타일. 걷지 않을 때의 자리다 */
export const standAt = (seat: Spot) => { const [x, y] = iso(...seat); return `translate3d(calc(${x.toFixed(1)} * var(--u)), calc(${y.toFixed(1)} * var(--u)), 0)`; };

/** 걷는 동안 요소를 길을 따라 옮긴다. 도중에 새로 생긴 말풍선도 지금 자리에서 이어 간다. depth: 앞뒤 순서도 함께 바꾼다 */
export function useWalk(ref: RefObject<HTMLElement | null>, { walk }: View, depth = false) {
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || !walk || !el.animate) return;
    const u = (el.offsetParent?.clientWidth || 640) / 640, n = Math.max(1, Math.ceil(walk.dur / 50));
    const at = Array.from({ length: n + 1 }, (_, i) => walk.pos((walk.dur * i) / n));
    const time = { duration: walk.dur, fill: "both" as const }, moves = [el.animate(at.map(([x, y]) => ({ transform: `translate3d(${(x * u).toFixed(2)}px, ${(y * u).toFixed(2)}px, 0)` })), time)];
    if (depth) moves.push(el.animate(at.map(([, y]) => ({ zIndex: String(Math.round(y)) })), time));
    const gone = performance.now() - walk.from;
    if (gone > 30) moves.forEach((m) => { m.currentTime = gone; });
    return () => moves.forEach((m) => m.cancel());
  }, [walk?.id]);
}

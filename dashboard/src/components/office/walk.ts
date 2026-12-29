// 라이브 오피스의 걸음: 길을 시간표로 바꾼다 (순수 함수). 발이 미끄러져 보이지 않게 띠의 걸음 폭에서 속도를 정한다
import { iso, type Spot } from "./floor";
import type { Clip } from "./sprites";

/** 걸음 두 가지. pace = 그 재생 속도(fps)에서 디딘 발이 바닥에 붙어 보이는 이동 속도(그림판 단위 / 초) */
const GAIT = {
  stroll: { f: "walkf", b: "walkb", fps: 15, pace: 16.5 },
  trot: { f: "runf", b: "runb", fps: 22, pace: 49 },
} as const satisfies Record<string, { f: Clip; b: Clip; fps: number; pace: number }>;
export type Gait = keyof typeof GAIT;
/** 먼 길은 발을 더 빨리 굴려 이 시간 안에 닿게 한다. 걸음은 초당 28칸을 넘지 않는다 */
const LONGEST = 4600, FASTEST = 28;
/** 출발과 정지에 드는 시간 */
const RAMP = 240;

export interface Leg { at: number; clip: Clip; flip: boolean }
export interface Walk { /** 걸리는 시간(ms) */ dur: number; fps: number; legs: Leg[]; /** 출발 뒤 ms 때의 그림판 자리 */ pos: (ms: number) => Spot }

/** 걷는 방향 → 띠와 좌우 뒤집기. f 는 화면 왼쪽 아래, b 는 오른쪽 위로 걷는 모습이다 */
export const facing = (dx: number, dy: number) => (dy < 0 ? { back: true, flip: dx < 0 } : { back: false, flip: dx > 0 });

export function planWalk(path: Spot[], gait: Gait): Walk | null {
  const pts = path.map(([x, y]) => iso(x, y)), g = GAIT[gait];
  const cum = [0];
  for (let i = 1; i < pts.length; i++) cum.push(cum[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
  const all = cum[cum.length - 1];
  if (all < 2) return null;
  const quick = gait === "trot" ? Math.min(FASTEST / g.fps, Math.max(1, all / g.pace / ((LONGEST - RAMP) / 1000))) : 1;
  const v = (g.pace * quick) / 1000, ramp = Math.min(RAMP, all / v), dur = all / v + ramp;
  /** 등가속으로 출발하고 멈춘다 */
  const gone = (t: number) => (t <= 0 ? 0 : t >= dur ? all : t < ramp ? (v * t * t) / (2 * ramp) : t > dur - ramp ? all - (v * (dur - t) ** 2) / (2 * ramp) : v * (t - ramp / 2));
  const when = (s: number) => { let lo = 0, hi = dur; for (let i = 0; i < 24; i++) { const m = (lo + hi) / 2; if (gone(m) < s) lo = m; else hi = m; } return Math.round(hi); };
  const legs: Leg[] = [];
  for (let i = 1; i < pts.length; i++) {
    const dx = pts[i][0] - pts[i - 1][0], dy = pts[i][1] - pts[i - 1][1], last = legs[legs.length - 1];
    let { back, flip } = facing(dx, dy);
    if (last && Math.abs(dx) < 3) flip = last.flip; // 거의 세로로 걷는 짧은 길에서 몸을 뒤집지 않는다
    const clip = back ? g.b : g.f;
    if (!last || last.clip !== clip || last.flip !== flip) legs.push({ at: i === 1 ? 0 : when(cum[i - 1]), clip, flip });
  }
  const pos = (ms: number): Spot => {
    const s = gone(ms);
    let i = 1;
    while (i < pts.length - 1 && cum[i] < s) i++;
    const k = cum[i] === cum[i - 1] ? 1 : (s - cum[i - 1]) / (cum[i] - cum[i - 1]);
    return [pts[i - 1][0] + (pts[i][0] - pts[i - 1][0]) * k, pts[i - 1][1] + (pts[i][1] - pts[i - 1][1]) * k];
  };
  return { dur: Math.round(dur), fps: Math.round(g.fps * quick * 10) / 10, legs, pos };
}

/** 그림판 자리 → 격자. 걷는 도중에 갈 곳이 바뀌면 지금 자리에서 다시 길을 찾는다 */
export function ungrid([sx, sy]: Spot): Spot {
  const [ox, oy] = iso(0, 0), a = (sx - ox) / 28, b = (sy - oy) / 14;
  return [(a + b) / 2, (b - a) / 2];
}

// 라이브 오피스의 바닥: 그림판 좌표 · 구역 · 설 자리 · 비켜 갈 가구 (순수 함수, 시험이 직접 부른다)
import type { Zone } from "./agents";

export type Spot = [number, number];

// 아이소메트릭 좌표: 격자 한 칸 = 화면 56×28. 그림판은 640×350 이고 방의 앞 모서리(y 344)까지 다 들어온다
export const TW = 56, TH = 28;
const OX = 8 * (TW / 2) + 24, OY = 64;
export const iso = (x: number, y: number): Spot => [OX + (x - y) * (TW / 2), OY + (x + y) * (TH / 2)];
export const ZONE_RECT: Record<Zone, [number, number, number, number]> = {
  plan: [0, 0, 4, 4], research: [4, 0, 8, 4], lab: [8, 0, 12, 4], review: [0, 4, 6, 8], lounge: [6, 4, 12, 8],
};

/** 그림판. 방의 앞 모서리(y 344)까지 다 들어온다 */
export const FRAME = "0 0 640 350";
/** 구역 이름은 방 밖에 적는다(뒷벽 위 둘 · 앞 모서리 아래 셋). 선이 글자에서 멀어지는 쪽이라 겹치지 않고, 어느 캐릭터도 이름을 가리지 않는다 */
export const SIGN: Record<Zone, Spot> = { plan: [273.2, 21], research: [379.6, 74.2], lab: [505, 286], review: [6, 224], lounge: [422, 327] };

/** 쉬는 자리: 줄을 맞추지 않고 흩어져 서되 1.1칸 넘게 떨어져 뒷사람도 드러난다. 가운데부터 차고, 끝의 두 자리는 서성일 때 옮겨 갈 빈자리다 */
const LOUNGE: Spot[] = [
  [7.6, 4.75], [9, 5.05], [7.95, 6.25], [9.2, 6.5], [10.35, 6.2], [6.5, 5.1], [6.6, 6.5], [10.3, 4.75], [11.5, 6.6], [11.55, 5.4], [10.45, 7.4], [6.45, 7.6],
];
/** 검토 자리는 회의 탁자 둘레다(탁자 위에 서지 않는다) */
const AROUND: Spot[] = [[1, 5.2], [2.2, 4.7], [3.6, 4.6], [1.2, 7], [4.9, 5], [5.3, 6.4], [3.4, 7.55], [2.3, 7.6], [0.8, 6.1], [5.2, 7.5]];
/** 구역의 자리 목록. 이웃과 0.9칸 넘게 떨어져 있다 */
export function seatsOf(zone: Zone): Spot[] {
  if (zone === "lounge") return LOUNGE;
  if (zone === "review") return AROUND;
  const [x0, y0] = ZONE_RECT[zone];
  return Array.from({ length: 6 }, (_, i): Spot => [x0 + 1 + (i % 3) * 1.2, y0 + 1.6 + Math.floor(i / 3) * 1.25]);
}

/** 걸어서 지나갈 수 없는 가구 [x, y, 폭, 깊이, 높이(칸)]. 방 그림(OfficeRoom)의 가구와 같은 자리다. 그림을 고치면 여기도 고친다 */
export const BLOCKS: [number, number, number, number, number][] = [
  [0.15, 0.22, 0.45, 0.45, 0.7], [4.5, 0.6, 1.3, 0.7, 0.33], [6.3, 0.6, 1.3, 0.7, 0.33], [8.4, 0.4, 2.3, 0.8, 0.36], [10.95, 0.35, 0.8, 0.7, 0.76],
  [11.1, 4.3, 0.62, 0.6, 0.68], [7, 7.18, 2.6, 0.66, 0.33], [11.25, 7.25, 0.4, 0.4, 0.4],
];
const TABLE = { x: 3, y: 6, r: 1.2 };
const PAD = 0.27, STEP = 0.25, W = 48, H = 32;
/** 높이 1칸은 화면에서 바닥 1.225칸만큼 위로 올라간다. 캐릭터는 늘 방 앞에 그려지므로, 가구에 가려져야 할 뒷자리로는 다니지 않는다 */
const RISE = 1.225;
const behind = (x: number, y: number, [bx, by, w, d, h]: (typeof BLOCKS)[number]) =>
  Math.max(0, bx - x, by - y) < Math.min(h * RISE, bx + w - x, by + d - y);
/** 몸 반폭만큼 떨어지지 못하거나 가구 뒤에 가려지는 곳은 막힌 곳 */
export const blocked = (x: number, y: number) =>
  x < 0.25 || y < 0.25 || x > 11.8 || y > 7.8 || Math.hypot(x - TABLE.x, y - TABLE.y) < TABLE.r + PAD
  || BLOCKS.some((b) => (x > b[0] - PAD && x < b[0] + b[2] + PAD && y > b[1] - PAD && y < b[1] + b[3] + PAD) || behind(x, y, b));

const far = (a: Spot, b: Spot) => Math.hypot(a[0] - b[0], a[1] - b[1]);
/** 앉은 사람 곁(0.55칸)은 되도록 돌아간다 */
const NEAR = 0.55;

/** a 에서 b 로 곧장 갈 수 있는가. 출발 · 도착 자리 바로 곁은 가구에 붙어 있어도 된다 */
function clear(a: Spot, b: Spot, ends: Spot[], people: Spot[]) {
  const n = Math.max(1, Math.ceil(far(a, b) / 0.06));
  for (let i = 0; i <= n; i++) {
    const p: Spot = [a[0] + ((b[0] - a[0]) * i) / n, a[1] + ((b[1] - a[1]) * i) / n];
    if (ends.some((e) => far(e, p) < 0.5)) continue;
    if (blocked(p[0], p[1]) || people.some((q) => far(q, p) < NEAR)) return false;
  }
  return true;
}

/** 가구와 서 있는 사람을 피해 가는 길. 격자에서 찾은 뒤 곧게 편다 */
export function route(from: Spot, to: Spot, people: Spot[] = []): Spot[] {
  const ends = [from, to];
  if (clear(from, to, ends, people)) return [from, to];
  const cell = (p: Spot) => Math.min(H - 1, Math.max(0, Math.round(p[1] / STEP))) * W + Math.min(W - 1, Math.max(0, Math.round(p[0] / STEP)));
  const at = (c: number): Spot => [(c % W) * STEP, Math.floor(c / W) * STEP];
  const shut = (p: Spot) => blocked(p[0], p[1]) && !ends.some((e) => far(e, p) < 0.5);
  const start = cell(from), goal = cell(to), cost = new Float64Array(W * H).fill(Infinity), prev = new Int32Array(W * H).fill(-1), open = new Set([start]);
  cost[start] = 0;
  while (open.size) {
    let c = -1, best = Infinity;
    for (const o of open) { const f = cost[o] + far(at(o), at(goal)); if (f < best) { best = f; c = o; } }
    if (c === goal) break;
    open.delete(c);
    const cx = c % W, cy = Math.floor(c / W);
    for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
      const nx = cx + dx, ny = cy + dy;
      if ((!dx && !dy) || nx < 0 || ny < 0 || nx >= W || ny >= H) continue;
      const n = ny * W + nx, p = at(n);
      if (n !== goal && shut(p) || (dx && dy && (shut(at(cy * W + nx)) || shut(at(ny * W + cx))))) continue; // 모서리를 가로지르지 않는다
      const next = cost[c] + Math.hypot(dx, dy) * STEP + (people.some((q) => far(q, p) < NEAR) ? 1 : 0);
      if (next < cost[n]) { cost[n] = next; prev[n] = c; open.add(n); }
    }
  }
  if (cost[goal] === Infinity) return [from, to];
  const path: Spot[] = [to];
  for (let c = prev[goal]; c > -1 && c !== start; c = prev[c]) path.unshift(at(c));
  path.unshift(from);
  // 곧장 갈 수 있는 데까지 건너뛰어 꺾임을 줄인다. 사람 곁을 지나야만 하는 길이면 가구만 본다
  const out: Spot[] = [from];
  for (let i = 0; i < path.length - 1;) {
    let j = path.length - 1;
    while (j > i + 1 && !clear(path[i], path[j], ends, people)) j--;
    out.push(path[j]);
    i = j;
  }
  return out;
}

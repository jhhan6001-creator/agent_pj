// Platform 4.30.0 · 움직임 계산 (ADR 050). 순수 함수만 둔다(node 로 바로 시험한다). 화면에 거는 일은 lib/spring.ts · lib/flip.ts
/** "280ms" · "0.28s" → 280 — 순수 함수 */
export function toMs(v: string): number {
  const n = parseFloat(v);
  return Number.isFinite(n) ? (/ms\s*$/.test(v) ? n : n * 1000) : 0;
}

/** 놓은 자리(from px)와 속도(px/s)에서 0 으로 돌아오는 자리들. 1/60 초 간격 — 순수 함수 */
export function springFrames(from: number, velocity = 0, { stiffness = 420, damping = 36, maxSeconds = 0.6 } = {}): number[] {
  const dt = 1 / 240, out = [from];
  let x = from, v = velocity;
  for (let t = 0, i = 1; t < maxSeconds; t += dt, i++) {
    v += (-stiffness * x - damping * v) * dt;
    x += v * dt;
    if (i % 4 === 0) out.push(Math.round(x * 100) / 100);
    if (Math.abs(x) < 0.4 && Math.abs(v) < 8) break;
  }
  if (out[out.length - 1] !== 0) out.push(0);
  return out;
}

/** 몸짓의 속도(px/s). 마지막 두 위치만 본다 — 멈췄다 놓으면 0 */
export class Velocity {
  private a: [number, number] | null = null;
  private b: [number, number] | null = null;
  reset() { this.a = this.b = null; }
  add(x: number, t: number) { this.a = this.b; this.b = [x, t]; }
  at(t: number): number {
    if (!this.a || !this.b || t - this.b[1] > 80) return 0;
    const dt = this.b[1] - this.a[1];
    return dt > 0 ? Math.max(-4000, Math.min(4000, ((this.b[0] - this.a[0]) / dt) * 1000)) : 0;
  }
}

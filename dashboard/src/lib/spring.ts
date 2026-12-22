// Platform 4.29.0 · 손가락을 놓은 뒤의 움직임 (ADR 049). 스프링은 몸짓에만 쓴다: 밀던 속도를 이어받아 제자리로 돌아온다.
//  단추 · 창 · 목록처럼 몸짓이 아닌 움직임은 정해진 시간과 곡선(design-tokens.css)을 쓴다.
import { prefersReducedMotion } from "./motion";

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

/** 끝난 자리는 CSS 가 갖고 있고(보통 0), 여기서는 그 사이만 보여 준다 */
export function settle(el: HTMLElement | null, from: number, velocity: number, transform: (x: number) => string): void {
  if (!el || Math.abs(from) < 1 || prefersReducedMotion() || typeof el.animate !== "function") return;
  const frames = springFrames(from, velocity);
  el.animate(frames.map((x) => ({ transform: transform(x) })), { duration: ((frames.length - 1) * 1000) / 60, easing: "linear" });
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

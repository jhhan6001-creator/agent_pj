// Platform 4.29.0 · 손가락을 놓은 뒤의 움직임 (ADR 049). 스프링은 몸짓에만 쓴다: 밀던 속도를 이어받아 제자리로 돌아온다.
//  단추 · 창 · 목록처럼 몸짓이 아닌 움직임은 정해진 시간과 곡선(design-tokens.css)을 쓴다.
import { motionToken } from "./flip";
import { prefersReducedMotion } from "./motion";
import { springFrames, toMs } from "./motionMath";
export { Velocity } from "./motionMath";

/** 끝난 자리는 CSS 가 갖고 있고(보통 0), 여기서는 그 사이만 보여 준다 */
export function settle(el: HTMLElement | null, from: number, velocity: number, transform: (x: number) => string, done?: () => void): void {
  if (!el || Math.abs(from) < 1 || prefersReducedMotion() || typeof el.animate !== "function") { done?.(); return; }
  const frames = springFrames(from, velocity);
  const a = el.animate(frames.map((x) => ({ transform: transform(x) })), { duration: ((frames.length - 1) * 1000) / 60, easing: "linear" });
  a.onfinish = a.oncancel = () => done?.();
}

/** 밀던 쪽으로 빠져나간 뒤 done 을 부른다. 처리한 줄은 목록에서 사라지므로 되돌리지 않고, 남아 있으면(처리 실패) 잠시 뒤 제자리에 다시 놓는다 */
export function leave(el: HTMLElement | null, from: number, to: number, transform: (x: number) => string, done: () => void): void {
  if (!el || prefersReducedMotion() || typeof el.animate !== "function") { done(); return; }
  const a = el.animate([{ transform: transform(from) }, { transform: transform(to) }],
    { duration: toMs(motionToken("--dur-press", "160ms")), easing: motionToken("--ease-exit", "ease"), fill: "forwards" });
  a.onfinish = () => { done(); window.setTimeout(() => a.cancel(), 400); };
}

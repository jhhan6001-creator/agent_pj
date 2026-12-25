// Platform 4.30.0 · 평면 맞춤 무대 (ADR 050): PCB 와 하우징의 원본 선을 겹쳐 놓고 끌고 확대하며 본다.
//  - 기하는 도면 좌표(mm) 그대로 두고 화면 변환만 건다. 표시 · 이름표 · 의견은 화면 크기(px)로 그려 확대해도 커지지 않는다.
//  - 이름표는 번호 대신 말로 붙인다(「홀 4」). 홀 이름은 기판 안쪽에, 간격은 하우징 밖으로 끌어내 적어 선과 겹치지 않는다. 고른 것에는 값과 어긋난 두 중심이 함께 보인다.
//  - 고른 곳으로 갈 때만 0.28초 동안 옮겨 간다: 전체에서 어디였는지 놓치지 않게. 끌기에는 관성이 없고, 움직임을 줄인 설정이면 바로 옮긴다.
//  - 하우징이 같으면 PCB 판본을 바꿔도 보던 자리와 배율이 그대로라, 두 판본을 번갈아 눌러 같은 자리를 견줄 수 있다.
import { forwardRef, useCallback, useEffect, useId, useImperativeHandle, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { Maximize2, ZoomIn, ZoomOut } from "lucide-react";
import type { DesignComment, DesignResult } from "../../api/client";
import { alignTransform, boundsOf, circlePath, gridStep, pathOf, place, type Align, type State } from "../../lib/bench";
import { motionToken } from "../../lib/flip";
import { prefersReducedMotion } from "../../lib/motion";
import { toMs } from "../../lib/motionMath";
import { StatusMark } from "../Glyphs";
import { IconComment } from "../icons/AxIcons";
import { PersonAvatar } from "../People";

export type Pt = [number, number];
export interface View { cx: number; cy: number; zoom: number }
/** 도면 위에 이름표를 붙일 곳: 잰 두 점(PCB 쪽 at, 하우징 쪽 to) */
export interface Spot { id: string; at: Pt; to: Pt; name: string; value: string; state: State; gap: boolean }
export interface PlaneHandle { focus: (at: Pt, zoom?: number) => void; view: () => View }

const MIN = 0.5, MAX = 200;
const clampZoom = (z: number) => Math.min(MAX, Math.max(MIN, z));

const PlaneStage = forwardRef<PlaneHandle, {
  geometry: DesignResult["geometry"]; label: string; start?: View | null; spots: Spot[]; picked: string; onPick: (id: string) => void;
  comments: DesignComment[]; openComment: string; onComment: (id: string) => void; pin: Pt | null; placing: boolean; onPlacing: (on: boolean) => void; onPlace: (p: Pt) => void;
  /** 이전 판본의 자리 */ ghost?: { from: Pt; to: Pt; name: string } | null;
}>(function PlaneStage({ geometry: g, label, start, spots, picked, onPick, comments, openComment, onComment, pin, placing, onPlacing, onPlace, ghost }, ref) {
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState<[number, number]>([0, 0]);
  const [W, H] = size;
  const grid = useId();

  const pcb = useMemo(() => (g.pcb ? {
    path: [pathOf(g.pcb.outline), ...g.pcb.loops.map(pathOf), ...g.pcb.holes.map((c) => circlePath(c.c, c.r))].filter(Boolean).join(" "),
    holes: g.pcb.holes,
  } : null), [g]);
  const wall = useMemo(() => (g.housing ? [...g.housing.loops.map(pathOf), ...g.housing.circles.map((c) => circlePath(c.c, c.r))].join(" ") : ""), [g]);
  const area = useMemo(() => boundsOf([...(g.housing?.loops.flat() ?? []), ...(g.pcb?.outline ?? []), ...(g.pcb?.loops.flat() ?? [])], g.housing?.circles), [g]);
  const home = useMemo<View>(() => (area ? { cx: (area[0] + area[2]) / 2, cy: (area[1] + area[3]) / 2, zoom: 1 } : { cx: 0, cy: 0, zoom: 1 }), [area]);
  const [view, setView] = useState<View>(start ?? home);
  const pad = W < 560 ? 44 : 48; // 하우징 밖으로 끌어낸 이름표가 설 자리
  const base = area && W ? Math.min((W - pad * 2) / Math.max(area[2] - area[0], 0.1), (H - pad * 2) / Math.max(area[3] - area[1], 0.1)) : 1;
  const k = base * view.zoom; // 1mm 가 화면에서 몇 px 인가
  const sx = (x: number) => (x - view.cx) * k + W / 2, sy = (y: number) => (view.cy - y) * k + H / 2;

  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const measure = () => setSize([el.clientWidth, el.clientHeight]);
    measure();
    const ro = new ResizeObserver(measure); ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // 카메라: 지금 자리에서 갈 자리까지. 배율은 곱으로 이어야 고르게 다가간다
  const now = useRef(view); now.current = view;
  const cam = useRef(0);
  const halt = () => cancelAnimationFrame(cam.current);
  useEffect(() => halt, []);
  const go = useCallback((to: View) => {
    halt();
    if (prefersReducedMotion()) { setView(to); return; }
    const from = now.current, t0 = performance.now(), ms = toMs(motionToken("--dur-move", "280ms")), l0 = Math.log(from.zoom), l1 = Math.log(to.zoom);
    const step = (t: number) => {
      const p = Math.min(1, Math.max(0, (t - t0) / ms)), e = 1 - (1 - p) ** 3;
      setView(p >= 1 ? to : { cx: from.cx + (to.cx - from.cx) * e, cy: from.cy + (to.cy - from.cy) * e, zoom: Math.exp(l0 + (l1 - l0) * e) });
      if (p < 1) cam.current = requestAnimationFrame(step);
    };
    cam.current = requestAnimationFrame(step);
  }, []);
  useImperativeHandle(ref, () => ({ focus: (at, zoom = 8) => go({ cx: at[0], cy: at[1], zoom }), view: () => now.current }), [go]);

  /** 화면의 한 점을 붙든 채 배율을 바꾼다 */
  const zoomAt = useCallback((px: number, py: number, f: number, dx = 0, dy = 0) => setView((v) => {
    const zoom = clampZoom(v.zoom * f), k0 = base * v.zoom, k1 = base * zoom;
    const x = v.cx + (px - W / 2) / k0, y = v.cy - (py - H / 2) / k0;
    return { zoom, cx: x - (px + dx - W / 2) / k1, cy: y + (py + dy - H / 2) / k1 };
  }), [base, W, H]);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const wheel = (e: WheelEvent) => {
      e.preventDefault(); halt();
      const r = el.getBoundingClientRect();
      zoomAt(e.clientX - r.left, e.clientY - r.top, Math.exp(-Math.max(-120, Math.min(120, e.deltaY)) * 0.002));
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  }, [zoomAt]);

  const hands = useRef(new Map<number, Pt>());
  const moved = useRef(false);
  const at = (e: { clientX: number; clientY: number }): Pt => { const r = box.current!.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  const down = (e: PointerEvent) => { if (e.button !== 0) return; halt(); if (!hands.current.size) moved.current = false; hands.current.set(e.pointerId, at(e)); };
  const drag = (e: PointerEvent<SVGSVGElement>) => {
    const was = hands.current.get(e.pointerId);
    if (!was) return;
    const is = at(e), other = [...hands.current].find(([id]) => id !== e.pointerId)?.[1];
    if (!moved.current && Math.hypot(is[0] - was[0], is[1] - was[1]) < 4) return;
    if (!moved.current) { moved.current = true; e.currentTarget.setPointerCapture(e.pointerId); }
    if (other) {
      const f = Math.hypot(is[0] - other[0], is[1] - other[1]) / Math.max(8, Math.hypot(was[0] - other[0], was[1] - other[1]));
      zoomAt((was[0] + other[0]) / 2, (was[1] + other[1]) / 2, f, (is[0] - was[0]) / 2, (is[1] - was[1]) / 2);
    } else zoomAt(was[0], was[1], 1, is[0] - was[0], is[1] - was[1]);
    hands.current.set(e.pointerId, is);
  };
  const up = (e: PointerEvent) => { hands.current.delete(e.pointerId); };
  const tap = (e: { clientX: number; clientY: number }) => {
    if (!placing || moved.current) return;
    const [px, py] = at(e);
    onPlace([Math.round((view.cx + (px - W / 2) / k) * 1000) / 1000, Math.round((view.cy - (py - H / 2) / k) * 1000) / 1000]);
  };
  const keys = (e: KeyboardEvent) => {
    const pan: Record<string, Pt> = { ArrowLeft: [48, 0], ArrowRight: [-48, 0], ArrowUp: [0, 48], ArrowDown: [0, -48] };
    if (pan[e.key]) { e.preventDefault(); zoomAt(W / 2, H / 2, 1, ...pan[e.key]); }
    else if (e.key === "+" || e.key === "=") zoomAt(W / 2, H / 2, 1.5);
    else if (e.key === "-") zoomAt(W / 2, H / 2, 1 / 1.5);
    else if (e.key === "0") go(home);
    else if (e.key === "Escape" && placing) onPlacing(false);
  };

  const step = gridStep(1 / k, 40), cell = step * k;
  const crowded = spots.length > 12 && view.zoom < 2.5; // 홀이 많은 기판은 다가갔을 때만 이름을 모두 붙인다
  const inside = (x: number, y: number) => x > -40 && x < W + 40 && y > -20 && y < H + 20;
  /** 이름표에 적을 글(고르면 값까지)과 그 폭 */
  const tag = (s: Spot) => { const text = s.id === picked ? `${s.name} ${s.value}` : s.name; return { text, wide: Math.ceil([...text].reduce((w, c) => w + (c > "\u2e80" ? 13 : /\s/.test(c) ? 4 : 8), 0)) + (s.state.shape ? 17 : 2) }; };
  /** 간격의 이름표 자리: 가까운 쪽 하우징 바깥. 다가가서 바깥이 안 보이면 잰 자리 바로 옆 */
  const pull = (s: Spot) => {
    const left = s.at[0] < (area ? (area[0] + area[2]) / 2 : 0), x = sx(s.at[0]), out = area ? sx(left ? area[0] : area[2]) + (left ? -8 : 8) : x;
    const need = tag(s).wide + 10;
    return { left, x: left ? (out > need ? out : Math.min(x, sx(s.to[0])) - 26) : out < W - need ? out : Math.max(x, sx(s.to[0])) + 26 };
  };
  const radius = (list: { c: Pt; r: number }[] | undefined, p: Pt) => list?.find((h) => Math.hypot(h.c[0] - p[0], h.c[1] - p[1]) < 0.01)?.r ?? 0;
  const holeR = (p: Pt) => radius(pcb?.holes, p);

  return (
    <div ref={box} className="view-stage plane" data-placing={placing || undefined} data-vaul-no-drag>
      {W > 0 && (
        <svg width={W} height={H} role="group" tabIndex={0} aria-label={`${label}. 방향키로 옮기고 더하기 · 빼기로 확대합니다. 0을 누르면 전체를 봅니다.`}
          onPointerDown={down} onPointerMove={drag} onPointerUp={up} onPointerCancel={up} onClick={tap} onDoubleClick={(e) => { const [px, py] = at(e); zoomAt(px, py, 1.8); }} onKeyDown={keys}>
          <defs><pattern id={grid} width={cell} height={cell} x={sx(0)} y={sy(0)} patternUnits="userSpaceOnUse"><circle cx={0.9} cy={0.9} r={0.9} className="plane-dot" /></pattern></defs>
          <rect width={W} height={H} fill={`url(#${grid})`} />
          <g transform={`translate(${W / 2} ${H / 2}) scale(${k}) translate(${-view.cx} ${view.cy})`}>
            {pcb && <path d={pcb.path} fillRule="evenodd" className="plane-pcb" />}
            {wall && <path d={wall} className="plane-wall" />}
          </g>
          {spots.filter((s) => s.gap).map((s) => { const g = pull(s), x = sx(s.at[0]), y = sy(s.at[1]); return inside(x, y) && <path key={s.id} className="plane-lead" d={`M${(x + sx(s.to[0])) / 2} ${y}H${g.x}`} />; })}
          {ghost && <g className="plane-ghost"><circle cx={sx(ghost.from[0])} cy={sy(ghost.from[1])} r={Math.max(4, holeR(ghost.to) * k)} /><path d={`M${sx(ghost.from[0])} ${sy(ghost.from[1])}L${sx(ghost.to[0])} ${sy(ghost.to[1])}`} /></g>}
          {spots.map((s) => {
            const on = s.id === picked, x = sx(s.at[0]), y = sy(s.at[1]), x2 = sx(s.to[0]), y2 = sy(s.to[1]);
            if ((!on && !s.state.shape) || !inside(x, y)) return null;
            return (
              <g key={s.id} className="plane-mark" data-tone={s.state.tone} data-on={on || undefined}>
                <circle cx={s.gap ? (x + x2) / 2 : x} cy={s.gap ? (y + y2) / 2 : y} r={s.gap ? Math.max(9, Math.hypot(x2 - x, y2 - y) / 2 + 6) : Math.max(9, holeR(s.at) * k + 5)} />
                {on && <path className="plane-off" d={`M${x} ${y}L${x2} ${y2}`} />}
                {on && !s.gap && <><path className="plane-c1" d={`M${x - 6} ${y}h12M${x} ${y - 6}v12`} /><path className="plane-c2" d={`M${x2 - 6} ${y2}h12M${x2} ${y2 - 6}v12`} /></>}
              </g>
            );
          })}
          {pin && <circle className="plane-pin-dot" cx={sx(pin[0])} cy={sy(pin[1])} r={5} />}
        </svg>
      )}
      {W > 0 && spots.map((s) => {
        const on = s.id === picked, x = sx(s.at[0]), y = sy(s.at[1]);
        if ((crowded && !on && !s.state.shape) || !inside(x, y)) return null;
        const { text, wide } = tag(s);
        const out = s.gap ? pull(s) : null, left = out ? out.left : x > W / 2; // 홀은 기판 안쪽으로, 두 원의 바깥에
        const r = Math.max(9, holeR(s.at) * k + 5), x2 = sx(s.to[0]), r2 = radius(g.housing?.circles, s.to) * k + 3;
        const old = ghost && Math.hypot(ghost.to[0] - s.at[0], ghost.to[1] - s.at[1]) < 0.01 ? sx(ghost.from[0]) : x; // 옛 자리의 점선도 비켜 간다
        const edge = out ? out.x : left ? Math.min(x - r, x2 - r2, old - r) : Math.max(x + r, x2 + r2, old + r);
        const px = Math.min(W - wide - 4, Math.max(4, left ? edge - 6 - wide : edge + 6));
        const py = Math.min(H - 14, Math.max(14, y));
        return (
          <button key={s.id} type="button" className="plane-tag" data-tone={s.state.shape ? s.state.tone : undefined} data-on={on || undefined} data-end={left || undefined}
            style={{ "--x": `${Math.round(px)}px`, "--y": `${Math.round(py)}px`, "--w": `${wide}px` } as CSSProperties} aria-pressed={on} title={`${s.name} ${s.value}`} onClick={() => onPick(s.id)}>
            {s.state.shape && <StatusMark shape={s.state.shape} title={s.state.text} />}<span className="num">{text}</span>
          </button>
        );
      })}
      {W > 0 && ghost && <span className="plane-tag" data-mid style={{ "--x": `${Math.round(sx(ghost.from[0]))}px`, "--y": `${Math.round(sy(ghost.from[1]) - Math.max(4, holeR(ghost.to) * k) - 14)}px` } as CSSProperties}>{ghost.name}</span>}
      {W > 0 && comments.map((c, i) => {
        if (c.x === null || c.y === null) return null;
        const x = sx(c.x), y = sy(c.y);
        const r = Math.max(3, holeR([c.x, c.y]) * k + 5); // 홀에 단 의견은 홀 표시 아래에 매달린다
        return inside(x, y) && (
          <button key={c.id} type="button" className="plane-pin" data-on={c.id === openComment || undefined} style={{ "--x": `${Math.round(x)}px`, "--y": `${Math.round(y + r)}px` } as CSSProperties}
            aria-label={`의견 ${i + 1}, ${c.author_name}: ${c.body}`} title={`${c.author_name}: ${c.body}`} onClick={() => onComment(c.id)}><PersonAvatar name={c.author_name} size={24} /></button>
        );
      })}
      <Tools>
        <button type="button" className="btn-quiet is-icon" onClick={() => go({ ...now.current, zoom: clampZoom(now.current.zoom * 1.8) })} aria-label="확대"><ZoomIn className="h-4 w-4" /></button>
        <button type="button" className="btn-quiet is-icon" onClick={() => go({ ...now.current, zoom: clampZoom(now.current.zoom / 1.8) })} aria-label="축소"><ZoomOut className="h-4 w-4" /></button>
        <button type="button" className="btn-quiet is-icon" onClick={() => go(home)} aria-label="전체 보기" title="전체 보기"><Maximize2 className="h-4 w-4" /></button>
      </Tools>
      <div className="view-tools" data-side="right">
        <button type="button" className="btn-quiet" aria-pressed={placing} onClick={() => onPlacing(!placing)}><IconComment className="h-4 w-4" />{placing ? "취소" : "위치에 의견"}</button>
      </div>
      {placing && <p className="plane-tip" role="status">의견을 남길 곳을 누르세요</p>}
      {W > 0 && <span className="plane-scale num" style={{ width: `${cell}px` }}>{Number(step.toFixed(3))} mm</span>}
    </div>
  );
});
const Tools = ({ children }: { children: ReactNode }) => <div className="view-tools" role="group" aria-label="도면 확대 · 축소">{children}</div>;
export default PlaneStage;

/** 방향 후보 하나의 작은 그림: 하우징 안에 PCB 를 그 방향으로 놓는다. 1번 홀을 채워 방향을 알아보게 한다 */
export function MiniPlan({ geometry: g, align }: { geometry: DesignResult["geometry"]; align: Align }) {
  const b = boundsOf(g.housing?.loops.flat() ?? [], g.housing?.circles) ?? boundsOf((g.pcb?.outline ?? []), [])!;
  const m = Math.max(b[2] - b[0], b[3] - b[1]) * 0.05, one = g.pcb?.holes[0];
  return (
    <svg viewBox={`${b[0] - m} ${-b[3] - m} ${b[2] - b[0] + 2 * m} ${b[3] - b[1] + 2 * m}`} className="plane-mini" aria-hidden>
      {g.pcb && <path d={[pathOf(g.pcb.outline), ...g.pcb.loops.map(pathOf), ...g.pcb.holes.map((c) => circlePath(c.c, c.r))].join(" ")} fillRule="evenodd" className="plane-pcb" transform={alignTransform(align)} />}
      {g.housing && <path d={g.housing.loops.map(pathOf).join(" ")} className="plane-wall" />}
      {one && (() => { const p = place(one.c, align); return <circle cx={p[0]} cy={-p[1]} r={one.r * 1.25} className="plane-one" />; })()}
    </svg>
  );
}

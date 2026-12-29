// Platform 4.30.0 · 빛길 (ADR 050): 한 실행의 단계가 앞뒤 순서대로 서고, 끝난 곳까지 빛이 지나가 있다.
//  · 끌고 확대하는 빈 캔버스 대신 우리 계기의 홈과 빛으로 그린다. 확대가 없으니 단계 이름은 늘 읽히는 크기다
//  · 단계에 마우스나 초점을 대면 위 눈금판이 그 단계로 바뀌고, 누르면 오른쪽에 자세한 내용이 열린다
//  · 움직임은 일이 생긴 순간에만 있다(빛이 다음 단계로 이어질 때 · 단계 상태가 바뀔 때). 계속 도는 효과는 위쪽 작업 표시 하나뿐이다
import { useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import type { useProbe } from "../../hooks/useProbe";
import { linkPath, stepAgent, type Link, type RunStep } from "../../lib/runView";
import AgentMark, { AgentFace } from "../AgentMark";
import { Word } from "../ui";

/** 한 줄의 높이 · 첫 줄 표의 가운데 · 이름표가 끝나는 곳(rem), 표의 크기(px) */
const ROW = 6.8, TOP = 3, LABEL = 4.6, MARK = 40;

export default function RunStage({ steps, links, times, sel, look: { probe, hold, drop }, changed, onPick }: {
  steps: RunStep[]; links: Link[]; /** 단계마다 걸린 시간 */ times: Record<string, string>;
  sel: string; /** 훑어 읽는 단계 */ look: ReturnType<typeof useProbe<string>>; /** 상태가 막 바뀐 단계 */ changed: Record<string, string>;
  onPick: (id: string, from: HTMLElement) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 0, rem: 16 });
  useLayoutEffect(() => {
    const el = box.current!;
    const measure = () => setSize({ w: el.clientWidth, rem: parseFloat(getComputedStyle(document.documentElement).fontSize) || 16 });
    measure();
    const watch = new ResizeObserver(measure);
    watch.observe(el);
    return () => watch.disconnect();
  }, []);

  const cols = Math.max(...steps.map((s) => s.col)) + 1, rows = Math.max(...steps.map((s) => s.row));
  const at = new Map(steps.map((s) => [s.id, s]));
  const geo = { colW: size.w / cols, rowH: ROW * size.rem, y0: TOP * size.rem, label: LABEL * size.rem, half: MARK / 2 };
  const look = probe || sel;
  const beside = new Set(links.filter((l) => l.from === look || l.to === look).flatMap((l) => [l.from, l.to]));
  const paths = size.w ? links.map((l) => {
    const a = at.get(l.from)!, b = at.get(l.to)!;
    // 기술 검토는 단계마다 따로 받으므로, 통과한 단계의 빛은 다른 단계를 기다리지 않고 검토까지 간다
    return { ...l, d: linkPath(a, b, steps, geo), lit: a.done && (b.kind === "reviewer" || b.begun), near: !!look && (l.from === look || l.to === look) };
  }) : [];

  return (
    <div className="flow-scroll">
      <div ref={box} className="flow-stage" data-look={!!look || undefined} style={{ "--cols": cols, "--rows": rows, "--row": `${ROW}rem`, "--top": `${TOP}rem`, "--label": `${LABEL}rem` } as CSSProperties}>
        <svg className="flow-lines" aria-hidden width={size.w} height="100%">
          {paths.map((p) => <path key={p.id} d={p.d} />)}
          {paths.map((p) => <path key={p.id} d={p.d} className="flow-beam" pathLength={1} data-lit={p.lit || undefined} />)}
          {paths.filter((p) => p.near).map((p) => <path key={p.id} d={p.d} className="flow-near" data-lit={p.lit || undefined} />)}
        </svg>
        <ol aria-label="AI 작업 단계 (순서대로)">
          {steps.map((s) => {
            const on = sel === s.id, time = times[s.id];
            return (
              <li key={s.id} style={{ "--col": s.col, "--at": s.row } as CSSProperties} data-far={(!!look && look !== s.id && !beside.has(s.id)) || undefined}>
                <button type="button" className="flow-stop" data-step={s.id} aria-pressed={on} data-tone={s.state.tone} data-done={s.done || undefined} data-wait={(!s.begun && s.state.tone === "muted") || undefined}
                  {...hold(s.id)} onPointerLeave={() => drop(s.id)}
                  onClick={(e) => onPick(s.id, e.currentTarget)}>
                  {stepAgent(s) ? <AgentFace agent={stepAgent(s)} size={MARK} running={s.state.tone === "run"} />
                    : <AgentMark agent={s.agent} size={MARK} running={s.state.tone === "run"} />}
                  <b>{s.name}</b>
                  <span key={changed[s.id] ?? "still"} className={changed[s.id] ? "node-changed" : undefined}>
                    {s.state.tone === "muted" && s.done && s.kind === "agent" && !s.reused && time
                      ? <small><span className="sr-only">통과, </span>{time}</small>
                      : <Word tone={s.state.tone} shape={s.state.shape}>{s.state.text}</Word>}
                  </span>
                </button>
              </li>
            );
          })}
        </ol>
      </div>
    </div>
  );
}

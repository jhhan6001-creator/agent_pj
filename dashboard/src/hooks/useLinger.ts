// Platform 4.59.0: 도는 중이던 것이 사라질 때, 어떻게 끝났는지 알면 끝나는 모습을 보일 만큼만 마지막 값을 붙잡는다.
//  까닭을 모르면 붙잡지 않는다. 결과를 늦게 보이지 않게, 결과는 부르는 쪽이 기다리지 않고 함께 그린다.
import { useEffect, useReducer, useRef } from "react";
import type { FxEnd } from "../components/fx/fxClips";

/** 되풀이 한 바퀴를 마저 도는 시간(길면 1.34초) + 끝나는 동작(0.8초) */
export const LINGER_MS = 2200;

export function useLinger<T>(now: T | null | false | undefined, end: FxEnd, /** 무엇의 실행인지. 바뀌면 붙잡지 않는다(다른 과제로 넘어간 화면) */ of = "", ms = LINGER_MS): { value: T | null; end: FxEnd } {
  const held = useRef<{ value: T; end: FxEnd; of: string } | null>(null);
  const [, again] = useReducer((n: number) => n + 1, 0);
  if (held.current && held.current.of !== of) held.current = null;
  if (now) held.current = { value: now, end: "", of };
  else if (held.current && !held.current.end) held.current = end ? { ...held.current, end } : null;
  const live = !!now;
  useEffect(() => {
    if (live || !held.current) return;
    const t = window.setTimeout(() => { held.current = null; again(); }, ms);
    return () => window.clearTimeout(t);
  }, [live, ms]);
  return held.current ?? { value: null, end: "" };
}

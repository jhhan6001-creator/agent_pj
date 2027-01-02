// Platform 4.80.0 · 실행 이벤트(execution)를 앱 전체에서 한곳에 모은다. 오른쪽 축소 오피스가 읽는다(5.0 작업 단위 11, ADR 080)
//  · App 이 이벤트마다 넣는다. 읽는 쪽(축소 오피스)은 펼쳐 있을 때만 구독해, 접힌 동안에는 다시 그리지 않는다
import { useSyncExternalStore } from "react";
import type { ExecEvent } from "../api/client";

const MAX = 200;
let list: ExecEvent[] = [];
const subs = new Set<() => void>();

export function feedExec(e: ExecEvent): void {
  list = [...list.slice(-(MAX - 1)), e];
  subs.forEach((f) => f());
}
export const clearExecs = (): void => { list = []; subs.forEach((f) => f()); };

export function useLiveExecs(on = true): ExecEvent[] {
  return useSyncExternalStore((f) => { if (!on) return () => undefined; subs.add(f); return () => { subs.delete(f); }; }, () => list, () => list);
}

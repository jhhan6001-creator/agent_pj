// Platform 4.84.0 · 화면 파일을 미리 받는다 (ADR 084)
//  React 는 기다림 안내를 한 번 그리면 깜빡이지 않게 약 0.3초를 붙잡는다. 파일이 금방 와도 메뉴를 처음 누르면 그만큼 비어 보였다.
//  · lazy(): React.lazy 와 쓰는 법이 같고 preload() 가 더 있다. 이미 받은 화면은 기다림 없이 바로 그린다
//  · warmPages(): 첫 화면이 뜬 뒤 브라우저가 한가할 때 하나씩 받는다. 데이터 절약 모드나 느린 통신에서는 받지 않는다
//  · warmOnIntent(): 메뉴나 과제 줄에 마우스 · 초점이 닿으면 그 화면만 먼저 받는다
import { createElement, lazy as reactLazy, useState, type ComponentType } from "react";

export type PageFile<T extends ComponentType<any>> = T & { preload: () => Promise<void> };

export function lazy<T extends ComponentType<any>>(get: () => Promise<{ default: T }>): PageFile<T> {
  let got: T | null = null;
  let asking: Promise<{ default: T }> | null = null;
  const ask = () => (asking ??= get().then((m) => { got = m.default; return m; }, (e) => { asking = null; throw e; }));
  const Wait = reactLazy(ask) as unknown as T;
  // 그리는 동안에는 처음 고른 것을 그대로 쓴다: 중간에 바꾸면 화면이 처음부터 다시 만들어진다
  const Page = (props: any) => { const [Shown] = useState<T>(() => got ?? Wait); return createElement(Shown, props); };
  return Object.assign(Page, { preload: () => ask().then(() => undefined, () => undefined) }) as unknown as PageFile<T>;
}

type Net = { saveData?: boolean; effectiveType?: string };
/** 미리 받아도 되는 통신인가 — 순수 함수. 알 수 없으면(Safari · Firefox) 받는다 */
export const mayWarm = (net: Net | undefined, online: boolean): boolean =>
  online && !net?.saveData && !/(^|-)2g$|^3g$/.test(net?.effectiveType ?? "");

const allowed = () => mayWarm((navigator as Navigator & { connection?: Net }).connection, navigator.onLine);
const whenIdle = (fn: () => void): (() => void) => {
  if (typeof window.requestIdleCallback === "function") { const id = window.requestIdleCallback(fn, { timeout: 4000 }); return () => window.cancelIdleCallback(id); }
  const t = window.setTimeout(fn, 600); return () => window.clearTimeout(t);
};

/** 차례대로 하나씩. 돌려준 함수를 부르면 남은 것은 받지 않는다 */
export function warmPages(files: { preload: () => Promise<void> }[]): () => void {
  let stop = false, cancel = () => {};
  const next = (i: number) => {
    if (stop || i >= files.length || !allowed()) return;
    cancel = whenIdle(() => { void files[i].preload().then(() => next(i + 1)); });
  };
  next(0);
  return () => { stop = true; cancel(); };
}

/** 앱 안의 링크(#…)에 손이 닿았을 때 그 화면 파일을 받는다 */
export function warmOnIntent(fileOf: (hash: string) => { preload: () => Promise<void> } | undefined): () => void {
  const on = (e: Event) => {
    const hash = (e.target as HTMLElement | null)?.closest?.('a[href^="#"]')?.getAttribute("href");
    if (hash && allowed()) void fileOf(hash)?.preload();
  };
  const kinds = ["pointerover", "focusin"] as const;
  kinds.forEach((k) => document.addEventListener(k, on, { passive: true }));
  return () => kinds.forEach((k) => document.removeEventListener(k, on));
}

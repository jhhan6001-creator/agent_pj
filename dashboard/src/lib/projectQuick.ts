// Platform 4.55.0 · 휴대폰 과제 줄을 길게 누르면(450ms) 빠른 메뉴 시트가 열린다(layouts/MobileAppShell).
import { useRef, type PointerEvent, type MouseEvent } from "react";
import { haptic } from "./haptics";

const EVT = "rdax:project-quick";
export const HOLD_MS = 450;

export function openProjectQuick(projectId: string) {
  window.dispatchEvent(new CustomEvent<string>(EVT, { detail: projectId }));
}
export function onProjectQuick(fn: (projectId: string) => void): () => void {
  const h = (e: Event) => fn((e as CustomEvent<string>).detail);
  window.addEventListener(EVT, h);
  return () => window.removeEventListener(EVT, h);
}

/** 길게 누르기. 10px 넘게 움직이면(스크롤 · 밀기) 취소, 발동한 뒤의 누름(click)은 삼킨다. 손가락(터치)에서만 */
export function useLongPress(onHold: () => void) {
  const t = useRef(0), at = useRef<{ x: number; y: number } | null>(null), fired = useRef(false);
  const stop = () => { window.clearTimeout(t.current); at.current = null; };
  return {
    onPointerDown: (e: PointerEvent) => {
      if (e.pointerType !== "touch") return;
      fired.current = false; at.current = { x: e.clientX, y: e.clientY };
      t.current = window.setTimeout(() => { fired.current = true; haptic("tick"); onHold(); }, HOLD_MS);
    },
    onPointerMove: (e: PointerEvent) => { const a = at.current; if (a && Math.hypot(e.clientX - a.x, e.clientY - a.y) > 10) stop(); },
    onPointerUp: stop, onPointerCancel: stop,
    onClickCapture: (e: MouseEvent) => { if (fired.current) { fired.current = false; e.preventDefault(); e.stopPropagation(); } },
    onContextMenu: (e: MouseEvent) => { if (fired.current || at.current) e.preventDefault(); },
  };
}

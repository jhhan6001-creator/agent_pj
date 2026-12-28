// Platform 1.23.0: 모달 공통 포커스 규칙
//  · 열릴 때: 연 요소를 기억하고, 대화상자 안의 [data-autofocus] 또는 대화상자 자체로 포커스를 옮긴다
//    (이미 안쪽에 포커스가 있으면 건드리지 않는다).
//  · 열려 있는 동안: Tab/Shift+Tab이 대화상자 밖으로 나가지 않는다. onEscape가 있으면 Esc로 닫는다.
//  · 닫힐 때: 연 요소가 아직 화면에 있으면 그 요소로 포커스를 돌려준다. 스크롤 위치는 움직이지 않는다.
// Platform 4.19.0
//  · 돌아갈 곳은 닫는 시점에 다시 찾는다: 연 요소 → 같은 기능의 새 단추(opts.fallback 선택자) → 현재 화면 제목.
//  · 가두지 않는 창(trap: false)에서 사용자가 이미 바깥 요소를 눌러 초점을 옮겼으면 빼앗지 않는다.
//  · Esc 는 한 번에 한 층만 닫는다: 초점이 없으면 가장 나중에 열린 창이, 다른 층이 처리한 Esc 는 건너뛴다.
import { useEffect, useRef, type RefObject } from "react";

const FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])';

/** 열린 순서. 초점이 어디에도 없을 때(body) Esc 를 받을 창을 정한다 */
const layers: object[] = [];

const visible = (n: HTMLElement) => n.isConnected && n !== document.body && n.getClientRects().length > 0;

/** 현재 화면 제목으로 초점을 옮긴다(메뉴 이동 · 돌아갈 단추가 사라졌을 때). 제목이 없으면 본문 영역 */
export function focusPageTitle(): void {
  const main = document.querySelector<HTMLElement>("main");
  const el = Array.from(main?.querySelectorAll<HTMLElement>("h1, [data-page-title], h2") ?? []).find((n) => visible(n) && !n.closest("[role=dialog]")) ?? main;
  if (!el) return;
  if (!el.hasAttribute("tabindex")) el.setAttribute("tabindex", "-1");
  el.focus({ preventScroll: true });
}

/** 제자리에서 펼친 입력 칸의 첫 칸으로. 휴대폰은 가상 키보드가 화면을 덮으므로 사람이 칸을 누를 때 연다 */
export function focusFirstField(box: HTMLElement | null): void {
  if (window.matchMedia("(pointer: coarse)").matches) return;
  box?.querySelector<HTMLElement>("textarea, select, input:not([type=file])")?.focus({ preventScroll: true });
}

export function useDialogFocus(ref: RefObject<HTMLElement | null>, opts: { enabled?: boolean; onEscape?: () => void; trap?: boolean; fallback?: string } = {}) {
  const { enabled = true, trap = true } = opts;
  const escRef = useRef(opts.onEscape);
  escRef.current = opts.onEscape;
  const fallbackRef = useRef(opts.fallback);
  fallbackRef.current = opts.fallback;

  useEffect(() => {
    if (!enabled) return;
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const box = ref.current;
    let shown = !!box; // 창을 그리지 않은 채 붙어 있던 화면이 사라질 때는 초점을 건드리지 않는다
    const layer = {};
    layers.push(layer);
    if (box && !box.contains(document.activeElement)) {
      const target = box.querySelector<HTMLElement>("[data-autofocus]") ?? box;
      if (target === box && !box.hasAttribute("tabindex")) box.setAttribute("tabindex", "-1");
      target.focus({ preventScroll: true });
    }
    const onKey = (e: KeyboardEvent) => {
      const el = ref.current;
      if (!el) return;
      shown = true;
      // 겹친 대화상자에서는 포커스를 가진 쪽만 Esc에 반응한다
      const inside = el.contains(document.activeElement) || document.activeElement === document.body;
      if (e.key === "Escape") {
        if (e.defaultPrevented || !escRef.current || !inside) return;
        if (document.activeElement === document.body && layers[layers.length - 1] !== layer) return;
        e.preventDefault();
        escRef.current();
        return;
      }
      if (!trap || e.key !== "Tab" || !inside) return;
      const items = Array.from(el.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((n) => n.offsetParent !== null || n === document.activeElement);
      if (!items.length) { e.preventDefault(); return; }
      const first = items[0], last = items[items.length - 1];
      if (e.shiftKey && (document.activeElement === first || document.activeElement === el)) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      layers.splice(layers.indexOf(layer), 1);
      if (!shown) return;
      const now = document.activeElement;
      const moved = now && now !== document.body && now !== opener && !box?.contains(now);
      if (!trap && moved) return;
      if (opener && visible(opener)) { opener.focus({ preventScroll: true }); return; }
      const again = fallbackRef.current ? Array.from(document.querySelectorAll<HTMLElement>(fallbackRef.current)).find(visible) : undefined;
      if (again) { again.focus({ preventScroll: true }); return; }
      focusPageTitle();
    };
  }, [enabled, trap, ref]);
}

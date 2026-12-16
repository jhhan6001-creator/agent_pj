// Platform 1.23.0: 모달 공통 포커스 규칙
//  · 열릴 때: 연 요소를 기억하고, 대화상자 안의 [data-autofocus] 또는 대화상자 자체로 포커스를 옮긴다
//    (이미 안쪽에 포커스가 있으면 건드리지 않는다).
//  · 열려 있는 동안: Tab/Shift+Tab이 대화상자 밖으로 나가지 않는다. onEscape가 있으면 Esc로 닫는다.
//  · 닫힐 때: 연 요소가 아직 화면에 있으면 그 요소로 포커스를 돌려준다. 스크롤 위치는 움직이지 않는다.
import { useEffect, useRef, type RefObject } from "react";

const FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])';

export function useDialogFocus(ref: RefObject<HTMLElement | null>, opts: { enabled?: boolean; onEscape?: () => void; trap?: boolean } = {}) {
  const { enabled = true, trap = true } = opts;
  const escRef = useRef(opts.onEscape);
  escRef.current = opts.onEscape;

  useEffect(() => {
    if (!enabled) return;
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const box = ref.current;
    if (box && !box.contains(document.activeElement)) {
      const target = box.querySelector<HTMLElement>("[data-autofocus]") ?? box;
      if (target === box && !box.hasAttribute("tabindex")) box.setAttribute("tabindex", "-1");
      target.focus({ preventScroll: true });
    }
    const onKey = (e: KeyboardEvent) => {
      const el = ref.current;
      if (!el) return;
      // 겹친 대화상자에서는 포커스를 가진 쪽만 Esc에 반응한다
      const inside = el.contains(document.activeElement) || document.activeElement === document.body;
      if (e.key === "Escape" && escRef.current && inside) { escRef.current(); return; }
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
      if (opener && opener.isConnected) opener.focus({ preventScroll: true });
    };
  }, [enabled, trap, ref]);
}

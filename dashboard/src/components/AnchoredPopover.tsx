// 4.28.0 누른 단추 바로 아래에 여는 작은 창 (PC). 바깥을 누르거나 Esc 로 닫히고 초점은 단추로 돌아간다
import { useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";
import { useDialogFocus } from "../hooks/useDialogFocus";
import { usePresence } from "../lib/motion";

const OUT_MS = 140; // --dur-popover-out
const GAP = 6, EDGE = 8;

export function AnchoredPopover({ anchor, open, onClose, label, width = 300, children }: {
  anchor: RefObject<HTMLElement | null>; open: boolean; onClose: () => void; label: string; width?: number; children: ReactNode;
}) {
  const box = useRef<HTMLDivElement>(null);
  const { mounted, state } = usePresence(open, OUT_MS);
  const [place, setPlace] = useState({ left: 0, top: 0, origin: 0 });
  useDialogFocus(box, { enabled: open, onEscape: onClose, trap: false });

  useLayoutEffect(() => {
    if (!open) return;
    const put = () => {
      const r = anchor.current?.getBoundingClientRect();
      if (!r) return;
      const left = Math.max(EDGE, Math.min(r.left, window.innerWidth - width - EDGE));
      setPlace({ left, top: r.bottom + GAP, origin: r.left + Math.min(r.width, width) / 2 - left });
    };
    const outside = (e: PointerEvent) => {
      const to = e.target as Node;
      if (!box.current?.contains(to) && !anchor.current?.contains(to)) onClose();
    };
    put();
    window.addEventListener("resize", put);
    document.addEventListener("scroll", put, { passive: true, capture: true });
    document.addEventListener("pointerdown", outside);
    return () => {
      window.removeEventListener("resize", put);
      document.removeEventListener("scroll", put, { capture: true });
      document.removeEventListener("pointerdown", outside);
    };
  }, [open, anchor, width, onClose]);

  if (!mounted) return null;
  return createPortal(
    <div ref={box} role="dialog" aria-label={label} tabIndex={-1} data-state={state} inert={state === "closed" || undefined}
      style={{ left: place.left, top: place.top, width, maxHeight: `calc(100dvh - ${place.top + EDGE}px)`, ["--popover-origin" as string]: `${place.origin}px top` }}
      className="popover fixed z-popover overflow-y-auto rounded-xl border border-line-strong bg-surface outline-none">
      {children}
    </div>, document.body);
}

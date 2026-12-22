// 4.28.0 같은 내용을 PC 에서는 가운데 창으로, 휴대폰에서는 아래 시트로 여는 틀
import { useRef, type HTMLAttributes, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { useDialogFocus } from "../hooks/useDialogFocus";
import { useIsMobile } from "../hooks/useIsMobile";
import { useModalPresence } from "../lib/motion";
import MobileBottomSheet from "./MobileBottomSheet";

/** 부모가 조건부로 그리는 창의 열림 상태. close 는 닫힘 전환을 보여 준 뒤 onClose 를 부른다 */
export function useSheet(onClose: () => void) {
  const mobile = useIsMobile();
  const { state, close } = useModalPresence(onClose, mobile ? 500 : 180);
  return { mobile, state, close };
}

export function SheetDialog({ sheet: { mobile, state, close }, title, kicker, width, footer, sheetFooter, backdrop, children }: {
  sheet: ReturnType<typeof useSheet>; title: string; kicker?: string; width: number; /** PC 창 아래 줄 */ footer?: ReactNode;
  /** 휴대폰 시트 아래 줄 */ sheetFooter?: ReactNode; /** 창 바깥까지 받는 동작 (파일 끌어 놓기) */ backdrop?: HTMLAttributes<HTMLDivElement>; children: ReactNode;
}) {
  const box = useRef<HTMLDivElement>(null);
  useDialogFocus(box, { enabled: !mobile, onEscape: close });
  if (mobile) return <MobileBottomSheet open={state === "open"} onClose={close} title={title} kicker={kicker} footer={sheetFooter}>{children}</MobileBottomSheet>;
  return createPortal(
    <div data-state={state} className="scrim fixed inset-0 z-modal flex items-center justify-center bg-scrim/60 p-6"
      onMouseDown={(e) => { if (e.target === e.currentTarget) close(); }} {...backdrop}>
      <div ref={box} role="dialog" aria-modal="true" aria-label={title} data-state={state} style={{ width }}
        className="modal flex max-h-full max-w-full flex-col overflow-hidden rounded-2xl border border-line bg-surface-raised">
        <div className="flex min-h-[3.5rem] shrink-0 items-center gap-3 border-b border-line py-2 pl-5 pr-3">
          <div className="min-w-0 flex-1">
            <h2 className="t-card">{title}</h2>
            {kicker && <p className="truncate text-aux text-fg-muted" title={kicker}>{kicker}</p>}
          </div>
          <button type="button" className="rounded-lg p-1.5 text-fg-muted hover:bg-overlay/[0.06]" onClick={close} aria-label="닫기"><X className="h-4 w-4" /></button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto">{children}</div>
        {footer && <div className="shrink-0 border-t border-line px-5 py-3">{footer}</div>}
      </div>
    </div>, document.body);
}

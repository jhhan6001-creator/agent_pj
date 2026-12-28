// 4.29.0 같은 내용을 PC 에서는 가운데 창으로, 휴대폰에서는 아래 시트로 여는 틀
// 4.30.0 (ADR 050): 모든 창이 이 틀 하나를 쓴다. 모서리 · 머리 높이 · 제목 크기 · 발의 단추 자리가 같다.
//  초점은 열릴 때 안으로, 닫힐 때 연 단추로 돌아가고 Tab 은 밖으로 나가지 않는다(PC useDialogFocus · 휴대폰 MobileBottomSheet).
//  locked 는 저장 · 전송이 끝나기 전에 바탕 · Esc · 닫기 단추로 창이 사라지지 않게 한다
import { useRef, type HTMLAttributes, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useDialogFocus } from "../hooks/useDialogFocus";
import { useIsMobile } from "../hooks/useIsMobile";
import { useModalPresence } from "../lib/motion";
import MobileBottomSheet from "./MobileBottomSheet";
import { CloseButton } from "./ui";

/** 부모가 조건부로 그리는 창의 열림 상태. close 는 닫힘 전환을 보여 준 뒤 onClose 를 부른다 */
export function useSheet(onClose: () => void) {
  const mobile = useIsMobile();
  const { state, close } = useModalPresence(onClose, mobile ? 500 : 180);
  return { mobile, state, close };
}

export function SheetDialog({ sheet: { mobile, state, close }, title, kicker, width, note, footer, backdrop, locked = false, children }: {
  sheet: ReturnType<typeof useSheet>; title: string; kicker?: string; width: number;
  /** 발 왼쪽의 한 줄 안내 */ note?: ReactNode;
  /** 발의 단추. 휴대폰에서도 같은 단추를 쓴다 */ footer?: ReactNode;
  /** 창 바깥까지 받는 동작 (파일 끌어 놓기) */ backdrop?: HTMLAttributes<HTMLDivElement>;
  /** 저장 · 전송 중에는 닫히지 않는다 */ locked?: boolean; children: ReactNode;
}) {
  const box = useRef<HTMLDivElement>(null);
  const leave = () => { if (!locked) close(); };
  useDialogFocus(box, { enabled: !mobile, onEscape: leave });
  const foot = (footer || note) && <div className="win-f">{note && <p className="win-note">{note}</p>}{footer}</div>;
  if (mobile) return <MobileBottomSheet open={state === "open"} onClose={leave} locked={locked} title={title} kicker={kicker} footer={foot || undefined}>{children}</MobileBottomSheet>;
  return createPortal(
    <div data-state={state} className="scrim fixed inset-0 z-modal flex items-center justify-center bg-scrim/60 p-6"
      onMouseDown={(e) => { if (e.target === e.currentTarget) leave(); }} {...backdrop}>
      <div ref={box} role="dialog" aria-modal="true" aria-label={title} data-state={state} style={{ width: `${width / 15}rem` }} className="modal win">
        <header className="win-h">
          <div className="min-w-0 flex-1">
            <h2 className="t-section">{title}</h2>
            {kicker && <p className="truncate text-aux text-fg-muted" title={kicker}>{kicker}</p>}
          </div>
          <CloseButton onClick={leave} disabled={locked} />
        </header>
        <div className="min-h-0 flex-1 overflow-y-auto">{children}</div>
        {foot}
      </div>
    </div>, document.body);
}

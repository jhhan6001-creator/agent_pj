// v0.91 반응형 인스펙터: PC(≥768px) 우측 480px 직각 패널 ↔ 모바일 vaul 바텀 시트(55% 요약 / 92% 전체)
// 1.15.0 PC 패널: 열기 400ms · 닫기 200ms(오른쪽 16px, transition 이라 도중에 반대로 이어짐). 열 때 패널로 초점을 옮기고
//   닫으면(Esc · 닫기 단추) 패널을 연 요소로 초점을 돌려준다. 모바일 시트는 vaul 이 움직임을 맡는다(CSS transform 을 겹치지 않음).
import { useEffect, useRef, type ReactNode } from "react";
import { enterInspector, useCopilotStatus } from "../lib/copilotBus";
import { usePresence } from "../lib/motion";
import { useIsMobile } from "../hooks/useIsMobile";
import MobileBottomSheet from "./MobileBottomSheet";
import { CloseButton } from "./ui";

export default function AdaptiveInspector({ open, onClose, label = "상세 인스펙터", bodyClass = "divide-y divide-line", returnFocus, ...now }: {
  open: boolean; onClose: () => void; title: ReactNode; kicker?: ReactNode; children: ReactNode; footer?: ReactNode;
  /** PC 패널 머리 왼쪽에 홀로 서는 그림(3D 아이콘 56px). 휴대폰 시트에는 그리지 않는다 */
  art?: ReactNode;
  label?: string; bodyClass?: string;
  /** 닫을 때 초점을 돌려줄 곳을 직접 정한다(흐름도 노드처럼 마우스로 눌러도 초점을 받지 않는 요소). 없으면 연 요소 */
  returnFocus?: () => HTMLElement | null;
}) {
  const mobile = useIsMobile();
  const { mounted, state } = usePresence(open && !mobile, 200);
  const panel = useRef<HTMLElement>(null);
  const opener = useRef<HTMLElement | null>(null);
  useEffect(() => {
    if (mobile) return;
    if (open) {
      const a = document.activeElement as HTMLElement | null;
      if (a && a !== document.body && !panel.current?.contains(a)) opener.current = a;
      return;
    }
    const back = returnFocus?.() ?? opener.current;
    opener.current = null;
    // 다음 프레임에 확인한다(흐름도 노드는 Esc 를 받으면 스스로 초점을 놓는다).
    //  초점이 사라졌거나 · 패널 안이거나 · 돌아갈 곳 자체일 때만 되돌린다(사용자가 이미 다른 곳을 누른 경우는 그대로 둔다)
    // 돌아갈 요소가 잠깐 숨겨져 있으면(흐름도는 선택이 바뀐 노드를 한 프레임 다시 잰다) 몇 프레임 더 시도한다
    let r = 0;
    let tries = 0;
    const restore = () => {
      const a = document.activeElement;
      if (!back?.isConnected || !(!a || a === document.body || a === back || panel.current?.contains(a))) return;
      back.focus({ preventScroll: true });
      if (document.activeElement !== back && ++tries < 12) r = requestAnimationFrame(restore);
    };
    r = requestAnimationFrame(restore);
    return () => cancelAnimationFrame(r);
  }, [open, mobile]);
  // 보이기 시작한 뒤(visibility 가 풀린 뒤)에야 초점을 받을 수 있다
  useEffect(() => {
    if (state === "open" && !mobile && !panel.current?.contains(document.activeElement)) panel.current?.focus({ preventScroll: true });
  }, [state, mobile]);
  // 4.19.0: 오른쪽 자리는 하나. 상세창이 열리면 코파일럿은 뒤에서 기다린다
  const chat = useCopilotStatus();
  useEffect(() => { if (open && !mobile) return enterInspector(); }, [open, mobile]);
  useEffect(() => {
    if (!open || mobile) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && !e.defaultPrevented) { e.preventDefault(); onClose(); } };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, mobile, onClose]);

  // 4.30.0: 닫히는 200ms 동안 글이 먼저 비지 않게 마지막 내용을 들고 나간다
  const held = useRef(now);
  if (open) held.current = now;
  const { title, kicker, children, footer, art } = mobile ? now : held.current;

  if (mobile) {
    return (
      <MobileBottomSheet snap open={open} onClose={onClose} title={title} kicker={kicker}
        footer={footer ? <div className="flex flex-wrap justify-end gap-2">{footer}</div> : undefined}>
        <div className={bodyClass}>{children}</div>
      </MobileBottomSheet>
    );
  }
  if (!mounted) return null;
  return (
    <aside role="dialog" aria-label={label} ref={panel} tabIndex={-1} data-state={state} inert={state === "closed" || undefined}
      className="inspector fixed bottom-0 right-0 top-0 z-dock flex w-[480px] max-w-full flex-col border-l border-line-inspect bg-surface shadow-float outline-none lg:w-[480px] md:w-[420px]">
      {/* 4.30.0: 제목은 자르지 않는다. 길면 두세 줄로 접히고 단추는 첫 줄에 머문다 */}
      <div className="flex shrink-0 items-start gap-2 border-b border-line py-2.5 pl-5 pr-3">
        {art && <span className="mr-2 grid h-14 w-14 shrink-0 place-items-center">{art}</span>}
        <div className={`min-w-0 flex-1 py-1 ${art ? "self-center" : ""}`}>
          <h3 className="t-section break-keep [overflow-wrap:anywhere]"><span>{title}</span></h3>
          {kicker && <div className="mt-0.5 text-sm text-fg-muted">{kicker}</div>}
        </div>
        {chat.open && <button type="button" className="btn-quiet shrink-0" onClick={onClose}>대화로 돌아가기</button>}
        <CloseButton label="닫기 (Esc)" onClick={onClose} className="shrink-0" />
      </div>
      <div className={`min-h-0 flex-1 overflow-y-auto ${bodyClass}`}>{children}</div>
      {footer && <div className="flex flex-wrap justify-end gap-2 border-t border-line px-5 py-3">{footer}</div>}
    </aside>
  );
}

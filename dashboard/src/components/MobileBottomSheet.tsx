// v0.91 → Platform 1.16.0 모바일 바텀 시트 (vaul · MIT)
//  - 네이티브 둥근 상단(22px) + 유리 하이라이트 엣지 + backdrop-blur
//  - MemoSheet: useVisualViewport() 가상 키보드 높이 추적 + 16px 자동 확장 입력창으로 키보드 가림 0%
//  - 제목 line-clamp-2 break-keep (1줄 강제 말줄임 방지)
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Drawer } from "vaul";
import { focusPageTitle } from "../hooks/useDialogFocus";
import { useVisualViewport } from "../hooks/useVisualViewport";
import { CloseButton } from "./ui";

export const SHEET_SNAPS = [0.55, 0.92];
/** 처음 높이. 주소창이 떠 있는 작은 화면에서는 55% 가 담을 것보다 낮아, 적어도 rem 만큼은 열린다 */
const firstSnap = (rem: number) => Math.min(SHEET_SNAPS[1], Math.max(SHEET_SNAPS[0], rem * parseFloat(getComputedStyle(document.documentElement).fontSize) / window.innerHeight));
let sheetCount = 0;

export default function MobileBottomSheet({ open, onClose, title, kicker, children, footer, snap = false, tall = false, nested = false, keyboardDock = false, locked = false, fallback }: {
  open: boolean; onClose: () => void; title: ReactNode; kicker?: ReactNode; children: ReactNode; footer?: ReactNode;
  /** true 면 [0.55, 0.92] 두 단계 스냅. 숫자면 처음 높이가 적어도 그만큼(rem)이다 */ snap?: boolean | number; nested?: boolean;
  /** 안에서 고르는 동안 시트가 들썩이지 않게 처음부터 끝까지 같은 높이(92%)로 선다 */ tall?: boolean;
  /** true 면 가상 키보드 높이에 맞춰 시트 하단을 키보드 위에 밀착 */ keyboardDock?: boolean;
  /** 저장 · 전송 중: 끌어내리거나 바탕을 눌러도 닫히지 않는다 */ locked?: boolean;
  /** 연 단추가 시트와 함께 사라지는 경우 대신 돌아갈 단추의 선택자. 없으면 화면 제목(useDialogFocus 와 같은 규칙) */ fallback?: string;
}) {
  const snaps = useRef(SHEET_SNAPS); // vaul 은 배열이 바뀌면 다시 자리를 잡으므로, 열 때 한 번만 정한다
  const [active, setActive] = useState<number | string | null>(null); // null 이면 처음 높이
  const { height: vvh, keyboardHeight } = useVisualViewport(open && keyboardDock);

  // 4.30.0: 열리면 초점이 시트 안으로 들어가고, 닫히면 연 단추로 돌아간다(vaul 은 초점을 옮기지 않는다).
  //  글자 칸으로는 돌려보내지 않는다. 닫자마자 가상 키보드가 다시 올라온다
  const opener = useRef<Element | null>(null);
  const was = useRef(false);
  if (open && !was.current) {
    opener.current = document.activeElement;
    snaps.current = typeof snap === "number" ? [firstSnap(snap), SHEET_SNAPS[1]] : SHEET_SNAPS;
  }
  was.current = open;

  useEffect(() => { if (open) setActive(null); }, [open]);
  // 1.7.0: 열려 있는 동안 html.sheet-open → body overscroll 잠금 + 당겨서 새로고침 중지 (시트 여러 개면 개수로 센다)
  useEffect(() => {
    if (!open) return;
    sheetCount += 1;
    document.documentElement.classList.add("sheet-open");
    return () => { sheetCount = Math.max(0, sheetCount - 1); if (!sheetCount) document.documentElement.classList.remove("sheet-open"); };
  }, [open]);

  const frac = typeof active === "number" ? active : snaps.current[0];
  const Root = nested ? Drawer.NestedRoot : Drawer.Root;
  const snapProps = snap ? { snapPoints: snaps.current, activeSnapPoint: frac, setActiveSnapPoint: setActive, fadeFromIndex: 0 } : {};
  const dockStyle = keyboardDock
    ? {
        maxHeight: `${Math.max(300, Math.min(vvh - 12, Math.round(vvh * 0.92)))}px`,
        bottom: keyboardHeight > 0 ? `${keyboardHeight}px` : "0px",
      }
    : undefined;

  return (
    <Root open={open} onOpenChange={(o) => { if (!o) onClose(); }} noBodyStyles dismissible={!locked} repositionInputs={!snap && !keyboardDock} {...(snapProps as object)}>
      <Drawer.Portal>
        <Drawer.Overlay className="scrim fixed inset-0 z-scrim bg-scrim/65" />
        <Drawer.Content aria-describedby={undefined} style={dockStyle}
          onOpenAutoFocus={(e) => {
            const box = e.currentTarget as HTMLElement;
            (box.querySelector<HTMLElement>("[data-autofocus]") ?? box).focus({ preventScroll: true });
          }}
          onPointerDownOutside={(e) => { if ((e.target as Element).closest(".notes")) e.preventDefault(); }} // 시트 위에 뜬 알림 · 「실행 취소」를 눌러도 시트는 그대로다
          onEscapeKeyDown={(e) => { if (document.activeElement?.matches('[role="combobox"][aria-expanded="true"]') || document.querySelector("dialog[open]")) e.preventDefault(); }} // 펼친 목록이나 그 위의 원문 창이 있으면 Esc 는 그것만 닫는다
          onCloseAutoFocus={() => {
            const el = opener.current, now = document.activeElement;
            if (now && now !== document.body) return; // 다음 화면이나 다른 창이 이미 초점을 잡았다
            const back = el instanceof HTMLElement && el.isConnected ? el : fallback ? document.querySelector<HTMLElement>(fallback) : null;
            if (!back) focusPageTitle();
            else if (!back.matches("input, textarea, select")) back.focus({ preventScroll: true });
          }}
          className={`fixed inset-x-0 bottom-0 z-modal flex flex-col glass-thick rounded-t-2xl border-t border-line-strong outline-none transition-[bottom] duration-hover ease-drawer ${
            snap ? "h-full" : tall ? "h-[92dvh]" : "max-h-[92dvh]"}`}>
          {/* 4.30.0: snap 이면 시트의 보이는 높이(처음 높이 또는 92%)에 맞춘 칸 안에 머리 · 본문 · 단추를 담는다. 머리 높이가 달라도 아래 단추가 화면 밖으로 밀리지 않는다 */}
          <div className={`flex min-h-0 flex-col ${snap ? "shrink-0" : "flex-1"}`} style={snap ? { height: `${frac * 100}dvh` } : undefined}>
          <div className="flex shrink-0 justify-center pb-1 pt-2.5">
            <Drawer.Handle className="!h-1 !w-11 !rounded-full !bg-line-control/80" />
          </div>
          <div className="flex min-h-[3.1rem] shrink-0 items-center gap-2 border-b border-line py-1.5 pl-4 pr-1.5">
            <div className="min-w-0 flex-1">
              <Drawer.Title className="line-clamp-2 break-keep text-t4 font-semibold leading-snug text-fg-strong">{title}</Drawer.Title>
              {kicker && <div className="mt-0.5 text-t5 text-fg-muted">{kicker}</div>}
            </div>
            <CloseButton onClick={onClose} disabled={locked} className="shrink-0" />
          </div>
          <div className="sheet-scroll min-h-0 flex-1 overflow-y-auto">
            {children}
            {!footer && <div className="pb-safe" />}
          </div>
          {footer && (
            <div className="shrink-0 border-t border-line px-4 pt-3"
              style={{ paddingBottom: keyboardDock && keyboardHeight > 0 ? "0.75rem" : "calc(0.75rem + var(--safe-bottom))" }}>
              {footer}
            </div>
          )}
          </div>
        </Drawer.Content>
      </Drawer.Portal>
    </Root>
  );
}

/** 메모 입력 시트: 보완 요청 · 슬라이드 보완 메모 · 지연 사유 등 (가상 키보드 밀착 + 자동 확장 입력창) */
export function MemoSheet({ open, onClose, title, kicker, placeholder, submitLabel = "보내기", onSubmit, extra, initial = "", nested }: {
  open: boolean; onClose: () => void; title: ReactNode; kicker?: ReactNode; placeholder?: string; submitLabel?: string;
  onSubmit: (text: string) => Promise<unknown> | void; extra?: ReactNode; initial?: string; nested?: boolean;
}) {
  const [text, setText] = useState(initial);
  const [busy, setBusy] = useState(false);
  const areaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => { if (open) setText(initial); }, [open, initial]);
  useEffect(() => {
    const el = areaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.max(104, Math.min(200, el.scrollHeight))}px`;
  }, [text, open]);

  const send = async () => {
    if (!text.trim()) return;
    setBusy(true);
    try { await onSubmit(text.trim()); } finally { setBusy(false); }
  };
  return (
    <MobileBottomSheet open={open} onClose={onClose} title={title} kicker={kicker} nested={nested} keyboardDock
      locked={busy}
      footer={<div className="win-f">
        <button className="btn-ghost" disabled={busy} onClick={onClose}>취소</button>
        <button className="btn-primary" disabled={!text.trim() || busy} onClick={send}>{busy ? "보내는 중…" : submitLabel}</button>
      </div>}>
      <div className="space-y-3 px-4 py-3">
        {extra}
        <textarea ref={areaRef} className="input min-h-[104px] text-[16px] leading-relaxed" aria-label={typeof title === "string" ? title : "메모"} readOnly={busy}
          autoFocus value={text} onChange={(e) => setText(e.target.value)} placeholder={placeholder} />
      </div>
    </MobileBottomSheet>
  );
}

// v0.91 → Platform 1.16.0 모바일 바텀 시트 (vaul · MIT)
//  - 네이티브 둥근 상단(22px) + 유리 하이라이트 엣지 + backdrop-blur
//  - MemoSheet: useVisualViewport() 가상 키보드 높이 추적 + 16px 자동 확장 입력창으로 키보드 가림 0%
//  - 제목 line-clamp-2 break-keep (1줄 강제 말줄임 방지)
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Drawer } from "vaul";
import { X } from "lucide-react";
import { useVisualViewport } from "../hooks/useVisualViewport";

export const SHEET_SNAPS = [0.55, 0.92];
let sheetCount = 0;

export default function MobileBottomSheet({ open, onClose, title, kicker, children, footer, snap = false, nested = false, keyboardDock = false }: {
  open: boolean; onClose: () => void; title: ReactNode; kicker?: ReactNode; children: ReactNode; footer?: ReactNode;
  /** true 면 [0.55, 0.92] 두 단계 스냅 */ snap?: boolean; nested?: boolean;
  /** true 면 가상 키보드 높이에 맞춰 시트 하단을 키보드 위에 밀착 */ keyboardDock?: boolean;
}) {
  const [active, setActive] = useState<number | string | null>(SHEET_SNAPS[0]);
  const { height: vvh, keyboardHeight } = useVisualViewport(open && keyboardDock);

  useEffect(() => { if (open) setActive(SHEET_SNAPS[0]); }, [open]);
  // 1.7.0: 열려 있는 동안 html.sheet-open → body overscroll 잠금 + 당겨서 새로고침 중지 (시트 여러 개면 개수로 센다)
  useEffect(() => {
    if (!open) return;
    sheetCount += 1;
    document.documentElement.classList.add("sheet-open");
    return () => { sheetCount = Math.max(0, sheetCount - 1); if (!sheetCount) document.documentElement.classList.remove("sheet-open"); };
  }, [open]);

  const frac = typeof active === "number" ? active : SHEET_SNAPS[0];
  const Root = nested ? Drawer.NestedRoot : Drawer.Root;
  const snapProps = snap ? { snapPoints: SHEET_SNAPS, activeSnapPoint: active, setActiveSnapPoint: setActive, fadeFromIndex: 0 } : {};
  const dockStyle = keyboardDock
    ? {
        maxHeight: `${Math.max(300, Math.min(vvh - 12, Math.round(vvh * 0.92)))}px`,
        bottom: keyboardHeight > 0 ? `${keyboardHeight}px` : "0px",
      }
    : undefined;

  return (
    <Root open={open} onOpenChange={(o) => { if (!o) onClose(); }} noBodyStyles repositionInputs={!snap && !keyboardDock} {...(snapProps as object)}>
      <Drawer.Portal>
        <Drawer.Overlay className="fixed inset-0 z-[70] bg-black/65 backdrop-blur-[3px]" />
        <Drawer.Content aria-describedby={undefined} style={dockStyle}
          className={`fixed inset-x-0 bottom-0 z-[71] flex flex-col rounded-t-[22px] border-t border-white/[0.12] bg-[#0F1117] shadow-[0_-14px_40px_rgba(0,0,0,0.6)] outline-none transition-[bottom] duration-150 ease-[cubic-bezier(0.32,0.72,0,1)] ${
            snap ? "h-full" : "max-h-[92dvh]"}`}>
          <div aria-hidden className="pointer-events-none absolute inset-x-10 top-0 h-px bg-gradient-to-r from-transparent via-white/20 to-transparent" />
          <div className="flex shrink-0 justify-center pb-1 pt-2.5">
            <Drawer.Handle className="!h-1 !w-11 !rounded-full !bg-zinc-600/80" />
          </div>
          <div className="flex min-h-[3.1rem] shrink-0 items-center gap-2 border-b border-white/[0.08] py-1.5 pl-4 pr-1.5">
            <div className="min-w-0 flex-1">
              {kicker && <div className="text-[0.72rem] font-medium text-zinc-400">{kicker}</div>}
              <Drawer.Title className="line-clamp-2 break-keep text-[1rem] font-semibold leading-snug text-zinc-50">{title}</Drawer.Title>
            </div>
            <button className="touch-icon rounded-full text-zinc-400 active:bg-white/[0.08]" onClick={onClose} aria-label="닫기"><X className="h-5 w-5" /></button>
          </div>
          {/* snap 모드: 보이는 높이(55% 또는 92%)만큼만 스크롤 영역을 잡아 절반 상태에서도 끝까지 스크롤 */}
          <div className="sheet-scroll min-h-0 flex-1 overflow-y-auto"
            style={snap ? { flex: "none", height: `calc(${frac * 100}dvh - 4.4rem ${footer ? "- 4.25rem" : ""})` } : undefined}>
            {children}
            {!footer && <div className="pb-safe" />}
          </div>
          {footer && (
            <div className="shrink-0 border-t border-white/[0.08] px-4 pt-3"
              style={{ paddingBottom: keyboardDock && keyboardHeight > 0 ? "0.75rem" : "calc(0.75rem + var(--safe-bottom))" }}>
              {footer}
            </div>
          )}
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
      footer={<div className="grid grid-cols-2 gap-2.5">
        <button className="btn-ghost justify-center rounded-xl" onClick={onClose}>취소</button>
        <button className="btn-primary justify-center rounded-xl font-semibold" disabled={!text.trim() || busy} onClick={send}>{busy ? "보내는 중…" : submitLabel}</button>
      </div>}>
      <div className="space-y-3 px-4 py-3">
        {extra}
        <textarea ref={areaRef} className="input min-h-[104px] rounded-xl bg-[#090B0F] p-3 text-[16px] leading-relaxed"
          autoFocus value={text} onChange={(e) => setText(e.target.value)} placeholder={placeholder} />
      </div>
    </MobileBottomSheet>
  );
}

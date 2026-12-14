// v0.91 모바일 바텀 시트 (vaul · MIT)
//  - snap 모드: [0.55 요약 | 0.92 전체] — 상단 핸들을 위로 끌면 전체 화면, 아래로 밀면 닫힘
//  - auto 모드(snapPoints 없음): 내용 높이만큼 (빠른 입력 · 메모 · 과제 전환)
//  - noBodyStyles: 닫아도 뒤 현황판 스크롤 위치가 그대로 남는다
import { useEffect, useState, type ReactNode } from "react";
import { Drawer } from "vaul";
import { X } from "lucide-react";

export const SHEET_SNAPS = [0.55, 0.92];
let sheetCount = 0;

export default function MobileBottomSheet({ open, onClose, title, kicker, children, footer, snap = false, nested = false }: {
  open: boolean; onClose: () => void; title: ReactNode; kicker?: ReactNode; children: ReactNode; footer?: ReactNode;
  /** true 면 [0.55, 0.92] 두 단계 스냅 */ snap?: boolean; nested?: boolean;
}) {
  const [active, setActive] = useState<number | string | null>(SHEET_SNAPS[0]);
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
  return (
    <Root open={open} onOpenChange={(o) => { if (!o) onClose(); }} noBodyStyles repositionInputs={!snap} {...(snapProps as object)}>
      <Drawer.Portal>
        <Drawer.Overlay className="fixed inset-0 z-[70] bg-black/60" />
        <Drawer.Content aria-describedby={undefined}
          className={`fixed inset-x-0 bottom-0 z-[71] flex flex-col border-t border-line-inspect bg-ink-900 outline-none ${
            snap ? "h-full" : "max-h-[92dvh]"}`}>
          <div className="flex shrink-0 justify-center pb-1 pt-2.5">
            <Drawer.Handle className="!h-1 !w-10 !rounded-sm !bg-[#36363E]" />
          </div>
          <div className="flex min-h-[3rem] shrink-0 items-center gap-2 border-b border-line pl-4 pr-1">
            {kicker && <span className="text-xs text-[#A1A1AA]">{kicker}</span>}
            <Drawer.Title className="min-w-0 flex-1 truncate text-base font-semibold text-zinc-100">{title}</Drawer.Title>
            <button className="touch-icon rounded-sm text-zinc-400" onClick={onClose} aria-label="닫기"><X className="h-5 w-5" /></button>
          </div>
          {/* snap 모드: 보이는 높이(55% 또는 92%)만큼만 스크롤 영역을 잡아 절반 상태에서도 끝까지 스크롤 */}
          <div className="sheet-scroll min-h-0 flex-1 overflow-y-auto"
            style={snap ? { flex: "none", height: `calc(${frac * 100}dvh - 4.4rem ${footer ? "- 4.25rem" : ""})` } : undefined}>
            {children}
            {!footer && <div className="pb-safe" />}
          </div>
          {footer && <div className="shrink-0 border-t border-line px-4 pt-3 pb-[calc(0.75rem+var(--safe-bottom))]">{footer}</div>}
        </Drawer.Content>
      </Drawer.Portal>
    </Root>
  );
}

/** 메모 입력 시트: 보완 요청 · 슬라이드 보완 메모 · 지연 사유 등 */
export function MemoSheet({ open, onClose, title, kicker, placeholder, submitLabel = "보내기", onSubmit, extra, initial = "", nested }: {
  open: boolean; onClose: () => void; title: ReactNode; kicker?: ReactNode; placeholder?: string; submitLabel?: string;
  onSubmit: (text: string) => Promise<unknown> | void; extra?: ReactNode; initial?: string; nested?: boolean;
}) {
  const [text, setText] = useState(initial);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (open) setText(initial); }, [open, initial]);
  const send = async () => {
    if (!text.trim()) return;
    setBusy(true);
    try { await onSubmit(text.trim()); } finally { setBusy(false); }
  };
  return (
    <MobileBottomSheet open={open} onClose={onClose} title={title} kicker={kicker} nested={nested}
      footer={<div className="grid grid-cols-2 gap-2">
        <button className="btn-ghost justify-center" onClick={onClose}>취소</button>
        <button className="btn-primary justify-center" disabled={!text.trim() || busy} onClick={send}>{submitLabel}</button>
      </div>}>
      <div className="space-y-3 px-4 py-3">
        {extra}
        <textarea className="input h-32" autoFocus value={text} onChange={(e) => setText(e.target.value)} placeholder={placeholder} />
      </div>
    </MobileBottomSheet>
  );
}

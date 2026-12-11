// v0.91 반응형 인스펙터: PC(≥768px) 우측 480px 직각 패널 ↔ 모바일 vaul 바텀 시트(55% 요약 / 92% 전체)
import { useEffect, type ReactNode } from "react";
import { X } from "lucide-react";
import { useIsMobile } from "../hooks/useIsMobile";
import MobileBottomSheet from "./MobileBottomSheet";

export default function AdaptiveInspector({ open, onClose, title, kicker = "상세", children, footer, label = "상세 인스펙터", bodyClass = "divide-y divide-line" }: {
  open: boolean; onClose: () => void; title: ReactNode; kicker?: ReactNode; children: ReactNode; footer?: ReactNode;
  label?: string; bodyClass?: string;
}) {
  const mobile = useIsMobile();
  useEffect(() => {
    if (!open || mobile) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, mobile, onClose]);

  if (mobile) {
    return (
      <MobileBottomSheet snap open={open} onClose={onClose} title={title} kicker={kicker}
        footer={footer ? <div className="flex flex-wrap justify-end gap-2">{footer}</div> : undefined}>
        <div className={bodyClass}>{children}</div>
      </MobileBottomSheet>
    );
  }
  if (!open) return null;
  return (
    <aside role="dialog" aria-label={label}
      className="fixed bottom-0 right-0 top-0 z-40 flex w-[480px] max-w-full animate-slidein flex-col border-l border-line-inspect bg-ink-900 lg:w-[480px] md:w-[420px]">
      <div className="flex min-h-[3.2rem] shrink-0 items-center gap-2 border-b border-line px-4">
        {kicker && <span className="text-xs text-[#A1A1AA]">{kicker}</span>}
        <span className="truncate text-base font-semibold text-zinc-100">{title}</span>
        <button className="ml-auto rounded-sm p-1 text-zinc-400 hover:bg-ink-800 hover:text-zinc-200" onClick={onClose} aria-label="닫기 (Esc)">
          <X className="h-4 w-4" />
        </button>
      </div>
      <div className={`min-h-0 flex-1 overflow-y-auto ${bodyClass}`}>{children}</div>
      {footer && <div className="flex flex-wrap justify-end gap-2 border-t border-line px-4 py-3">{footer}</div>}
    </aside>
  );
}

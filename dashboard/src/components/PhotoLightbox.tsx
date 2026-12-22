// Platform 1.23.0: 의견 사진 확대 보기
//  · 새 탭 대신 같은 화면 위에서 크게 본다. 닫으면 누른 사진으로 포커스가 돌아가고, 읽던 스크롤 위치는 그대로다.
//  · ← → 로 같은 의견의 다른 사진, Esc 로 닫기. 「원본 열기」는 기존처럼 새 탭.
import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { ChevronLeft, ChevronRight, X } from "lucide-react";
import { IconOpen } from "./icons/AxIcons";
import { useDialogFocus } from "../hooks/useDialogFocus";
import { useModalPresence } from "../lib/motion";

export interface LightboxImage { url: string; name: string }

export default function PhotoLightbox({ images, index, onIndex, onClose: closeNow }: {
  images: LightboxImage[]; index: number; onIndex: (i: number) => void; onClose: () => void;
}) {
  const { state: presence, close: onClose } = useModalPresence(closeNow); // 4.13.0 M-06: 닫힘 전환 180ms
  const ref = useRef<HTMLDivElement>(null);
  useDialogFocus(ref, { onEscape: onClose });
  const n = images.length;
  const cur = images[Math.min(Math.max(index, 0), n - 1)];
  useEffect(() => {
    // 배경 스크롤만 잠그고 위치는 건드리지 않는다
    const html = document.documentElement;
    const prev = html.style.overflow;
    html.style.overflow = "hidden";
    return () => { html.style.overflow = prev; };
  }, []);
  useEffect(() => {
    if (n < 2) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "ArrowRight") onIndex((index + 1) % n);
      else if (e.key === "ArrowLeft") onIndex((index - 1 + n) % n);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [index, n, onIndex]);
  if (!cur) return null;
  return createPortal(
    <div data-state={presence} className="scrim fixed inset-0 z-modal flex items-center justify-center bg-scrim/85 p-3 md:p-8"
      onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={ref} role="dialog" aria-modal="true" aria-label={`사진 크게 보기: ${cur.name}`} data-state={presence} className="modal relative flex max-h-full w-full max-w-5xl flex-col gap-2 outline-none">
        <div className="flex items-center gap-2 text-sm text-fg">
          <span className="min-w-0 flex-1 truncate">{cur.name}</span>
          {n > 1 && <span className="num shrink-0 text-meta text-fg-muted">{index + 1} / {n}</span>}
          <a href={cur.url} target="_blank" rel="noreferrer" className="touch-icon inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg text-fg-secondary hover:bg-overlay/[0.08]" aria-label="원본 새 탭에서 열기" title="원본 열기">
            <IconOpen className="h-4 w-4" aria-hidden />
          </a>
          <button type="button" data-autofocus className="touch-icon inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg text-fg-secondary hover:bg-overlay/[0.08]" onClick={onClose} aria-label="닫기">
            <X className="h-5 w-5" aria-hidden />
          </button>
        </div>
        <div className="relative flex min-h-0 flex-1 items-center justify-center">
          <img src={cur.url} alt={cur.name} className="max-h-[80dvh] max-w-full rounded-lg object-contain" />
          {n > 1 && <>
            <button type="button" className="touch-icon absolute inline-flex h-11 w-11 items-center justify-center left-1 top-1/2 -translate-y-1/2 rounded-full bg-scrim/55 text-fg-strong hover:bg-scrim/75" onClick={() => onIndex((index - 1 + n) % n)} aria-label="이전 사진">
              <ChevronLeft className="h-5 w-5" aria-hidden />
            </button>
            <button type="button" className="touch-icon absolute inline-flex h-11 w-11 items-center justify-center right-1 top-1/2 -translate-y-1/2 rounded-full bg-scrim/55 text-fg-strong hover:bg-scrim/75" onClick={() => onIndex((index + 1) % n)} aria-label="다음 사진">
              <ChevronRight className="h-5 w-5" aria-hidden />
            </button>
          </>}
        </div>
      </div>
    </div>,
    document.body,
  );
}

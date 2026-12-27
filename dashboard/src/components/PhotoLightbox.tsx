// Platform 1.23.0: 의견 사진 확대 보기
//  · 새 탭 대신 같은 화면 위에서 크게 본다. 닫으면 누른 사진으로 포커스가 돌아가고, 읽던 스크롤 위치는 그대로다.
//  · ← → 로 같은 의견의 다른 사진, Esc 로 닫기. 「원본 열기」는 기존처럼 새 탭.
//  · 4.30.0: 다른 창과 같은 틀(.win). 밝은 테마에서 어두운 막 위의 글자가 묻히던 것을 고치고, 넘기기는 사진 위가 아니라 머리에 둔다
import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { ChevronLeft, ChevronRight } from "lucide-react";
import FileImage from "./FileImage";
import { IconOpen } from "./icons/AxIcons";
import { useDialogFocus } from "../hooks/useDialogFocus";
import { useModalPresence } from "../lib/motion";
import { CloseButton } from "./ui";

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
    <div data-state={presence} className="scrim fixed inset-0 z-modal flex items-center justify-center bg-scrim/60 p-3 md:p-6"
      onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={ref} role="dialog" aria-modal="true" aria-label={`사진 크게 보기: ${cur.name}`} data-state={presence} className="modal win photo">
        <header className="win-h">
          <h2 className="t-section" title={cur.name}>{cur.name}</h2>
          {n > 1 && (
            <div role="group" aria-label="사진 넘기기" className="photo-turn">
              <button type="button" className="btn-quiet is-icon touch-icon" onClick={() => onIndex((index - 1 + n) % n)} aria-label="이전 사진" title="이전 사진 (←)"><ChevronLeft className="h-4 w-4" aria-hidden /></button>
              <span className="num" role="status">{index + 1} / {n}</span>
              <button type="button" className="btn-quiet is-icon touch-icon" onClick={() => onIndex((index + 1) % n)} aria-label="다음 사진" title="다음 사진 (→)"><ChevronRight className="h-4 w-4" aria-hidden /></button>
            </div>
          )}
          <a href={cur.url} target="_blank" rel="noreferrer" className="btn-quiet is-icon touch-icon" aria-label="원본 새 탭에서 열기" title="원본 열기"><IconOpen className="h-4 w-4" aria-hidden /></a>
          <CloseButton focus className="" onClick={onClose} />
        </header>
        <div className="photo-stage"><FileImage src={cur.url} alt={cur.name} lost="사진을 불러오지 못했습니다" /></div>
      </div>
    </div>,
    document.body,
  );
}

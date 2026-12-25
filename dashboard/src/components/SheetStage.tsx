// Platform 4.30.0 · 종이 도면 무대 (ADR 050): 회로 탭과 산출물 탭이 함께 쓰는 확대 · 이동 칸
//  종이(흰 바탕 그림)는 부르는 쪽이 children 으로 넣는다. 무대 위에는 확대 도구만 얹는다.
import type { ReactNode } from "react";
import { TransformComponent, TransformWrapper } from "react-zoom-pan-pinch";
import { Maximize2, ZoomIn, ZoomOut } from "lucide-react";

export default function SheetStage({ label, children }: { label: string; children: ReactNode }) {
  return (
    <TransformWrapper minScale={0.6} maxScale={8} initialScale={1} centerOnInit wheel={{ step: 0.12 }} doubleClick={{ step: 0.8 }}>
      {({ zoomIn, zoomOut, resetTransform }) => (
        <div className="view-stage" data-vaul-no-drag>
          <TransformComponent wrapperClass="!h-full !w-full" contentClass="!h-full !w-full !flex items-center justify-center">{children}</TransformComponent>
          <div className="view-tools" role="group" aria-label={`${label} 확대 · 축소`}>
            <button type="button" className="btn-quiet is-icon" onClick={() => zoomIn()} aria-label="확대"><ZoomIn className="h-4 w-4" /></button>
            <button type="button" className="btn-quiet is-icon" onClick={() => zoomOut()} aria-label="축소"><ZoomOut className="h-4 w-4" /></button>
            <button type="button" className="btn-quiet is-icon" onClick={() => resetTransform()} aria-label="화면에 맞추기"><Maximize2 className="h-4 w-4" /></button>
          </div>
        </div>
      )}
    </TransformWrapper>
  );
}
export const STAGE_NOTE = "휠이나 두 손가락으로 확대하고 끌어서 옮깁니다. 두 번 누르면 확대합니다.";

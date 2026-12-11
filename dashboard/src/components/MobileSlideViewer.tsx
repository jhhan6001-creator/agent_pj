// v0.91 결과 PPT 슬라이드 터치 뷰어 (모바일)
//  - CSS Scroll Snap(snap-x snap-mandatory) 사진첩 스와이프 + 상단 '3 / 12' 표시
//  - 핀치 줌 · 더블 탭 2배 (react-zoom-pan-pinch · MIT). 확대 중에는 슬라이드 넘김을 잠그고 손가락으로 이동
//  - [크게 보기]: 검은 전체 화면 (폰을 가로로 돌리면 더 크게)
//  - 하단 고정 [이 슬라이드 보완 메모] → 슬라이드 번호가 붙은 메모를 Slack 과제 스레드 + Blackboard 에 등록
import { useCallback, useEffect, useRef, useState } from "react";
import { TransformComponent, TransformWrapper, type ReactZoomPanPinchRef } from "react-zoom-pan-pinch";
import { Maximize2, MessageSquarePlus, X } from "lucide-react";
import { api, type Slide } from "../api/client";
import { MemoSheet } from "./MobileBottomSheet";

/** 스크롤 위치 → 현재 슬라이드 번호(0부터) — 순수 함수 */
export const slideIndexAt = (scrollLeft: number, width: number, count: number) =>
  width > 0 ? Math.max(0, Math.min(count - 1, Math.round(scrollLeft / width))) : 0;

function SlidePane({ s, onZoom, full }: { s: Slide; onZoom: (zoomed: boolean) => void; full: boolean }) {
  const [scale, setScale] = useState(1);
  const ref = useRef<ReactZoomPanPinchRef>(null);
  useEffect(() => { onZoom(scale > 1.02); }, [scale, onZoom]);
  return (
    <div className={`flex w-full shrink-0 snap-center snap-always items-center justify-center ${full ? "h-full" : "aspect-video"} bg-ink-950`}>
      {s.image_url ? (
        <TransformWrapper ref={ref} minScale={1} maxScale={5} initialScale={1} centerOnInit
          doubleClick={{ mode: "toggle", step: 0.7 }} panning={{ disabled: scale <= 1.02, velocityDisabled: true }}
          onTransform={(_, st) => setScale(st.scale)} wheel={{ disabled: true }}>
          <TransformComponent wrapperStyle={{ width: "100%", height: "100%" }} contentStyle={{ width: "100%", height: "100%" }}>
            <img src={s.image_url} alt={`슬라이드 ${s.slide_no}`} draggable={false} className="h-full w-full select-none object-contain" />
          </TransformComponent>
        </TransformWrapper>
      ) : (
        <div className="p-5 text-center">
          <div className="text-base font-semibold text-zinc-100">{s.title}</div>
          <ul className="mt-2 space-y-1 text-sm text-zinc-300">{(s.bullets ?? []).map((b, i) => <li key={i}>• {b}</li>)}</ul>
        </div>
      )}
    </div>
  );
}

export default function MobileSlideViewer({ projectId, slides, toast, canMemo = true }: {
  projectId: string; slides: Slide[]; toast: (t: string, tone?: "info" | "ok" | "err") => void; canMemo?: boolean;
}) {
  const track = useRef<HTMLDivElement>(null);
  const [idx, setIdx] = useState(0);
  const [zoomed, setZoomed] = useState(false);
  const [full, setFull] = useState(false);
  const [memo, setMemo] = useState(false);
  const cur = slides[Math.min(idx, slides.length - 1)];

  const onScroll = () => {
    const el = track.current;
    if (el) setIdx(slideIndexAt(el.scrollLeft, el.clientWidth, slides.length));
  };
  const onZoom = useCallback((z: boolean) => setZoomed(z), []);
  // 크게 보기 전환 시 같은 슬라이드 유지
  useEffect(() => {
    const el = track.current;
    if (el) el.scrollTo({ left: idx * el.clientWidth });
  }, [full]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!full) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = prev; };
  }, [full]);

  if (!slides.length || !cur) return null;
  const wrap = full ? "fixed inset-0 z-[72] flex flex-col bg-black pt-safe" : "relative";
  return (
    <div className={wrap}>
      <div className={`flex items-center gap-2 ${full ? "h-12 px-2" : "pb-2"}`}>
        <span className="mono rounded-sm bg-ink-850 px-2 py-1 text-sm text-zinc-100" aria-live="polite">{idx + 1} / {slides.length}</span>
        <span className="min-w-0 flex-1 truncate text-xs text-zinc-400">{zoomed ? "확대 중 · 두 번 탭하면 원래 크기" : "좌우로 넘기기 · 두 손가락 확대 · 두 번 탭 2배"}</span>
        <button className="touch-icon rounded-sm text-zinc-300" aria-label={full ? "크게 보기 닫기" : "크게 보기"} onClick={() => setFull((f) => !f)}>
          {full ? <X className="h-5 w-5" /> : <Maximize2 className="h-4 w-4" />}
        </button>
      </div>
      <div ref={track} onScroll={onScroll}
        className={`no-scrollbar flex snap-x snap-mandatory ${zoomed ? "overflow-x-hidden" : "overflow-x-auto"} ${full ? "min-h-0 flex-1" : "border border-line"}`}
        style={{ overscrollBehaviorX: "contain" }}>
        {slides.map((s) => <SlidePane key={s.slide_no} s={s} onZoom={onZoom} full={full} />)}
      </div>
      {!full && (
        <div className="mt-2">
          <div className="label">발표 노트 / 예상 Q&A</div>
          <div className="min-h-12 whitespace-pre-wrap bg-ink-950 p-3 text-sm text-zinc-300">{cur.notes || "(노트 없음)"}</div>
        </div>
      )}
      {canMemo && (
        <div className={full ? "pb-safe px-3 pt-2" : "mt-3"}>
          <button className="btn-ghost w-full justify-center" onClick={() => setMemo(true)}>
            <MessageSquarePlus className="h-4 w-4" />이 슬라이드 보완 메모 <span className="mono text-zinc-400">#{cur.slide_no}</span>
          </button>
        </div>
      )}
      <MemoSheet open={memo} onClose={() => setMemo(false)} kicker={`슬라이드 ${cur.slide_no}`} title="이 슬라이드 보완 메모"
        placeholder="예: 3번 표의 출력 단위를 W 로 통일, 파형 캡처 해상도 높여 주세요" submitLabel="Slack · Blackboard 에 등록"
        onSubmit={async (t) => {
          try {
            const r = await api.slideFeedback(projectId, cur.slide_no, t);
            toast(`슬라이드 ${cur.slide_no} 보완 메모를 등록했습니다${r.slack ? " · Slack 스레드에도 남겼습니다" : ""}.`, "ok");
            setMemo(false);
          } catch (e: any) { toast(e.message, "err"); }
        }} />
    </div>
  );
}

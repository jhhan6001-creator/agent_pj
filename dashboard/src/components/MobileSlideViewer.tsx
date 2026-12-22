// v0.91 결과 PPT 슬라이드 터치 뷰어 (모바일)
//  - CSS Scroll Snap(snap-x snap-mandatory) 사진첩 스와이프 + 상단 '3 / 12' 표시
//  - 핀치 줌 · 더블 탭 2배 (react-zoom-pan-pinch · MIT). 확대 중에는 슬라이드 넘김을 잠그고 손가락으로 이동
//  - [크게 보기]: 검은 전체 화면 (폰을 가로로 돌리면 더 크게)
//  - 하단 고정 [이 슬라이드 보완 메모] → 슬라이드 번호가 붙은 메모를 Slack 과제 스레드 + Blackboard 에 등록
import { useCallback, useEffect, useRef, useState } from "react";
import { TransformComponent, TransformWrapper, type ReactZoomPanPinchRef } from "react-zoom-pan-pinch";
import { Maximize2, X } from "lucide-react";
import { IconComment } from "./icons/AxIcons";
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
    <div className={`flex w-full shrink-0 snap-center snap-always items-center justify-center ${full ? "h-full" : "aspect-video"} bg-canvas`}>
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
          <div className="text-base font-semibold text-fg-strong">{s.title}</div>
          <ul className="mt-2 space-y-1 text-sm text-fg-secondary">{(s.bullets ?? []).map((b, i) => <li key={i}>• {b}</li>)}</ul>
        </div>
      )}
    </div>
  );
}

export default function MobileSlideViewer({ projectId, slides, toast, canMemo = true, deckRef, changedSlides = [] }: {
  projectId: string; slides: Slide[]; toast: (t: string, tone?: "info" | "ok" | "err") => void; canMemo?: boolean;
  /** 1.22.0 메모에 판본 · 장 식별 정보를 붙이고, 수정 후 바뀐 장을 먼저 보여준다 */
  deckRef?: { artifact_id: string; version: number } | null; changedSlides?: number[];
}) {
  const track = useRef<HTMLDivElement>(null);
  const [idx, setIdx] = useState(0);
  const firstChanged = slides.findIndex((s) => changedSlides.includes(s.slide_no));
  const jump = (i: number) => { const el = track.current; setIdx(i); if (el) el.scrollTo({ left: i * el.clientWidth }); };
  // 새 판본이 열리면 바뀐 첫 장부터 보여준다
  useEffect(() => { if (firstChanged > 0) jump(firstChanged); }, [deckRef?.artifact_id]); // eslint-disable-line react-hooks/exhaustive-deps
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
  // design-lint-disable-next-line L01: 전체 화면 슬라이드 바탕은 두 테마 모두 검정
  const wrap = full ? "fixed inset-0 z-modal flex flex-col bg-black pt-safe" : "relative";
  return (
    <div className={wrap}>
      <div className={`flex items-center gap-2 ${full ? "h-12 px-2" : "pb-2"}`}>
        <span className="mono rounded-md bg-surface px-2 py-1 text-sm text-fg-strong" aria-live="polite">{idx + 1} / {slides.length}</span>
        <span className="min-w-0 flex-1 truncate text-xs text-fg-muted">{zoomed ? "확대 중 · 두 번 탭하면 원래 크기" : "좌우로 넘기기 · 두 손가락 확대 · 두 번 탭 2배"}</span>
        <button className="touch-icon rounded-md text-fg-secondary" aria-label={full ? "크게 보기 닫기" : "크게 보기"} onClick={() => setFull((f) => !f)}>
          {full ? <X className="h-5 w-5" /> : <Maximize2 className="h-4 w-4" />}
        </button>
      </div>
      <div ref={track} onScroll={onScroll}
        className={`no-scrollbar flex snap-x snap-mandatory ${zoomed ? "overflow-x-hidden" : "overflow-x-auto"} ${full ? "min-h-0 flex-1" : "border border-line"}`}
        style={{ overscrollBehaviorX: "contain" }}>
        {slides.map((s) => <SlidePane key={s.slide_no} s={s} onZoom={onZoom} full={full} />)}
      </div>
      {!full && changedSlides.length > 0 && (
        <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs text-fg-muted">
          <span>{deckRef ? `v${deckRef.version} ` : ""}바뀐 장</span>
          {changedSlides.map((n) => {
            const i = slides.findIndex((s) => s.slide_no === n);
            return i < 0 ? null : (
              <button key={n} type="button" onClick={() => jump(i)}
                className={`mono rounded-md px-1.5 py-0.5 ${i === idx ? "bg-brand/25 text-accent" : "bg-surface text-fg"}`}>#{n}</button>
            );
          })}
        </div>
      )}
      {!full && (
        <div className="mt-2">
          <div className="label">발표 노트 / 예상 Q&A</div>
          <div className="min-h-12 whitespace-pre-wrap bg-canvas p-3 text-sm text-fg-secondary">{cur.notes || "(노트 없음)"}</div>
        </div>
      )}
      {canMemo && (
        <div className={full ? "pb-safe px-3 pt-2" : "mt-3"}>
          <button className="btn-ghost w-full justify-center" onClick={() => setMemo(true)}>
            <IconComment className="h-4 w-4" />이 슬라이드 보완 메모 <span className="mono text-fg-muted">#{cur.slide_no}</span>
          </button>
        </div>
      )}
      <MemoSheet open={memo} onClose={() => setMemo(false)} kicker={`슬라이드 ${cur.slide_no}`} title="이 슬라이드 보완 메모"
        placeholder="예: 3번 표의 출력 단위를 W 로 통일, 파형 캡처 해상도 높여 주세요" submitLabel="Slack · Blackboard 에 등록"
        onSubmit={async (t) => {
          try {
            const r = await api.slideFeedback(projectId, cur.slide_no, t, { artifact_id: deckRef?.artifact_id, slide_title: cur.title });
            if (r.stale) {
              toast(`메모는 v${deckRef?.version ?? ""} 기준으로 보존했습니다. 판본이 바뀌어 ${r.suggested_slide_no ? `해당 장은 현재 #${r.suggested_slide_no}입니다` : "현재 판본에서 해당 장을 찾지 못했습니다"}.`, "info");
            } else toast(`슬라이드 ${cur.slide_no} 보완 메모를 등록했습니다${r.slack ? " · Slack 스레드에도 남겼습니다" : ""}.`, "ok");
            setMemo(false);
          } catch (e: any) { toast(e.message, "err"); }
        }} />
    </div>
  );
}

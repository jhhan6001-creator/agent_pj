// Platform 3.4.0 · 전역 AI 동작 인디케이션 애니메이션 배너 (실시간 경과 타이머 + 쓸기 선. 4.13.0: 테두리 광선 · 맥동 삭제)
// 3.5.0: since(시작 시각)로 경과 시간이 화면을 다시 그려도 처음부터 세지 않게, live(지금 하는 일 한 줄)로
// 「AI가 지금 무엇을 하는지」를 보여 준다. 모션 감소 설정이면 움직임 없이 같은 정보만 보인다.
import { useEffect, useState } from "react";
import { Check } from "lucide-react";
import { OpticalAperture } from "./fx";
import { useOffscreenPause } from "../hooks/useOffscreenPause";

export default function AiPulseBanner({
  title,
  detail = "",
  compact = false,
  live = "",
  since,
  steps,
}: {
  title: string;
  detail?: string;
  compact?: boolean;
  /** 지금 하는 일 (진행 알림 최신 한 줄) */
  live?: string;
  /** 작업 시작 시각 (ms). 없으면 배너가 뜬 순간부터 센다 */
  since?: number;
  /** 단계 표시: [이름, 상태] — done · now · todo */
  steps?: [string, "done" | "now" | "todo"][];
}) {
  const [start] = useState(() => since ?? Date.now());
  const sweepRef = useOffscreenPause<HTMLDivElement>();
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, []);
  const sec = Math.max(0, Math.floor((now - (since ?? start)) / 1000));
  const mm = String(Math.floor(sec / 60)).padStart(2, "0");
  const ss = String(sec % 60).padStart(2, "0");

  return (
    <div
      role="status"
      aria-live="polite"
      className={`relative overflow-hidden rounded-xl border border-accent-line/45 bg-accent-softer ${
        compact ? "px-3.5 py-2.5" : "px-4 py-3.5"
      }`}
    >
      <div className="relative flex items-center gap-3">
        <span className="relative flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-accent-soft text-accent-strong">
          <OpticalAperture size={20} state="thinking" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="text-sm font-semibold text-fg-strong">{title}</span>
            <span className="led" data-tone="run" aria-hidden />
          </div>
          {detail && <p className={`mt-0.5 text-xs text-fg-secondary ${compact ? "truncate" : ""}`}>{detail}</p>}
          {live && <p className="mt-1 truncate text-xs text-accent" title={live}>지금: {live}</p>}
          {steps && steps.length > 0 && (
            <ol className="mt-1.5 flex flex-wrap gap-1.5 text-meta">
              {steps.map(([label, st]) => (
                <li key={label} className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 ${
                  st === "done" ? "border-ok-icon/30 text-ok" : st === "now" ? "border-accent-line/50 bg-brand/10 text-accent" : "border-line text-fg-subtle"}`}>
                  {st === "done" ? <Check className="optical-step-done h-3 w-3" aria-hidden /> : st === "now" ? <span className="led" data-tone="run" aria-hidden /> : "·"} {label}
                </li>
              ))}
            </ol>
          )}
          <div ref={sweepRef} className="light-sweep mt-2 w-full" data-source="engine" data-state="run" aria-hidden />
        </div>
        <span className="num shrink-0 rounded-md border border-accent-line/30 bg-brand/10 px-2 py-0.5 font-mono text-xs text-accent" aria-label={`경과 ${mm}분 ${ss}초`}>
          {mm}:{ss}
        </span>
      </div>
    </div>
  );
}

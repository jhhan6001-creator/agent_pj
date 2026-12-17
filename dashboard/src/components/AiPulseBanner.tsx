// Platform 3.4.0 · 전역 AI 동작 인디케이션 애니메이션 배너 (BorderBeam + 맥동 오브 + 실시간 경과 타이머 + 흐르는 막대)
// 3.5.0: since(시작 시각)로 경과 시간이 화면을 다시 그려도 처음부터 세지 않게, live(지금 하는 일 한 줄)로
// 「AI가 지금 무엇을 하는지」를 보여 준다. 모션 감소 설정이면 움직임 없이 같은 정보만 보인다.
import { useEffect, useState } from "react";
import { Sparkles } from "lucide-react";
import { BorderBeam } from "./fx";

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
      className={`relative overflow-hidden rounded-xl border border-brand/45 bg-gradient-to-r from-brand/[0.12] via-[#0F1722] to-brand/[0.06] ${
        compact ? "px-3.5 py-2.5" : "px-4 py-3.5"
      }`}
    >
      <BorderBeam durationSec={4.5} colorFrom="#01B2BA" colorTo="#38BDF8" />
      <div className="relative flex items-center gap-3">
        <span className="relative flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-brand/20 text-brand-ink">
          <span className="absolute inset-0 rounded-full bg-brand/35 motion-safe:animate-ping" />
          <Sparkles className="relative h-4 w-4 motion-safe:animate-pulse" aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="text-sm font-semibold text-zinc-50">{title}</span>
            <span className="inline-flex gap-0.5" aria-hidden>
              <span className="h-1.5 w-1.5 rounded-full bg-[#5EEAD4] motion-safe:animate-bounce [animation-delay:0ms]" />
              <span className="h-1.5 w-1.5 rounded-full bg-[#5EEAD4] motion-safe:animate-bounce [animation-delay:150ms]" />
              <span className="h-1.5 w-1.5 rounded-full bg-[#5EEAD4] motion-safe:animate-bounce [animation-delay:300ms]" />
            </span>
          </div>
          {detail && <p className={`mt-0.5 text-xs text-zinc-300 ${compact ? "truncate" : ""}`}>{detail}</p>}
          {live && <p className="mt-1 truncate text-xs text-brand-ink" title={live}>지금: {live}</p>}
          {steps && steps.length > 0 && (
            <ol className="mt-1.5 flex flex-wrap gap-1.5 text-meta">
              {steps.map(([label, st]) => (
                <li key={label} className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 ${
                  st === "done" ? "border-emerald-400/30 text-emerald-300" : st === "now" ? "border-brand/50 bg-brand/10 text-brand-ink" : "border-white/10 text-zinc-500"}`}>
                  {st === "done" ? "✓" : st === "now" ? <span className="ai-dot" aria-hidden /> : "·"} {label}
                </li>
              ))}
            </ol>
          )}
          <div className="relative mt-2 h-1 w-full overflow-hidden rounded-full bg-white/[0.08]">
            <div className="ai-sweep-bar absolute inset-y-0 w-2/5 rounded-full bg-gradient-to-r from-transparent via-[#5EEAD4] to-transparent" />
          </div>
        </div>
        <span className="num shrink-0 rounded-md border border-brand/30 bg-brand/10 px-2 py-0.5 font-mono text-xs text-brand-ink" aria-label={`경과 ${mm}분 ${ss}초`}>
          {mm}:{ss}
        </span>
      </div>
    </div>
  );
}

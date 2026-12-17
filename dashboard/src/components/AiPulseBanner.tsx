// Platform 3.4.0 · 전역 AI 동작 인디케이션 애니메이션 배너 (BorderBeam + 맥동 오브 + 실시간 경과 타이머 + 쉬머 바)
import { useEffect, useState } from "react";
import { Sparkles } from "lucide-react";
import { BorderBeam } from "./fx";

export default function AiPulseBanner({
  title,
  detail = "",
  compact = false,
}: {
  title: string;
  detail?: string;
  compact?: boolean;
}) {
  const [sec, setSec] = useState(0);
  useEffect(() => {
    setSec(0);
    const t = window.setInterval(() => setSec((s) => s + 1), 1000);
    return () => window.clearInterval(t);
  }, [title]);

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
        <span className="relative flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-brand/20 text-[#7CEAEF]">
          <span className="absolute inset-0 animate-ping rounded-full bg-brand/35" />
          <Sparkles className="relative h-4 w-4 animate-pulse" aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="text-sm font-semibold text-zinc-50">{title}</span>
            <span className="inline-flex gap-0.5" aria-hidden>
              <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-[#5EEAD4] [animation-delay:0ms]" />
              <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-[#5EEAD4] [animation-delay:150ms]" />
              <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-[#5EEAD4] [animation-delay:300ms]" />
            </span>
          </div>
          {detail && <p className="mt-0.5 truncate text-xs text-zinc-300">{detail}</p>}
          <div className="mt-2 h-1 w-full overflow-hidden rounded-full bg-white/[0.08]">
            <div className="h-full w-2/5 animate-pulse rounded-full bg-gradient-to-r from-transparent via-[#5EEAD4] to-transparent" />
          </div>
        </div>
        <span className="num shrink-0 rounded-md border border-brand/30 bg-brand/10 px-2 py-0.5 font-mono text-xs text-[#7CEAEF]">
          {mm}:{ss}
        </span>
      </div>
    </div>
  );
}

// Platform 3.4.0 · AI가 도는 동안 무엇을 하는지 알리는 줄 (과제 계획 · 과제 대화 · 산출물 만들기)
// 3.5.0: since(시작 시각)로 경과 시간이 화면을 다시 그려도 처음부터 세지 않게, live(지금 하는 일 한 줄)로
// 「AI가 지금 무엇을 하는지」를 보여 준다. 모션 감소 설정이면 움직임 없이 같은 정보만 보인다.
// 4.30.0 (ADR 050): AiWorking 과 같은 틀을 쓴다. 움직이는 것은 아래 도광선 하나이고, 끝난 단계는 체크 · 지금 단계는 굵은 글자다.
//  경과 시간은 1초마다 바뀌므로 화면 낭독기가 읽는 구역(role=status) 밖에 둔다.
import { useEffect, useState } from "react";
import { Check } from "lucide-react";
import { spanText } from "../lib/dates";
import { useOffscreenPause } from "../hooks/useOffscreenPause";
import { EngineGlyph } from "./AiSignals";

export default function AiPulseBanner({ title, detail = "", live = "", since, steps, className = "" }: {
  title: string;
  detail?: string;
  /** 지금 하는 일 (진행 알림 최신 한 줄) */
  live?: string;
  /** 작업 시작 시각 (ms). 없으면 배너가 뜬 순간부터 센다 */
  since?: number;
  /** 단계 표시: [이름, 상태] — done · now · todo */
  steps?: [string, "done" | "now" | "todo"][];
  className?: string;
}) {
  const [start] = useState(() => since ?? Date.now());
  const sweepRef = useOffscreenPause<HTMLDivElement>();
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, []);
  return (
    <div className={`ai-working border border-line bg-surface ${className}`}>
      <div className="flex items-start gap-3 px-4 py-3">
        <span className="flex h-8 w-8 shrink-0 items-center justify-center" aria-hidden><EngineGlyph size={28} /></span>
        <div role="status" className="min-w-0 flex-1 break-keep">
          <p className="text-t4 font-semibold text-fg-strong">{title}</p>
          {(live || detail) && <p className="text-t5 text-fg-muted">{live || detail}</p>}
          {!!steps?.length && (
            <ol className="ai-steps">
              {steps.map(([label, st]) => <li key={label} data-state={st}>{st === "done" && <Check className="optical-step-done h-3.5 w-3.5" aria-label="끝남" />}{label}</li>)}
            </ol>
          )}
        </div>
        <span className="num shrink-0 text-t5 text-fg-muted">{spanText(Math.floor((now - (since ?? start)) / 1000))}</span>
      </div>
      <div ref={sweepRef} className="light-sweep absolute inset-x-0 bottom-0" data-source="engine" data-state="run" aria-hidden />
    </div>
  );
}

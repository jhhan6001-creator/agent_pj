// Platform 1.11.0 · AI 작업 진행 표시
//  「개요서 다시 만들기」 「내 AI로 정리」 「제안서 초안」처럼 AI가 도는 동안 무엇을 하고 있는지 보여 준다.
//  - 맨 위: 움직이는 점 + 지금 하는 일(…중) + 걸린 시간
//  - 아래: 서버가 보낸 진행 단계(progress 이벤트) 최근 4개. 끝난 단계는 ✓, 지금 단계는 움직이는 점
//  - 얇은 진행 막대(끝을 모르는 작업이라 흐르는 막대)
import { useEffect, useMemo, useState } from "react";
import type { BusEvent } from "../api/client";

/** 진행 메시지에서 이모지 · [태그] 를 걷어 사람이 읽는 문장만 남긴다 (순수 함수) */
export function cleanStep(msg = ""): string {
  return msg
    .replace(/^[\p{Extended_Pictographic}️‍\s]+/u, "")
    .replace(/^\[[^\]]{1,24}\]\s*/, "")
    .replace(/\*/g, "")
    .replace(/\.{3}$|…$/, "")
    .trim();
}

const mmss = (sec: number) => `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`;

export default function AiWorking({ projectId, title, events, since, hint, className = "" }: {
  projectId: string; title: string; events: BusEvent[]; since: number; hint?: string; className?: string;
}) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const t = window.setInterval(() => setNow(Date.now()), 1000); return () => window.clearInterval(t); }, []);
  const steps = useMemo(() => {
    const out: string[] = [];
    for (const e of events) {
      if (e.project_id !== projectId || e.type !== "progress") continue;
      if (e.created_at && Date.parse(e.created_at) < since - 2000) continue;
      const s = cleanStep(e.message);
      if (s && out[out.length - 1] !== s) out.push(s);
    }
    return out.slice(-4);
  }, [events, projectId, since]);
  const elapsed = Math.max(0, Math.round((now - since) / 1000));
  const current = steps[steps.length - 1];
  return (
    <div role="status" aria-live="polite" className={`ai-working border border-line bg-ink-900 ${className}`}>
      <div className="flex items-center gap-3 px-4 py-3">
        <span className="ai-orb" aria-hidden><i /><i /><i /></span>
        <div className="min-w-0 flex-1">
          <div className="ai-shimmer truncate text-sm font-semibold">{title}</div>
          <div className="truncate text-xs text-zinc-400">{current || hint || "AI가 작업을 시작했습니다"}</div>
        </div>
        <span className="mono shrink-0 text-xs tabular-nums text-zinc-400" aria-label={`${elapsed}초 경과`}>{mmss(elapsed)}</span>
      </div>
      {steps.length > 1 && (
        <ol className="space-y-1 border-t border-line px-4 py-2 text-xs">
          {steps.map((s, i) => {
            const last = i === steps.length - 1;
            return (
              <li key={i + s} className={`flex items-start gap-2 ${last ? "text-zinc-200" : "text-zinc-500"}`}>
                <span className="mt-0.5 w-3 shrink-0 text-center" aria-hidden>{last ? <span className="ai-dot" /> : "✓"}</span>
                <span className="min-w-0 flex-1 truncate">{s}</span>
              </li>
            );
          })}
        </ol>
      )}
      <div className="ai-bar" aria-hidden />
    </div>
  );
}

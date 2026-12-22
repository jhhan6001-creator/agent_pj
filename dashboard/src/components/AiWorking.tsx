// Platform 1.11.0 · AI 작업 진행 표시
//  「개요서 다시 만들기」 「내 AI로 정리」 「제안서 초안」처럼 AI가 도는 동안 무엇을 하고 있는지 보여 준다.
//  - 맨 위: 움직이는 점 + 지금 하는 일(…중) + 걸린 시간
//  - 아래: 서버가 보낸 진행 단계(progress 이벤트) 최근 4개. 끝난 단계는 ✓, 지금 단계는 움직이는 점
//  - 얇은 진행 막대(끝을 모르는 작업이라 흐르는 막대)
// 1.12.0: 누가 일하는지 먼저 보여 준다. 「AX 코어 엔진」(청록 · 궤도 모양) / 「내 AI · GPT · PC 이름」(보라 · PC 신호 모양).
//  내 PC에서 실행 승인을 기다리면 제목 · 막대가 호박색으로 바뀌고 무엇을 눌러야 하는지 적는다.
// 1.23.0: 출처 표시에서 PC 이름을 뺀다(「내 AI · GPT」 + 제공자 로고). 출처 색은 상태와 따로 유지하고,
//  상태는 제목·막대·「대기」 표시로만 알린다. 움직이는 효과는 아래 막대 하나뿐이며 대기 중에는 멈춘다.
import { useEffect, useMemo, useState } from "react";
import { Check } from "lucide-react";
import type { BusEvent } from "../api/client";
import { engineFor, personalFor, useAiActivity } from "../lib/aiActivity";
import { ENGINE_INK, EngineGlyph, PERSONAL_INK, PersonalGlyph, providerName } from "./AiSignals";
import { ProviderMark, providerKey } from "./ProviderMark";
import { useOffscreenPause } from "../hooks/useOffscreenPause";

/** 진행 메시지에서 이모지 · [태그] 를 걷어 사람이 읽는 문장만 남긴다 (순수 함수) */
export function cleanStep(msg = ""): string {
  return msg
    .replace(/^[\p{Extended_Pictographic}️‍\s]+/u, "")
    .replace(/^\[[^\]]{1,24}\]\s*/, "")
    .replace(/\*/g, "")
    .replace(/\.{3}$|…$/, "")
    .trim();
}

/** 출처 한 줄 (순수 함수) — PC 이름 없이 「내 AI · GPT」 / 「홍길동님의 개인 AI」 / 「AX 코어 엔진 · 분석 담당」 */
export function sourceLabel({ personal, who = "", provider = "", agent = "" }: { personal: boolean; who?: string; provider?: string; agent?: string }): string {
  if (personal) return who ? `${who}님의 개인 AI` : `내 AI${provider ? ` · ${providerName(provider)}` : ""}`;
  return `AX 코어 엔진${agent ? ` · ${agent} 담당` : ""}`;
}

const mmss = (sec: number) => `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`;

export default function AiWorking({ projectId, title, events, since, hint, source = "engine", who = "", asker = "", className = "" }: {
  projectId: string; title: string; events: BusEvent[]; since: number; hint?: string;
  /** 처음부터 알고 있는 실행 주체 (서버가 내 AI 단계를 보내면 그쪽이 우선) */
  source?: "engine" | "personal";
  /** 다른 팀원의 개인 AI 작업이면 그 이름 (그 사람의 PC 단계는 본인 화면에만 오므로 여기서는 이름만 보인다) */
  who?: string; /** 4.28.0: 이 작업을 시킨 사람 */ asker?: string; className?: string;
}) {
  const act = useAiActivity();
  const mine = who ? undefined : personalFor(act, projectId);
  const eng = engineFor(act, projectId);
  const personal = !!mine || source === "personal";
  const queued = mine?.state === "queued";
  const wait = mine?.state === "approval" || queued;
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
  // 출처: 누구의 AI인지와 어떤 모델인지만. 기기(PC) 이름은 화면에 드러내지 않는다.
  const srcLabel = sourceLabel({ personal, who, provider: mine?.provider, agent: eng?.agent });
  const logo = personal && !who && mine?.provider && providerKey(mine.provider) ? mine.provider : "";
  const shown = queued ? "켜진 내 기기를 기다리는 중" : wait ? "Connect에 요청 전달 중" : title;
  const sub = queued ? "내 PC 중 한 대에서 RD-AX Connect를 켜면 이어서 처리합니다. 급하면 내 AI 연결 › 내 PC에서 ‘팀 엔진으로 실행’을 누르세요."
    : wait ? "수동 모드에서 실행 승인을 기다리는 중이면 PC의 Connect 알림을 확인하세요." : current || hint || "AI가 작업을 시작했습니다";
  const sweepRef = useOffscreenPause<HTMLDivElement>();
  // PC가 이미 실행 중이면 「승인하세요」 안내는 지난 말이므로 뺀다
  const tidy = (t: string) => (mine && !wait ? t.replace(/\s*·\s*PC 알림에서 실행을 승인하세요/, "") : t);
  return (
    <div role="status" aria-live="polite"
      className={`ai-working border border-line bg-surface ${className}`}>
      <div className="flex items-center gap-3 px-4 py-3">
        <span className="flex h-8 w-8 shrink-0 items-center justify-center" aria-hidden>
          {personal ? <PersonalGlyph size={28} state={mine?.state ?? "running"} /> : <EngineGlyph size={28} agentColor={eng?.color} />}
        </span>
        <div className="min-w-0 flex-1">
          <div className="ai-src max-w-full" style={{ color: personal ? PERSONAL_INK : ENGINE_INK }}>
            {logo && <ProviderMark provider={logo} size={14} />}
            <span className="truncate">{srcLabel}</span>
            {asker && <span className="shrink-0 text-t5 font-normal text-fg-muted">요청 {asker}</span>}
            {wait && <span className="shrink-0 rounded border border-warn-icon/40 bg-warn-led/10 px-1.5 text-meta font-semibold text-warn">대기</span>}
          </div>
          <div className={`truncate text-sm font-semibold ${wait ? "text-warn" : "text-fg-strong"}`}>{shown}</div>
          <div className={`text-xs ${wait ? "text-warn/90" : "truncate text-fg-muted"}`}>{tidy(sub)}</div>
        </div>
        <span className="mono shrink-0 text-xs tabular-nums text-fg-muted" aria-label={`${elapsed}초 경과`}>{mmss(elapsed)}</span>
      </div>
      {steps.length > 1 && (
        <ol className="space-y-1 border-t border-line px-4 py-2 text-xs">
          {steps.map((s, i) => {
            const last = i === steps.length - 1;
            return (
              <li key={i + s} className={`flex items-start gap-2 ${last ? "text-fg" : "text-fg-subtle"}`}>
                <span className="mt-0.5 w-3 shrink-0 text-center" aria-hidden>{last ? <span className="led" data-tone="run" /> : <Check className="optical-step-done inline h-3 w-3" />}</span>{/* 점은 멈춘 표지 — 움직임은 아래 막대 하나 */}
                <span className="min-w-0 flex-1 truncate">{tidy(s)}</span>
              </li>
            );
          })}
        </ol>
      )}
      <div ref={sweepRef} className="light-sweep absolute inset-x-0 bottom-0" data-source={personal ? "personal" : "engine"} data-state={wait ? "wait" : "run"} aria-hidden />
    </div>
  );
}

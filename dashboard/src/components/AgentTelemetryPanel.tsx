// Platform 4.30.0 (ADR 050): 줄마다 에이전트 표시 · 24시간 활동 막대(모든 줄이 같은 눈금) · 상태 · 경과. 시간 말은 한글로 쓴다.
// (이력) v0.8 에이전트 가동 텔레메트리 — 행마다 상태(RUN/IDLE/ERR) · 라이브 경과 타이머 · 최근 24시간 1시간 단위 24칸
import { useEffect, useState } from "react";
import { fmtAgo, type AgentRow, type AgentTelemetry } from "../api/client";
import AgentMark from "./AgentMark";
import MiniBars from "./MiniBars";
import { SkeletonRows } from "./motion";
import { StatusMark } from "./Glyphs";

const STATE: Record<string, string> = { RUN: "text-run font-semibold", IDLE: "text-fg-muted", ERR: "text-danger font-semibold" };
// 1.6.1 (R5): 화면 표시는 한글, 영어 이름은 마우스를 올렸을 때 보조로 보인다
const STATE_KO: Record<string, string> = { RUN: "실행 중", IDLE: "대기", ERR: "오류" };
const AGENT_KO: Record<string, string> = {
  researcher: "리서치 총괄", engineering: "회로·펌웨어·기구", reviewer: "기술 검토", ppt: "보고서(PPT) 작성", router: "작업 배분·일정",
};

/** 실행이 얼마나 이어지고 있는지. 1시간까지는 초를 함께 보여 움직이고 있음을 알 수 있다 */
export function elapsed(fromIso: string, now: number) {
  if (!fromIso) return "-";
  const s = Math.max(0, Math.floor((now - new Date(fromIso).getTime()) / 1000));
  if (s < 60) return `${s}초`;
  if (s < 3600) return `${Math.floor(s / 60)}분 ${String(s % 60).padStart(2, "0")}초`;
  if (s < 86400) return `${Math.floor(s / 3600)}시간 ${Math.floor((s % 3600) / 60)}분`;
  return `${Math.floor(s / 86400)}일`;
}

export default function AgentTelemetryPanel({ data, onRow }: { data: AgentTelemetry | null; onRow?: (r: AgentRow) => void }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const t = window.setInterval(() => setNow(Date.now()), 1000); return () => window.clearInterval(t); }, []);
  const rows = data?.agents ?? [];
  const hours = data?.hours ?? 24;
  const max = Math.max(1, ...rows.flatMap((r) => r.hours));
  const running = data?.running.length ?? 0;
  return (
    <section className="min-w-0" aria-labelledby="runs-h">
      <div className="sec-h">
        <h2 id="runs-h">AI 분석 작업 현황</h2><span className="sec-n num">최근 {hours}시간</span>
        {running > 0 && <span className="num ml-auto inline-flex items-center gap-1.5 text-sm font-semibold text-run"><StatusMark shape="run" live />실행 중 {running}</span>}
      </div>
      {rows.length > 0 ? (
        <>
          <div className="divide-y divide-line">
            {rows.map((r) => {
              const total = r.hours.reduce((a, b) => a + b, 0), errs = r.errors.reduce((a, b) => a + b, 0);
              return (
                <button key={r.key} onClick={() => onRow?.(r)} className="run-row hover-row"
                  title={`${r.label}${r.last_message ? ` · ${r.last_message}` : ` · 최근 ${hours}시간 실행 없음`}`}
                  aria-label={`${AGENT_KO[r.key] ?? r.label} ${STATE_KO[r.state] ?? r.state}, 최근 ${hours}시간 이벤트 ${total}건${errs ? `, 오류 ${errs}건` : ""}`}>
                  <AgentMark agent={r.key} running={r.state === "RUN"} />
                  <span className="truncate font-medium text-fg-strong">{AGENT_KO[r.key] ?? r.label}</span>
                  <MiniBars values={r.hours} errors={r.errors} max={max} live={r.state === "RUN"}
                    titleOf={(i) => `${r.hours.length - 1 - i ? `${r.hours.length - 1 - i}시간 전` : "지금"} · 이벤트 ${r.hours[i]}건${r.errors[i] ? ` · 오류 ${r.errors[i]}건` : ""}`} />
                  <span className={`inline-flex items-center gap-1.5 whitespace-nowrap ${STATE[r.state]}`}>
                    <StatusMark shape={r.state === "RUN" ? "run" : r.state === "ERR" ? "stop" : "idle"} live={r.state === "RUN"} />{STATE_KO[r.state] ?? r.state}
                  </span>
                  <span className="num whitespace-nowrap text-right text-fg-muted">{r.state === "RUN" ? elapsed(r.started_at, now) : r.last_at ? fmtAgo(r.last_at) : "기록 없음"}</span>
                </button>
              );
            })}
          </div>
          <div className="run-row run-axis" aria-hidden><span>{hours}시간 전</span><span>지금</span></div>
        </>
      ) : data ? <div className="drow text-fg-muted">표시할 AI 분석 작업이 없습니다.</div>
        : <SkeletonRows rows={5} cols={[7, 18, 2.5, 3]} />}
    </section>
  );
}

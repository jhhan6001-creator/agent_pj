// v0.8 에이전트 가동 텔레메트리 — 행마다 상태(RUN/IDLE/ERR) · 라이브 경과 타이머 · 최근 24시간 1시간 단위 24칸 블록 바
import { useEffect, useState } from "react";
import type { AgentRow, AgentTelemetry } from "../api/client";
import { SkeletonRows } from "./motion";
import { StatusMark } from "./Glyphs";
import { ProviderIcon } from "./icons/ProviderIcons";

const STATE: Record<string, string> = { RUN: "text-status-live", IDLE: "text-zinc-500", ERR: "text-status-error" };
// 1.6.1 (R5): 화면 표시는 한글, 영어 이름은 마우스를 올렸을 때 보조로 보인다
const STATE_KO: Record<string, string> = { RUN: "실행 중", IDLE: "대기", ERR: "오류" };
const AGENT_KO: Record<string, string> = {
  researcher: "리서치 총괄", engineering: "회로·펌웨어·기구", reviewer: "기술 검토", ppt: "보고서(PPT) 작성", router: "작업 배분·일정",
};

export function elapsed(fromIso: string, now: number) {
  if (!fromIso) return "-";
  const s = Math.max(0, Math.floor((now - new Date(fromIso).getTime()) / 1000));
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m${String(s % 60).padStart(2, "0")}s`;
  if (s < 86400) return `${Math.floor(s / 3600)}h${String(Math.floor((s % 3600) / 60)).padStart(2, "0")}m`;
  return `${Math.floor(s / 86400)}d`;
}

function Blocks({ row }: { row: AgentRow }) {
  const max = Math.max(1, ...row.hours);
  const n = row.hours.length;
  // 1.6.1 (R4): 24시간 동안 한 번도 안 돈 행은 빈 칸 24개 대신 옅은 기준선 하나로 줄인다
  if (!row.hours.some((v) => v > 0)) {
    return <div className="flex h-3 flex-1 items-center" aria-hidden><div className="h-px w-full bg-seg-todo" /></div>;
  }
  return (
    <div className="flex h-3 flex-1 items-end gap-[2px]" aria-hidden>
      {row.hours.map((v, i) => {
        const err = row.errors[i] > 0;
        const level = v === 0 ? 0 : Math.max(0.3, v / max);
        return (
          <div key={i} title={`${n - 1 - i}시간 전 · 이벤트 ${v}${err ? ` · 오류 ${row.errors[i]}` : ""}`}
            className={`block-cell h-full flex-1 ${err ? "bg-seg-bad" : v ? "bg-zinc-200" : "bg-seg-todo"} ${i === n - 1 && row.state === "RUN" ? "block-now" : ""}`}
            style={{ animationDelay: `${i * 14}ms`, ...(v && !err ? { opacity: level } : {}) }} />
        );
      })}
    </div>
  );
}

export default function AgentTelemetryPanel({ data, onRow }: { data: AgentTelemetry | null; onRow?: (r: AgentRow) => void }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const t = window.setInterval(() => setNow(Date.now()), 1000); return () => window.clearInterval(t); }, []);
  const rows = data?.agents ?? [];
  return (
    <section className="min-w-0">
      <div className="sec-h">
        AI 분석 작업 현황 <span className="text-sm font-normal text-zinc-400">(최근 {data?.hours ?? 24}h)</span>
        <span className="ml-auto mono normal-case tracking-normal text-zinc-400">{data ? `실행 중 ${data.running.length}` : ""}</span>
      </div>
      <div className="divide-y divide-line">
        {rows.map((r) => (
          <button key={r.key} onClick={() => onRow?.(r)} className="block-row drow w-full text-left hover:bg-ink-850 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
            title={`${r.label}${r.last_message ? ` · ${r.last_message}` : " · 최근 24시간 실행 없음"}`}
            aria-label={`${AGENT_KO[r.key] ?? r.label} ${STATE_KO[r.state] ?? r.state}${r.provider ? ` · ${r.provider} ${r.model ?? ""}` : ""}`}>
            <span className={`flex w-36 shrink-0 items-center gap-2 truncate ${r.state === "IDLE" ? "text-zinc-400" : "text-zinc-100"}`}>
              {r.provider && <ProviderIcon provider={r.provider} size={16} title={`${r.provider}${r.model ? ` · ${r.model}` : ""}`} />}
              <span className="truncate">{AGENT_KO[r.key] ?? r.label}</span>
            </span>
            <Blocks row={r} />
            <span className={`inline-flex w-16 shrink-0 items-center gap-1.5 text-xs ${STATE[r.state]}`}>
              <StatusMark shape={r.state === "RUN" ? "run" : r.state === "ERR" ? "stop" : "idle"} live={r.state === "RUN"} />
              {STATE_KO[r.state] ?? r.state}
            </span>
            <span className="mono td-num w-16 shrink-0 text-zinc-400">
              {r.state === "RUN" ? elapsed(r.started_at, now) : r.last_at ? `${elapsed(r.last_at, now)}전` : "-"}
            </span>
          </button>
        ))}
        {!rows.length && (data ? <div className="drow text-zinc-400">표시할 AI 분석 작업이 없습니다.</div>
          : <SkeletonRows rows={5} cols={[7, 18, 2.5, 3]} />)}
      </div>
    </section>
  );
}

// v0.8 에이전트 가동 텔레메트리 — 행마다 상태(RUN/IDLE/ERR) · 라이브 경과 타이머 · 최근 24시간 1시간 단위 24칸 블록 바
import { useEffect, useState } from "react";
import type { AgentRow, AgentTelemetry } from "../api/client";

const STATE: Record<string, string> = { RUN: "text-[#3B82F6]", IDLE: "text-zinc-500", ERR: "text-[#EF4444]" };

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
  return (
    <div className="flex h-3 flex-1 gap-[2px]" aria-hidden>
      {row.hours.map((v, i) => {
        const err = row.errors[i] > 0;
        const level = v === 0 ? 0 : Math.max(0.3, v / max);
        return (
          <div key={i} title={`${n - 1 - i}시간 전 · 이벤트 ${v}${err ? ` · 오류 ${row.errors[i]}` : ""}`}
            className={`flex-1 ${err ? "bg-[#EF4444]" : v ? "bg-zinc-200" : "bg-seg-todo"}`}
            style={v && !err ? { opacity: level } : undefined} />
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
        Agent Runtime Telemetry <span className="normal-case tracking-normal text-zinc-600">(최근 {data?.hours ?? 24}h)</span>
        <span className="ml-auto mono normal-case tracking-normal text-zinc-600">{data ? `${data.running.length} running` : ""}</span>
      </div>
      <div className="divide-y divide-line">
        {rows.map((r) => (
          <button key={r.key} onClick={() => onRow?.(r)} className="drow w-full text-left hover:bg-ink-850"
            title={r.last_message || "최근 24시간 실행 없음"}>
            <span className="w-32 shrink-0 truncate text-zinc-200">{r.label}</span>
            <Blocks row={r} />
            <span className={`mono w-10 shrink-0 ${STATE[r.state]}`}>{r.state}</span>
            <span className="mono w-16 shrink-0 text-right text-zinc-400">
              {r.state === "RUN" ? elapsed(r.started_at, now) : r.last_at ? `${elapsed(r.last_at, now)}전` : "-"}
            </span>
          </button>
        ))}
        {!rows.length && <div className="drow text-zinc-600">불러오는 중…</div>}
      </div>
    </section>
  );
}

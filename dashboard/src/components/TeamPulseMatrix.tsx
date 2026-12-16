// v0.8 → Platform 1.18 팀원 활동 매트릭스 (Slack vs 대시보드/모바일 활동 명확 구분 + 출처별 필터)
import { useState } from "react";
import { DISCIPLINE_LABEL, fmtAgo, type Pulse8, type PulseMember } from "../api/client";
import { clean } from "./ui";
import { SkeletonRows } from "./motion";
import { EmptyTeamActivity } from "./EmptyArt";
import { RoleIcon, StatusMark } from "./Glyphs";

const MARK: Record<string, { shape: "ok" | "warn" | "idle"; cls: string; label: string }> = {
  active: { shape: "ok", cls: "text-emerald-500", label: "활동 중" },
  today: { shape: "warn", cls: "text-amber-500", label: "오늘 활동" },
  idle: { shape: "idle", cls: "text-zinc-500", label: "비활성" },
};

export function SourceBadge({ source }: { source?: string }) {
  const s = source || "slack";
  if (s === "slack") {
    return (
      <span className="inline-flex shrink-0 items-center rounded border border-purple-400/35 bg-purple-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-purple-200">
        Slack
      </span>
    );
  }
  const label = s === "mobile" ? "모바일" : s === "ai_engine" ? "AI" : "대시보드";
  return (
    <span className="inline-flex shrink-0 items-center rounded border border-[#01B2BA]/35 bg-[#01B2BA]/15 px-1.5 py-0.5 text-[10px] font-semibold text-[#6EE7EB]">
      {label}
    </span>
  );
}

export function Spark({ values, days }: { values: number[]; days?: string[] }) {
  const max = Math.max(1, ...values);
  const w = 7 * 6 - 2;
  return (
    <svg width={w} height={14} viewBox={`0 0 ${w} 14`} className="shrink-0" role="img"
      aria-label={`최근 7일 활동 ${values.join(", ")}`}>
      {values.map((v, i) => {
        const h = v ? Math.max(2, Math.round((v / max) * 14)) : 1;
        return (
          <rect key={i} x={i * 6} y={14 - h} width={4} height={h} className="grow-y" style={{ animationDelay: `${i * 45}ms` }}
            fill={v ? (i === values.length - 1 ? "#E4E4E7" : "#A1A1AA") : "#27272A"}>
            <title>{`${days?.[i] ?? ""} · ${v}건`}</title>
          </rect>
        );
      })}
    </svg>
  );
}

export default function TeamPulseMatrix({ pulse, onMember, limit = 8 }: {
  pulse: Pulse8 | null; onMember?: (m: PulseMember) => void; limit?: number;
}) {
  const [srcFilter, setSrcFilter] = useState<"all" | "slack" | "dashboard">("all");
  const allMembers = pulse?.members ?? [];
  const filtered = allMembers.filter((m) => {
    if (srcFilter === "slack") return (m.slack_count ?? 0) > 0 || m.last_source === "slack";
    if (srcFilter === "dashboard") return (m.dashboard_count ?? 0) > 0 || m.last_source === "dashboard" || m.last_source === "mobile";
    return true;
  });
  const members = filtered.slice(0, limit);
  const sc = pulse?.source_counts;

  return (
    <section className="min-w-0">
      <div className="sec-h flex-wrap gap-2">
        <span>팀원 활동</span>
        {sc && (
          <span className="text-xs font-normal text-zinc-400">
            Slack <strong className="num text-purple-200">{sc.slack}</strong> · 대시보드 <strong className="num text-[#6EE7EB]">{sc.dashboard}</strong>
          </span>
        )}
        <div className="ml-auto flex items-center gap-1" role="group" aria-label="활동 출처 필터">
          {([
            ["all", "전체"],
            ["slack", "Slack"],
            ["dashboard", "대시보드"],
          ] as const).map(([k, label]) => (
            <button
              key={k}
              type="button"
              onClick={() => setSrcFilter(k)}
              aria-pressed={srcFilter === k}
              className={`rounded-md px-2 py-0.5 text-[11px] font-medium transition-colors ${
                srcFilter === k
                  ? "bg-white/[0.12] text-zinc-100"
                  : "text-zinc-400 hover:text-zinc-200"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>
      <div className="divide-y divide-line">
        {members.map((m) => (
          <button key={m.key} onClick={() => onMember?.(m)} className="drow w-full text-left hover:bg-ink-850" title={clean(m.last_summary)}>
            <StatusMark shape={MARK[m.status]?.shape ?? "idle"} className={MARK[m.status]?.cls ?? "text-zinc-500"}
              live={m.status === "active"} title={MARK[m.status]?.label} />
            <span className="flex w-36 shrink-0 items-center gap-1.5 text-zinc-200">
              <span className="truncate">{m.name}</span>
              {m.discipline && <span className="inline-flex shrink-0 items-center gap-1 text-xs text-zinc-400">
                <RoleIcon role={m.discipline} size={16} />{DISCIPLINE_LABEL[m.discipline] ?? m.discipline}</span>}
            </span>
            <Spark values={m.daily ?? []} days={pulse?.days} />
            <span className="mono shrink-0 text-[11px] text-zinc-400 max-md:hidden" title="7일간 Slack / 대시보드 활동 건수">
              S {m.slack_count ?? 0} · 웹 {m.dashboard_count ?? 0}
            </span>
            <span className="min-w-0 flex-1 flex items-center gap-1.5 truncate text-xs text-zinc-400">
              {m.last_at && <SourceBadge source={m.last_source} />}
              <span className="truncate">{clean(m.last_summary) || "-"}</span>
            </span>
            {(m.byok_providers?.length ?? 0) > 0 && <span className="tag shrink-0 max-md:hidden" title="개인 API 키 연결됨">BYOK</span>}
            <span className="num td-num text-xs w-16 shrink-0 text-zinc-400">{m.last_at ? fmtAgo(m.last_at) : "-"}</span>
          </button>
        ))}
        {!members.length && (pulse ? <div className="px-4 py-6 text-center text-sm text-zinc-400"><div className="mb-3"><EmptyTeamActivity /></div>선택한 출처의 활동 기록이 없습니다.</div>
          : <SkeletonRows rows={4} cols={[6, 2.6, 16, 3]} />)}
      </div>
    </section>
  );
}

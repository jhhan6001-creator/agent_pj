// v0.8 Slack 팀원 활동 매트릭스 — 40px 행: 상태 점(30분 초록/오늘 앰버/비활성 회색) · 7일 스파크바(SVG) · 주 채널 · 최근 활동 1줄
import { DISCIPLINE_LABEL, fmtAgo, type Pulse8, type PulseMember } from "../api/client";
import { clean } from "./ui";
import { SkeletonRows } from "./motion";
import { EmptyTeamActivity } from "./EmptyArt";
import { RoleIcon, StatusMark } from "./Glyphs";

const MARK: Record<string, { shape: "ok" | "warn" | "idle"; cls: string; label: string }> = {
  active: { shape: "ok", cls: "text-emerald-500", label: "활동 중" }, today: { shape: "warn", cls: "text-amber-500", label: "오늘 활동" },
  idle: { shape: "idle", cls: "text-zinc-500", label: "비활성" },
};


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
  const members = (pulse?.members ?? []).slice(0, limit);
  return (
    <section className="min-w-0">
      <div className="sec-h">
        팀원 활동 <span className="text-sm font-normal text-zinc-400">(Slack · 대시보드)</span>
        {pulse && <span className="num ml-auto text-xs normal-case tracking-normal text-zinc-400">활동 중 {pulse.counts.active ?? 0} · 오늘 {pulse.counts.today ?? 0}</span>}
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
            <span className="w-20 shrink-0 truncate text-xs text-zinc-400 max-md:hidden">{m.channels[0] ?? "-"}</span>
            <span className="min-w-0 flex-1 truncate text-xs text-zinc-400">{clean(m.last_summary) || "-"}</span>
            {(m.byok_providers?.length ?? 0) > 0 && <span className="tag shrink-0 max-md:hidden" title="개인 API 키 연결됨">BYOK</span>}
            <span className="num td-num text-xs w-20 shrink-0 text-zinc-400">{m.last_at ? fmtAgo(m.last_at) : "-"}</span>
          </button>
        ))}
        {!members.length && (pulse ? <div className="px-4 py-6 text-center text-sm text-zinc-400"><div className="mb-3"><EmptyTeamActivity /></div>활동 기록이 없습니다. 관리자 화면에서 팀원(Slack ID ↔ 이메일)을 등록하세요.</div>
          : <SkeletonRows rows={4} cols={[6, 2.6, 16, 3]} />)}
      </div>
    </section>
  );
}

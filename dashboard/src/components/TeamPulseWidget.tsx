// v0.6: Slack 팀원 활동 현황 (Team Pulse)
// 이름 · 직군 배지 · 활동 상태 점(1시간 이내 초록 / 오늘 노랑 / 비활성 회색) · 참여 채널 · 최근 활동 1줄 + 협업 타임라인
import { useEffect, useState } from "react";
import { Users } from "lucide-react";
import { api, DISCIPLINE_COLOR, DISCIPLINE_LABEL, fmtAgo, type TeamPulse } from "../api/client";
import { Card, Empty } from "./ui";
import { RoleIcon } from "./Glyphs";

const DOT: Record<string, { cls: string; label: string }> = {
  active: { cls: "bg-ok-led", label: "최근 1시간 활동" },
  today: { cls: "bg-warn-led", label: "오늘 활동" },
  idle: { cls: "bg-line-control", label: "오늘 활동 없음" },
};
const ACTION: Record<string, string> = {
  mention: "봇 호출", message: "메시지", file_upload: "파일", override: "수정 요청", approve: "승인",
};

export function DisciplineBadge({ d }: { d: string }) {
  if (!d) return null;
  return <span className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-xs ${DISCIPLINE_COLOR[d] ?? "border-line-strong text-fg-secondary"}`}>
    <RoleIcon role={d} size={16} className="" />{DISCIPLINE_LABEL[d] ?? d}</span>;
}

export default function TeamPulseWidget({ tick }: { tick: number }) {
  const [data, setData] = useState<TeamPulse | null>(null);
  const [err, setErr] = useState("");
  const [showTimeline, setShowTimeline] = useState(false);

  useEffect(() => {
    api.teamPulse(7).then((d) => { setData(d); setErr(""); }).catch((e) => setErr(e.message));
    const t = window.setInterval(() => api.teamPulse(7).then(setData).catch(() => undefined), 60000); // 상태 점 갱신
    return () => window.clearInterval(t);
  }, [tick]);

  return (
    <Card title="팀원 활동 (Slack)" icon={<Users className="h-4 w-4 text-fg-muted" />}
      right={data && (
        <div className="flex items-center gap-3 text-xs font-normal text-fg-muted">
          {(["active", "today", "idle"] as const).map((k) => (
            <span key={k} className="flex items-center gap-1" title={DOT[k].label}>
              <span className={`h-2 w-2 rounded-full ${DOT[k].cls}`} />{data.counts[k] ?? 0}
            </span>
          ))}
          <button className="btn-ghost py-0.5 text-xs" onClick={() => setShowTimeline((v) => !v)}>{showTimeline ? "카드" : "타임라인"}</button>
        </div>
      )}>
      {err ? <Empty>{err}</Empty> : !data ? <Empty>불러오는 중…</Empty> : showTimeline ? (
        data.timeline.length === 0 ? <Empty art="team">최근 7일 활동이 없습니다.</Empty> : (
          <ul className="max-h-96 divide-y divide-line overflow-y-auto">
            {data.timeline.map((l) => (
              <li key={l.id} className="flex items-start gap-2 px-4 py-2 text-sm">
                <span className="w-16 shrink-0 text-xs text-fg-muted">{fmtAgo(l.created_at)}</span>
                <span className="shrink-0 font-medium text-fg">{l.user_name}</span>
                <DisciplineBadge d={l.discipline} />
                <span className="shrink-0 rounded bg-surface-subtle px-1.5 text-xs text-fg-secondary">{ACTION[l.action_type] ?? l.action_type}</span>
                <span className="min-w-0 flex-1 truncate text-fg-secondary" title={l.summary}>{l.summary}</span>
                <span className="shrink-0 text-xs text-fg-muted">{l.channel_name}</span>
              </li>
            ))}
          </ul>
        )
      ) : data.members.length === 0 ? (
        <Empty art="team">아직 기록된 팀원 활동이 없습니다. Slack 채널에서 봇을 멘션하거나 관리자 모드에서 팀원을 등록하세요.</Empty>
      ) : (
        <div className="grid max-h-96 gap-2 overflow-y-auto p-3 sm:grid-cols-2">
          {data.members.map((m) => (
            <div key={m.key} className="rounded-lg border border-line bg-canvas/60 p-3">
              <div className="flex items-center gap-2">
                <span className={`h-2.5 w-2.5 rounded-full ${DOT[m.status].cls} ${m.status === "active" ? "animate-pulse" : ""}`}
                  title={DOT[m.status].label} aria-label={DOT[m.status].label} />
                <span className="font-semibold text-fg-strong">{m.name}</span>
                <DisciplineBadge d={m.discipline} />
                <span className="ml-auto text-xs text-fg-muted">오늘 {m.today_count}</span>
              </div>
              <div className="mt-1.5 truncate text-xs text-fg-secondary" title={m.last_summary}>
                {m.last_at ? <><span className="text-fg-muted">{fmtAgo(m.last_at)}: </span>{m.last_summary}</> : <span className="text-fg-muted">최근 7일 활동 없음</span>}
              </div>
              {m.channels.length > 0 && (
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {m.channels.map((c) => <span key={c} className="rounded bg-surface-subtle px-1.5 py-0.5 text-xs text-fg-secondary">{c}</span>)}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

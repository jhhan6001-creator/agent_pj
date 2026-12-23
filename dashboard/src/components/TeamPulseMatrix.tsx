// v0.8 → Platform 1.18 팀원 활동 매트릭스 (Slack vs 대시보드/모바일 활동 명확 구분 + 출처별 필터)
import { useState } from "react";
import { DISCIPLINE_LABEL, fmtAgo, type Pulse8, type PulseMember } from "../api/client";
import { clean } from "./ui";
import { SkeletonRows } from "./motion";
import { EmptyTeamActivity } from "./EmptyArt";
import { RoleIcon, StatusMark } from "./Glyphs";
import { PersonTag } from "./People";

const MARK: Record<string, { shape: "ok" | "warn" | "idle"; cls: string; label: string }> = {
  active: { shape: "ok", cls: "text-ok-icon", label: "활동 중" },
  today: { shape: "warn", cls: "text-warn-icon", label: "오늘 활동" },
  idle: { shape: "idle", cls: "text-fg-subtle", label: "비활성" },
};

export function SourceBadge({ source }: { source?: string }) {
  const s = source || "slack";
  if (s === "slack") {
    return (
      <span className="tag shrink-0">
        Slack
      </span>
    );
  }
  const label = s === "mobile" ? "모바일" : s === "ai_engine" ? "AI" : "대시보드";
  return (
    <span className="tag shrink-0">{label}</span>
  );
}

// 4.14.0 10.2(roster): 7일 활동량을 칸 7개의 순차 색(accent-50 → 300, 4단계)으로. 0은 빈 칸(경계만), 등장 애니메이션 없음
const HEAT = ["", "bg-accent-50", "bg-accent-100", "bg-accent-200", "bg-accent-300"];
export function Spark({ values, days }: { values: number[]; days?: string[] }) {
  const max = Math.max(1, ...values);
  return (
    <span className="inline-flex shrink-0 gap-[2px]" role="img" aria-label={`최근 7일 활동 ${values.join(", ")}`}>
      {values.map((v, i) => {
        const lv = v ? Math.min(4, Math.max(1, Math.ceil((v / max) * 4))) : 0;
        return (
          <span key={i} title={`${days?.[i] ?? ""} · ${v}건`}
            className={`h-3.5 w-[5px] ${lv ? HEAT[lv] : "border border-line"}`} />
        );
      })}
    </span>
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
          <span className="text-xs font-normal text-fg-muted">
            Slack <strong className="num text-fg-strong">{sc.slack}</strong> · 대시보드 <strong className="num text-fg-strong">{sc.dashboard}</strong>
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
              className={`press rounded-full px-2.5 py-0.5 text-meta font-medium ${
                srcFilter === k ? "bg-accent-soft text-accent" : "text-fg-muted hover:text-fg"}`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>
      {/* 4.15.0 10.2 roster: 사람 이름 열 고정, 칸 surface + 1px line 격자, 7일 활동 순차 색 4단계. 0은 빈 칸, 기록 없음은 — */}
      {members.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[44rem] border-collapse text-sm">
            <caption className="sr-only">팀원별 최근 7일 활동</caption>
            <thead>
              <tr className="text-t5 text-fg-muted">
                <th scope="col" className="sticky left-0 z-sticky bg-surface px-3 py-2 text-left font-medium">팀원</th>
                {(pulse?.days ?? []).map((d) => <th key={d} scope="col" className="num w-9 px-0 py-2 text-center font-normal">{d.slice(-2)}</th>)}
                <th scope="col" className="px-3 py-2 text-left font-medium">최근 활동</th>
                <th scope="col" className="w-16 px-3 py-2 text-right font-medium">경과</th>
              </tr>
            </thead>
            <tbody>
              {members.map((m) => {
                const vals = m.daily ?? [];
                const max = Math.max(1, ...vals);
                return (
                  <tr key={m.key} className="border-t border-line" title={clean(m.last_summary)}>
                    <th scope="row" className="sticky left-0 z-sticky bg-surface px-3 py-1.5 text-left font-normal">
                      <button type="button" onClick={() => onMember?.(m)} className="flex w-48 items-center gap-1.5 text-fg hover:underline">
                        <StatusMark shape={MARK[m.status]?.shape ?? "idle"} className={MARK[m.status]?.cls ?? "text-fg-subtle"}
                          live={m.status === "active"} title={MARK[m.status]?.label} />
                        <PersonTag email={m.email} name={m.name} size={24} className="font-medium" />
                        {m.discipline && <span className="inline-flex shrink-0 items-center gap-1 text-xs text-fg-muted">
                          <RoleIcon role={m.discipline} size={14} />{DISCIPLINE_LABEL[m.discipline] ?? m.discipline}</span>}
                      </button>
                    </th>
                    {(pulse?.days ?? []).map((d, i) => {
                      const v = vals[i];
                      const lv = v ? Math.min(4, Math.max(1, Math.ceil((v / max) * 4))) : 0;
                      return (
                        <td key={d} className={`h-8 border-l border-line/60 p-0 text-center ${lv ? HEAT[lv] : ""}`} title={`${d} · ${v ?? "기록 없음"}${v !== undefined ? "건" : ""}`}>
                          {v === undefined ? <span className="text-fg-subtle" aria-label="기록 없음">—</span> : <span className="sr-only">{v}건</span>}
                        </td>
                      );
                    })}
                    <td className="border-l border-line/60 px-3 py-1.5">
                      <span className="flex min-w-0 items-center gap-1.5 text-xs text-fg-muted">
                        {m.last_at && <SourceBadge source={m.last_source} />}
                        <span className="truncate">{clean(m.last_summary) || "-"}</span>
                        <span className="num ml-auto shrink-0 max-md:hidden" title="7일간 Slack / 대시보드 활동 건수">S {m.slack_count ?? 0} · 웹 {m.dashboard_count ?? 0}</span>
                        {(m.byok_providers?.length ?? 0) > 0 && <span className="tag shrink-0 max-md:hidden" title="개인 API 키 연결됨">BYOK</span>}
                      </span>
                    </td>
                    <td className="num px-3 py-1.5 text-right text-xs text-fg-muted">{m.last_at ? fmtAgo(m.last_at) : "-"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      <div>
        {!members.length && (pulse ? <div className="px-4 py-6 text-center text-sm text-fg-muted"><div className="mb-3"><EmptyTeamActivity /></div>선택한 출처의 활동 기록이 없습니다.</div>
          : <SkeletonRows rows={4} cols={[6, 2.6, 16, 3]} />)}
      </div>
    </section>
  );
}

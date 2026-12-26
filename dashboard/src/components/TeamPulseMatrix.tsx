// Platform 4.30.0 (ADR 050): 칸 안에 건수를 쓰고 색 눈금은 팀 전체가 같다. 출처 거르기는 공통 분할 선택, 표는 가로로 밀지 않아도 한눈에 들어온다.
// (이력) v0.8 → Platform 1.18 팀원 활동 매트릭스 (Slack vs 대시보드/모바일 활동 명확 구분 + 출처별 필터)
import { useState } from "react";
import { DISCIPLINE_LABEL, fmtAgo, type Pulse8, type PulseMember } from "../api/client";
import { PersonAvatar } from "./People";
import { clean, Dots, Empty } from "./ui";
import LoadState from "./LoadState";
import { RoleIcon, StatusMark } from "./Glyphs";
import { SegTabs } from "./SegTabs";
import { useAccount } from "../hooks/useAccount";

const MARK: Record<string, { shape: "ok" | "warn" | "idle"; cls: string; label: string }> = {
  active: { shape: "ok", cls: "text-ok-icon", label: "활동 중" },
  today: { shape: "ok", cls: "text-fg-subtle", label: "오늘 활동" },
  idle: { shape: "idle", cls: "text-fg-subtle", label: "오늘 활동 없음" },
};
/** 활동이 들어온 곳 */
export const SOURCE_KO: Record<string, string> = { slack: "Slack", mobile: "모바일", ai_engine: "AI", dashboard: "대시보드" };

// 4.14.0 10.2(roster): 7일 활동량을 순차 색(accent-50 → 300, 4단계)으로. 0은 점, 받은 적 없는 날은 —
const HEAT = ["", "bg-accent-50", "bg-accent-100", "bg-accent-200", "bg-accent-300"];

export default function TeamPulseMatrix({ pulse, onMember, limit = 8, lost, retry = () => undefined }: {
  pulse: Pulse8 | null; onMember?: (m: PulseMember) => void; limit?: number; lost?: string; retry?: () => unknown;
}) {
  const mine = useAccount()?.email;
  const [srcFilter, setSrcFilter] = useState<"all" | "slack" | "dashboard">("all");
  const allMembers = pulse?.members ?? [];
  const filtered = allMembers.filter((m) => {
    if (srcFilter === "slack") return (m.slack_count ?? 0) > 0 || m.last_source === "slack";
    if (srcFilter === "dashboard") return (m.dashboard_count ?? 0) > 0 || m.last_source === "dashboard" || m.last_source === "mobile";
    return true;
  });
  const members = filtered.slice(0, limit);
  const sc = pulse?.source_counts;
  const days = pulse?.days ?? [];
  const max = Math.max(1, ...allMembers.flatMap((m) => m.daily ?? [])); // 같은 색은 어느 줄에서나 같은 건수
  const count = (n?: number) => (n === undefined ? undefined : <span className="num text-fg-muted">{n}</span>);

  return (
    <section className="min-w-0" aria-labelledby="pulse-h">
      <div className="sec-h">
        <h2 id="pulse-h">팀원 활동</h2><span className="sec-n">최근 7일</span>
        <SegTabs size="sm" className="ml-auto" label="활동 출처" value={srcFilter} onChange={setSrcFilter} items={[
          { id: "all", label: "전체" }, { id: "slack", label: "Slack", badge: count(sc?.slack) }, { id: "dashboard", label: "대시보드", badge: count(sc?.dashboard) }]} />
      </div>
      {members.length > 0 ? (
        <div className="heat-wrap">
          <table className="heat-table w-full text-sm">
            <caption className="sr-only">팀원별 최근 7일 활동 건수</caption>
            <thead>
              <tr className="text-t5 text-fg-muted">
                <th scope="col" className="sticky left-0 z-sticky w-36 py-2 pl-5 pr-2 text-left font-medium">팀원</th>
                {days.map((d, i) => <th key={d} scope="col" className={`num w-9 px-0 py-2 text-center ${i === days.length - 1 ? "font-semibold text-fg-strong" : "font-normal"}`}>{i === days.length - 1 ? "오늘" : d.slice(-2)}</th>)}
                <th scope="col" className="py-2 pl-3 pr-5 text-left font-medium">최근 활동</th>
              </tr>
            </thead>
            <tbody>
              {members.map((m) => {
                const mark = MARK[m.status] ?? MARK.idle;
                return (
                  <tr key={m.key} className="hover-row border-t border-line" title={clean(m.last_summary)}>
                    <th scope="row" className="sticky left-0 z-sticky py-2 pl-5 pr-2 text-left font-normal">
                      <button type="button" onClick={() => onMember?.(m)} className="flex max-w-full items-center gap-2 text-left">
                        <StatusMark shape={mark.shape} className={mark.cls} live={m.status === "active"} title={mark.label} />
                        <PersonAvatar name={m.name} size={28} me={!!m.email && m.email === mine} />
                        <span className="min-w-0">
                          <span className="block truncate font-medium text-fg-strong">{m.name}</span>
                          {m.discipline && <span className="flex items-center gap-1 text-xs text-fg-muted"><RoleIcon role={m.discipline} size={14} />{DISCIPLINE_LABEL[m.discipline] ?? m.discipline}</span>}
                        </span>
                      </button>
                    </th>
                    {days.map((d, i) => {
                      const v = (m.daily ?? [])[i];
                      const lv = v ? Math.min(4, Math.max(1, Math.ceil((v / max) * 4))) : 0;
                      return (
                        <td key={d} title={`${d} · ${v ?? "기록 없음"}${v !== undefined ? "건" : ""}`}>
                          <span className={`heat num ${HEAT[lv]}`}>
                            {v === undefined ? <span aria-label="기록 없음">—</span> : v ? <>{v}<span className="sr-only">건</span></> : <><i aria-hidden /><span className="sr-only">0건</span></>}
                          </span>
                        </td>
                      );
                    })}
                    <td className="py-2 pl-3 pr-5">
                      {m.last_summary && <span className="heat-say block truncate text-fg-secondary">{clean(m.last_summary)}</span>}
                      <span className="num block text-xs text-fg-muted">
                        <Dots items={[m.last_at ? SOURCE_KO[m.last_source || "slack"] ?? "대시보드" : "기록 없음", m.last_at && fmtAgo(m.last_at), (m.byok_providers?.length ?? 0) > 0 && "개인 API 키"]} /></span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : pulse ? <Empty art="team" compact>{srcFilter === "all" ? "최근 7일 활동 기록이 없습니다." : "이 출처의 활동 기록이 없습니다."}</Empty>
        : <LoadState what="팀원 활동을" lost={lost} retry={retry} rows={4} cols={[6, 2.6, 16, 3]} />}
    </section>
  );
}

// Platform 3.1.0 · RD-AX 3.0 Phase 2: 과제 GPS 바 — 과제 어느 탭에서든 맨 위 1줄
//   [최종 산출물] · [현재 위치 N/M단계 · 단계명] · [현재 집중 TASK: 담당 → 다음: 담당]
//   맞춤 계획이 없는 기존 과제는 트랙 스테퍼 · 개요서를 그대로 두고 「맞춤 계획으로 전환」만 보여 준다.
import { ArrowRight, Flag, MapPin, Route } from "lucide-react";
import type { PlanGps, PlanGpsStage, PlanResponse } from "../api/client";
import { PersonTag } from "./People";

const who = (s: PlanGpsStage | null) => {
  if (!s) return "";
  const name = s.owner_name || s.discipline_label || "담당 미정";
  return s.owner_name && s.discipline_label ? `${name}(${s.discipline_label})` : name;
};

export function gpsLine(g: PlanGps): string {
  if (g.all_done) return `최종 산출물: ${g.final_deliverable} · 전체 ${g.total}단계 완료`;
  const c = g.current;
  return [`최종 산출물: ${g.final_deliverable || "미기재"}`,
    c ? `현재 위치: ${c.seq}/${g.total}단계 · ${c.title}` : "",
    c ? `현재 집중 TASK: ${who(c)}${g.next ? ` → 다음: ${who(g.next)}` : ""}` : ""].filter(Boolean).join(" · ");
}

export default function ProjectGpsBanner({ data, onOpenPlan, onConvert, converting = false, mobile = false }: {
  data: PlanResponse | null; onOpenPlan: () => void; onConvert?: () => void; converting?: boolean; mobile?: boolean;
}) {
  if (!data) return null;
  const { plan, gps } = data;
  if (!plan || !gps) {
    if (!data.can_edit || !onConvert) return null;
    return (
      <div className="flex flex-wrap items-center gap-2 rounded-xl border border-line bg-surface px-3.5 py-2 text-sm text-fg-secondary">
        <Route className="h-4 w-4 shrink-0 text-fg-muted" aria-hidden />
        <span className="min-w-0 flex-1 break-keep">트랙 단계로 진행 중입니다. 이 과제에 맞는 단계 · 담당 · 완료 기준으로 바꿀 수 있습니다.</span>
        <button className="btn-ghost shrink-0" disabled={converting} onClick={onConvert}>맞춤 계획으로 전환</button>
      </div>
    );
  }
  if (!gps.agreed) {
    return (
      <button type="button" onClick={onOpenPlan} data-gps="draft"
        className="flex w-full items-center gap-2 rounded-xl border border-line bg-surface px-3.5 py-2 text-left text-sm text-fg-secondary transition-colors hover:border-line-strong">
        <Route className="h-4 w-4 shrink-0 text-fg-muted" aria-hidden />
        <span className="min-w-0 flex-1 truncate">과제 계획 {plan.status_label} · 단계 {plan.stages.length}개{plan.open_comments ? ` · 의견 ${plan.open_comments}건` : ""} · 최종 산출물: {plan.final_deliverable || "미기재"}</span>
        <span className="shrink-0 text-xs text-fg-muted">계획 보기</span>
      </button>
    );
  }
  const c = gps.current;
  const pct = gps.total ? Math.round((gps.done / gps.total) * 100) : 0;
  return (
    <button type="button" onClick={onOpenPlan} data-gps="agreed" title={gpsLine(gps)} aria-label={`과제 GPS: ${gpsLine(gps)}`}
      className="group relative flex w-full items-center gap-3 overflow-hidden rounded-xl bg-surface-subtle px-3.5 py-2 text-left text-sm transition-colors hover:bg-surface-hover">
      {/* 4.14.0 9.18 단계 막대: 완료 · 현재(12px, 막힘이면 빗금) · 남은 칸 */}
      {!mobile && <span className="seg-wrap w-24 shrink-0" aria-hidden title={`${pct}% 완료`}>
        {Array.from({ length: gps.total || 0 }, (_, i) => {
          const cur = !!c && !gps.all_done && i === c.seq - 1;
          return <span key={i} className="seg-cell" data-current={cur || undefined}
            data-status={i < gps.done ? "done" : cur ? (c?.status === "blocked" ? "conflict" : "in_progress") : "todo"} />;
        })}
      </span>}
      <span className="relative flex min-w-0 flex-1 items-center gap-x-3 gap-y-0.5 overflow-hidden">
        <span className="flex min-w-0 items-center gap-1.5">
          <Flag className="h-4 w-4 shrink-0 text-fg-subtle" aria-hidden />
          <span className="truncate text-fg"><span className="text-fg-muted">최종 산출물 </span>{gps.final_deliverable || "미기재"}</span>
        </span>
        {/* 4.19.0: 휴대폰은 바로 위 한 줄(현재 단계 · 담당 · 마감)과 겹치지 않게 최종 산출물만 */}
        {!mobile && <span className="flex min-w-0 items-center gap-1.5">
          <MapPin className="h-4 w-4 shrink-0 text-fg-subtle" aria-hidden />
          <span className="truncate text-fg-strong">
            {gps.all_done ? `전체 ${gps.total}단계 완료` : c ? <><span className="num">{c.seq}/{gps.total}</span>단계 · {c.title}</> : "단계 없음"}
            {c?.status === "blocked" && <span className="ml-1.5 text-danger">막힘</span>}
          </span>
        </span>}
        {!mobile && c && !gps.all_done && (
          <span className="flex min-w-0 items-center gap-1.5 text-fg-secondary">
            {c.owner_email ? <PersonTag email={c.owner_email} name={c.owner_name} /> : <span className="truncate">{who(c)}</span>}
            {gps.next && <><ArrowRight className="h-3.5 w-3.5 shrink-0 text-fg-subtle" aria-hidden /><span className="truncate text-fg-muted">{who(gps.next)}</span></>}
          </span>
        )}
      </span>
      <span className="relative shrink-0 text-xs text-fg-muted">{gps.status === "locked" ? `v${gps.version} 확정` : `v${gps.version} 개정 협의`}</span>
      <span className="relative shrink-0 text-xs font-medium text-accent-strong group-hover:underline">과제 계획 열기</span>
    </button>
  );
}

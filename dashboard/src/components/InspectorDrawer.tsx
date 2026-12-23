// v0.91: AdaptiveInspector 로 감싸 모바일(<768px)에서는 vaul 바텀 시트(55% 요약 / 92% 전체)로 열린다
// v0.8 Master-Detail 인스펙터 — 현황판 KPI/항목 클릭 시 우측 480px 직각 패널 (페이지 이동 없음)
// URL ?inspect=active_projects | idea_rooms | pending_actions | bottlenecks | agent_runs | member:<key> 와 동기화 (새로고침·링크 공유)
import { useEffect, useState, type ReactNode } from "react";
import { Square } from "lucide-react";
import AdaptiveInspector from "./AdaptiveInspector";
import { useIsMobile } from "../hooks/useIsMobile";
import {
  api, dayWord, fmtClock, fmtAgo, type AgentTelemetry, type BnList, type Bottleneck, type BusEvent, type MemberDetail, type PendingAction,
  type Project, type ProjectSegments,
} from "../api/client";
import BottleneckModal, { BnDot } from "./BottleneckModal";
import { useAuth } from "../context/AuthContext";
import SegmentedTrackBar from "./SegmentedTrackBar";
import { elapsed } from "./AgentTelemetryPanel";
import MiniBars from "./MiniBars";
import { SourceBadge } from "./TeamPulseMatrix";
import { clean } from "./ui";
import { GuideApproval, GuideBottleneck } from "./GuideArt";
import { StatusMark } from "./Glyphs";
import { ProjectThumb, ProjectTag } from "./ProjectThumb";

export type InspectKey = "active_projects" | "idea_rooms" | "pending_actions" | "bottlenecks" | "agent_runs" | `member:${string}`;

export const readInspect = (): InspectKey | null =>
  (new URLSearchParams(location.search).get("inspect") as InspectKey | null) || null;

export function writeInspect(k: InspectKey | null) {
  const u = new URL(location.href);
  if (k) u.searchParams.set("inspect", k); else u.searchParams.delete("inspect");
  history.replaceState(history.state, "", u.toString());
}

const ACTION_LABEL: Record<string, string> = {
  mention: "멘션", message: "메시지", file_upload: "업로드", approve: "승인", override: "수정 지시",
  command: "AI 지시", urgent_task: "긴급업무", milestone: "일정",
};
const PROVIDER: Record<string, string> = { anthropic: "Claude", openai: "OpenAI", gemini: "Gemini", openrouter: "OpenRouter" };

function Row({ children, onClick, title }: { children: ReactNode; onClick?: () => void; title?: string }) {
  const cls = "flex min-h-[3.4667rem] w-full items-center gap-3 px-4 py-2 text-left text-sm";
  return onClick
    ? <button className={`${cls} hover:bg-surface`} onClick={onClick} title={title}>{children}</button>
    : <div className={cls} title={title}>{children}</div>;
}

/** 4.20.0: 해결한 병목은 활성 목록에서 빠지고 여기에서만 본다. 펼칠 때 불러온다 */
function ResolvedBottlenecks({ open: openCount, onOpen }: { open: number; onOpen: (projectId: string) => void }) {
  const [show, setShow] = useState(false);
  const [items, setItems] = useState<Bottleneck[] | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { // 하나를 해소하면(openCount 변화) 이력도 다시 읽는다
    if (!show) return;
    let live = true;
    setErr("");
    api.bottlenecks("", "resolved").then((r) => { if (live) setItems([...r.items].sort((a, b) => b.resolved_at.localeCompare(a.resolved_at))); })
      .catch((e) => { if (live) setErr(e.message); });
    return () => { live = false; };
  }, [show, openCount]);
  return (
    <section className="border-t border-line px-4 py-3 text-sm" data-bn-history>
      <button type="button" className="btn-ghost" aria-expanded={show} onClick={() => setShow(!show)}>{show ? "해결 이력 닫기" : "해결 이력 보기"}</button>
      {show && (err ? <p role="alert" className="mt-2 text-danger">{err}</p> : !items ? <p role="status" className="mt-2 text-fg-muted">불러오는 중입니다.</p>
        : !items.length ? <p className="mt-2 text-fg-muted">해결한 병목이 아직 없습니다.</p> : (
          <ul className="mt-2 divide-y divide-line">
            {items.map((b) => (
              <li key={b.id} className="py-2.5">
                <p className="break-words font-medium text-fg-strong">{b.title}</p>
                <p className="text-fg-muted"><button type="button" className="hover:underline" onClick={() => onOpen(b.project_id)}>{b.project_name || "공통"}</button>{` · ${fmtAgo(b.resolved_at)} 해결`}{` · ${b.days_open}일 걸림`}</p>
                {b.resolution_note && <p className="break-words text-fg-secondary">{b.resolution_note}</p>}
              </li>
            ))}
          </ul>
        ))}
    </section>
  );
}

export default function InspectorDrawer({ inspect, onClose, projects, segments, pending, telemetry, progress, onOpen,
  onPromote, toast, reload, bottlenecks }: {
  inspect: InspectKey | null; onClose: () => void; projects: Project[]; segments: ProjectSegments[]; bottlenecks?: BnList | null;
  pending: PendingAction[]; telemetry: AgentTelemetry | null; progress: BusEvent[];
  onOpen: (projectId: string) => void; onPromote: (projectId: string) => void;
  toast: (t: string, tone?: "info" | "ok" | "err") => void; reload: () => void;
}) {
  const { can } = useAuth();
  const mobile = useIsMobile();
  const [member, setMember] = useState<MemberDetail | null>(null);
  const [now, setNow] = useState(Date.now());
  const [bnModal, setBnModal] = useState<(Partial<Bottleneck> & { mode?: "create" | "resolve" }) | null>(null);
  const memberKey = inspect?.startsWith("member:") ? inspect.slice(7) : "";

  useEffect(() => {
    setMember(null);
    if (memberKey) api.member(memberKey).then(setMember).catch((e) => toast(e.message, "err"));
  }, [memberKey, toast]);
  useEffect(() => {
    if (inspect !== "agent_runs") return;
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, [inspect]);

  if (!inspect) return null;
  const act = async (fn: () => Promise<unknown>, ok: string) => {
    try { await fn(); toast(ok, "ok"); reload(); } catch (e: any) { toast(e.message, "err"); }
  };
  const active = projects.filter((p) => (p.lifecycle_stage ?? "ACTIVE") === "ACTIVE");
  const ideas = projects.filter((p) => p.lifecycle_stage === "IDEA");
  const segOf = (pid: string) => segments.find((s) => s.project_id === pid);
  const title: Record<string, string> = {
    active_projects: `정식 과제 ${active.length}`, idea_rooms: `아이디어방 ${ideas.length}`,
    pending_actions: `팀장 승인 대기 ${pending.length}`, agent_runs: `AI 분석 작업 현황 ${telemetry?.running.length ?? 0}`,
    bottlenecks: `병목·지연 ${bottlenecks?.summary.open ?? 0}`,
  };

  let body: ReactNode = null;
  if (inspect === "active_projects") {
    body = active.length === 0 ? <Row><span className="text-fg-muted">정식 과제가 없습니다.</span></Row> : active.map((p) => {
      const s = segOf(p.project_id);
      const cur = s?.segments[s.current_index];
      return (
        <Row key={p.project_id} onClick={() => onOpen(p.project_id)} title="과제 워크스페이스로 이동">
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <ProjectThumb id={p.project_id} size={24} />
              <span className="mono text-fg-muted">{p.project_code || "-"}</span>
              <span className="truncate text-fg-strong">{p.project_name}</span>
              <span className="tag ml-auto shrink-0">{p.track_name}</span>
            </div>
            <div className="mt-1.5 flex items-center gap-3">
              <SegmentedTrackBar segments={s?.segments ?? []} pct={s?.progress_pct} compact />
              <span className="truncate text-xs text-fg-muted">{cur ? `현재: ${cur.label}` : ""}</span>
            </div>
            {p.issues?.[0] && <div className="mt-1 truncate text-xs text-warn/80">{clean(p.issues[0])}</div>}
          </div>
        </Row>
      );
    });
  } else if (inspect === "idea_rooms") {
    body = ideas.length === 0 ? <Row><span className="text-fg-muted">아이디어방이 없습니다.</span></Row>
      : ideas.map((p) => (
        <Row key={p.project_id}>
          <ProjectThumb id={p.project_id} size={32} />
          <button className="min-w-0 flex-1 text-left" onClick={() => onOpen(p.project_id)}>
            <div className="truncate text-fg-strong">{p.project_name}</div>
            <div className="truncate text-xs text-fg-muted">
              {p.has_brief ? `개요서 있음 · 추천 ${p.track_name}` : "개요서 작성 전"}{p.channel_name ? ` · ${p.channel_name}` : ""} · {fmtAgo(p.updated_at)}
            </div>
          </button>
          {can("approve_gates") && (
            <button className="btn-primary shrink-0 px-2 py-1 text-xs" onClick={() => onPromote(p.project_id)}>정식 프로젝트 발의</button>
          )}
        </Row>
      ));
  } else if (inspect === "pending_actions") {
    body = pending.length === 0 ? <div className="px-4 py-6 text-center text-sm text-fg-muted"><GuideApproval size={240} /><p className="mt-2">판단·승인을 기다리는 항목이 없습니다. 단계 산출물이 준비되면 여기에서 확인하고 승인합니다.</p></div>
      : pending.map((a) => (
        <Row key={a.project_id}>
          <StatusMark shape={a.kind === "gate" ? "stop" : "warn"} className={a.kind === "gate" ? "text-danger" : "text-warn-icon"} title={a.kind === "gate" ? "팀장 승인 필요" : "확인 필요"} />
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2"><ProjectTag id={a.project_id} name={a.project_name} className="text-fg-strong" />
              <span className="shrink-0 text-xs text-fg-muted">{a.label}</span></div>
            {a.issue && <div className="truncate text-xs text-fg-muted">{clean(a.issue)}</div>}
          </div>
          {a.can_approve && (
            <button className="btn-primary shrink-0 px-2 py-1 text-xs"
              onClick={() => act(() => api.approve(a.project_id), "승인했습니다. 다음 단계를 이어서 실행합니다.")}>승인</button>
          )}
          <button className="btn-ghost shrink-0 px-2 py-1 text-xs" onClick={() => onOpen(a.project_id)}>상세</button>
        </Row>
      ));
  } else if (inspect === "bottlenecks") {
    const items = bottlenecks?.items ?? [];
    body = (
      <>
        <div className="sec-d">오래 걸린 순 · 빨간 점은 팀장 개입 필요</div>
        {items.length === 0 && <div className="px-4 py-6 text-center text-sm text-fg-muted"><GuideBottleneck size={240} /><p className="mt-2">지금 걸려 있는 병목·지연이 없습니다. 일이 막히면 아래 [병목·지연 보고]나 Slack에서 `@봇 병목 보고:`로 남기세요.</p></div>}
        {items.map((b) => (
          <div key={b.id} data-hl={b.id} className="flex min-h-[3.4667rem] w-full items-start gap-3 px-4 py-3 text-sm">
            <span className="mt-2"><BnDot alert={b.alert} /></span>
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2">
                <span className="truncate text-fg-strong">{b.title}</span>
                <span className={`num ml-auto shrink-0 ${b.alert === "red" ? "text-danger" : "text-warn"}`}>{dayWord(b.d_label, true)}</span>
              </div>
              <div className="truncate text-xs text-fg-muted">
                <button className="align-bottom hover:underline" onClick={() => onOpen(b.project_id)}><ProjectTag id={b.project_id} name={b.project_name || "공통"} size={16} /></button>
                {" · "}{b.category_label}{b.counterparty ? ` · ${b.counterparty}` : ""}
                {b.expected_resolve_date ? ` · 해소 예정 ${b.expected_resolve_date}${b.overdue ? " (초과)" : ""}` : ""}
                {b.status === "escalated" ? " · 팀장 개입 필요" : ""}
              </div>
              {b.impact_summary && <div className="truncate text-xs text-fg-secondary">영향: {b.impact_summary}</div>}
            </div>
            {bottlenecks?.can_report && (
              <button className="btn-ghost shrink-0 px-2 py-1 text-xs" onClick={() => setBnModal({ ...b, mode: "resolve" })}>해소</button>
            )}
          </div>
        ))}
        {bottlenecks?.can_report && (
          <div className="px-4 py-3"><button className="btn-ghost text-xs" onClick={() => setBnModal({})}>+ 병목·지연 보고</button></div>
        )}
        <ResolvedBottlenecks open={items.length} onOpen={onOpen} />
      </>
    );
  } else if (inspect === "agent_runs") {
    const runs = telemetry?.running ?? [];
    const pids = new Set(runs.map((r) => r.project_id));
    const log = progress.filter((e) => e.message && (pids.size === 0 || pids.has(e.project_id ?? ""))).slice(-30).reverse();
    body = (
      <>
        {runs.length === 0 && <Row><span className="text-fg-muted">지금 실행 중인 AI 분석 작업이 없습니다.</span></Row>}
        {runs.map((r) => {
          const p = projects.find((x) => x.project_id === r.project_id);
          const ev = [...progress].reverse().find((e) => e.project_id === r.project_id);
          return (
            <Row key={r.run_id}>
              <span className="led" data-tone="run" aria-hidden />
              <button className="min-w-0 flex-1 text-left" onClick={() => onOpen(r.project_id)}>
                <ProjectTag id={r.project_id} name={r.project_name} className="text-fg-strong" />
                <div className="truncate text-xs text-fg-muted">{clean(ev?.message) || "실행 중"}</div>
              </button>
              <span className="mono shrink-0 text-fg-secondary">{elapsed(r.started_at || p?.latest_run_updated_at || "", now)}</span>
              {can("run_commands") && (
                <button className="btn-danger shrink-0 px-2 py-1 text-xs"
                  onClick={() => act(() => api.cancelRun(r.project_id), "작업 중단을 요청했습니다.")}><Square className="mr-1 inline h-3 w-3" aria-hidden />중단</button>
              )}
            </Row>
          );
        })}
        <div className="sec-h mt-2 border-t">실시간 로그 <span className="text-xs font-normal text-fg-muted">내 PC AI 워커 진행 포함</span></div>
        {log.length === 0 && <Row><span className="text-fg-muted">최근 진행 메시지가 없습니다.</span></Row>}
        {log.map((e, i) => (
          <div key={i} className="flex gap-3 px-4 py-1.5 text-xs">
            <span className="mono shrink-0 text-fg-muted">{fmtClock(e.created_at, true)}</span>
            <span className="min-w-0 flex-1 text-fg-secondary">{clean(e.message)}</span>
          </div>
        ))}
      </>
    );
  } else if (memberKey) {
    body = !member ? <Row><span className="text-fg-muted">불러오는 중…</span></Row> : (
      <>
        <div className="grid grid-cols-3 divide-x divide-line border-b border-line">
          <div className="px-4 py-3"><div className="text-xs text-fg-muted">오늘 (Slack · 웹)</div>
            <div className="mono mt-1 text-lg text-fg-strong">{member.today_count} <span className="text-xs text-fg-muted">(S {member.slack_count ?? 0} · 웹 {member.dashboard_count ?? 0})</span></div></div>
          <div className="px-4 py-3"><div className="text-xs text-fg-muted">7일</div><div className="mt-1"><MiniBars className="w-24" values={member.daily ?? []} label={`최근 7일 활동 ${(member.daily ?? []).join(", ")}건`} /></div></div>
          <div className="px-4 py-3"><div className="text-xs text-fg-muted">개인 LLM</div>
            <div className="mt-1 truncate text-xs text-fg-secondary">
              {member.byok_providers.length ? member.byok_providers.map((p) => PROVIDER[p] ?? p).join(" · ") : "공용 키 사용"}
              {member.mcp_last_used && <span className="text-fg-muted"> · MCP</span>}
            </div></div>
        </div>
        <div className="sec-h">참여 채널 · 위치</div>
        <Row><span className="text-xs text-fg-secondary">{member.channels.length ? member.channels.join(" · ") : "-"}</span></Row>
        <div className="sec-h border-t">최근 활동 타임라인 (Slack · 대시보드 구분)</div>
        {member.timeline.length === 0 && <Row><span className="text-fg-muted">기록 없음</span></Row>}
        {member.timeline.map((t) => (
          <div key={t.id} className="flex items-center gap-2.5 border-b border-line px-4 py-2 text-xs last:border-0">
            <span className="mono w-14 shrink-0 text-fg-muted">{fmtAgo(t.created_at)}</span>
            <SourceBadge source={t.source} />
            <span className="w-14 shrink-0 text-fg-muted">{ACTION_LABEL[t.action_type] ?? t.action_type}</span>
            <span className="min-w-0 flex-1 text-fg-secondary">{clean(t.summary)}<span className="text-fg-muted"> · {t.channel_name}</span></span>
          </div>
        ))}
      </>
    );
  }

  return (
    <>
      {/* 모바일: 시트 안(transform)에서는 고정 모달이 갇히므로, 병목 모달을 띄우는 동안 시트를 잠시 내린다 */}
      <AdaptiveInspector open={!(mobile && bnModal)} onClose={onClose} title={memberKey ? (member?.name ?? "팀원") : title[inspect] ?? ""}>
        {body}
      </AdaptiveInspector>
      {bnModal && <BottleneckModal projects={projects} initial={bnModal} toast={toast} onClose={() => setBnModal(null)}
        onSaved={() => { setBnModal(null); reload(); }} />}
    </>
  );
}

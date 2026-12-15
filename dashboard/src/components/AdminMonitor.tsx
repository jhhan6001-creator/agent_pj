// Platform 1.16.0 · 관리자 「시스템 관제」 (Engine 2.6 관제 API 4종 시각화)
//  ① 계정 · 접속   GET /api/admin/monitor/users  · POST /api/admin/users/{email}/designate-admin · 승인(approve) · 허가제(approval)
//  ② 공용 API 비용 GET /api/admin/monitor/api-usage — 일일 예산 게이지 · 공용 vs 개인 구독 분담 · 일자별 추이 · 순위
//  ③ 로컬 DB · 자산 GET /api/admin/monitor/overview — 저장소 용량 · 표 레코드 · 멀티모달 자산 · 지식 파이프라인 · 벤치마크 추이
//  ④ 저활용 진단  GET /api/admin/monitor/underutilized — 활용률 5종 · HIGH/MEDIUM 권고 카드 + 바로 가기
//  서버 응답을 그대로 그리며 계산은 표시용(비율 · 정렬)만 한다. 숫자는 JetBrains Mono · tabular. 차트 색은 뜻으로만 쓴다:
//  공용 API(AX 엔진) = Teal, 개인 구독(내 AI) = 보라(personal), 주의 = 호박, 위험 = 코랄.
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { OFFICE_AGENTS, officeAgentOf } from "./office/agents";
import {
  Area, AreaChart, CartesianGrid, Cell, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import {
  Activity, AlertTriangle, BookOpen, Boxes, CircuitBoard, Cpu, Database, FileImage, FileSpreadsheet, FileText, Gauge, HardDrive,
  Laptop, Loader2, MessageSquare, MonitorPlay, Network, Play, Presentation, RefreshCcw, ShieldCheck, Smartphone, Sparkles, Users,
} from "lucide-react";
import {
  api, fmtAgo, fmtUsd, type MonitorUser, type Project,
} from "../api/client";
import { SegTabs } from "./SegTabs";
import { Disclosure } from "./motion";
import { SpotlightCard } from "./fx/SpotlightCard";
import { StatusMark } from "./Glyphs";
import { useAuth } from "../context/AuthContext";

type Tab = "users" | "usage" | "data" | "under";
const TABLE_LABEL: Record<string, string> = {
  projects: "과제", artifacts: "산출물", runs: "실행", execution_events: "실행 이벤트", learned_rules: "학습 규칙",
  users: "계정", team_activity_log: "팀 활동", milestones_and_meetings: "일정 · 회의", rag_catalog: "지식창고 문서",
  engineering_entities: "온톨로지 엔티티", engineering_relations: "온톨로지 관계", user_access_sessions: "접속 세션",
};
function agentName(id: string): string {
  const o = officeAgentOf(id);
  const a = OFFICE_AGENTS.find((x) => x.id === o);
  return a ? (o === id ? a.label : `${a.label} · ${id}`) : id;
}

export type AdminJump = "access" | "rag" | "cost";
type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

const TEAL = "#01B2BA";
const PERSONAL = "#A78BFA";
const GRID = "#1F2535";
const TICK = { fill: "#A7B1C2", fontSize: 13, fontFamily: "JetBrains Mono Variable, JetBrains Mono, monospace" };
const bytes = (n: number) => (n >= 1073741824 ? `${(n / 1073741824).toFixed(2)} GB` : n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB`
  : n >= 1024 ? `${Math.round(n / 1024)} KB` : `${n} B`);
const tok = (n: number) => (n >= 1e6 ? `${(n / 1e6).toFixed(2)}M` : n >= 1e3 ? `${(n / 1e3).toFixed(1)}K` : String(n));

/** 공통 상태 줄: 불러오는 중 · 실패(다시 시도) */
function Loading({ err, retry, what }: { err: string; retry: () => void; what: string }) {
  return err ? (
    <div className="panel flex flex-wrap items-center gap-3 px-5 py-5 text-sm text-zinc-300" role="alert">
      <AlertTriangle className="h-4 w-4 text-warn" aria-hidden />{what}을(를) 불러오지 못했습니다: {err}
      <button className="btn-ghost ml-auto" onClick={retry}><RefreshCcw className="h-4 w-4" />다시 시도</button>
    </div>
  ) : (
    <div className="panel flex items-center gap-2 px-5 py-6 text-sm text-fg-muted" role="status">
      <Loader2 className="h-4 w-4 animate-spin" aria-hidden />{what}을(를) 불러오는 중입니다.
    </div>
  );
}

function useLoad<T>(fn: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [err, setErr] = useState("");
  const load = useCallback(() => { fn().then((d) => { setData(d); setErr(""); }).catch((e) => setErr(e.message || "오류")); }, deps); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [load]);
  return { data, err, load };
}

function Stat({ label, value, sub, tone = "text-white", icon, alert }: {
  label: string; value: ReactNode; sub?: ReactNode; tone?: string; icon?: ReactNode; alert?: "danger" | "warn";
}) {
  return (
    <SpotlightCard className="min-h-[7rem] px-5 py-4">
      {alert && <span aria-hidden className={`absolute inset-x-0 top-0 h-[2px] bg-gradient-to-r ${alert === "danger" ? "from-danger via-danger/50" : "from-warn via-warn/50"} to-transparent`} />}
      <div className="flex items-center gap-2 text-sm font-medium text-fg-muted">{label}<span className="ml-auto text-zinc-500">{icon}</span></div>
      <div className={`metric mt-2 text-t6-kpi ${tone}`}>{value}</div>
      {sub && <div className="mt-1 text-xs text-fg-muted">{sub}</div>}
    </SpotlightCard>
  );
}

function Panel({ title, right, children, className = "", icon }: { title: ReactNode; right?: ReactNode; children: ReactNode; className?: string; icon?: ReactNode }) {
  return (
    <section className={`card overflow-hidden ${className}`}>
      <div className="flex flex-wrap items-center gap-2 border-b border-white/[0.06] px-5 py-3">
        {icon}<h3 className="t-card">{title}</h3>{right && <div className="ml-auto flex flex-wrap items-center gap-2 text-sm">{right}</div>}
      </div>
      {children}
    </section>
  );
}

function GlassTip({ active, payload, label, fmt }: any) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border border-white/[0.1] px-3 py-2 text-sm text-zinc-200 shadow-float backdrop-blur-xl" style={{ background: "var(--surface-glass)" }}>
      <div className="mb-1 font-semibold">{label}</div>
      {payload.map((p: any) => (
        <div key={p.dataKey} className="flex items-center gap-2">
          <span className="h-2.5 w-2.5 rounded-md" style={{ background: p.color || p.stroke }} />
          <span className="text-fg-muted">{p.name}</span>
          <span className="ml-auto pl-4 font-mono tabular-nums">{fmt ? fmt(p.value) : p.value}</span>
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- ① 계정 · 허가제 · 실시간 접속자
const STATUS_LABEL: Record<string, { label: string; cls: string; shape: "ok" | "warn" | "stop" | "idle" }> = {
  active: { label: "활성", cls: "text-emerald-300", shape: "ok" },
  pending: { label: "승인 대기", cls: "text-rose-300", shape: "stop" },
  rejected: { label: "거절", cls: "text-fg-muted", shape: "idle" },
  suspended: { label: "정지", cls: "text-amber-300", shape: "warn" },
};

function DeviceBadges({ u }: { u: MonitorUser }) {
  const kinds = new Set(u.registered_devices);
  return (
    <div className="flex flex-wrap gap-1">
      {kinds.has("desktop") && <span className="chip"><Laptop className="h-3.5 w-3.5" aria-hidden />PC</span>}
      {kinds.has("mobile") && <span className="chip"><Smartphone className="h-3.5 w-3.5" aria-hidden />휴대폰</span>}
      {u.connect_pc_count > 0 && <span className={`chip ${u.connect_pc_online ? "border-brand/40 text-emerald-300" : ""}`}>
        <Cpu className="h-3.5 w-3.5" aria-hidden />Connect {u.connect_pc_count}</span>}
      {!kinds.size && !u.connect_pc_count && <span className="text-xs text-fg-subtle">접속 기록 없음</span>}
    </div>
  );
}

function UsersTab({ toast }: { toast: Toast }) {
  const { me } = useAuth();
  const { data, err, load } = useLoad(() => api.monitorUsers(), []);
  const [busy, setBusy] = useState("");
  const act = async (key: string, fn: () => Promise<unknown>, ok: string) => {
    setBusy(key);
    try { await fn(); toast(ok, "ok"); load(); } catch (e: any) { toast(e.message, "err"); } finally { setBusy(""); }
  };
  if (!data) return <Loading err={err} retry={load} what="계정 · 접속 현황" />;
  const s = data.summary;
  const pol = data.access_policy;
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3.5 xl:grid-cols-4">
        <Stat label="지금 접속 중" value={s.online_now} sub={`웹 ${s.web_online} · Connect PC ${s.connect_pc_online} · 전체 ${s.total_accounts}명`}
          tone={s.online_now ? "text-run" : "text-white"} icon={<span className={`inline-block h-2.5 w-2.5 rounded-full ${s.online_now ? "live-dot bg-run" : "bg-zinc-600"}`} style={s.online_now ? { boxShadow: "0 0 10px rgb(115 185 86 / 0.6)" } : undefined} />} />
        <Stat label="가입 승인 대기" value={s.pending_approvals} tone={s.pending_approvals ? "text-danger" : "text-white"}
          alert={s.pending_approvals ? "danger" : undefined} sub={pol.approval_required ? "허가제 켜짐" : "허가제 꺼짐 · 가입 즉시 활성"} icon={<ShieldCheck className="h-4 w-4" />} />
        <Stat label="관리자" value={s.admins_count} sub={pol.lead_emails_env.length ? `.env 고정 ${pol.lead_emails_env.length}명 포함` : "관리자 콘솔에서 지정"} icon={<Users className="h-4 w-4" />} />
        <Stat label="휴대폰 등록 인원" value={s.mobile_registered_users} sub="휴대폰 브라우저로 접속한 적이 있는 팀원" icon={<Smartphone className="h-4 w-4" />} />
      </div>

      <Panel title="팀원별 접속 · 기기" icon={<Users className="h-[18px] w-[18px] text-brand" aria-hidden />}
        right={<>
          <span className="text-fg-muted">허가제</span>
          <button role="switch" aria-checked={pol.approval_required} disabled={busy === "policy"}
            onClick={() => act("policy", () => api.setApproval(!pol.approval_required), pol.approval_required ? "허가제를 껐습니다." : "허가제를 켰습니다. 새 가입은 승인 후 사용할 수 있습니다.")}
            className={`relative h-6 w-11 shrink-0 rounded-full transition-colors duration-200 ${pol.approval_required ? "bg-brand" : "bg-ink-700 ring-1 ring-white/10"}`}>
            <span className={`absolute left-0 top-0.5 h-5 w-5 rounded-full bg-white shadow transition-transform duration-200 ${pol.approval_required ? "translate-x-[1.35rem]" : "translate-x-0.5"}`} />
            <span className="sr-only">가입 허가제 {pol.approval_required ? "켜짐" : "꺼짐"}</span>
          </button>
          <button className="btn-ghost px-2.5 py-1 text-xs" onClick={load}><RefreshCcw className="h-3.5 w-3.5" />새로 고침</button>
        </>}>
        {data.users.length === 0 ? <p className="px-5 py-6 text-sm text-fg-muted">등록된 계정이 없습니다.</p> : (
          <div className="m-table-wrap">
            <table className="m-cards w-full min-w-[56rem] text-sm">
              <thead className="thead-band"><tr className="h-11 border-b border-white/[0.06] text-left">
                <th className="eyebrow px-5">팀원</th><th className="eyebrow px-3">상태</th><th className="eyebrow px-3">기기</th>
                <th className="eyebrow px-3">최근 접속</th><th className="eyebrow px-3">Slack 7일</th><th className="eyebrow px-3">개인 AI</th>
                <th className="eyebrow px-5 text-right">관리</th>
              </tr></thead>
              <tbody className="divide-y divide-white/[0.05]">
                {data.users.map((u) => {
                  const st = STATUS_LABEL[u.account_status] ?? STATUS_LABEL.active;
                  const self = me?.email === u.email;
                  return (
                    <tr key={u.email} className="hover-row align-top">
                      <td className="px-5 py-3" data-label="팀원">
                        <div className="flex items-center gap-2.5">
                          <span className="relative flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-ink-800 text-xs font-bold text-zinc-200 ring-1 ring-white/[0.08]">
                            {(u.display_name || u.email).slice(0, 1)}
                            <span className={`absolute -bottom-0.5 -right-0.5 h-3 w-3 rounded-full ring-2 ring-ink-850 ${u.online_now ? "bg-run" : "bg-zinc-600"}`}
                              title={u.online_now ? "지금 접속 중" : "오프라인"} />
                          </span>
                          <div className="min-w-0">
                            <div className="flex items-center gap-1.5 font-semibold text-fg-strong">
                              <span className="truncate">{u.display_name}</span>
                              {u.is_designated_admin && <span className="shrink-0 whitespace-nowrap rounded-full bg-brand/15 px-1.5 text-xs font-semibold text-emerald-300">관리자</span>}
                            </div>
                            <div className="truncate text-xs text-fg-subtle">{u.email}</div>
                          </div>
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-3 py-3" data-label="상태">
                        <span className={`inline-flex items-center gap-1.5 ${st.cls}`}><StatusMark shape={st.shape} />{st.label}</span>
                        <div className="mt-0.5 text-xs text-fg-subtle">{u.online_now ? "지금 접속 중" : "오프라인"}</div>
                      </td>
                      <td className="px-3 py-3" data-label="기기"><DeviceBadges u={u} /></td>
                      <td className="px-3 py-3" data-label="최근 접속">
                        <div className="num text-zinc-200">{u.last_web_seen_at ? fmtAgo(u.last_web_seen_at) : "기록 없음"}</div>
                        {u.web_total_hits > 0 && <div className="num text-xs text-fg-subtle">요청 {u.web_total_hits.toLocaleString()}회</div>}
                      </td>
                      <td className="max-w-[16rem] px-3 py-3" data-label="Slack 7일">
                        <div className="num text-zinc-200">{u.slack_7d_count}건{u.last_slack_seen_at ? <span className="text-fg-subtle"> · {fmtAgo(u.last_slack_seen_at)}</span> : ""}</div>
                        {u.last_slack_summary && <div className="line-clamp-2 text-xs text-fg-muted">{u.last_slack_summary}</div>}
                      </td>
                      <td className="px-3 py-3 text-zinc-300" data-label="개인 AI">{u.ai_subscription_label || <span className="text-fg-subtle">미연결</span>}</td>
                      <td className="px-5 py-3" data-label="관리">
                        <div className="flex flex-wrap justify-end gap-1.5">
                          {u.account_status === "pending" && (
                            <button className="btn-primary px-2.5 py-1 text-xs" disabled={busy === u.email + "a"}
                              onClick={() => act(u.email + "a", () => api.approveSignup(u.email), `${u.display_name}님을 승인했습니다.`)}>승인</button>
                          )}
                          {u.email !== "local" && u.account_status !== "pending" && (
                            <button className="btn-ghost px-2.5 py-1 text-xs" disabled={busy === u.email + "d" || (self && u.is_designated_admin)}
                              title={self && u.is_designated_admin ? "본인의 관리자 권한은 여기서 해제할 수 없습니다" : undefined}
                              onClick={() => act(u.email + "d", () => api.designateAdmin(u.email, !u.is_designated_admin),
                                u.is_designated_admin ? `${u.display_name}님을 일반 팀원으로 바꿨습니다.` : `${u.display_name}님을 관리자로 지정했습니다.`)}>
                              {u.is_designated_admin ? "관리자 해제" : "관리자 지정"}</button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        <div className="space-y-2 border-t border-white/[0.06] px-5 py-3 text-sm text-zinc-300">
          <Disclosure summary={<span className="font-medium">관리자를 지정하는 3가지 방법</span>}>
            <ol className="readable mt-2 list-decimal space-y-1.5 pl-6 text-sm text-zinc-300">
              {pol.how_to_designate_admin.map((h, i) => <li key={i}>{h}</li>)}
            </ol>
          </Disclosure>
          <p className="text-xs text-fg-muted">{pol.persistent_access_note}</p>
        </div>
      </Panel>
    </div>
  );
}

// ---------------------------------------------------------------- ② 공용 API 토큰 · 비용 · 예산
function BudgetGauge({ pct, today, limit, remaining, blocked }: { pct: number; today: number; limit: number; remaining: number | null; blocked: boolean }) {
  const tone = blocked || pct >= 100 ? "danger" : pct >= 80 ? "warn" : "ok";
  const bar = tone === "danger" ? "from-danger to-rose-400" : tone === "warn" ? "from-warn to-danger" : "from-brand to-brand-bright";
  return (
    <Panel title="오늘 공용 API 예산" icon={<Gauge className="h-[18px] w-[18px] text-brand" aria-hidden />}
      right={blocked ? <span className="rounded-full bg-danger/15 px-2 text-xs font-semibold text-rose-300" style={{ boxShadow: "var(--glow-danger-sm)" }}>차단됨</span> : undefined}>
      <div className="px-5 py-4">
        {limit > 0 ? (
          <>
            <div className="flex items-baseline gap-2">
              <span className={`metric text-t6-kpi ${tone === "danger" ? "text-danger" : tone === "warn" ? "text-warn" : "text-white"}`}>{pct.toFixed(1)}%</span>
              <span className="text-sm text-fg-muted">소진 · {fmtUsd(today)} / {fmtUsd(limit)}</span>
            </div>
            <div className="mt-3 h-3 overflow-hidden rounded-full bg-ink-800 ring-1 ring-white/[0.06]" role="meter" aria-valuemin={0} aria-valuemax={100}
              aria-valuenow={Math.min(100, pct)} aria-label="오늘 공용 API 예산 소진율">
              <i className={`block h-full rounded-full bg-gradient-to-r ${bar} transition-[width] duration-fill ease-out`} style={{ width: `${Math.min(100, pct)}%` }} />
            </div>
            <div className="mt-2 flex justify-between text-xs text-fg-muted">
              <span>남은 한도 <span className="num text-zinc-200">{remaining === null ? "-" : fmtUsd(remaining)}</span></span>
              <span>80% 주의 · 100% 차단</span>
            </div>
          </>
        ) : (
          <>
            <div className="metric text-t6-kpi">{fmtUsd(today)}</div>
            <p className="mt-1 text-sm text-fg-muted">일일 한도가 정해져 있지 않습니다(.env DAILY_COST_LIMIT_USD).</p>
          </>
        )}
      </div>
    </Panel>
  );
}

function UsageTab({ projects }: { projects: Project[] }) {
  const [days, setDays] = useState("30");
  const { data, err, load } = useLoad(() => api.monitorApiUsage(Number(days)), [days]);
  const series = useMemo(() => (data?.daily_series ?? []).map((d) => ({ ...d, day: d.day.slice(5) })), [data]);
  if (!data) return <Loading err={err} retry={load} what="공용 API 사용량" />;
  const bg = data.budget_guard;
  const shared = data.period_shared.total_tokens;
  const personal = data.period_personal_offload.total_tokens;
  const donut = [{ name: "공용 API (AX 엔진)", value: shared, color: TEAL }, { name: "개인 구독 (내 AI)", value: personal, color: PERSONAL }];
  const projName = (id: string) => projects.find((p) => p.project_id === id)?.project_name ?? (id || "공통");
  const rank = (rows: any[], key: string, label: (v: string) => string) =>
    [...rows].sort((a, b) => b.cost_usd - a.cost_usd || b.total_tokens - a.total_tokens).slice(0, 6).map((r) => ({ name: label(String(r[key])), cost: r.cost_usd, tokens: r.total_tokens }));
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2">
        <SegTabs label="기간" size="sm" value={days} onChange={setDays} items={[{ id: "7", label: "7일" }, { id: "30", label: "30일" }, { id: "90", label: "90일" }]} />
        {data.mock_llm && <span className="chip">모의 LLM 실행 중 · 실제 비용 0</span>}
        <span className="ml-auto flex flex-wrap gap-1.5">
          {data.configured_shared_providers.map((p) => (
            <span key={p.provider} className={`chip ${p.key_configured ? "border-brand/40 text-emerald-300" : ""}`} title={p.default_model}>
              <StatusMark shape={p.key_configured ? "ok" : "idle"} />{p.provider} {p.key_configured ? "키 있음" : "키 없음"}
            </span>
          ))}
        </span>
      </div>
      <div className="grid gap-4 xl:grid-cols-3">
        <BudgetGauge pct={bg.daily_budget_used_pct} today={bg.today_shared_cost_usd} limit={bg.daily_cost_limit_usd}
          remaining={bg.remaining_daily_budget_usd} blocked={bg.is_blocked} />
        <Panel title="개인 구독 분담률" icon={<Sparkles className="h-[18px] w-[18px] text-personal" aria-hidden />} className="xl:col-span-1">
          <div className="flex items-center gap-4 px-5 py-4">
            <div className="relative h-[8.5rem] w-[8.5rem] shrink-0">
              {shared + personal > 0 ? (
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart accessibilityLayer={false}>
                    <Pie data={donut} dataKey="value" innerRadius="70%" outerRadius="100%" stroke="var(--surface-1)" strokeWidth={3}
                      startAngle={90} endAngle={-270} animationDuration={650}>
                      {donut.map((d) => <Cell key={d.name} fill={d.color} />)}
                    </Pie>
                    <Tooltip content={<GlassTip fmt={(v: number) => `${tok(v)} 토큰`} />} />
                  </PieChart>
                </ResponsiveContainer>
              ) : <div className="h-full w-full rounded-full border-[10px] border-ink-800" />}
              <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
                <span className="metric text-2xl">{data.period_personal_offload.token_offload_ratio_pct}%</span>
                <span className="text-xs text-fg-muted">개인 구독</span>
              </div>
            </div>
            <dl className="min-w-0 space-y-2 text-sm">
              <div><dt className="flex items-center gap-1.5 text-fg-muted"><i className="h-2.5 w-2.5 rounded-md" style={{ background: TEAL }} />공용 API</dt>
                <dd className="num font-semibold text-zinc-100">{tok(shared)} 토큰 · {fmtUsd(data.period_shared.cost_usd)}</dd></div>
              <div><dt className="flex items-center gap-1.5 text-fg-muted"><i className="h-2.5 w-2.5 rounded-md" style={{ background: PERSONAL }} />개인 구독</dt>
                <dd className="num font-semibold text-zinc-100">{tok(personal)} 토큰 · {data.period_personal_offload.calls}회</dd></div>
            </dl>
          </div>
          <p className="border-t border-white/[0.06] px-5 py-2.5 text-xs text-fg-muted">개인 구독으로 처리한 몫만큼 공용 API 비용이 줄어듭니다. 기간 {data.days}일.</p>
        </Panel>
        <Stat label="오늘 공용 API 호출" value={data.today_shared.calls.toLocaleString()} icon={<Activity className="h-4 w-4" />}
          sub={`입력 ${tok(data.today_shared.input_tokens)} · 출력 ${tok(data.today_shared.output_tokens)} 토큰 · ${fmtUsd(data.today_shared.cost_usd)}`} />
      </div>

      <Panel title="일자별 비용 · 공용 vs 개인 구독" icon={<Activity className="h-[18px] w-[18px] text-brand" aria-hidden />}
        right={<span className="flex gap-3 text-xs text-fg-muted">
          <span className="flex items-center gap-1.5"><i className="h-2.5 w-2.5 rounded-md" style={{ background: TEAL }} />공용 API 비용</span>
          <span className="flex items-center gap-1.5"><i className="h-2.5 w-2.5 rounded-md" style={{ background: PERSONAL }} />개인 구독 환산 비용</span>
        </span>}>
        {series.length === 0 ? <p className="px-5 py-8 text-center text-sm text-fg-muted">이 기간에 기록된 호출이 없습니다.</p> : (
          <div className="h-64 px-2 py-4">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={series} margin={{ left: 8, right: 28, top: 8 }} accessibilityLayer={false}>
                <defs>
                  <linearGradient id="g-shared" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor={TEAL} stopOpacity={0.45} /><stop offset="100%" stopColor={TEAL} stopOpacity={0} /></linearGradient>
                  <linearGradient id="g-personal" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor={PERSONAL} stopOpacity={0.35} /><stop offset="100%" stopColor={PERSONAL} stopOpacity={0} /></linearGradient>
                </defs>
                <CartesianGrid stroke={GRID} vertical={false} />
                <XAxis dataKey="day" tick={TICK} tickLine={false} axisLine={{ stroke: GRID }} minTickGap={16} />
                <YAxis tick={TICK} tickLine={false} axisLine={false} width={56} tickFormatter={(v) => `$${v}`} />
                <Tooltip content={<GlassTip fmt={fmtUsd} />} cursor={{ stroke: "#343c50" }} />
                <Area type="monotone" dataKey="shared_cost_usd" name="공용 API" stroke={TEAL} strokeWidth={2} fill="url(#g-shared)" animationDuration={650} />
                <Area type="monotone" dataKey="personal_cost_usd" name="개인 구독" stroke={PERSONAL} strokeWidth={2} fill="url(#g-personal)" animationDuration={650} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        )}
      </Panel>

      <div className="grid gap-4 xl:grid-cols-3">
        {([["제공사별", rank(data.by_provider, "provider", (v) => v)], ["에이전트별", rank(data.by_agent, "agent_id", agentName)],
          ["과제별", rank(data.by_project, "project_id", projName)]] as [string, { name: string; cost: number; tokens: number }[]][]).map(([t, rows]) => (
          <Panel key={t} title={`${t} 공용 API 비용`}>
            {rows.length === 0 ? <p className="px-5 py-6 text-sm text-fg-muted">기록 없음</p> : (
              <ol className="space-y-2.5 px-5 py-4">
                {rows.map((r) => {
                  const max = Math.max(...rows.map((x) => x.cost), 1e-9);
                  return (
                    <li key={r.name}>
                      <div className="flex items-baseline gap-2 text-sm"><span className="min-w-0 flex-1 truncate text-zinc-200">{r.name}</span>
                        <span className="num font-mono text-zinc-100">{fmtUsd(r.cost)}</span></div>
                      <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-ink-800">
                        <i className="block h-full rounded-full bg-gradient-to-r from-brand to-brand-bright transition-[width] duration-fill ease-out" style={{ width: `${(r.cost / max) * 100}%` }} />
                      </div>
                      <div className="num mt-0.5 text-xs text-fg-subtle">{tok(r.tokens)} 토큰</div>
                    </li>
                  );
                })}
              </ol>
            )}
          </Panel>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- ③ 로컬 DB · 멀티모달 자산 · 벤치마크
const ASSETS: { key: string; label: string; icon: typeof FileText }[] = [
  { key: "pdf_docs", label: "PDF 문서", icon: BookOpen },
  { key: "pptx_decks", label: "PPT 보고서", icon: Presentation },
  { key: "raster_images", label: "그림 (PNG · JPG)", icon: FileImage },
  { key: "schematics_svg", label: "회로도 (SVG)", icon: CircuitBoard },
  { key: "simulators_html", label: "웹 시뮬레이터", icon: MonitorPlay },
  { key: "excel_workbooks", label: "엑셀 시트", icon: FileSpreadsheet },
  { key: "memory_markdown", label: "Slack 기억 (MD)", icon: MessageSquare },
  { key: "artifact_reports", label: "에이전트 보고서", icon: FileText },
  { key: "csv_lab_logs", label: "계측 CSV", icon: Activity },
];
const STORE_COLORS = ["#01B2BA", "#A78BFA", "#F59E0B", "#73B956"];

function ConfirmRun({ label, running, onRun, icon }: { label: string; running: boolean; onRun: () => void; icon: ReactNode }) {
  const [ask, setAsk] = useState(false);
  useEffect(() => { if (!ask) return; const t = window.setTimeout(() => setAsk(false), 5000); return () => window.clearTimeout(t); }, [ask]);
  return ask ? (
    <button className="btn-primary" disabled={running} onClick={() => { setAsk(false); onRun(); }}>한 번 더 누르면 실행</button>
  ) : (
    <button className="btn-ghost" disabled={running} onClick={() => setAsk(true)}>
      {running ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : icon}{running ? "실행 중…" : label}</button>
  );
}

function DataTab({ toast, canRun }: { toast: Toast; canRun: boolean }) {
  const { data, err, load } = useLoad(() => api.monitorOverview(30), []);
  const [running, setRunning] = useState("");
  const run = async (k: string, fn: () => Promise<any>, msg: (r: any) => string) => {
    setRunning(k);
    try { const r = await fn(); toast(msg(r), "ok"); load(); } catch (e: any) { toast(e.message, "err"); } finally { setRunning(""); }
  };
  if (!data) return <Loading err={err} retry={load} what="로컬 DB · 자산 현황" />;
  const st = data.storage;
  const parts = [
    { name: "blackboard.db (SQLite)", v: st.sqlite_bytes }, { name: "벡터 저장소 (Qdrant)", v: st.qdrant_bytes },
    { name: "지식창고 원문", v: st.knowledge_base_bytes }, { name: "작업 공간 (workspace)", v: st.workspace_bytes },
  ];
  const total = Math.max(1, st.total_managed_bytes);
  const kp = data.knowledge_pipeline;
  const hist = [...data.benchmark.history].reverse().map((b) => ({ t: (b.timestamp || "").slice(5, 10), score: b.total_score, v: b.engine_version }));
  const latest = data.benchmark.latest;
  const tables = Object.entries(st.table_counts);
  return (
    <div className="space-y-5">
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <Panel title="로컬 저장소 용량" icon={<HardDrive className="h-[18px] w-[18px] text-brand" aria-hidden />}
          right={<span className="num font-mono text-zinc-100">{bytes(st.total_managed_bytes)}</span>}>
          <div className="px-5 py-4">
            <div className="flex h-4 overflow-hidden rounded-full bg-ink-800 ring-1 ring-white/[0.06]" role="img"
              aria-label={parts.map((p) => `${p.name} ${bytes(p.v)}`).join(", ")}>
              {parts.map((p, i) => p.v > 0 && <i key={p.name} className="block h-full border-r-2 border-ink-850 last:border-r-0 transition-[width] duration-fill ease-out"
                style={{ width: `${(p.v / total) * 100}%`, background: STORE_COLORS[i], minWidth: 4 }} />)}
            </div>
            <ul className="mt-3 grid gap-x-6 gap-y-1.5 sm:grid-cols-2">
              {parts.map((p, i) => (
                <li key={p.name} className="flex items-center gap-2 text-sm">
                  <i className="h-2.5 w-2.5 shrink-0 rounded-md" style={{ background: STORE_COLORS[i] }} />
                  <span className="min-w-0 flex-1 truncate text-zinc-300">{p.name}</span><span className="num font-mono text-zinc-100">{bytes(p.v)}</span>
                </li>
              ))}
            </ul>
          </div>
          <div className="grid grid-cols-2 gap-2 border-t border-white/[0.06] p-4 sm:grid-cols-3 lg:grid-cols-4">
            {tables.map(([k, v]) => (
              <div key={k} className="rounded-lg border border-white/[0.06] bg-white/[0.02] px-3 py-2">
                <div className="truncate text-xs text-fg-subtle" title={k}>{TABLE_LABEL[k] ?? k}</div>
                <div className="metric text-lg">{v.toLocaleString()}</div>
              </div>
            ))}
          </div>
        </Panel>
        <Panel title="지식 파이프라인" icon={<Network className="h-[18px] w-[18px] text-brand" aria-hidden />}>
          <dl className="grid grid-cols-2 gap-3 p-4">
            {[["적재 문서", kp.total_documents, `활성 ${kp.active_documents} · 격리 ${kp.quarantined_documents}`], ["청크", kp.total_chunks, "검색 단위"],
              ["검색 인용", kp.total_search_hits, "누적 히트"], ["공학 온톨로지", kp.ontology_entities, `관계 ${kp.ontology_relations}`]].map(([l, v, s]) => (
              <div key={String(l)} className="tile">
                <dt className="text-xs text-fg-muted">{l}</dt><dd className="metric text-2xl">{Number(v).toLocaleString()}</dd>
                <dd className="text-xs text-fg-subtle">{s}</dd>
              </div>
            ))}
          </dl>
          <div className="border-t border-white/[0.06] px-5 py-3 text-xs text-fg-muted">
            실행 중 파이프라인 <span className="num text-zinc-200">{data.pipeline_health.active_runs}</span>건 · 버전 Platform {data.versions.platform} · Engine {data.versions.engine} · Connect {data.versions.connect}
          </div>
        </Panel>
      </div>

      <Panel title="멀티모달 자산" icon={<Boxes className="h-[18px] w-[18px] text-brand" aria-hidden />}
        right={<span className="num font-mono text-zinc-100">{bytes(data.multimodal_assets.total_bytes)}</span>}>
        <ul className="grid grid-cols-2 gap-3 p-4 sm:grid-cols-3 xl:grid-cols-5">
          {ASSETS.map(({ key, label, icon: Icon }) => {
            const n = data.multimodal_assets.counts[key] ?? 0;
            return (
              <li key={key} className="tile flex items-center gap-3">
                <span className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-lg ring-1 ${n ? "bg-brand/10 ring-brand/30" : "bg-white/[0.03] ring-white/[0.06]"}`}>
                  <Icon className={`h-5 w-5 ${n ? "text-emerald-300" : "text-zinc-500"}`} aria-hidden /></span>
                <div className="min-w-0"><div className="truncate text-xs text-fg-muted">{label}</div><div className="metric text-xl">{n.toLocaleString()}</div></div>
              </li>
            );
          })}
          <li className="tile flex items-center gap-3">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-white/[0.03] ring-1 ring-white/[0.06]"><Network className="h-5 w-5 text-zinc-400" aria-hidden /></span>
            <div className="min-w-0"><div className="truncate text-xs text-fg-muted">온톨로지 엔티티 · 관계</div><div className="metric text-xl">{kp.ontology_entities} · {kp.ontology_relations}</div></div>
          </li>
        </ul>
      </Panel>

      <Panel title="AX Engine 벤치마크" icon={<Database className="h-[18px] w-[18px] text-brand" aria-hidden />}
        right={canRun ? <>
          <ConfirmRun label="지금 벤치마크 실행" running={running === "bench"} icon={<Play className="h-4 w-4" aria-hidden />}
            onRun={() => run("bench", api.benchmarkRun, (r) => `벤치마크 ${r.total_score}/${r.max_score}점`)} />
          <ConfirmRun label="재귀 개선 사이클" running={running === "rec"} icon={<RefreshCcw className="h-4 w-4" aria-hidden />}
            onRun={() => run("rec", api.recursiveImprove, (r) => `규칙 ${r.promoted_rules_count}건 승격`)} />
        </> : <span className="text-xs text-fg-muted">실행은 기준 관리 권한이 필요합니다</span>}>
        <div className="grid gap-4 p-4 lg:grid-cols-[14rem_minmax(0,1fr)]">
          <div className="tile">
            <div className="text-xs text-fg-muted">최근 점수 (100점 만점, 목표 80)</div>
            <div className={`metric mt-1 text-t6-kpi ${latest ? (latest.total_score >= 80 ? "text-white" : "text-warn") : "text-fg-subtle"}`}>{latest ? latest.total_score : "–"}</div>
            <div className="text-xs text-fg-subtle">{latest ? `Engine ${latest.engine_version} · ${fmtAgo(latest.timestamp)}${latest.mock_llm ? " · 모의 LLM" : ""}` : "측정 기록이 없습니다"}</div>
          </div>
          {hist.length < 2 ? <p className="self-center text-sm text-fg-muted">두 번 이상 측정하면 점수 추이를 선으로 그립니다.</p> : (
            <div className="h-44">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={hist} margin={{ left: 0, right: 28, top: 8 }} accessibilityLayer={false}>
                  <CartesianGrid stroke={GRID} vertical={false} />
                  <XAxis dataKey="t" tick={TICK} tickLine={false} axisLine={{ stroke: GRID }} />
                  <YAxis domain={[0, 100]} ticks={[0, 40, 80, 100]} tick={TICK} tickLine={false} axisLine={false} width={36} />
                  <Tooltip content={<GlassTip fmt={(v: number) => `${v}점`} />} />
                  <Line dataKey="score" name="점수" stroke={TEAL} strokeWidth={2.5} dot={{ r: 3, fill: TEAL }} animationDuration={650} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </Panel>
    </div>
  );
}

// ---------------------------------------------------------------- ④ 저활용 영역 자동 진단
const JUMPS: Record<string, { label: string; to: Tab | AdminJump | "bench" | "rec" }> = {
  "/api/admin/monitor/users": { label: "계정 · 접속 보기", to: "users" },
  "/api/admin/monitor/api-usage": { label: "공용 API 비용 보기", to: "usage" },
  "/api/admin/users": { label: "팀원 · 권한 설정 열기", to: "access" },
  "/api/admin/rag/stats": { label: "RAG DB 맵 열기", to: "rag" },
  "/api/admin/benchmark/run": { label: "벤치마크 실행", to: "bench" },
  "/api/admin/benchmark/history": { label: "벤치마크 추이 보기", to: "data" },
  "/api/admin/recursive-improve": { label: "재귀 개선 사이클 실행", to: "rec" },
};

function Score({ label, pct, on }: { label: string; pct?: number; on?: boolean }) {
  const v = pct ?? (on ? 100 : 0);
  const tone = v >= 70 ? TEAL : v >= 40 ? "#F59E0B" : "#E94F45";
  const r = 26; const c = 2 * Math.PI * r;
  return (
    <SpotlightCard className="flex items-center gap-3 px-4 py-3.5">
      <svg viewBox="0 0 64 64" className="h-14 w-14 shrink-0 -rotate-90" aria-hidden>
        <circle cx="32" cy="32" r={r} fill="none" stroke="#1D2438" strokeWidth="7" />
        <circle cx="32" cy="32" r={r} fill="none" stroke={tone} strokeWidth="7" strokeLinecap="round" strokeDasharray={c}
          strokeDashoffset={c * (1 - v / 100)} style={{ transition: "stroke-dashoffset 650ms cubic-bezier(0.16,1,0.3,1)" }} />
      </svg>
      <div className="min-w-0">
        <div className="text-xs text-fg-muted">{label}</div>
        <div className="metric text-2xl">{pct === undefined ? (on ? "활성" : "비어 있음") : `${pct}%`}</div>
      </div>
    </SpotlightCard>
  );
}

function UnderTab({ toast, go, setTab, canRun }: { toast: Toast; go: (j: AdminJump) => void; setTab: (t: Tab) => void; canRun: boolean }) {
  const { data, err, load } = useLoad(() => api.monitorUnderutilized(30), []);
  const [running, setRunning] = useState("");
  if (!data) return <Loading err={err} retry={load} what="저활용 진단" />;
  const sb = data.utilization_scoreboard;
  const fire = async (to: string) => {
    if (to === "bench" || to === "rec") {
      setRunning(to);
      try {
        const r: any = to === "bench" ? await api.benchmarkRun() : await api.recursiveImprove();
        toast(to === "bench" ? `벤치마크 ${r.total_score}/${r.max_score}점` : `규칙 ${r.promoted_rules_count}건 승격`, "ok"); load();
      } catch (e: any) { toast(e.message, "err"); } finally { setRunning(""); }
    } else if (to === "access" || to === "rag" || to === "cost") go(to);
    else setTab(to as Tab);
  };
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3.5 lg:grid-cols-3 xl:grid-cols-5">
        <Score label="에이전트 활용" pct={sb.agent_coverage_pct} />
        <Score label="RAG 인용 문서" pct={sb.rag_hit_coverage_pct} />
        <Score label="그래픽 스튜디오 비율" pct={sb.studio_visual_ratio_pct} />
        <Score label="공학 온톨로지" on={sb.ontology_populated} />
        <Score label="활동 팀원" pct={sb.active_member_ratio_pct} />
      </div>
      <Panel title="진단 결과 · 패치 권고" icon={<AlertTriangle className="h-[18px] w-[18px] text-warn" aria-hidden />}
        right={<span className="flex gap-1.5">
          <span className="chip num text-rose-300">긴급 {data.finding_counts.high}</span>
          <span className="chip num text-amber-300">주의 {data.finding_counts.medium}</span>
          <span className="text-xs text-fg-muted">최근 {data.days}일</span>
        </span>}>
        {data.recommendations.length === 0 ? (
          <p className="flex items-center gap-2 px-5 py-6 text-sm text-zinc-300"><StatusMark shape="ok" className="text-ok" />사각지대가 없습니다.</p>
        ) : (
          <ul className="grid gap-3 p-4 lg:grid-cols-2">
            {data.recommendations.map((f) => {
              const high = f.priority === "HIGH";
              const j = JUMPS[f.auto_action];
              const isRun = j && (j.to === "bench" || j.to === "rec");
              return (
                <li key={f.id} className={`relative overflow-hidden rounded-xl border bg-ink-800/50 p-4 ${high ? "border-danger/35" : "border-warn/30"}`}>
                  <span aria-hidden className={`absolute inset-y-0 left-0 w-[3px] ${high ? "bg-danger" : "bg-warn"}`} />
                  <div className="flex items-start gap-2">
                    <span className={`shrink-0 rounded-full px-2 py-0.5 text-xs font-bold ${high ? "bg-danger/15 text-rose-300" : "bg-warn/15 text-amber-300"}`}>{high ? "긴급" : "주의"}</span>
                    <h4 className="t-card min-w-0 flex-1">{f.title}</h4>
                  </div>
                  <dl className="mt-2 space-y-1.5 text-sm">
                    <div><dt className="eyebrow inline">지표 </dt><dd className="inline text-zinc-200">{f.metric}</dd></div>
                    <div><dt className="eyebrow inline">근거 </dt><dd className="inline break-words text-zinc-300">{f.evidence}</dd></div>
                    <div className="rounded-lg bg-white/[0.03] px-3 py-2"><dt className="eyebrow">권고</dt><dd className="mt-0.5 text-zinc-200">{f.recommended_patch}</dd></div>
                  </dl>
                  {j && (!isRun || canRun) && (
                    <button className="btn-ghost mt-3" disabled={running === j.to} onClick={() => fire(j.to)}>
                      {running === j.to ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : isRun ? <Play className="h-4 w-4" aria-hidden /> : null}
                      {j.label}</button>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </Panel>
    </div>
  );
}

export default function AdminMonitor({ projects, toast, go }: { projects: Project[]; toast: Toast; go: (j: AdminJump) => void }) {
  const { can } = useAuth();
  const [tab, setTab] = useState<Tab>("users");
  const items: { id: Tab; label: ReactNode }[] = [
    { id: "users", label: <><Users className="h-4 w-4" aria-hidden />계정 · 접속</> },
    { id: "usage", label: <><Gauge className="h-4 w-4" aria-hidden />공용 API 비용</> },
    { id: "data", label: <><Database className="h-4 w-4" aria-hidden />로컬 DB · 자산</> },
    { id: "under", label: <><AlertTriangle className="h-4 w-4" aria-hidden />저활용 진단</> },
  ];
  return (
    <div className="space-y-5">
      <div className="relative overflow-hidden rounded-2xl border border-white/[0.07] px-5 py-4" style={{ backgroundImage: "var(--grad-surface-hero)" }}>
        <div className="relative flex flex-wrap items-center gap-3">
          <div>
            <div className="eyebrow">Engine 2.6 관제</div>
            <h2 className="t-section">시스템 관제 센터</h2>
          </div>
          <SegTabs className="ml-auto" label="시스템 관제 보기" value={tab} onChange={setTab} items={items} />
        </div>
      </div>
      {tab === "users" && <UsersTab toast={toast} />}
      {tab === "usage" && <UsageTab projects={projects} />}
      {tab === "data" && <DataTab toast={toast} canRun={can("manage_rules")} />}
      {tab === "under" && <UnderTab toast={toast} go={go} setTab={setTab} canRun={can("manage_rules")} />}
    </div>
  );
}

// Platform 4.30.0 · 관리자 「시스템 관제」 (Engine 2.6 관제 API 4종, ADR 050)
//  ① 계정 · 접속   GET /api/admin/monitor/users  · POST /api/admin/users/{email}/designate-admin · 승인(approve) · 가입 승인제(approval)
//  ② 공용 API 비용 GET /api/admin/monitor/api-usage — 오늘 예산 · 개인 구독이 맡은 몫 · 일자별 추이 · 어디에 썼나
//  ③ 로컬 DB · 자산 GET /api/admin/monitor/overview — 저장소 · 산출물 파일과 DB 기록 · 지식 파이프라인 · 벤치마크
//  ④ 저활용 진단  GET /api/admin/monitor/underutilized — 활용률 자 하나 · 권고 줄
//  서버 응답을 그대로 그리며 계산은 표시용(비율 · 정렬)만 한다. 견주는 그림은 가로 막대뿐이고(Gauges.tsx) 숫자에는 색을 넣지 않는다:
//  살펴야 할 때만 뒤따르는 말에 상태 색이 붙는다. 공용 API = 청록, 개인 구독 = 파랑은 계열을 가르는 색이다.
import { useCallback, useEffect, useMemo, useState, type CSSProperties, type ReactNode } from "react";
import { Area, AreaChart, CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Loader2, Play } from "lucide-react";
import { IconCircuit, IconImage, IconKnowledge, IconMeeting, IconNext, IconRefresh, IconReport, IconRisk, IconSheet, IconSimulator, IconSlides, IconStorage, IconTeam, IconTest, IconUsage } from "./icons/AxIcons";
import { OFFICE_AGENTS, officeAgentOf } from "./office/agents";
import { api, fmtAgo, fmtClock, fmtDay, fmtUsd, type MonitorUser, type Project } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { useArmed } from "../hooks/useArmed";
import ActionButton from "./ActionButton";
import ChartTip from "./ChartTip";
import { ChartTable } from "./ChartTable";
import { Bars, Gauge, Ledger, Scale, Split, type BarItem } from "./Gauges";
import { Disclosure } from "./motion";
import { SegChoice, SegTabs } from "./SegTabs";
import StatStrip from "./StatStrip";
import { Card, Dots, Empty, Word } from "./ui";

type Tab = "users" | "usage" | "data" | "under";
export type AdminJump = "access" | "rag" | "cost" | "inbox";
type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

const TABLE_LABEL: Record<string, string> = {
  projects: "과제", artifacts: "산출물", runs: "실행", execution_events: "실행 이벤트", learned_rules: "학습 규칙",
  users: "계정", team_activity_log: "팀 활동", milestones_and_meetings: "일정 · 회의", rag_catalog: "지식창고 문서",
  engineering_entities: "온톨로지 항목", engineering_relations: "온톨로지 관계", user_access_sessions: "접속 세션",
};
export const PROVIDER_LABEL: Record<string, string> = { claude: "Claude", anthropic: "Claude", gemini: "Gemini", google: "Gemini", openai: "OpenAI" };
const providerName = (id: string) => PROVIDER_LABEL[id.toLowerCase()] ?? id;
function agentName(id: string): string {
  if (id === "quick_ask") return "코파일럿 즉답";
  const o = officeAgentOf(id);
  const a = OFFICE_AGENTS.find((x) => x.id === o);
  return a ? (o === id ? a.label : `${a.label} · ${id}`) : id || "기타";
}

// 4.12.3: 차트 색은 테마 변수(design-tokens.css --chart-*). 눈금은 Pretendard + tabular-nums(9.12)
const TEAL = "var(--chart-team)";
const PERSONAL = "var(--chart-personal)";
const STORE_COLORS = ["var(--chart-4cat-1)", "var(--chart-4cat-2)", "var(--chart-4cat-3)", "var(--chart-4cat-4)"];
const GRID = "var(--chart-grid)";
const RING = "rgb(var(--c-surface))";
const TICK = { fill: "var(--chart-tick)", fontSize: 13, fontVariantNumeric: "tabular-nums" };
const bytes = (n: number) => (n >= 1073741824 ? `${(n / 1073741824).toFixed(2)} GB` : n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB`
  : n >= 1024 ? `${Math.round(n / 1024)} KB` : `${n} B`);
const tok = (n: number) => (n >= 1e6 ? `${(n / 1e6).toFixed(2)}M` : n >= 1e3 ? `${(n / 1e3).toFixed(1)}K` : String(n));

/** 불러오는 중 · 실패(다시 시도) */
function Loading({ err, retry, what }: { err: string; retry: () => void; what: string }) {
  return (
    <Card>
      {err
        ? <Empty art="offline" compact title={`${what}을 읽지 못했습니다`} action={<button className="btn-ghost" onClick={retry}><IconRefresh className="h-4 w-4" />다시 시도</button>}>{err}</Empty>
        : <p className="flex items-center gap-2 px-5 py-6 text-sm text-fg-muted" role="status"><Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" aria-hidden />{what}을 불러오는 중입니다.</p>}
    </Card>
  );
}

function useLoad<T>(fn: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [err, setErr] = useState("");
  const [at, setAt] = useState<Date | null>(null);
  /** 다시 불러온 결과를 돌려준다(새로 고침 단추가 끝남을 보여 줄지 정한다) */
  const load = useCallback((): Promise<boolean> => fn().then((d) => { setData(d); setErr(""); setAt(new Date()); return true; })
    .catch((e) => { setErr(e.message || "오류"); return false; }), deps); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { void load(); }, [load]);
  return { data, err, load, at };
}

// 4.15.0 10.10 telemetry 「Date updates」: 차트 오른쪽 위 마지막 갱신 시각
function Updated({ at }: { at: Date | null }) {
  return at ? <span className="num text-xs font-normal text-fg-subtle">마지막 갱신 {fmtClock(at)}</span> : null;
}

const CellHead = ({ children, right }: { children: ReactNode; right?: ReactNode }) => <h4 className="cell-h">{children}{right && <span>{right}</span>}</h4>;

/** 비용이 드는 실행: 같은 단추를 4초 안에 한 번 더 눌러야 시작한다 */
function RunButton({ armed, running, onClick, children }: { armed: boolean; running: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button className="btn-ghost" disabled={running} onClick={onClick}>
      {running ? <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" aria-hidden /> : <Play className="h-4 w-4" aria-hidden />}
      {running ? "실행 중" : armed ? "한 번 더 누르면 실행" : children}
    </button>
  );
}

type RunKey = "bench" | "rec";
function useEngineRuns(toast: Toast, after: () => unknown) {
  const { armed, twice } = useArmed<RunKey>();
  const [running, setRunning] = useState<RunKey | "">("");
  const start = (k: RunKey) => twice(k, async () => {
    setRunning(k);
    try {
      if (k === "bench") { const r: any = await api.benchmarkRun(); toast(`벤치마크 ${r.total_score}/${r.max_score}점`, "ok"); }
      else { const r: any = await api.recursiveImprove(); toast(`규칙 ${r.promoted_rules_count}건을 기준으로 올렸습니다.`, "ok"); }
      void after();
    } catch (e: any) { toast(e.message, "err"); } finally { setRunning(""); }
  });
  return { armed, running, start };
}

// ---------------------------------------------------------------- ① 계정 · 가입 승인제 · 지금 접속
/** 차례: 승인을 기다리는 사람 → 지금 접속 중 → 최근에 접속한 순 */
const rowOrder = (u: MonitorUser) => (u.account_status === "pending" ? 0 : u.online_now ? 1 : 2);

function Presence({ u }: { u: MonitorUser }) {
  if (u.account_status === "pending") return <Word tone="danger" shape="stop">승인 대기</Word>;
  if (u.account_status === "suspended" || u.account_status === "rejected") return <Word shape="idle">{u.account_status === "suspended" ? "정지" : "거절"}</Word>;
  if (u.online_now) return <Word tone="accent" shape="ok">지금 접속 중</Word>;
  return <span className="num text-fg">{u.last_web_seen_at ? fmtAgo(u.last_web_seen_at) : <span className="text-fg-subtle">접속 기록 없음</span>}</span>;
}

function UsersTab({ toast }: { toast: Toast }) {
  const { me } = useAuth();
  const { data, err, load } = useLoad(() => api.monitorUsers(), []);
  const [busy, setBusy] = useState("");
  const act = async (key: string, fn: () => Promise<unknown>, ok: string) => {
    setBusy(key);
    try { await fn(); toast(ok, "ok"); void load(); } catch (e: any) { toast(e.message, "err"); } finally { setBusy(""); }
  };
  if (!data) return <Loading err={err} retry={load} what="접속 현황" />;
  const s = data.summary;
  const pol = data.access_policy;
  const rows = [...data.users].sort((a, b) => rowOrder(a) - rowOrder(b) || (b.last_web_seen_at || "").localeCompare(a.last_web_seen_at || ""));
  return (
    <Card title="팀원별 접속 · 기기" right={<>
      <label className="flex cursor-pointer items-center gap-2 text-sm font-normal text-fg-secondary">가입 승인제
        <button role="switch" aria-checked={pol.approval_required} aria-label="가입 승인제" disabled={busy === "policy"} className="switch"
          onClick={() => act("policy", () => api.setApproval(!pol.approval_required), pol.approval_required ? "가입 승인제를 껐습니다. 새 가입은 바로 활성이 됩니다." : "가입 승인제를 켰습니다. 새 가입은 승인한 뒤 사용할 수 있습니다.")}>
          <span className="switch-thumb" aria-hidden />
        </button>
      </label>
      <ActionButton icon={<IconRefresh className="h-4 w-4" />} done="갱신됨" onAction={load}>새로 고침</ActionButton>
    </>}>
      <StatStrip band label="계정과 접속" items={[
        { key: "now", label: "지금 접속 중", value: s.online_now, unit: "명", note: `전체 ${s.total_accounts}명`, title: `웹 ${s.web_online}명 · Connect PC ${s.connect_pc_online}대` },
        { key: "wait", label: "가입 승인 대기", value: s.pending_approvals, unit: "명", note: s.pending_approvals ? "승인 필요" : undefined, tone: "danger" },
        { key: "admin", label: "관리자", value: s.admins_count, unit: "명", note: pol.lead_emails_env.length ? `고정 ${pol.lead_emails_env.length}명` : undefined, title: pol.lead_emails_env.length ? ".env LEAD_EMAILS 에 적은 사람은 화면에서 해제할 수 없습니다" : undefined },
        { key: "phone", label: "휴대폰으로 접속한 팀원", value: s.mobile_registered_users, unit: "명" },
      ]} />
      {rows.length === 0 ? <Empty art="team">등록된 계정이 없습니다.</Empty> : (
        <div className="m-table-wrap border-t border-line">
          <table className="m-cards m-people w-full table-fixed text-sm">
            <colgroup><col style={{ width: "29%" }} /><col style={{ width: "21%" }} /><col style={{ width: "25%" }} /><col style={{ width: "11%" }} /><col style={{ width: "14%" }} /></colgroup>
            <thead className="thead-band"><tr className="border-b border-line">
              <th scope="col" className="th !pl-5">팀원</th><th scope="col" className="th">접속 · 기기</th><th scope="col" className="th">Slack 최근 7일</th>
              <th scope="col" className="th">개인 AI</th><th scope="col" className="th !pr-5"><span className="sr-only">관리</span></th>
            </tr></thead>
            <tbody className="divide-y divide-line">
              {rows.map((u) => {
                const self = me?.email === u.email;
                const kinds = new Set(u.registered_devices);
                const devices = [kinds.has("desktop") && "PC", kinds.has("mobile") && "휴대폰", u.connect_pc_count > 0 && `Connect ${u.connect_pc_count}대`].filter(Boolean) as string[];
                return (
                  <tr key={u.email} className="hover-row">
                    <td className="py-3 pl-5 pr-3">
                      <div className="flex items-center gap-2.5">
                        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-surface-subtle text-xs font-bold text-fg ring-1 ring-line" aria-hidden>{(u.display_name || u.email).slice(0, 1)}</span>
                        <div className="min-w-0">
                          <div className="flex items-center gap-2 font-semibold text-fg-strong"><span className="truncate">{u.display_name || u.email}</span>{u.is_designated_admin && <Word tone="lead">관리자</Word>}</div>
                          <div className="truncate text-xs text-fg-subtle" title={u.email}>{u.email}</div>
                        </div>
                      </div>
                    </td>
                    <td className="px-3 py-3" data-label="접속 · 기기" title={u.web_total_hits > 0 ? `지금까지 요청 ${u.web_total_hits.toLocaleString()}회` : undefined}>
                      <Presence u={u} />
                      {devices.length > 0 && <div className="text-xs text-fg-muted"><Dots items={devices} /></div>}
                    </td>
                    <td className="px-3 py-3" data-label="Slack 최근 7일">
                      {u.slack_7d_count > 0
                        ? <><Dots items={[<span className="num text-fg">{u.slack_7d_count}건</span>, u.last_slack_seen_at && <span className="num text-fg-muted">{fmtAgo(u.last_slack_seen_at)}</span>]} />
                          {u.last_slack_summary && <div className="line-clamp-1 text-xs text-fg-muted" title={u.last_slack_summary}>{u.last_slack_summary}</div>}</>
                        : <span className="text-fg-subtle">없음</span>}
                    </td>
                    <td className="px-3 py-3" data-label="개인 AI">{u.ai_subscription_label ? <span className="text-fg-secondary">{u.ai_subscription_label}</span> : <span className="text-fg-subtle">연결 전</span>}</td>
                    <td className="py-3 pl-3 pr-5 md:text-right">
                      {u.account_status === "pending" ? (
                        <button className="btn-primary" disabled={busy === u.email + "a"} onClick={() => act(u.email + "a", () => api.approveSignup(u.email), `${u.display_name || u.email}님을 승인했습니다.`)}>승인</button>
                      ) : self && u.is_designated_admin ? <span className="text-xs text-fg-subtle" title="본인의 관리자 권한은 여기서 해제할 수 없습니다">내 계정</span>
                        : u.email !== "local" && (
                          <button className="btn-quiet" disabled={busy === u.email + "d"}
                            onClick={() => act(u.email + "d", () => api.designateAdmin(u.email, !u.is_designated_admin),
                              u.is_designated_admin ? `${u.display_name}님을 일반 팀원으로 바꿨습니다.` : `${u.display_name}님을 관리자로 지정했습니다.`)}>
                            {u.is_designated_admin ? "관리자 해제" : "관리자 지정"}</button>
                        )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      <div className="space-y-1.5 border-t border-line px-5 py-3 text-sm text-fg-secondary max-md:px-4">
        <Disclosure summary="관리자를 지정하는 3가지 방법">
          <ul className="readable mt-1.5 list-disc space-y-1 pl-5 text-sm text-fg-secondary">
            {pol.how_to_designate_admin.map((h, i) => <li key={i}>{h}</li>)}
          </ul>
        </Disclosure>
        <p className="text-xs text-fg-muted">{pol.persistent_access_note}</p>
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------- ② 공용 API 토큰 · 비용 · 예산
type CostDay = { day: string; shared_cost_usd: number | null; personal_cost_usd: number | null };
/** 앞뒤 날이 모두 비어 선이 생기지 않는 날만 점으로 남긴다 */
const lonePoint = (rows: CostDay[], key: "shared_cost_usd" | "personal_cost_usd", color: string) => (p: any) =>
  rows[p.index]?.[key] != null && rows[p.index - 1]?.[key] == null && rows[p.index + 1]?.[key] == null
    ? <circle key={p.index} cx={p.cx} cy={p.cy} r={3.5} fill={color} stroke={RING} strokeWidth={2} /> : <g key={p.index} />;

function UsageTab({ projects }: { projects: Project[] }) {
  const [days, setDays] = useState("30");
  const { data, err, load, at } = useLoad(() => api.monitorApiUsage(Number(days)), [days]);
  // 「Separate gaps and zero」: 기록이 없는 날은 null 로 두어 선을 끊는다(0으로 그리지 않음)
  const series = useMemo(() => {
    const rows = data?.daily_series ?? [];
    if (!rows.length) return [];
    const byDay = new Map(rows.map((d) => [d.day, d]));
    const first = new Date(rows[0].day + "T00:00:00"), last = new Date(rows[rows.length - 1].day + "T00:00:00");
    const out: CostDay[] = [];
    for (let t = first; t <= last; t = new Date(t.getTime() + 86400000)) {
      const key = `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`;
      const d = byDay.get(key);
      out.push({ day: fmtDay(key), shared_cost_usd: d ? d.shared_cost_usd : null, personal_cost_usd: d ? d.personal_cost_usd : null });
      if (out.length > 400) break;
    }
    return out;
  }, [data]);
  if (!data) return <Loading err={err} retry={load} what="공용 API 사용량" />;
  const bg = data.budget_guard, today = data.today_shared, own = data.period_personal_offload, shared = data.period_shared;
  const limit = bg.daily_cost_limit_usd, used = bg.daily_budget_used_pct;
  const over = bg.is_blocked || used >= 100;
  const projName = (id: string) => projects.find((p) => p.project_id === id)?.project_name ?? (id ? "제목 미정 과제" : "과제에 매이지 않은 일");
  const rank = (rows: any[], key: string, label: (v: string) => string): BarItem[] =>
    [...rows].sort((a, b) => b.cost_usd - a.cost_usd || b.total_tokens - a.total_tokens).slice(0, 6)
      .map((r) => ({ key: String(r[key]), name: label(String(r[key] ?? "")), value: r.cost_usd, text: fmtUsd(r.cost_usd), note: tok(r.total_tokens) }));
  const ranks: [string, BarItem[]][] = [["제공사", rank(data.by_provider, "provider", providerName)], ["에이전트", rank(data.by_agent, "agent_id", agentName)], ["과제", rank(data.by_project, "project_id", projName)]];
  const top = Math.max(0, ...ranks.flatMap(([, rows]) => rows.map((r) => r.value)));
  return (
    <div className="space-y-5">
      <Card title="공용 API와 개인 구독" right={<SegChoice label="기간" size="sm" value={days} onChange={setDays} items={[{ id: "7", label: "7일" }, { id: "30", label: "30일" }, { id: "90", label: "90일" }]} />}>
        <div className="cells">
          <section>
            <CellHead right={over ? <Word tone="danger" shape="stop">차단됨</Word> : limit > 0 && used >= 80 ? <Word tone="warn" shape="warn">한도에 가까움</Word> : undefined}>오늘 공용 API 예산</CellHead>
            {limit > 0 ? <>
              <p className="fig"><b>{used.toFixed(1)}%</b><span className="num">{fmtUsd(limit)} 중 {fmtUsd(bg.today_shared_cost_usd)}</span></p>
              <Gauge label="오늘 공용 API 예산 소진율" value={used} mark={80} markText="80% 주의" start="0" end="100% 차단" tone={over ? "danger" : used >= 80 ? "warn" : undefined} />
            </> : <>
              <p className="fig"><b>{fmtUsd(bg.today_shared_cost_usd)}</b><span>오늘 쓴 비용</span></p>
              <p className="mt-1 text-sm text-fg-muted">하루 한도가 정해져 있지 않습니다. .env 의 DAILY_COST_LIMIT_USD 로 정합니다.</p>
            </>}
            <div className="cell-note"><Dots items={[
              bg.remaining_daily_budget_usd !== null && <span className="num">남은 한도 {fmtUsd(bg.remaining_daily_budget_usd)}</span>,
              <span className="num">호출 {today.calls.toLocaleString()}회</span>, <span className="num">입력 {tok(today.input_tokens)}</span>, <span className="num">출력 {tok(today.output_tokens)} 토큰</span>]} /></div>
          </section>
          <section>
            <CellHead right={`최근 ${data.days}일 토큰`}>개인 구독이 맡은 몫</CellHead>
            <p className="fig"><b>{own.token_offload_ratio_pct}%</b><span className="num">호출 {own.calls.toLocaleString()}회</span></p>
            <div className="mt-2.5"><Split label="토큰을 처리한 곳" parts={[
              { key: "own", name: "개인 구독", value: own.total_tokens, text: tok(own.total_tokens), color: PERSONAL },
              { key: "team", name: "공용 API", value: shared.total_tokens, text: <>{tok(shared.total_tokens)} <span className="font-normal text-fg-muted">{fmtUsd(shared.cost_usd)}</span></>, color: TEAL }]} /></div>
          </section>
        </div>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1 border-t border-line px-5 py-2.5 text-xs text-fg-muted max-md:px-4">
          <span>공용 API 키</span>
          {data.configured_shared_providers.map((p) => <span key={p.provider} title={p.default_model} className="inline-flex items-center gap-1.5">
            <Word tone={p.key_configured ? "accent" : "muted"} shape={p.key_configured ? "ok" : "idle"}>{providerName(p.provider)}</Word>{!p.key_configured && "없음"}</span>)}
          {data.mock_llm && <span className="ml-auto">모의 AI로 실행 중이라 실제 비용은 0입니다</span>}
        </div>
      </Card>

      <Card title="일자별 비용" right={<Updated at={at} />}>
        {series.length === 0 ? <Empty compact>이 기간에 기록된 호출이 없습니다.</Empty> : <>
          <p className="legend px-5 pt-3 max-md:px-4"><span><i className="key" data-line style={{ backgroundColor: TEAL }} aria-hidden />공용 API</span>
            <span><i className="key" data-line style={{ backgroundColor: PERSONAL }} aria-hidden />개인 구독을 API 값으로 환산</span></p>
          <div className="h-60 px-2 pb-3 pt-2">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={series} margin={{ left: 4, right: 20, top: 8 }} accessibilityLayer={false}>
                <CartesianGrid stroke={GRID} vertical={false} />
                <XAxis dataKey="day" tick={TICK} tickLine={false} axisLine={{ stroke: "var(--chart-axis)" }} minTickGap={16} />
                <YAxis tick={TICK} tickLine={false} axisLine={false} width={48} tickFormatter={(v) => `$${v}`} />
                <Tooltip content={<ChartTip fmt={fmtUsd} line />} cursor={{ stroke: "var(--chart-axis)" }} />
                <Area type="linear" dataKey="personal_cost_usd" name="개인 구독 환산" stroke={PERSONAL} strokeWidth={2} fill={PERSONAL} fillOpacity={0.1} connectNulls={false}
                  dot={lonePoint(series, "personal_cost_usd", PERSONAL)} activeDot={{ r: 4.5, stroke: RING, strokeWidth: 2 }} isAnimationActive={false} />
                <Area type="linear" dataKey="shared_cost_usd" name="공용 API" stroke={TEAL} strokeWidth={2} fill={TEAL} fillOpacity={0.1} connectNulls={false}
                  dot={lonePoint(series, "shared_cost_usd", TEAL)} activeDot={{ r: 4.5, stroke: RING, strokeWidth: 2 }} isAnimationActive={false} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
          <ChartTable caption="일자별 비용 (USD)" rows={series}
            cols={[{ key: "day", label: "날짜" }, { key: "shared_cost_usd", label: "공용 API (USD)", fmt: fmtUsd, num: true }, { key: "personal_cost_usd", label: "개인 구독 환산 (USD)", fmt: fmtUsd, num: true }]} />
        </>}
      </Card>

      <Card title="공용 API를 어디에 썼나" right={<span className="num text-sm font-normal text-fg-muted">최근 {data.days}일 합계 <b className="font-semibold text-fg-strong">{fmtUsd(shared.cost_usd)}</b></span>}>
        <div className="cells" style={{ "--col": "15rem" } as CSSProperties}>
          {ranks.map(([name, rows]) => (
            <section key={name}>
              <CellHead right="비용 · 토큰">{name}</CellHead>
              {rows.length === 0 ? <p className="text-sm text-fg-muted">기록이 없습니다.</p> : <Bars label={`${name}별 공용 API 비용`} items={rows} max={top} />}
            </section>
          ))}
        </div>
      </Card>
    </div>
  );
}

// ---------------------------------------------------------------- ③ 로컬 DB · 산출물 파일 · 벤치마크
const ASSETS: { key: string; label: string; icon: typeof IconReport }[] = [
  { key: "raster_images", label: "그림 (PNG · JPG)", icon: IconImage },
  { key: "artifact_reports", label: "에이전트 보고서", icon: IconReport },
  { key: "pdf_docs", label: "PDF 문서", icon: IconKnowledge },
  { key: "excel_workbooks", label: "엑셀 시트", icon: IconSheet },
  { key: "pptx_decks", label: "PPT 보고서", icon: IconSlides },
  { key: "memory_markdown", label: "Slack 기억", icon: IconMeeting },
  { key: "schematics_svg", label: "회로도 (SVG)", icon: IconCircuit },
  { key: "simulators_html", label: "웹 시뮬레이터", icon: IconSimulator },
  { key: "csv_lab_logs", label: "계측 CSV", icon: IconTest },
];
/** 벤치마크 채점 항목과 배점(core/benchmark_harness.py WEIGHTS) */
const BENCH_ITEMS: [key: string, label: string, max: number][] = [
  ["concrete_design", "구체적 설계", 20], ["calc_and_units", "계산 · 단위", 20], ["missing_conditions", "누락 조건 확인", 15], ["feasibility", "실현 가능성", 15],
  ["cross_consistency", "직군 간 일관성", 10], ["source_reliability", "출처 신뢰성", 10], ["deliverable_quality", "산출물 완성도", 10],
];
const BENCH_GOAL = 80;

function DataTab({ toast, canRun }: { toast: Toast; canRun: boolean }) {
  const { data, err, load, at } = useLoad(() => api.monitorOverview(30), []);
  const { armed, running, start } = useEngineRuns(toast, load);
  if (!data) return <Loading err={err} retry={load} what="저장소 현황" />;
  const st = data.storage, kp = data.knowledge_pipeline, mm = data.multimodal_assets, latest = data.benchmark.latest;
  const stores = [["작업 공간 (산출물)", st.workspace_bytes], ["지식창고 원문", st.knowledge_base_bytes], ["벡터 저장소 (Qdrant)", st.qdrant_bytes], ["blackboard.db (SQLite)", st.sqlite_bytes]] as [string, number][];
  const hist = [...data.benchmark.history].reverse().map((b) => ({ t: fmtDay(b.timestamp), score: b.total_score, v: b.engine_version }));
  const scores: Record<string, number> = latest?.scores ?? {};
  const items = BENCH_ITEMS.filter(([k]) => typeof scores[k] === "number");
  return (
    <div className="space-y-5">
      <Card title="로컬 저장소" right={<Updated at={at} />}>
        <div className="px-5 pb-5 pt-4 max-md:px-4">
          <p className="fig"><b>{bytes(st.total_managed_bytes)}</b><span>이 서버 PC에 쌓인 자료</span></p>
          <div className="mt-2.5"><Split label="저장소별 용량" parts={stores.map(([name, n], i) => ({ key: name, name, value: n, text: bytes(n), color: STORE_COLORS[i] }))} /></div>
        </div>
        <div className="cells border-t border-line">
          <section>
            <CellHead right={bytes(mm.total_bytes)}>산출물 파일</CellHead>
            <Ledger label="산출물 파일 수" items={ASSETS.map(({ key, label, icon: Icon }) => ({ key, name: label, value: mm.counts[key] ?? 0, icon: <Icon size={16} aria-hidden /> }))} />
          </section>
          <section>
            <CellHead right="건수">DB 기록</CellHead>
            <Ledger label="DB 표별 기록 수" items={Object.entries(st.table_counts).map(([k, n]) => ({ key: k, name: TABLE_LABEL[k] ?? k, value: n, title: k }))} />
          </section>
        </div>
      </Card>

      <Card title="지식 파이프라인">
        <StatStrip band label="지식 파이프라인" items={[
          { key: "docs", label: "문서", value: kp.total_documents, note: kp.quarantined_documents ? `검색 제외 ${kp.quarantined_documents}` : undefined },
          { key: "chunks", label: "검색 조각", value: kp.total_chunks.toLocaleString() },
          { key: "hits", label: "인용된 횟수", value: kp.total_search_hits.toLocaleString() },
          { key: "onto", label: "공학 온톨로지", value: kp.ontology_entities, note: `관계 ${kp.ontology_relations.toLocaleString()}` },
        ]} />
        <div className="border-t border-line px-5 py-2.5 text-xs text-fg-muted max-md:px-4"><Dots items={[
          data.pipeline_health.active_runs ? <Word tone="run" shape="run">{data.pipeline_health.active_runs}건 실행 중</Word> : "실행 중인 작업 없음",
          `Platform ${data.versions.platform}`, `Engine ${data.versions.engine}`, `Connect ${data.versions.connect}`]} /></div>
      </Card>

      <Card title="AX Engine 벤치마크" right={canRun ? <>
        <RunButton armed={armed === "bench"} running={running === "bench"} onClick={start("bench")}>벤치마크 실행</RunButton>
        <RunButton armed={armed === "rec"} running={running === "rec"} onClick={start("rec")}>개선 사이클 실행</RunButton>
      </> : <span className="text-xs font-normal text-fg-muted">실행은 기준 관리 권한이 필요합니다</span>}>
        {!latest ? <Empty compact>아직 측정한 기록이 없습니다. 한 번 실행하면 엔진 버전을 올릴 때마다 견줄 기준 점수가 생깁니다.</Empty> : <>
          <div className="cells" style={{ "--col": "17rem" } as CSSProperties}>
            <section>
              <CellHead right={fmtAgo(latest.timestamp)}>최근 점수</CellHead>
              <p className="fig"><b>{latest.total_score}</b><span>100점 만점</span></p>
              <Gauge label="최근 벤치마크 점수" value={latest.total_score} mark={BENCH_GOAL} markText={`목표 ${BENCH_GOAL}`} start="0" end="100" tone={latest.total_score >= BENCH_GOAL ? undefined : "warn"} />
              <div className="cell-note"><Dots items={[`Engine ${latest.engine_version}`, latest.mock_llm && "모의 AI로 측정"]} /></div>
            </section>
            <section>
              <CellHead right={`점선은 목표 ${BENCH_GOAL}점`}>점수 추이</CellHead>
              {hist.length < 2 ? <p className="text-sm text-fg-muted">두 번 이상 측정하면 점수 추이를 선으로 그립니다.</p> : (
                <div className="-ml-2 h-40">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={hist} margin={{ left: 0, right: 16, top: 6 }} accessibilityLayer={false}>
                      <CartesianGrid stroke={GRID} vertical={false} />
                      <XAxis dataKey="t" tick={TICK} tickLine={false} axisLine={{ stroke: "var(--chart-axis)" }} minTickGap={12} />
                      <YAxis domain={[0, 100]} ticks={[0, 50, 100]} tick={TICK} tickLine={false} axisLine={false} width={36} />
                      <Tooltip content={<ChartTip fmt={(v: number) => `${v}점`} line />} cursor={{ stroke: "var(--chart-axis)" }} />
                      <ReferenceLine y={BENCH_GOAL} stroke="var(--chart-tick)" strokeDasharray="4 4" />
                      <Line type="linear" dataKey="score" name="점수" stroke={TEAL} strokeWidth={2} dot={{ r: 4, fill: TEAL, stroke: RING, strokeWidth: 2 }} activeDot={{ r: 5, stroke: RING, strokeWidth: 2 }} isAnimationActive={false} />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              )}
            </section>
          </div>
          {items.length > 0 && (
            <section className="border-t border-line px-5 pb-4 pt-[1.1rem] max-md:px-4">
              <CellHead right="배점 대비">어디서 점수를 잃었나</CellHead>
              <Scale label="채점 항목별 점수" items={items.map(([k, name, max]) => ({ key: k, name, pct: Math.round((scores[k] / max) * 100), text: `${scores[k]} / ${max}`, low: scores[k] / max < 0.6 }))} />
            </section>
          )}
          {hist.length >= 2 && <ChartTable caption="벤치마크 점수 (100점 만점)" rows={hist} cols={[{ key: "t", label: "날짜" }, { key: "v", label: "엔진" }, { key: "score", label: "점수", num: true }]} />}
        </>}
      </Card>
    </div>
  );
}

// ---------------------------------------------------------------- ④ 저활용 영역 자동 진단
const JUMPS: Record<string, { label: string; to: Tab | AdminJump | RunKey }> = {
  "/api/admin/monitor/users": { label: "접속 현황 보기", to: "users" },
  "/api/admin/monitor/api-usage": { label: "공용 API 비용 보기", to: "usage" },
  "/api/admin/users": { label: "팀원 · 권한 설정 열기", to: "access" },
  "/api/admin/rag/stats": { label: "지식창고 열기", to: "rag" },
  "/api/admin/improvements": { label: "개선 대기함 열기", to: "inbox" },
  "/api/admin/pipeline-tuning": { label: "개선 대기함 열기", to: "inbox" },
  "/api/admin/benchmark/run": { label: "벤치마크 실행", to: "bench" },
  "/api/admin/benchmark/history": { label: "벤치마크 추이 보기", to: "data" },
  "/api/admin/recursive-improve": { label: "개선 사이클 실행", to: "rec" },
};
/** 서버가 항목별 점수를 JSON 으로 보낼 때(benchmark_low_score) 읽을 수 있는 말로 바꾼다 */
function readable(evidence: string): string {
  if (!evidence.trim().startsWith("{")) return evidence;
  try {
    const got = JSON.parse(evidence) as Record<string, number>;
    return BENCH_ITEMS.filter(([k]) => k in got).map(([k, name, max]) => `${name} ${got[k]}/${max}`).join(" · ") || evidence;
  } catch { return evidence; }
}
const LOW = 40;

function UnderTab({ toast, go, setTab, canRun }: { toast: Toast; go: (j: AdminJump) => void; setTab: (t: Tab) => void; canRun: boolean }) {
  const { data, err, load, at } = useLoad(() => api.monitorUnderutilized(30), []);
  const { armed, running, start } = useEngineRuns(toast, load);
  if (!data) return <Loading err={err} retry={load} what="활용 진단" />;
  const sb = data.utilization_scoreboard;
  const rates = [["일한 에이전트", sb.agent_coverage_pct], ["활동한 팀원", sb.active_member_ratio_pct], ["인용된 문서", sb.rag_hit_coverage_pct], ["그림이 붙은 산출물", sb.studio_visual_ratio_pct]] as [string, number][];
  const open = (to: Tab | AdminJump) => (to === "access" || to === "rag" || to === "cost" || to === "inbox" ? go(to) : setTab(to));
  return (
    <div className="space-y-5">
      <Card title="활용률" right={<span className="text-sm font-normal text-fg-muted">최근 {data.days}일</span>}>
        <div className="px-5 py-4 max-md:px-4"><Scale label="활용률" items={rates.map(([name, pct]) => ({ key: name, name, pct, low: pct < LOW }))} /></div>
        <p className="border-t border-line px-5 py-2.5 text-xs text-fg-muted max-md:px-4">공학 온톨로지는 {sb.ontology_populated ? "채워져 있어 부품을 바꿀 때 영향을 함께 찾습니다." : "아직 비어 있습니다. 회로 과제를 한 번 실행하면 부품과 관계가 쌓입니다."}</p>
      </Card>
      <Card title={<>진단과 권고 <span className="sec-n num">{data.recommendations.length}</span></>} right={<Updated at={at} />}>
        {data.recommendations.length === 0 ? <Empty art="done" compact>덜 쓰이는 곳이 없습니다.</Empty> : (
          <ul className="finds">
            {data.recommendations.map((f) => {
              const j = JUMPS[f.auto_action];
              const isRun = j?.to === "bench" || j?.to === "rec";
              return (
                <li key={f.id}>
                  {f.priority === "HIGH" ? <Word tone="warn" shape="warn">먼저</Word> : <Word shape="idle">다음</Word>}
                  <div className="min-w-0">
                    <h4>{f.title}</h4>
                    <p>{f.recommended_patch}</p>
                    <small><Dots items={[f.metric, readable(f.evidence)]} /></small>
                  </div>
                  {j && (isRun
                    ? canRun && <RunButton armed={armed === j.to} running={running === j.to} onClick={start(j.to as RunKey)}>{j.label}</RunButton>
                    : <button className="btn-ghost" onClick={() => open(j.to as Tab | AdminJump)}>{j.label}<IconNext className="h-4 w-4" /></button>)}
                </li>
              );
            })}
          </ul>
        )}
      </Card>
    </div>
  );
}

export default function AdminMonitor({ projects, toast, go }: { projects: Project[]; toast: Toast; go: (j: AdminJump) => void }) {
  const { can } = useAuth();
  const [tab, setTab] = useState<Tab>("users");
  const items: { id: Tab; label: ReactNode }[] = [
    { id: "users", label: <><IconTeam className="h-4 w-4" aria-hidden />계정 · 접속</> },
    { id: "usage", label: <><IconUsage className="h-4 w-4" aria-hidden />공용 API 비용</> },
    { id: "data", label: <><IconStorage className="h-4 w-4" aria-hidden />로컬 DB · 자산</> },
    { id: "under", label: <><IconRisk className="h-4 w-4" aria-hidden />저활용 진단</> },
  ];
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <h2 className="t-section">시스템 관제</h2>
        <SegTabs label="시스템 관제 보기" value={tab} onChange={setTab} items={items} />
      </div>
      {tab === "users" && <UsersTab toast={toast} />}
      {tab === "usage" && <UsageTab projects={projects} />}
      {tab === "data" && <DataTab toast={toast} canRun={can("manage_rules")} />}
      {tab === "under" && <UnderTab toast={toast} go={go} setTab={setTab} canRun={can("manage_rules")} />}
    </div>
  );
}

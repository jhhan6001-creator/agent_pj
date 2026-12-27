// v0.8 상세 창 — 현황판의 숫자 · 줄을 누르면 오른쪽에 열린다 (페이지 이동 없음)
// URL ?inspect=active_projects | idea_rooms | pending_actions | bottlenecks | agent_runs | member:<key> 와 동기화 (새로고침·링크 공유)
// v0.91: 모바일(<768px)에서는 바텀 시트(55% 요약 / 92% 전체)로 열린다
// 4.30.0 (ADR 050): 휴대폰 목록과 같은 줄(ListRows)을 쓴다. 줄을 누르면 과제가 열리고, 오른쪽 단추는 그 자리에서 처리한다.
//  같은 무게의 줄이 이어지므로 채운 단추를 두지 않는다. 승인 · 중단은 무슨 일이 생기는지 한 번 묻는다.
import { useEffect, useState, type ReactNode } from "react";
import { ChevronDown } from "lucide-react";
import AdaptiveInspector from "./AdaptiveInspector";
import { useIsMobile } from "../hooks/useIsMobile";
import useLoad from "../hooks/useLoad";
import {
  api, DISCIPLINE_LABEL, fmtAgo, fmtClock, fmtNear, type AgentTelemetry, type BnList, type Bottleneck, type BusEvent, type MemberDetail, type PendingAction,
  type Project, type ProjectSegments,
} from "../api/client";
import BottleneckModal from "./BottleneckModal";
import { useAccount } from "../hooks/useAccount";
import { useAuth } from "../context/AuthContext";
import { useProjects } from "../context/ProjectsContext";
import { agentLabel, stepText } from "../lib/aiActivity";
import { ask, askStop } from "../lib/ask";
import { gateText, gateWhat } from "../lib/gate";
import { requestProjectTab } from "../lib/copilotBus";
import { pendingTab, pendingWhy, type HomeLost, type HomePart } from "../lib/homeSignals";
import { elapsed } from "./AgentTelemetryPanel";
import LoadState, { LoadFail, STALE } from "./LoadState";
import MiniBars from "./MiniBars";
import { SOURCE_KO } from "./TeamPulseMatrix";
import { clean, Dots, Empty, Word } from "./ui";
import { MobileTactileCard } from "./fx";
import { BottleneckRow, IdeaRow, PendingWord, ProjectRow } from "./ListRows";
import { PersonAvatar } from "./People";
import { ProjectTag, ProjectThumb } from "./ProjectThumb";
import StatStrip from "./StatStrip";
import { IconBottleneck } from "./icons/AxIcons";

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
  command: "AI 지시", urgent_task: "긴급업무", milestone: "일정", note: "메모",
};
const PROVIDER: Record<string, string> = { anthropic: "Claude", openai: "OpenAI", gemini: "Gemini", openrouter: "OpenRouter" };

/** 4.20.0: 해결한 병목은 활성 목록에서 빠지고 여기에서만 본다. 펼칠 때 불러온다 */
function ResolvedBottlenecks({ open: openCount, onOpen }: { open: number; onOpen: (projectId: string) => void }) {
  const [show, setShow] = useState(false);
  return (
    <section className="solved" data-bn-history>
      <button type="button" className="btn-quiet" aria-expanded={show} onClick={() => setShow(!show)}>
        <ChevronDown className="roster-turn h-4 w-4" aria-hidden />{show ? "해결 이력 닫기" : "해결 이력 보기"}</button>
      {show && <ResolvedList changed={openCount} onOpen={onOpen} />}
    </section>
  );
}

/** changed: 하나를 해소하면 남은 수가 바뀌고 이력도 다시 읽는다 */
function ResolvedList({ changed, onOpen }: { changed: number; onOpen: (projectId: string) => void }) {
  const { data: items, lost, load } = useLoad(
    () => api.bottlenecks("", "resolved").then((r) => [...r.items].sort((a, b) => b.resolved_at.localeCompare(a.resolved_at))), [], changed);
  if (!items) return <LoadState what="해결 이력을" lost={lost} retry={load} rows={2} cols={[16]} />;
  return (
    <>
      {lost && <LoadFail word={STALE} retry={load}>{lost}</LoadFail>}
      {!items.length ? <p className="solved-none">해결한 병목이 아직 없습니다.</p> : (
        <ul className="m-rows">
          {items.map((b) => (
            <li key={b.id}>
              <b>{b.title}</b>
              {b.resolution_note && <p>{b.resolution_note}</p>}
              <small><Dots items={[
                b.project_id ? <button type="button" className="hover:underline" onClick={() => onOpen(b.project_id)}><ProjectTag id={b.project_id} name={b.project_name || "공통"} size={16} /></button> : "공통",
                b.resolved_at && `${fmtAgo(b.resolved_at)} 해결`, `${b.days_open}일 걸림`]} /></small>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

/** 팀원 한 사람: 숫자 → 어디서 일하는지 → 최근 활동 */
function MemberView({ m }: { m: MemberDetail }) {
  const daily = m.daily ?? [];
  const keys = m.byok_providers ?? [];
  const log = m.timeline ?? [];
  return (
    <>
      <StatStrip band dense label="활동 수" items={[
        { key: "today", label: "오늘", value: m.today_count ?? 0, unit: "건", note: `Slack ${m.slack_count ?? 0} · 대시보드 ${m.dashboard_count ?? 0}` },
        { key: "week", label: "최근 7일", value: m.week_count ?? 0, unit: "건", note: daily.length > 0 && <MiniBars className="w-24" values={daily} label={`최근 7일 활동 ${daily.join(", ")}건`} /> },
      ]} />
      <section className="part border-t border-line">
        <dl className="facts">
          <div><dt>참여 채널</dt><dd>{(m.channels ?? []).join(" · ") || "기록 없음"}</dd></div>
          <div><dt>개인 API 키</dt><dd>{keys.length ? keys.map((p) => PROVIDER[p] ?? p).join(" · ") : "없음 · 팀 공용 키 사용"}</dd></div>
          <div><dt>외부 AI 연결</dt><dd>{m.mcp_last_used ? `${fmtAgo(m.mcp_last_used)} 사용` : "사용 기록 없음"}</dd></div>
        </dl>
      </section>
      <section className="part">
        <h4 className="part-h">최근 활동</h4>
        {log.length === 0 ? <p className="part-note">최근 14일 활동 기록이 없습니다.</p> : (
          <ol className="log">
            {log.map((t) => (
              <li key={t.id}>
                <time className="num" dateTime={t.created_at}>{fmtNear(t.created_at)}</time>
                <span>{SOURCE_KO[t.source || "slack"] ?? "대시보드"} {ACTION_LABEL[t.action_type] ?? t.action_type}</span>
                <span>{clean(t.summary)}{t.channel_name && <span className="text-fg-subtle"> · {t.channel_name}</span>}</span>
              </li>
            ))}
          </ol>
        )}
      </section>
    </>
  );
}

export default function InspectorDrawer({ inspect, onClose, projects, segments, pending, telemetry, progress, onOpen,
  onPromote, toast, reload, bottlenecks, lost }: {
  inspect: InspectKey | null; onClose: () => void; projects: Project[]; segments: ProjectSegments[]; bottlenecks?: BnList | null;
  pending: PendingAction[]; telemetry: AgentTelemetry | null; progress: BusEvent[];
  onOpen: (projectId: string) => void; onPromote: (projectId: string) => void;
  toast: (t: string, tone?: "info" | "ok" | "err") => void; reload: () => unknown; /** 첫 화면이 받지 못한 자료 */ lost: HomeLost;
}) {
  const { can } = useAuth();
  const list = useProjects();
  const mine = useAccount()?.email;
  const mobile = useIsMobile();
  const [now, setNow] = useState(Date.now());
  const [busy, setBusy] = useState("");
  const [bnModal, setBnModal] = useState<(Partial<Bottleneck> & { mode?: "create" | "resolve" }) | null>(null);
  const memberKey = inspect?.startsWith("member:") ? inspect.slice(7) : "";

  const person = useLoad<MemberDetail | null>(async () => (memberKey ? api.member(memberKey) : null), [memberKey]);
  const member = person.stale ? null : person.data; // 다른 사람을 고르면 앞 사람의 기록을 남겨 두지 않는다
  useEffect(() => {
    if (inspect !== "agent_runs") return;
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, [inspect]);

  // 닫히는 동안에도 마지막 내용이 보이도록 창은 늘 그린다(AdaptiveInspector 가 들고 있는다)
  const act = async (key: string, fn: () => Promise<unknown>, ok: string) => {
    setBusy(key);
    try { await fn(); toast(ok, "ok"); reload(); } catch (e: any) { toast(e.message, "err"); } finally { setBusy(""); }
  };
  const approve = async (a: PendingAction) => {
    if (await ask({ title: "이 결과를 승인할까요?", facts: [["과제", a.project_name], ["승인할 내용", gateWhat(a.gate_kind)]], body: gateText(a.gate_kind), ok: "승인" }))
      await act(a.project_id, () => api.approve(a.project_id), "승인했습니다. 다음 단계를 이어서 실행합니다.");
  };
  const stop = async (pid: string, name: string) => {
    if (await askStop(name)) await act(pid, () => api.cancelRun(pid), "작업 중단을 요청했습니다.");
  };
  const active = projects.filter((p) => (p.lifecycle_stage ?? "ACTIVE") === "ACTIVE");
  const ideas = projects.filter((p) => p.lifecycle_stage === "IDEA");
  const runs = telemetry?.running ?? [];
  /** 아직 못 받은 자료는 「0건」 · 「없습니다」라고 적지 않는다. 받았으면 아무것도 돌려주지 않는다 */
  const unread = (got: boolean, what: string, why?: string) => (got ? null : <LoadState what={what} lost={why} retry={reload} rows={4} cols={[2.7, 16, 5]} />);
  const part = (p: HomePart, what: string) => unread(lost[p] === "", what, lost[p]);

  let name = "";
  let count = "";
  let kicker: ReactNode;
  let body: ReactNode = null;
  let footer: ReactNode;
  if (inspect === "active_projects") {
    const wait = unread(list.ready, "과제 목록을", list.lost);
    name = "정식 과제"; count = wait ? "" : `${active.length}개`;
    body = wait ?? (active.length === 0 ? <Empty compact art="track">아직 정식 과제가 없습니다.</Empty>
      : <div className="m-rows">{active.map((p) => <ProjectRow key={p.project_id} p={p} size={40} seg={segments.find((s) => s.project_id === p.project_id)} onOpen={() => onOpen(p.project_id)} />)}</div>);
  } else if (inspect === "idea_rooms") {
    const wait = unread(list.ready, "과제 목록을", list.lost);
    name = "아이디어방"; count = wait ? "" : `${ideas.length}개`;
    body = wait ?? (ideas.length === 0 ? <Empty compact art="track">아직 아이디어방이 없습니다.</Empty> : (
      <div className="m-rows">
        {ideas.map((p) => (
          <IdeaRow key={p.project_id} p={p} size={40} onOpen={() => onOpen(p.project_id)}
            action={can("approve_gates") && <button type="button" className="btn-ghost" aria-label={`정식 등록: ${p.project_name}`} title="정식 프로젝트 등록" onClick={() => onPromote(p.project_id)}>정식 등록</button>} />
        ))}
      </div>
    ));
  } else if (inspect === "pending_actions") {
    const wait = part("pending", "승인 · 보완 목록을");
    name = "승인 · 보완"; count = wait ? "" : `${pending.length}건`;
    body = wait ?? (pending.length === 0 ? <Empty compact art="done" title="기다리는 항목이 없습니다">단계 결과가 준비되면 여기에서 확인하고 승인합니다.</Empty> : (
      <div className="m-rows">
        {pending.map((a) => (
          <MobileTactileCard key={a.project_id} title={a.project_name} media={<ProjectThumb id={a.project_id} size={40} />}
            statusBadge={<PendingWord a={a} />}
            kicker={pendingWhy(a)} summary={a.issue ? clean(a.issue) : undefined}
            action={a.can_approve && <button type="button" className="btn-ghost" disabled={!!busy} aria-label={`${a.project_name} ${gateWhat(a.gate_kind)} 승인`} onClick={() => approve(a)}>승인</button>}
            onPress={() => { requestProjectTab(a.project_id, pendingTab(a)); onOpen(a.project_id); }} />
        ))}
      </div>
    ));
  } else if (inspect === "bottlenecks") {
    const items = bottlenecks?.items ?? [];
    const wait = can("view_milestones_meetings") ? part("bn", "병목 목록을") : <Empty compact art="locked">병목은 「필요 미팅 · 작은 마일스톤 보기」 권한이 있어야 보입니다. 팀장에게 요청하세요.</Empty>;
    name = "병목 · 지연"; count = wait ? "" : `${items.length}건`;
    kicker = items.length > 1 ? "오래 걸린 순서입니다" : undefined;
    body = wait ?? (
      <>
        {items.length === 0 ? <Empty compact art="done" title="걸려 있는 병목이 없습니다">일이 막히면 병목을 보고하거나 Slack 과제 채널에 「@봇 병목 보고: …」로 남겨 주세요.</Empty> : (
          <div className="m-rows">
            {items.map((b) => (
              <div key={b.id} data-hl={b.id}>
                <BottleneckRow b={b} onOpen={b.project_id ? () => onOpen(b.project_id) : undefined}
                  action={bottlenecks?.can_report && <button type="button" className="btn-ghost" aria-label={`${b.title} 해소`} onClick={() => setBnModal({ ...b, mode: "resolve" })}>해소</button>} />
              </div>
            ))}
          </div>
        )}
        <ResolvedBottlenecks open={items.length} onOpen={onOpen} />
      </>
    );
    footer = bottlenecks?.can_report && <button type="button" className="btn-ghost" onClick={() => setBnModal({})}><IconBottleneck className="h-4 w-4" />병목 보고</button>;
  } else if (inspect === "agent_runs") {
    const pids = new Set(runs.map((r) => r.project_id));
    const log = progress.filter((e) => e.message && (pids.size === 0 || pids.has(e.project_id ?? ""))).slice(-30).reverse();
    const wait = part("runs", "AI 작업 현황을");
    name = "진행 중인 AI 작업"; count = wait ? "" : `${runs.length}건`;
    body = (
      <>
        {wait ?? (runs.length === 0 ? <Empty compact art="flow">지금 실행 중인 AI 작업이 없습니다.</Empty> : (
          <div className="m-rows">
            {runs.map((r) => {
              const from = r.started_at || projects.find((x) => x.project_id === r.project_id)?.latest_run_updated_at || "";
              const last = [...progress].reverse().find((e) => e.project_id === r.project_id && e.message);
              return (
                <MobileTactileCard key={r.run_id} title={r.project_name} media={<ProjectThumb id={r.project_id} size={40} />}
                  statusBadge={<Word tone="run" shape="run" className="num">{elapsed(from, now) || "실행 중"}</Word>}
                  summary={stepText(last?.message) || "엔진이 단계를 진행하고 있습니다."}
                  action={can("run_commands") && <button type="button" className="btn-ghost" disabled={!!busy} aria-label={`${r.project_name} 작업 중단`} onClick={() => stop(r.project_id, r.project_name)}>중단</button>}
                  onPress={() => onOpen(r.project_id)} />
              );
            })}
          </div>
        ))}
        <section className="part border-t border-line">
          <h4 className="part-h">진행 기록</h4>
          {log.length === 0 ? <p className="part-note">아직 들어온 기록이 없습니다. 내 PC에서 실행한 작업의 진행도 여기에 쌓입니다.</p> : (
            <ol className="log">
              {log.map((e, i) => (
                <li key={i}><time className="num" dateTime={e.created_at}>{fmtClock(e.created_at, true)}</time><span>{agentLabel(e.agent_id ?? "") || "AX"}</span><span>{stepText(e.message)}</span></li>
              ))}
            </ol>
          )}
        </section>
      </>
    );
  } else if (memberKey) {
    name = member?.name || "팀원";
    kicker = member && <Dots items={[DISCIPLINE_LABEL[member.discipline] ?? member.discipline, member.last_at ? `마지막 활동 ${fmtNear(member.last_at)}` : "활동 기록 없음"]} />;
    body = member ? <MemberView m={member} /> : <LoadState what="팀원 정보를" lost={person.lost} retry={person.load} rows={5} cols={[8, 20]} />;
  }
  const title = memberKey && member
    ? <span className="inline-flex items-center gap-2.5"><PersonAvatar name={name} size={32} me={!!member?.email && member.email === mine} />{name}</span>
    : <>{name}{count && <span className="sec-n num ml-2">{count}</span>}</>;

  return (
    <>
      {/* 모바일: 시트 안(transform)에서는 고정 모달이 갇히므로, 병목 모달을 띄우는 동안 시트를 잠시 내린다 */}
      <AdaptiveInspector open={!!inspect && !(mobile && bnModal)} onClose={onClose} title={title} label={name} kicker={kicker} footer={footer} bodyClass="">
        {body}
      </AdaptiveInspector>
      {bnModal && <BottleneckModal projects={projects} initial={bnModal} toast={toast} onClose={() => setBnModal(null)}
        onSaved={() => { setBnModal(null); reload(); }} />}
    </>
  );
}

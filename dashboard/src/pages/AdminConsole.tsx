import useSettingsChange from "../hooks/useSettingsChange";
// v0.6 팀장 전용 관리자 모드
//  4.30.0 (ADR 050): 구역마다 같은 틀(제목 → 숫자 띠 → 가는 선으로 나눈 줄)이고, 고치는 일은 그 줄 안에서 펼쳐진다. 채운 단추는 지금 할 일(가입 승인)에만 둔다
import { useEffect, useState, type CSSProperties, type ReactNode } from "react";
import { ChevronDown, Eye, Plus, Save, Trash2 } from "lucide-react";
import { IconRefresh } from "../components/icons/AxIcons";
import { api, fmtDay, fmtTime, DISCIPLINE_LABEL, includeTest, setIncludeTest, type AdminUser, type Project, type WorkProfile } from "../api/client";
import ActionButton from "../components/ActionButton";
import ProviderAdmin from "./ProviderAdmin";
import CostPanel from "../components/CostPanel";
import LoadState from "../components/LoadState";
import RagCategoryMap from "../components/RagCategoryMap";
import AdminMonitor from "../components/AdminMonitor";
import MiniBars from "../components/MiniBars";
import ReferenceVaultPanel from "../components/ReferenceVaultPanel";
import StatStrip from "../components/StatStrip";
import ToolchainPanel from "../components/ToolchainPanel";
import WeeklyCollectPanel from "../components/WeeklyCollectPanel";
import RolloutAdmin from "../components/RolloutAdmin";
import { Fold, SkeletonRows } from "../components/motion";
import { SubNav } from "../components/SubNav";
import { Card, Empty, Soft, Word } from "../components/ui";
import { useAuth } from "../context/AuthContext";
import { useProjects } from "../context/ProjectsContext";
import { useArmed } from "../hooks/useArmed";
import useLoad from "../hooks/useLoad";
import { DESK_KIND } from "../lib/deskKinds";
import { roleName } from "../lib/people";
import { PersonAvatar, PersonTag } from "../components/People";
import { ProjectThumb } from "../components/ProjectThumb";
import { useAccount } from "../hooks/useAccount";
import { ask } from "../lib/ask";

type Section = "inbox" | "quality" | "monitor" | "providers" | "rag" | "cost" | "access" | "weekly" | "vault" | "toolchain" | "rollout";
type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
/** 코파일럿 제안 종류: core/proactive_engine.py · core/next_actions.py 가 붙이는 type 그대로 */
const SUGGESTION_LABEL: Record<string, string> = {
  spec_review: "입력자료 검토", input_digest: "입력자료 요약", brief_refine: "개요서 보완", stage_risk: "막힌 단계", stage_resume: "담당 단계 이어서", stage_prep: "담당 단계 준비",
  idea_draft_update: "아이디어방 초안", slack_evidence_sync: "Slack 근거 정리", research_apply: "리서치 반영", urgent_summary: "긴급업무 요약", urgent_due: "긴급업무 마감",
  mail_draft: "메일 초안", bottleneck_mail: "병목 확인 메일", collab_reply: "협조 요청 답", gate_approval: "승인 대기", directive_watch: "지켜보기로 한 일",
};
/** 업무 성향(core/work_profiles.py)의 코드값 */
const CHANNEL_LABEL: Record<string, string> = { slack_first: "Slack", dashboard_first: "대시보드 · 모바일", balanced: "Slack과 대시보드를 고르게" };
const RHYTHM_LABEL: Record<string, string> = { proactive: "마감 전에 먼저 끝냄", deadline_sensitive: "외부 병목이 잦아 일정을 미리 확인", standard: "일정대로 진행" };
/** 「desk_…」 는 첫 화면 할 일에서 나온 반응이다 */
const suggestionName = (k: string) => SUGGESTION_LABEL[k] ?? (k.startsWith("desk_") ? `첫 화면 ${DESK_KIND[k.slice(5)]?.label ?? "할 일"}` : k);

export default function AdminConsole({ tick, projects, toast, reloadProjects, inbox }: {
  tick: number; projects: Project[]; toast: Toast; reloadProjects: () => void;
  /** 4.53.0: 「AI 품질 개선 대기함」을 같은 왼쪽 목록의 첫 구역으로 둔다(지식·기준 관리의 탐색을 한 겹으로) */
  inbox?: { count: number; view: ReactNode };
}) {
  const { can, me } = useAuth();
  const sections: { id: Section; label: string; show: boolean; locked?: boolean; count?: number }[] = [
    { id: "inbox", label: "AI 품질 개선 대기함", show: !!inbox, count: inbox?.count },
    // 1.16.0 Engine 2.6 통합 관제 (계정 · 접속 / 공용 API 비용 / 로컬 DB · 자산 / 저활용 진단)
    { id: "monitor", label: "시스템 관제", show: can("manage_users_permissions") },
    { id: "quality", label: "코파일럿 품질", show: can("manage_users_permissions") },
    { id: "rag", label: "지식창고", show: can("view_rag_map") },
    { id: "cost", label: "API 비용 · 토큰", show: can("view_api_costs") },
    { id: "providers", label: "AI 연결 현황", show: can("manage_users_permissions") },
    { id: "access", label: "팀원 · 권한 설정", show: can("manage_users_permissions") },
    // Engine 4.18.0 (WR-01, ADR 071): 금요일 취합은 제출본만. 개인 초안은 서버가 보내지 않는다
    { id: "weekly", label: "주간보고 취합", show: can("manage_users_permissions") },
    // Platform 4.91.0 (5.0 단위 14, ADR 091): 기능별 끄기 · 시범 명단 · 중지 징후 · 전환 측정 · 이전 과제 열람 점검
    { id: "rollout", label: "운영 전환 · 측정", show: can("manage_users_permissions") },
    // 코어 PR 2: role === lead 와 manage_reference_vault 를 모두 만족할 때만 탭 자체를 렌더한다
    { id: "vault", label: "사내 기준 자료실", locked: true, show: me?.role === "lead" && can("manage_reference_vault") },
    // 코어 PR 3: 공학 툴체인 (팀장 전용, 서버도 role == lead 이중 확인)
    { id: "toolchain", label: "공학 툴체인", locked: true, show: can("manage_users_permissions") && me?.role === "lead" },
  ];
  const visible = sections.filter((s) => s.show);
  const [sec, setSec] = useState<Section>(visible[0]?.id ?? "rag");
  const [withTest, setWithTest] = useState(includeTest()); // v0.62
  if (visible.length === 0) return <Card><Empty art="locked">관리자 권한이 없습니다.</Empty></Card>;
  const cur = visible.some((s) => s.id === sec) ? sec : visible[0].id;
  // 시험 자료는 과제 목록과 지식창고에만 섞이므로 그 두 자리에서만 켜고 끈다
  const testToggle = (
    <label className="flex cursor-pointer items-center gap-2 text-sm font-normal text-fg-secondary"
      title="v03_test · pc_mock · rf-demo.* 같은 시험 자료를 과제 목록과 지식창고에 함께 보여 줍니다 (이 브라우저에만 적용)">
      <input type="checkbox" checked={withTest} onChange={(e) => { setIncludeTest(e.target.checked); setWithTest(e.target.checked); reloadProjects(); }} />
      시험 자료 포함
    </label>
  );

  return (
    // 4.53.0: 지식·기준 관리는 왼쪽 목록(SubNav) 한 겹이 장소, 그 안의 분할 선택(SegTabs)은 보기
    <div className="with-subnav">
      <SubNav label="지식·기준 관리 구역" value={cur} onChange={setSec}
        items={visible.map((s) => ({ id: s.id, label: s.label, locked: s.locked, count: s.count || undefined }))} />
      <div className="min-w-0 flex-1 space-y-5">
        {cur === "inbox" && inbox?.view}
        {cur === "monitor" && <AdminMonitor projects={projects} toast={toast} go={(j) => setSec(j === "inbox" && !inbox ? "monitor" : j)} />}
        {cur === "quality" && <CopilotQuality />}
        {cur === "rag" && <RagCategoryMap key={String(withTest)} tick={tick} projects={projects} toast={toast} extra={testToggle} />}
        {cur === "cost" && <CostPanel tick={tick} projects={projects} />}
        {cur === "providers" && <ProviderAdmin toast={toast} />}
        {cur === "vault" && <ReferenceVaultPanel toast={toast} />}
        {cur === "toolchain" && <ToolchainPanel toast={toast} />}
        {cur === "weekly" && <WeeklyCollectPanel toast={toast} />}
        {cur === "rollout" && <RolloutAdmin toast={toast} />}
        {cur === "access" && <AccessPanel projects={projects} toast={toast} reloadProjects={reloadProjects} testToggle={testToggle} />}
      </div>
    </div>
  );
}

type UsersPayload = Awaited<ReturnType<typeof api.users>>;

function AccessPanel({ projects, toast, reloadProjects, testToggle }: { projects: Project[]; toast: Toast; reloadProjects: () => void; testToggle: ReactNode }) {
  const { reload: reloadAuth, setPreview, me } = useAuth();
  const { ready } = useProjects();
  const [perms, setPerms] = useState<{ roles: Record<string, Record<string, boolean>>; labels: Record<string, string>; locked: string[][]; saved_path: string } | null>(null);
  const [users, setUsers] = useState<UsersPayload | null>(null);
  const [profiles, setProfiles] = useState<{ items: WorkProfile[]; profiles_dir: string } | null>(null);
  const [lost, setLost] = useState("");

  /** 권한 · 팀원 · 업무 성향을 함께 다시 읽는다. 하나라도 못 읽으면 false: 비어 있는 판은 그 자리에서, 보던 판은 알림으로 말한다 */
  const load = async (): Promise<boolean> => {
    let why = "";
    const failed = (e: any) => { why = e.message; };
    await Promise.all([api.permissions().then(setPerms).catch(failed), api.users().then(setUsers).catch(failed), api.workProfiles().then(setProfiles).catch(failed)]);
    setLost(why);
    if (why && users) toast(why, "err");
    return !why;
  };
  useEffect(() => { void load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useSettingsChange("admin", load);
  const refreshProfiles = async (): Promise<boolean> => {
    try {
      const r = await api.refreshWorkProfiles();
      setProfiles((prev) => ({ items: r.items, profiles_dir: prev?.profiles_dir ?? "workspace/_profiles" }));
      return true;
    } catch (e: any) { toast(e.message, "err"); return false; }
  };
  const saveLeadNote = async (email: string, note: string): Promise<boolean> => {
    try {
      const updated = await api.saveWorkProfileNotes(email, note);
      setProfiles((prev) => prev ? { ...prev, items: prev.items.map((p) => p.email === email ? updated : p) } : prev);
      return true;
    } catch (e: any) { toast(e.message, "err"); return false; }
  };
  const toggle = async (role: string, key: string, val: boolean) => {
    try {
      const r = await api.putPermissions({ [role]: { [key]: val } });
      setPerms((p) => (p ? { ...p, roles: r.roles } : p));
      reloadAuth();
    } catch (e: any) { toast(e.message, "err"); }
  };
  const setPrivate = async (p: Project, v: boolean) => {
    try { await api.setPrivate(p.project_id, v); reloadProjects(); } catch (e: any) { toast(e.message, "err"); }
  };
  const setApproval = async (on: boolean) => {
    if (!(await ask(on
      ? { title: "가입 승인제를 켤까요?", body: "등록하지 않은 사용자는 들어올 수 없게 됩니다. 기존 팀원의 이메일과 Slack ID를 먼저 등록했는지 확인하세요.", ok: "승인제 켜기", danger: true }
      : { title: "가입 승인제를 끌까요?", body: "등록하지 않은 이메일에 다시 기본 역할을 주고, 등록하지 않은 Slack 사용자의 접근도 허용합니다.", ok: "승인제 끄기", danger: true }))) return;
    try { await api.setApproval(on); void load(); } catch (e: any) { toast(e.message, "err"); }
  };
  const decide = async (email: string, approve: boolean) => {
    if (!(await ask({ title: approve ? "이 계정을 팀원으로 승인할까요?" : "이 가입 신청을 거절할까요?", body: email, ok: approve ? "승인" : "거절", danger: !approve }))) return;
    try {
      if (approve) await api.approveSignup(email);
      else await api.rejectSignup(email);
      void load();
    } catch (e: any) { toast(e.message, "err"); }
  };
  const pending = users?.users.filter((u) => u.account_status === "pending") ?? [];
  const roles = perms ? Object.keys(perms.roles) : [];
  const locked = (r: string, k: string) => !!perms?.locked.some(([lr, lk]) => lr === r && lk === k);

  if (lost && !users && !perms) return <Card title="팀원 · 권한 설정"><LoadState what="팀원과 권한을" lost={lost} retry={load} /></Card>; // 모두 못 읽었으면 한 번만 말한다
  return (
    <div className="space-y-5">
      {(users || !lost) && <Card title={<>가입 승인 {pending.length > 0 && <span className="sec-n num">{pending.length}</span>}</>} right={users && (
        <label className="flex cursor-pointer items-center gap-2 text-sm font-normal text-fg-secondary">가입 승인제
          <button role="switch" aria-checked={users.approval_required} aria-label="가입 승인제" className="switch" onClick={() => void setApproval(!users.approval_required)}><span className="switch-thumb" aria-hidden /></button>
        </label>)}>
        {pending.map((u, i) => (
          <div key={u.email} className="set-row">
            <span><PersonTag email={u.email} name={u.display_name || u.email} size={24} /><small>{u.display_name ? `${u.email} · ` : ""}{fmtTime(u.created_at)} 신청</small></span>
            <span className="flex items-center gap-2"><button className={i === 0 ? "btn-primary" : "btn-ghost"} onClick={() => void decide(u.email, true)}>승인</button><button className="btn-quiet" onClick={() => void decide(u.email, false)}>거절</button></span>
          </div>
        ))}
        {!users ? <LoadState what="가입 신청을" retry={load} rows={1} /> : <p className={`px-5 py-3 text-sm text-fg-muted max-md:px-4 ${pending.length ? "border-t border-line" : ""}`}>
          {pending.length ? "승인하면 팀원 역할로 시작합니다. Slack은 아래 팀원 목록에서 ID를 등록한 뒤 쓸 수 있습니다."
            : users.approval_required ? "기다리는 신청이 없습니다. 새로 로그인한 사람은 여기에서 승인한 뒤 들어올 수 있습니다." : `승인제가 꺼져 있어 새로 로그인한 사람은 바로 「${roleName(users.default_role)}」 역할로 들어옵니다.`}</p>}
      </Card>}

      <TeamCard users={users} lost={lost} toast={toast} reload={load} />

      <Card title="역할별 권한" right={me?.local && (
        <button className="btn-ghost" onClick={() => setPreview("member")} title="이 PC에서 팀원 권한 화면으로 바꿔 확인합니다"><Eye className="h-4 w-4" />팀원 화면 미리보기</button>)}>
        {!perms ? <LoadState what="역할별 권한을" lost={lost} retry={load} rows={5} cols={[14, 3, 3]} /> : (
          <table className="perm-table">
            <thead><tr><th scope="col">할 수 있는 일</th>{roles.map((r) => <th key={r} scope="col">{roleName(r)}</th>)}</tr></thead>
            <tbody>
              {Object.entries(perms.labels).map(([k, label]) => (
                <tr key={k}>
                  <th scope="row" title={k}>{label}</th>
                  {roles.map((r) => {
                    const on = !!perms.roles[r]?.[k], lk = locked(r, k);
                    return (
                      <td key={r}>
                        <button role="switch" aria-checked={on} aria-label={`${roleName(r)} · ${label}`} disabled={lk} onClick={() => void toggle(r, k, !on)}
                          title={lk ? "관리자 화면을 잃지 않도록 켜 둔 채 고정합니다" : undefined} className="switch"><span className="switch-thumb" aria-hidden /></button>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {perms && <p className="border-t border-line px-5 py-2.5 text-xs text-fg-muted max-md:px-4">누르는 즉시 모든 화면에 적용됩니다. 저장 위치는 {perms.saved_path} 입니다.</p>}
      </Card>

      <Card title="과제 공개 범위" right={testToggle}>
        {projects.length === 0 ? ready ? <Empty art="track" compact>과제가 없습니다.</Empty> : <SkeletonRows rows={2} cols={[2, 16]} /> : projects.map((p) => (
          <div key={p.project_id} className="set-row !py-2.5">
            <span className="flex items-center gap-3"><ProjectThumb id={p.project_id} size={32} /><span className="min-w-0">{p.project_name}{p.channel_name && <small>{p.channel_name}</small>}</span></span>
            <label className="flex cursor-pointer items-center gap-2.5 text-sm text-fg-muted">{p.is_private ? "팀장만 보기" : "팀 모두 보기"}
              <button role="switch" aria-checked={!!p.is_private} aria-label={`${p.project_name} 팀원에게 숨기기`} className="switch" onClick={() => void setPrivate(p, !p.is_private)}><span className="switch-thumb" aria-hidden /></button>
            </label>
          </div>
        ))}
      </Card>

      {/* Engine 2.8: 팀장 PC 로컬 전용 개인별 업무 성향 메모리 */}
      <Card title="업무 성향 메모리" right={<ActionButton icon={<IconRefresh className="h-4 w-4" />} done="갱신됨" onAction={refreshProfiles}>모두 새로 정리</ActionButton>}>
        <p className="measure px-5 pb-1 pt-3 text-sm text-fg-muted max-md:px-4">자주 쓰는 채널 · 잘하는 일 · 반복되는 병목처럼 일한 기록만 이 PC의 <code>{profiles?.profiles_dir ?? "workspace/_profiles"}</code> 에 모읍니다. 성격은 적지 않고 관리자만 볼 수 있습니다.</p>
        {!profiles ? <LoadState what="업무 성향 기록을" lost={lost} retry={load} rows={2} /> : profiles.items.length === 0 ? <Empty art="team" compact>아직 모은 기록이 없습니다. 「모두 새로 정리」를 누르면 지금까지의 활동으로 처음 정리합니다.</Empty>
          : <ul className="divide-y divide-line px-5 max-md:px-4">{profiles.items.map((p) => <ProfileRow key={p.email} p={p} onSave={(note) => saveLeadNote(p.email, note)} />)}</ul>}
      </Card>
    </div>
  );
}

type UserDraft = Partial<AdminUser> & { email: string };
const NEW_USER: UserDraft = { email: "", role: "member", discipline: "planner" };

/** 팀원 목록: 읽는 줄에서는 글자만 보이고, 「편집」을 누른 줄만 그 자리에서 입력란이 열린다 */
function TeamCard({ users, lost, toast, reload }: { users: UsersPayload | null; lost: string; toast: Toast; reload: () => Promise<boolean> }) {
  const [open, setOpen] = useState("");
  const mine = useAccount()?.email;
  const rows = users?.users.filter((u) => u.account_status !== "pending") ?? [];
  const show = (key: string) => setOpen((v) => (v === key ? "" : key));
  /** 고친 칸만 보낸다: 그 사이 다른 관리자가 바꾼 값을 되돌리지 않는다 */
  const save = async (email: string, changed: Partial<AdminUser>) => {
    if (changed.is_active === false && !(await ask({ title: "이 계정을 정지할까요?", body: `${email}\n등록된 PC와 토큰이 모두 해제됩니다. 산출물과 기록은 남습니다.`, ok: "계정 정지", danger: true }))) return;
    try { await api.putUser(email, changed); setOpen(""); await reload(); toast(`저장했습니다: ${email}`, "ok"); }
    catch (e: any) { toast(e.message, "err"); }
  };
  const remove = async (email: string) => {
    try { await api.deleteUser(email); setOpen(""); await reload(); toast(`팀원 목록에서 뺐습니다: ${email}`, "ok"); } catch (e: any) { toast(e.message, "err"); }
  };
  const sync = async (): Promise<boolean> => {
    try {
      const r = await api.syncSlackMembers();
      toast(r.ok ? `Slack 팀원 ${r.added}명을 새로 넣고 ${r.updated}명을 고쳤습니다.` : (r.message || "Slack이 연결되어 있지 않습니다."), r.ok ? "ok" : "info");
      await reload();
      return !!r.ok;
    } catch (e: any) { toast(e.message, "err"); return false; }
  };
  return (
    <Card title={<>팀원 {rows.length > 0 && <span className="sec-n num">{rows.length}</span>}</>} right={<>
      <ActionButton className="btn-quiet" done="맞춤" onAction={sync}>Slack 팀원과 맞추기</ActionButton>
      <button className="btn-ghost" aria-expanded={open === "new"} onClick={() => show("new")}><Plus className="h-4 w-4" />팀원 추가</button>
    </>}>
      {users && <Fold open={open === "new"} lazy><div className="border-b border-line pt-4"><UserForm from={NEW_USER} isNew roles={users.roles} onSave={save} onCancel={() => setOpen("")} /></div></Fold>}
      {!users ? <LoadState what="팀원 목록을" lost={lost} retry={reload} rows={5} cols={[2.4, 14, 6, 8]} /> : rows.length === 0 ? (
        <Empty art="team" compact>{users.approval_required ? "등록된 팀원이 없습니다. 새 사용자는 승인한 뒤 들어올 수 있습니다." : `등록된 팀원이 없습니다. 등록하지 않은 이메일은 「${roleName(users.default_role)}」 역할로 들어옵니다.`}</Empty>
      ) : (
        <ul className="roster" style={{ "--cols": "minmax(0,1.5fr) minmax(0,0.9fr) minmax(0,1.1fr) 4.2rem auto" } as CSSProperties}>
          {rows.map((u) => (
            <li key={u.email} data-open={open === u.email || undefined}>
              <div className="roster-row">
                <div className="flex items-center gap-3"><PersonAvatar name={u.display_name || u.email} size={32} me={u.email === mine} /><span className="min-w-0"><b>{u.display_name || <Soft>{u.email}</Soft>}</b><small><Soft>{u.email}</Soft></small></span></div>
                <div>{(u.role !== "lead" || u.discipline !== "lead") && <span className="mr-2">{DISCIPLINE_LABEL[u.discipline] ?? u.discipline}</span>}{u.role === "lead" && <Word tone="lead" className="font-semibold">팀장</Word>}</div>
                <div className="text-fg-muted">{u.slack_user_id ? <span className="num">Slack {u.slack_user_id}</span> : "Slack 연결 전"}{u.auth_origin === "slack_synced" && <small>Slack에서 가져옴</small>}</div>
                <div>{!u.is_active && <Word shape="idle">{u.account_status === "rejected" ? "거절" : "정지"}</Word>}</div>
                <button className="btn-quiet" aria-expanded={open === u.email} aria-label={`${u.display_name || u.email} 편집`} onClick={() => show(u.email)}>편집<ChevronDown className="roster-turn h-4 w-4" aria-hidden /></button>
              </div>
              <Fold open={open === u.email} lazy><UserForm from={u} roles={users.roles} onSave={save} onRemove={() => remove(u.email)} onCancel={() => setOpen("")} /></Fold>
            </li>
          ))}
        </ul>
      )}
      {!!users?.lead_emails.length && <p className="border-t border-line px-5 py-2.5 text-xs text-fg-muted max-md:px-4">.env 의 LEAD_EMAILS 에 적은 사람은 목록에 없어도 팀장입니다: {users.lead_emails.join(", ")}</p>}
    </Card>
  );
}

function UserForm({ from, isNew = false, roles, onSave, onRemove, onCancel }: {
  from: UserDraft; isNew?: boolean; roles: string[]; onSave: (email: string, changed: Partial<AdminUser>) => Promise<void>; onRemove?: () => void; onCancel: () => void;
}) {
  const [draft, setDraft] = useState<UserDraft>({ ...from });
  const { armed, twice } = useArmed<"remove">();
  const set = (patch: Partial<AdminUser>) => setDraft((d) => ({ ...d, ...patch }));
  const { email, ...now } = draft;
  const changed: Partial<AdminUser> = isNew ? now : Object.fromEntries(Object.entries(now).filter(([k, v]) => v !== from[k as keyof UserDraft]));
  return (
    <div className="roster-form">
      {isNew && <label className="block"><span className="label">회사 이메일</span><input className="input" type="email" value={email} onChange={(e) => set({ email: e.target.value })} /></label>}
      <label className="block"><span className="label">이름</span><input className="input" value={draft.display_name ?? ""} onChange={(e) => set({ display_name: e.target.value })} /></label>
      <label className="block"><span className="label">Slack ID</span><input className="input" placeholder="U0123ABC" value={draft.slack_user_id ?? ""} onChange={(e) => set({ slack_user_id: e.target.value })} /></label>
      <label className="block"><span className="label">직군</span><select className="input" value={draft.discipline} onChange={(e) => set({ discipline: e.target.value })}>{Object.entries(DISCIPLINE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
      <label className="block"><span className="label">역할</span><select className="input" value={draft.role} onChange={(e) => set({ role: e.target.value })}>{roles.map((r) => <option key={r} value={r}>{roleName(r)}</option>)}</select></label>
      <div className="roster-end">
        {!isNew && (
          <label className="flex cursor-pointer items-center gap-2 text-sm text-fg-secondary">
            <button role="switch" aria-checked={!!draft.is_active} aria-label="계정 사용" className="switch" onClick={() => set({ is_active: !draft.is_active })}><span className="switch-thumb" aria-hidden /></button>{draft.is_active ? "계정 사용 중" : "계정 정지"}
          </label>
        )}
        <span>
          {onRemove && <button className={`btn-quiet ${armed ? "is-armed" : ""}`} title="승인제가 꺼져 있으면 기본 역할로 다시 들어올 수 있습니다" onClick={twice("remove", onRemove)}><Trash2 className="h-4 w-4" />{armed ? "한 번 더 누르면 빠집니다" : "목록에서 빼기"}</button>}
          <button className="btn-quiet" onClick={onCancel}>취소</button>
          <button className="btn-primary" disabled={!email.includes("@") || Object.keys(changed).length === 0} onClick={() => void onSave(email.trim(), changed)}><Save className="h-4 w-4" />{isNew ? "추가" : "저장"}</button>
        </span>
      </div>
    </div>
  );
}

function ProfileRow({ p, onSave }: { p: WorkProfile; onSave: (note: string) => Promise<boolean> }) {
  const [note, setNote] = useState(p.lead_notes || "");
  const weights = Object.entries(p.action_weights || {}).sort((a, b) => b[1] - a[1]);
  const facts = ([["주로 쓰는 곳", CHANNEL_LABEL[p.preferred_channel] ?? p.preferred_channel], ["일하는 방식", RHYTHM_LABEL[p.work_rhythm] ?? p.work_rhythm],
    ["잘하는 일", p.strengths?.join(" · ")], ["반복된 병목", p.bottleneck_patterns?.join(" · ")],
    ["제안 반응", weights.map(([k, v]) => `${suggestionName(k)} ${Number(v).toFixed(2)}`).join(" · ")]] as [string, string | undefined][]).filter(([, v]) => v);
  return (
    <li className="profile">
      <p className="flex items-center gap-2"><PersonTag email={p.email} name={p.display_name || p.email} size={24} className="text-sm font-semibold text-fg-strong" /><span className="shrink-0">{DISCIPLINE_LABEL[p.discipline] ?? p.discipline} · {roleName(p.role)}</span></p>
      <dl className="facts">{facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd className={k === "제안 반응" ? "num" : undefined} title={k === "제안 반응" ? "1보다 크면 자주 실행하고 작으면 자주 넘긴 제안입니다" : undefined}>{v}</dd></div>)}</dl>
      <label className="block"><span className="label">코칭 메모 (AI의 다음 작업 제안과 브리핑에 반영)</span>
        <span className="flex items-end gap-2">
          <textarea rows={2} className="input flex-1 text-sm" placeholder="예: 회로 리뷰는 열해석 수치와 BOM 단가를 먼저 보여 줄 것" value={note} onChange={(e) => setNote(e.target.value)} />
          <ActionButton icon={<Save className="h-4 w-4" />} done="저장됨" disabled={note === (p.lead_notes || "")} onAction={() => onSave(note)}>저장</ActionButton>
        </span></label>
    </li>
  );
}

function CopilotQuality() {
  const { data, lost, load } = useLoad(api.copilotQuality);
  if (!data) return <Card title="코파일럿 품질"><LoadState what="코파일럿 기록을" lost={lost} retry={load} rows={4} /></Card>;
  // 최근 7일을 빠짐없이 세운다. 알리지 않은 날은 빈 칸으로 남는다(서버는 알린 날만 준다)
  const pushes = Array.from({ length: 7 }, (_, i) => new Date(Date.now() - (6 - i) * 864e5).toISOString().slice(0, 10)).map((day) => ({ day, n: data.pushes.find((p) => p.day === day)?.n ?? 0 }));
  const missed = data.rows.reduce((n, r) => n + r.missed, 0), shown = data.rows.reduce((n, r) => n + r.n, 0);
  const model = data.models[0];
  const place = (position: number) => (position ? `${position}번째` : "먼저 알림");
  return (
    <Card title="코파일럿 품질">
      <StatStrip band label="코파일럿 품질" items={[
        { key: "shown", label: "보여 준 제안", value: shown, unit: "건" },
        { key: "push", label: "먼저 알린 횟수", value: pushes.reduce((n, p) => n + p.n, 0), unit: "건",
          note: <MiniBars className="w-16" values={pushes.map((p) => p.n)} label={`날짜별 알림 ${pushes.map((p) => `${fmtDay(p.day)} ${p.n}건`).join(", ")}`} titleOf={(i) => `${fmtDay(pushes[i].day)} ${pushes[i].n}건`} /> },
        { key: "missed", label: "놓친 고객 약속", value: missed, unit: "건", note: missed ? "첫 제안에서 빠짐" : undefined, tone: "warn", title: "기한을 넘겼는데 첫 번째 제안에 올리지 않은 고객 약속입니다" },
        { key: "model", label: "최근 학습", value: model ? fmtDay(model.trained_at) : "", note: model ? (model.model_id === "rejected" ? "더 낫지 않아 기존 모델 유지" : "새 모델 적용") : "자료를 모으는 중" },
      ]} />
      {data.rows.length === 0 ? <Empty art="ai" compact>아직 보여 준 제안이 없습니다.</Empty> : (
        <div className="overflow-x-auto border-t border-line">
          <table className="w-full text-sm">
            <thead className="thead-band"><tr className="border-b border-line"><th scope="col" className="th !pl-5">제안</th><th scope="col" className="th" data-tucked>보인 자리</th><th scope="col" className="th th-num" data-tucked>보인 횟수</th><th scope="col" className="th th-num">24시간 안에 실행</th><th scope="col" className="th th-num !pr-5">보고 지나침</th></tr></thead>
            <tbody className="divide-y divide-line">
              {data.rows.map((r) => (
                <tr key={r.cand_type + r.position}><td className="td !pl-5 text-fg max-md:!pl-4">{suggestionName(r.cand_type)}<small className="num" data-tuck>{place(r.position)} · {r.n}번 보임</small></td><td className="td text-fg-muted" data-tucked>{place(r.position)}</td>
                  <td className="td td-num" data-tucked>{r.n}</td><td className="td td-num"><b className="font-semibold text-fg-strong">{r.executed}%</b></td><td className="td td-num !pr-5 text-fg-secondary">{r.ignored}%</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

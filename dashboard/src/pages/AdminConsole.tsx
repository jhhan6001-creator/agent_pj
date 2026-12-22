// v0.6 팀장 전용 관리자 모드
// 1. RAG DB 카테고리 현황 맵 & 정화 콘솔   2. API 비용·토큰 관제   3. 팀원 매핑 & 동적 권한 설정 (+ 과제 비공개)
import { useEffect, useState } from "react";
import { Eye, Plus, Save, Trash2 } from "lucide-react";
import { IconKey, IconKnowledge, IconRefresh, IconUser } from "../components/icons/AxIcons";
import { api, DISCIPLINE_LABEL, includeTest, setIncludeTest, type AdminUser, type Project, type WorkProfile } from "../api/client";
import ActionButton from "../components/ActionButton";
import ProviderAdmin from "./ProviderAdmin";
import CostPanel from "../components/CostPanel";
import RagCategoryMap from "../components/RagCategoryMap";
import AdminMonitor from "../components/AdminMonitor";
import ReferenceVaultPanel from "../components/ReferenceVaultPanel";
import ToolchainPanel from "../components/ToolchainPanel";
import { SubNav } from "../components/SubNav";
import { Card, Empty } from "../components/ui";
import { useAuth } from "../context/AuthContext";

type Section = "quality" | "monitor" | "providers" | "rag" | "cost" | "access" | "vault" | "toolchain";

export default function AdminConsole({ tick, projects, toast, reloadProjects }: {
  tick: number; projects: Project[]; toast: (t: string, tone?: "info" | "ok" | "err") => void; reloadProjects: () => void;
}) {
  const { can, me } = useAuth();
  const sections: { id: Section; label: string; show: boolean; locked?: boolean }[] = [
    // 1.16.0 Engine 2.6 통합 관제 (계정 · 접속 / 공용 API 비용 / 로컬 DB · 자산 / 저활용 진단)
    { id: "monitor", label: "시스템 관제", show: can("manage_users_permissions") },
    { id: "quality", label: "코파일럿 품질", show: can("manage_users_permissions") },
    { id: "rag", label: "RAG DB 맵 · 정화", show: can("view_rag_map") },
    { id: "cost", label: "API 비용 · 토큰", show: can("view_api_costs") },
    { id: "providers", label: "AI 연결 현황", show: can("manage_users_permissions") },
    { id: "access", label: "팀원 · 권한 설정", show: can("manage_users_permissions") },
    // 코어 PR 2: role === lead 와 manage_reference_vault 를 모두 만족할 때만 탭 자체를 렌더한다
    { id: "vault", label: "사내 기준 자료실", locked: true, show: me?.role === "lead" && can("manage_reference_vault") },
    // 코어 PR 3: 공학 툴체인 (팀장 전용, 서버도 role == lead 이중 확인)
    { id: "toolchain", label: "공학 툴체인", locked: true, show: can("manage_users_permissions") && me?.role === "lead" },
  ];
  const visible = sections.filter((s) => s.show);
  const [sec, setSec] = useState<Section>(visible[0]?.id ?? "rag");
  const [withTest, setWithTest] = useState(includeTest()); // v0.62
  if (visible.length === 0) return <Card><Empty>관리자 권한이 없습니다.</Empty></Card>;
  const cur = visible.some((s) => s.id === sec) ? sec : visible[0].id;

  return (
    // 4.15.0 10.10: 세 겹 분할 선택 대신 장소(PageTabs) · 장소(SubNav) · 보기(SegTabs)
    <div className="flex gap-6 max-lg:flex-col">
      <SubNav label="관리자 콘솔 구역" value={cur} onChange={setSec}
        items={visible.map((s) => ({ id: s.id, label: s.label, locked: s.locked }))} />
      <div className="min-w-0 flex-1 space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <label className="ml-auto flex cursor-pointer items-center gap-2 px-3 text-xs text-fg-muted"
          title="v03_test · pc_mock · rf-demo.* 같은 테스트/목업 데이터를 과제 목록과 RAG 맵에 함께 보여줍니다 (이 브라우저에만 적용)">
          <input type="checkbox" checked={withTest} onChange={(e) => {
            setIncludeTest(e.target.checked);
            setWithTest(e.target.checked);
            reloadProjects();
          }} />
          [테스트 항목 포함]
        </label>
      </div>
      {cur === "monitor" && <AdminMonitor projects={projects} toast={toast} go={(j) => setSec(j)} />}
      {cur === "quality" && <CopilotQuality />}
      {cur === "rag" && <RagCategoryMap key={String(withTest)} tick={tick} projects={projects} toast={toast} />}
      {cur === "cost" && <CostPanel tick={tick} projects={projects} />}
      {cur === "providers" && <ProviderAdmin />}
      {cur === "vault" && <ReferenceVaultPanel toast={toast} />}
      {cur === "toolchain" && <ToolchainPanel toast={toast} />}
      {cur === "access" && <AccessPanel projects={projects} toast={toast} reloadProjects={reloadProjects} />}
      </div>
    </div>
  );
}

function AccessPanel({ projects, toast, reloadProjects }: {
  projects: Project[]; toast: (t: string, tone?: "info" | "ok" | "err") => void; reloadProjects: () => void;
}) {
  const { reload: reloadAuth, setPreview, me } = useAuth();
  const [perms, setPerms] = useState<{ roles: Record<string, Record<string, boolean>>; labels: Record<string, string>; locked: string[][]; saved_path: string } | null>(null);
  const [users, setUsers] = useState<Awaited<ReturnType<typeof api.users>> | null>(null);
  const [draft, setDraft] = useState<Partial<AdminUser> & { email: string }>({ email: "", role: "member", discipline: "planner" });
  const [edits, setEdits] = useState<Record<string, Partial<AdminUser>>>({});
  const [profiles, setProfiles] = useState<{ items: WorkProfile[]; profiles_dir: string } | null>(null);
  const [noteEdits, setNoteEdits] = useState<Record<string, string>>({});
  const [refreshingProfiles, setRefreshingProfiles] = useState(false);

  /** 권한 · 팀원 · 업무 성향을 함께 다시 읽는다. 권한이나 팀원을 못 읽으면 false */
  const load = async (): Promise<boolean> => {
    const failed = (e: any) => { toast(e.message, "err"); return false; };
    const [perm, team] = await Promise.all([
      api.permissions().then((r) => { setPerms(r); return true; }).catch(failed),
      api.users().then((r) => { setUsers(r); return true; }).catch(failed),
      api.workProfiles().then(setProfiles).catch(() => {}),
    ]);
    return perm && team;
  };
  useEffect(() => { void load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const refreshProfiles = async () => {
    setRefreshingProfiles(true);
    try {
      const r = await api.refreshWorkProfiles();
      setProfiles((prev) => ({ items: r.items, profiles_dir: prev?.profiles_dir ?? "workspace/_profiles" }));
      toast(`팀원 업무 성향 메모리 ${r.count}명 최신화 완료 (팀장 PC 로컬 저장)`, "ok");
    } catch (e: any) { toast(e.message, "err"); }
    finally { setRefreshingProfiles(false); }
  };

  const saveLeadNote = async (email: string) => {
    try {
      const note = noteEdits[email] ?? "";
      const updated = await api.saveWorkProfileNotes(email, note);
      setProfiles((prev) => prev ? { ...prev, items: prev.items.map((p) => p.email === email ? updated : p) } : prev);
      setNoteEdits((prev) => { const n = { ...prev }; delete n[email]; return n; });
      toast(`${email} 팀장 코칭 메모 저장 (제안 정확도에 즉시 반영)`, "ok");
    } catch (e: any) { toast(e.message, "err"); }
  };

  const toggle = async (role: string, key: string, val: boolean) => {
    try {
      const r = await api.putPermissions({ [role]: { [key]: val } });
      setPerms((p) => (p ? { ...p, roles: r.roles } : p));
      toast(`${role} · ${perms?.labels[key]} → ${val ? "공개" : "차단"} (즉시 반영)`, "ok");
      reloadAuth();
    } catch (e: any) { toast(e.message, "err"); }
  };
  const saveUser = async (email: string, body: Partial<AdminUser>) => {
    if (body.is_active === false && !window.confirm(email + " 계정을 정지하고 등록된 PC와 토큰을 해제할까요?")) return;
    try { await api.putUser(email, body); toast(`${email} 저장`, "ok"); setEdits((e) => { const n = { ...e }; delete n[email]; return n; }); load(); }
    catch (e: any) { toast(e.message, "err"); }
  };
  const delUser = async (email: string) => {
    if (!window.confirm(`${email} 매핑을 삭제할까요? 승인제가 꺼져 있으면 기본 역할로 다시 접근할 수 있습니다.`)) return;
    try { await api.deleteUser(email); load(); } catch (e: any) { toast(e.message, "err"); }
  };
  const setPrivate = async (p: Project, v: boolean) => {
    try { await api.setPrivate(p.project_id, v); toast(`${p.project_name}: ${v ? "비공개" : "공개"}`, "ok"); reloadProjects(); }
    catch (e: any) { toast(e.message, "err"); }
  };

  const pending = users?.users.filter(u => u.account_status === "pending") ?? [];
  const decide = async (email: string, approve: boolean) => {
    if (!window.confirm(email + (approve ? " 계정을 팀원으로 승인할까요?" : " 가입을 거절할까요?"))) return;
    try {
      if (approve) await api.approveSignup(email);
      else await api.rejectSignup(email);
      load();
    } catch (e: any) { toast(e.message, "err"); }
  };
  const keys = perms ? Object.keys(perms.labels) : [];
  const roles = perms ? Object.keys(perms.roles) : [];
  const locked = (r: string, k: string) => !!perms?.locked.some(([lr, lk]) => lr === r && lk === k);

  return (
    <div className="grid gap-5 2xl:grid-cols-2">
      {users && <div className="2xl:col-span-2">
        <Card title="가입 승인" icon={<IconUser className="h-4 w-4 text-accent-icon" />}>
          <div className="space-y-3 p-4 text-sm">
            <div className="flex flex-wrap items-center gap-3">
              <strong>승인제 {users.approval_required ? "사용 중" : "꺼짐"}</strong>
              <span>대기 {pending.length}명 · 활성 {users.users.filter(u => u.is_active).length}명</span>
              <button className="btn-ghost ml-auto" onClick={async () => {
                try {
                  const r = await api.syncSlackMembers();
                  toast(r.ok ? `Slack 팀원 동기화 완료 (신규 ${r.added}명 · 갱신 ${r.updated}명)` : (r.message || "Slack 미연결"), r.ok ? "ok" : "info");
                  load();
                } catch (e: any) { toast(e.message, "err"); }
              }}>Slack 팀원 동기화</button>
              <ActionButton icon={<IconRefresh className="h-4 w-4" />} done="새로 불러왔습니다" onAction={load}>새로고침</ActionButton>
              <button className="btn-primary" onClick={async () => {
                if (!window.confirm(users.approval_required
                  ? "미등록 이메일에 다시 기본 역할을 부여하고 미등록 Slack 사용자의 접근을 허용할까요?"
                  : "미등록 사용자의 접근을 차단합니다. 기존 팀원의 이메일과 Slack ID를 등록했나요?")) return;
                try { await api.setApproval(!users.approval_required); load(); }
                catch (e: any) { toast(e.message, "err"); }
              }}>{users.approval_required ? "승인제 끄기" : "승인제 켜기"}</button>
            </div>
            <p className="text-xs text-fg-muted">회사 로그인과 팀원 매핑을 먼저 확인하세요. 승인하면 팀원으로 시작합니다. Slack은 아래에서 ID를 등록한 뒤 사용할 수 있습니다.</p>
            {pending.map(u => <div key={u.email} className="flex flex-wrap items-center gap-3 border-t border-line pt-3">
              <span>{u.email}</span><span className="text-xs text-fg-muted">{new Date(u.created_at).toLocaleString("ko-KR")}</span>
              <button className="btn-primary ml-auto" onClick={() => decide(u.email, true)}>팀원 승인</button>
              <button className="btn-danger" onClick={() => decide(u.email, false)}>거절</button>
            </div>)}
          </div>
        </Card>
      </div>}
      <Card title="역할별 세부 권한 (토글하면 즉시 반영)" icon={<IconKey className="h-4 w-4 text-warn" />}
        right={me?.local && (
          <button className="btn-ghost py-0.5 text-xs font-normal" onClick={() => setPreview("member")} title="이 PC 에서 팀원 권한 화면으로 전환해 확인">
            <Eye className="h-3.5 w-3.5" />팀원 화면 미리보기
          </button>
        )}>
        {!perms ? <Empty>불러오는 중…</Empty> : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead><tr><th className="th">항목</th>{roles.map((r) => <th key={r} className="th text-center">{r === "lead" ? "팀장(lead)" : r === "member" ? "팀원(member)" : r}</th>)}</tr></thead>
              <tbody>
                {keys.map((k) => (
                  <tr key={k} className="border-t border-line">
                    <td className="td"><div className="text-fg">{perms.labels[k]}</div><div className="font-mono text-xs text-fg-muted">{k}</div></td>
                    {roles.map((r) => {
                      const on = !!perms.roles[r]?.[k];
                      const lk = locked(r, k);
                      return (
                        <td key={r} className="td text-center">
                          <button role="switch" aria-checked={on} aria-label={`${r} ${perms.labels[k]}`} disabled={lk}
                            onClick={() => toggle(r, k, !on)} title={lk ? "관리자 모드 잠김 방지를 위해 고정" : ""}
                            className="switch align-middle">
                            <span className="switch-thumb" aria-hidden />
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="px-4 py-2 text-xs text-fg-muted">저장 위치: {perms.saved_path} (기본값은 config/permissions.json). 코드 수정·재시작 없이 바로 적용됩니다.</p>
          </div>
        )}
      </Card>

      <div className="space-y-5">
        <Card title="팀원 매핑 (이메일 Slack ID 직군 역할)" icon={<IconUser className="h-4 w-4 text-warn" />}>
          {!users ? <Empty>불러오는 중…</Empty> : (
            <div className="space-y-3 p-4">
              <div className="grid gap-2 md:grid-cols-[1.4fr_1fr_1fr_90px_100px_auto]">
                <input className="input" placeholder="이메일 (Cloudflare 로그인)" value={draft.email} onChange={(e) => setDraft({ ...draft, email: e.target.value })} />
                <input className="input" placeholder="Slack ID (U0123…)" value={draft.slack_user_id ?? ""} onChange={(e) => setDraft({ ...draft, slack_user_id: e.target.value })} />
                <input className="input" placeholder="표시 이름" value={draft.display_name ?? ""} onChange={(e) => setDraft({ ...draft, display_name: e.target.value })} />
                <select className="input" value={draft.discipline} onChange={(e) => setDraft({ ...draft, discipline: e.target.value })}>
                  {Object.entries(DISCIPLINE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
                <select className="input" value={draft.role} onChange={(e) => setDraft({ ...draft, role: e.target.value })}>
                  {users.roles.map((r) => <option key={r} value={r}>{r}</option>)}
                </select>
                <button className="btn-primary" disabled={!draft.email.includes("@")}
                  onClick={() => { const { email, ...rest } = draft; saveUser(email, rest).then(() => setDraft({ email: "", role: "member", discipline: "planner" })); }}>
                  <Plus className="h-4 w-4" />추가
                </button>
              </div>
              {users.users.length === 0 ? <Empty>등록된 팀원이 없습니다. {users.approval_required ? "신규 사용자는 승인 후 이용할 수 있습니다." : "미등록 이메일의 기본 역할은 " + users.default_role + "입니다."}</Empty> : (
                <table className="w-full">
                  <thead><tr><th className="th">이메일</th><th className="th">Slack ID</th><th className="th">이름</th><th className="th">직군</th><th className="th">역할</th><th className="th">활성</th><th className="th" /></tr></thead>
                  <tbody>
                    {users.users.filter(u => u.account_status !== "pending").map((u) => {
                      const e = { ...u, ...edits[u.email] };
                      const set = (patch: Partial<AdminUser>) => setEdits((x) => ({ ...x, [u.email]: { ...x[u.email], ...patch } }));
                      return (
                        <tr key={u.email} className="border-t border-line">
                          <td className="td text-xs">
                            <div>{u.email}</div>
                            {u.auth_origin === "slack_synced" && <span className="tag mt-0.5">Slack 자동 권한</span>}
                          </td>
                          <td className="td"><input className="input py-0.5 text-xs" value={e.slack_user_id} onChange={(ev) => set({ slack_user_id: ev.target.value })} /></td>
                          <td className="td"><input className="input py-0.5 text-xs" value={e.display_name} onChange={(ev) => set({ display_name: ev.target.value })} /></td>
                          <td className="td"><select className="input py-0.5 text-xs" value={e.discipline} onChange={(ev) => set({ discipline: ev.target.value })}>
                            {Object.entries(DISCIPLINE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></td>
                          <td className="td"><select className="input py-0.5 text-xs" value={e.role} onChange={(ev) => set({ role: ev.target.value })}>
                            {users.roles.map((r) => <option key={r} value={r}>{r}</option>)}</select></td>
                          <td className="td"><label className="flex items-center gap-1 whitespace-nowrap text-xs">{e.is_active ? "활성" : u.account_status === "rejected" ? "거절" : "정지"}<input type="checkbox" className="h-4 w-4 accent-accent-solid" checked={e.is_active} onChange={(ev) => set({ is_active: ev.target.checked })} /></label></td>
                          <td className="td"><div className="flex gap-1">
                            <button className="btn-ghost py-0.5 text-xs" disabled={!edits[u.email]} onClick={() => saveUser(u.email, edits[u.email])}><Save className="h-3.5 w-3.5" /></button>
                            <button className="text-fg-muted hover:text-danger" onClick={() => delUser(u.email)}><Trash2 className="h-4 w-4" /></button>
                          </div></td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              )}
              {users.lead_emails.length > 0 && <p className="text-xs text-fg-muted">.env LEAD_EMAILS (표에 없어도 팀장): {users.lead_emails.join(", ")}</p>}
            </div>
          )}
        </Card>

        <Card title="과제 공개 범위" icon={<IconKey className="h-4 w-4 text-warn" />}>
          {projects.length === 0 ? <Empty>과제가 없습니다.</Empty> : (
            <ul className="divide-y divide-line">
              {projects.map((p) => (
                <li key={p.project_id} className="flex items-center gap-3 px-4 py-2 text-sm">
                  <span className="min-w-0 flex-1 truncate text-fg">{p.project_name} {p.channel_name && <span className="text-xs text-fg-muted">{p.channel_name}</span>}</span>
                  <label className="flex items-center gap-2 text-xs text-fg-muted">
                    <input type="checkbox" className="h-4 w-4 accent-warn-icon" checked={!!p.is_private} onChange={(e) => setPrivate(p, e.target.checked)} />
                    비공개 (팀원 숨김)
                  </label>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      {/* Engine 2.8: 팀장 PC 로컬 전용 개인별 업무 성향 메모리 */}
      <div className="2xl:col-span-2">
        <Card
          title="업무 성향 메모리 (팀장 PC 로컬 전용)"
          icon={<IconKnowledge className="h-4 w-4 text-accent-icon" />}
          right={
            <button className="btn-primary py-1 text-xs" disabled={refreshingProfiles} onClick={refreshProfiles}>
              <IconRefresh className={`h-3.5 w-3.5 ${refreshingProfiles ? "animate-spin motion-reduce:animate-none" : ""}`} />
              {refreshingProfiles ? "분석 중…" : "전체 팀원 메모리 최신화"}
            </button>
          }
        >
          <div className="space-y-3 p-4">
            <p className="text-xs text-fg-muted">
              객관적 업무 활동(선호 채널 · 강점 · 반복 병목 패턴 · 제안 실행/무시 가중치)만 팀장 PC 로컬 DB와{" "}
              <code className="font-mono text-fg-secondary">{profiles?.profiles_dir ?? "workspace/_profiles"}</code>에 누적합니다.
              개인 성격 평가는 기록하지 않으며, 관리자 외에는 열람할 수 없습니다.
            </p>
            {!profiles || profiles.items.length === 0 ? (
              <Empty>누적된 업무 성향 메모리가 없습니다. 우측 [전체 팀원 메모리 최신화] 버튼을 눌러 첫 스냅샷을 생성하세요.</Empty>
            ) : (
              <div className="grid gap-3 md:grid-cols-2">
                {profiles.items.map((p) => {
                  const noteVal = noteEdits[p.email] !== undefined ? noteEdits[p.email] : (p.lead_notes || "");
                  const dirty = noteEdits[p.email] !== undefined && noteEdits[p.email] !== (p.lead_notes || "");
                  const weights = Object.entries(p.action_weights || {});
                  return (
                    <div key={p.email} className="rounded-xl border border-line bg-surface-1/60 p-3.5 space-y-2.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <strong className="text-sm text-fg-strong">{p.display_name || p.email}</strong>
                        <span className="rounded bg-overlay/5 px-1.5 py-0.5 text-meta text-fg-secondary">
                          {DISCIPLINE_LABEL[p.discipline] ?? p.discipline} · {p.role}
                        </span>
                        <span className="ml-auto font-mono text-meta text-fg-muted">{p.email}</span>
                      </div>

                      <div className="flex flex-wrap gap-1.5 text-meta">
                        <span className="chip" data-tone="accent">
                          선호 채널: {p.preferred_channel || "balanced"}
                        </span>
                        {p.work_rhythm && (
                          <span className="rounded-md border border-line bg-overlay/5 px-2 py-0.5 text-fg-secondary">
                            {p.work_rhythm}
                          </span>
                        )}
                      </div>

                      {p.strengths?.length > 0 && (
                        <div className="text-xs text-fg-secondary">
                          <span className="text-fg-muted">강점: </span>
                          {p.strengths.join(" · ")}
                        </div>
                      )}
                      {p.bottleneck_patterns?.length > 0 && (
                        <div className="text-xs text-warn/90">
                          <span className="text-fg-muted">반복 병목: </span>
                          {p.bottleneck_patterns.join(" · ")}
                        </div>
                      )}
                      {weights.length > 0 && (
                        <div className="flex flex-wrap gap-1 text-meta">
                          <span className="text-fg-muted">제안 가중치:</span>
                          {weights.map(([k, v]) => (
                            <span key={k} className="rounded bg-overlay/5 px-1.5 py-0.5 font-mono text-fg-secondary">
                              {k}: {Number(v).toFixed(2)}
                            </span>
                          ))}
                        </div>
                      )}

                      <div className="space-y-1.5 pt-1 border-t border-line/60">
                        <label className="block text-meta text-fg-muted">
                          팀장 코칭 지침 메모 (AI 다음 작업 제안·브리핑에 반영)
                        </label>
                        <div className="flex gap-2">
                          <textarea
                            rows={2}
                            className="input flex-1 text-xs"
                            placeholder="예: 회로 리뷰 시 열해석 수치와 BOM 단가를 먼저 요약해서 제안할 것"
                            value={noteVal}
                            onChange={(ev) => setNoteEdits((prev) => ({ ...prev, [p.email]: ev.target.value }))}
                          />
                          <button
                            className="btn-primary self-end py-1.5 text-xs"
                            disabled={!dirty}
                            onClick={() => saveLeadNote(p.email)}
                          >
                            <Save className="h-3.5 w-3.5" />저장
                          </button>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}

function CopilotQuality() {
  const [data,setData] = useState<Awaited<ReturnType<typeof api.copilotQuality>>>();
  const [error,setError] = useState(false);
  useEffect(() => { api.copilotQuality().then(setData).catch(() => setError(true)); }, []);
  return <Card title="코파일럿 품질">
    {!data ? <Empty>{error ? "기록을 불러오지 못했습니다." : "집계 중…"}</Empty> :
      <div className="space-y-3 overflow-x-auto p-4 text-sm">
        <p>팀 전체 알림 수 · {data.pushes.map(x => x.day+" "+x.n+"건").join(" / ") || "기록 없음"}</p>
        <p>기한을 넘긴 고객 약속이 추천에서 빠진 횟수 · {data.rows.reduce((n,r)=>n+r.missed,0)}회</p>
        <p>최근 학습 · {data.models[0] ? data.models[0].trained_at.slice(0,10)+(data.models[0].model_id==="rejected"?" 기존 모델 유지":" 새 모델 적용") : "자료 수집 중"}</p>
        <table className="w-full text-right tabular-nums"><thead><tr><th className="text-left">종류</th><th>위치</th><th>노출</th><th>24시간 내 실행</th><th>본 뒤 무응답</th></tr></thead>
        <tbody>{data.rows.map(r=><tr key={r.cand_type+r.position} className="border-t border-line"><td className="py-2 text-left">{r.cand_type}</td><td>{r.position || "알림"}</td><td>{r.n}</td><td>{r.executed}%</td><td>{r.ignored}%</td></tr>)}</tbody></table>
      </div>}
  </Card>;
}

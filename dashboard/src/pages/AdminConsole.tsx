// v0.6 🔒 팀장 전용 관리자 모드
// 1. RAG DB 카테고리 현황 맵 & 정화 콘솔   2. API 비용·토큰 관제   3. 팀원 매핑 & 동적 권한 설정 (+ 과제 비공개)
import { useEffect, useState } from "react";
import { Eye, KeyRound, Plus, Save, Trash2, UserCog } from "lucide-react";
import { api, DISCIPLINE_LABEL, includeTest, setIncludeTest, type AdminUser, type Project } from "../api/client";
import CostPanel from "../components/CostPanel";
import RagCategoryMap from "../components/RagCategoryMap";
import { Card, Empty } from "../components/ui";
import { useAuth } from "../context/AuthContext";

type Section = "rag" | "cost" | "access";

export default function AdminConsole({ tick, projects, toast, reloadProjects }: {
  tick: number; projects: Project[]; toast: (t: string, tone?: "info" | "ok" | "err") => void; reloadProjects: () => void;
}) {
  const { can } = useAuth();
  const sections: { id: Section; label: string; show: boolean }[] = [
    { id: "rag", label: "RAG DB 맵 · 정화", show: can("view_rag_map") },
    { id: "cost", label: "API 비용 · 토큰", show: can("view_api_costs") },
    { id: "access", label: "팀원 · 권한 설정", show: can("manage_users_permissions") },
  ];
  const visible = sections.filter((s) => s.show);
  const [sec, setSec] = useState<Section>(visible[0]?.id ?? "rag");
  const [withTest, setWithTest] = useState(includeTest()); // v0.62
  if (visible.length === 0) return <Card><Empty>관리자 권한이 없습니다.</Empty></Card>;
  const cur = visible.some((s) => s.id === sec) ? sec : visible[0].id;

  return (
    <div className="space-y-4">
      <div className="flex gap-1 rounded-xl border border-amber-700/40 bg-amber-950/10 p-1">
        {visible.map((s) => (
          <button key={s.id} onClick={() => setSec(s.id)}
            className={`rounded-lg px-4 py-1.5 text-sm ${cur === s.id ? "bg-amber-600/30 text-amber-100 ring-1 ring-amber-500/50" : "text-slate-400 hover:bg-slate-800"}`}>
            {s.label}
          </button>
        ))}
        <label className="ml-auto flex cursor-pointer items-center gap-2 px-3 text-xs text-slate-400"
          title="v03_test · pc_mock · rf-demo.* 같은 테스트/목업 데이터를 과제 목록과 RAG 맵에 함께 보여줍니다 (이 브라우저에만 적용)">
          <input type="checkbox" checked={withTest} onChange={(e) => {
            setIncludeTest(e.target.checked);
            setWithTest(e.target.checked);
            reloadProjects();
          }} />
          [테스트 항목 포함]
        </label>
      </div>
      {cur === "rag" && <RagCategoryMap key={String(withTest)} tick={tick} projects={projects} toast={toast} />}
      {cur === "cost" && <CostPanel tick={tick} projects={projects} />}
      {cur === "access" && <AccessPanel projects={projects} toast={toast} reloadProjects={reloadProjects} />}
    </div>
  );
}

function AccessPanel({ projects, toast, reloadProjects }: {
  projects: Project[]; toast: (t: string, tone?: "info" | "ok" | "err") => void; reloadProjects: () => void;
}) {
  const { reload: reloadAuth, setPreview, me } = useAuth();
  const [perms, setPerms] = useState<{ roles: Record<string, Record<string, boolean>>; labels: Record<string, string>; locked: string[][]; saved_path: string } | null>(null);
  const [users, setUsers] = useState<{ users: AdminUser[]; roles: string[]; lead_emails: string[]; default_role: string } | null>(null);
  const [draft, setDraft] = useState<Partial<AdminUser> & { email: string }>({ email: "", role: "member", discipline: "planner" });
  const [edits, setEdits] = useState<Record<string, Partial<AdminUser>>>({});

  const load = () => {
    api.permissions().then(setPerms).catch((e) => toast(e.message, "err"));
    api.users().then(setUsers).catch((e) => toast(e.message, "err"));
  };
  useEffect(load, []); // eslint-disable-line react-hooks/exhaustive-deps

  const toggle = async (role: string, key: string, val: boolean) => {
    try {
      const r = await api.putPermissions({ [role]: { [key]: val } });
      setPerms((p) => (p ? { ...p, roles: r.roles } : p));
      toast(`${role} · ${perms?.labels[key]} → ${val ? "공개" : "차단"} (즉시 반영)`, "ok");
      reloadAuth();
    } catch (e: any) { toast(e.message, "err"); }
  };
  const saveUser = async (email: string, body: Partial<AdminUser>) => {
    try { await api.putUser(email, body); toast(`${email} 저장`, "ok"); setEdits((e) => { const n = { ...e }; delete n[email]; return n; }); load(); }
    catch (e: any) { toast(e.message, "err"); }
  };
  const delUser = async (email: string) => {
    if (!window.confirm(`${email} 매핑을 삭제할까요?`)) return;
    try { await api.deleteUser(email); load(); } catch (e: any) { toast(e.message, "err"); }
  };
  const setPrivate = async (p: Project, v: boolean) => {
    try { await api.setPrivate(p.project_id, v); toast(`${p.project_name}: ${v ? "비공개" : "공개"}`, "ok"); reloadProjects(); }
    catch (e: any) { toast(e.message, "err"); }
  };

  const keys = perms ? Object.keys(perms.labels) : [];
  const roles = perms ? Object.keys(perms.roles) : [];
  const locked = (r: string, k: string) => !!perms?.locked.some(([lr, lk]) => lr === r && lk === k);

  return (
    <div className="grid gap-5 2xl:grid-cols-2">
      <Card title="역할별 세부 권한 (토글하면 즉시 반영)" icon={<KeyRound className="h-4 w-4 text-amber-300" />}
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
                  <tr key={k} className="border-t border-slate-800">
                    <td className="td"><div className="text-slate-200">{perms.labels[k]}</div><div className="font-mono text-[10px] text-slate-500">{k}</div></td>
                    {roles.map((r) => {
                      const on = !!perms.roles[r]?.[k];
                      const lk = locked(r, k);
                      return (
                        <td key={r} className="td text-center">
                          <button role="switch" aria-checked={on} aria-label={`${r} ${perms.labels[k]}`} disabled={lk}
                            onClick={() => toggle(r, k, !on)} title={lk ? "관리자 모드 잠김 방지를 위해 고정" : ""}
                            className={`relative inline-flex h-5 w-9 items-center rounded-full transition disabled:opacity-50 ${on ? "bg-emerald-500" : "bg-slate-700"}`}>
                            <span className={`inline-block h-4 w-4 rounded-full bg-white shadow transition ${on ? "translate-x-4" : "translate-x-0.5"}`} />
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="px-4 py-2 text-[11px] text-slate-500">저장 위치: {perms.saved_path} (기본값은 config/permissions.json). 코드 수정·재시작 없이 바로 적용됩니다.</p>
          </div>
        )}
      </Card>

      <div className="space-y-5">
        <Card title="팀원 매핑 (이메일 ↔ Slack ID ↔ 직군 ↔ 역할)" icon={<UserCog className="h-4 w-4 text-amber-300" />}>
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
              {users.users.length === 0 ? <Empty>등록된 팀원이 없습니다. 등록하지 않은 이메일은 '{users.default_role}' 역할로 접속됩니다.</Empty> : (
                <table className="w-full">
                  <thead><tr><th className="th">이메일</th><th className="th">Slack ID</th><th className="th">이름</th><th className="th">직군</th><th className="th">역할</th><th className="th">활성</th><th className="th" /></tr></thead>
                  <tbody>
                    {users.users.map((u) => {
                      const e = { ...u, ...edits[u.email] };
                      const set = (patch: Partial<AdminUser>) => setEdits((x) => ({ ...x, [u.email]: { ...x[u.email], ...patch } }));
                      return (
                        <tr key={u.email} className="border-t border-slate-800">
                          <td className="td text-xs">{u.email}</td>
                          <td className="td"><input className="input py-0.5 text-xs" value={e.slack_user_id} onChange={(ev) => set({ slack_user_id: ev.target.value })} /></td>
                          <td className="td"><input className="input py-0.5 text-xs" value={e.display_name} onChange={(ev) => set({ display_name: ev.target.value })} /></td>
                          <td className="td"><select className="input py-0.5 text-xs" value={e.discipline} onChange={(ev) => set({ discipline: ev.target.value })}>
                            {Object.entries(DISCIPLINE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></td>
                          <td className="td"><select className="input py-0.5 text-xs" value={e.role} onChange={(ev) => set({ role: ev.target.value })}>
                            {users.roles.map((r) => <option key={r} value={r}>{r}</option>)}</select></td>
                          <td className="td"><input type="checkbox" className="h-4 w-4 accent-emerald-500" checked={e.is_active} onChange={(ev) => set({ is_active: ev.target.checked })} /></td>
                          <td className="td"><div className="flex gap-1">
                            <button className="btn-ghost py-0.5 text-xs" disabled={!edits[u.email]} onClick={() => saveUser(u.email, edits[u.email])}><Save className="h-3.5 w-3.5" /></button>
                            <button className="text-slate-500 hover:text-rose-400" onClick={() => delUser(u.email)}><Trash2 className="h-4 w-4" /></button>
                          </div></td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              )}
              {users.lead_emails.length > 0 && <p className="text-[11px] text-slate-500">.env LEAD_EMAILS (표에 없어도 팀장): {users.lead_emails.join(", ")}</p>}
            </div>
          )}
        </Card>

        <Card title="과제 공개 범위" icon={<KeyRound className="h-4 w-4 text-amber-300" />}>
          {projects.length === 0 ? <Empty>과제가 없습니다.</Empty> : (
            <ul className="divide-y divide-slate-800">
              {projects.map((p) => (
                <li key={p.project_id} className="flex items-center gap-3 px-4 py-2 text-sm">
                  <span className="min-w-0 flex-1 truncate text-slate-200">{p.project_name} <span className="text-xs text-slate-500">({p.project_id})</span></span>
                  <label className="flex items-center gap-2 text-xs text-slate-400">
                    <input type="checkbox" className="h-4 w-4 accent-amber-500" checked={!!p.is_private} onChange={(e) => setPrivate(p, e.target.checked)} />
                    🔒 비공개 (팀원 숨김)
                  </label>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}

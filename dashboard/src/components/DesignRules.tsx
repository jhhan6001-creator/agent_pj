// v0.85 설계·검토 기준 (구 '경험 규칙' learned_rules) — 팀원 전원 열람 · 신규 제안 / 팀장 확정 · 수정 · 삭제
import { RoleIcon } from "./Glyphs";
import { useCallback, useEffect, useState } from "react";
import { Check, Plus, Trash2, X } from "lucide-react";
import { IconEdit } from "./icons/AxIcons";
import { api, fmtTime, type Project, type Rule } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { Empty, SectionHead } from "./ui";
import { SegChoice } from "./SegTabs";
import { ask } from "../lib/ask";

const DOMAINS = ["general", "hw", "fw", "me", "regulatory"];
export const DOMAIN_LABEL: Record<string, string> = { general: "공통", hw: "회로(HW)", fw: "펌웨어(FW)", me: "기구(ME)", regulatory: "인증·규제" };

function RuleRow({ r, projName, onDone, toast }: { r: Rule; projName: (id: string) => string; onDone: () => void;
  toast: (t: string, tone?: "info" | "ok" | "err") => void }) {
  const { can } = useAuth();
  const lead = can("manage_rules");
  const [edit, setEdit] = useState(false);
  const [text, setText] = useState(r.rule_text);
  const [domain, setDomain] = useState(r.domain);
  const act = async (fn: () => Promise<unknown>, ok: string) => {
    try { await fn(); toast(ok, "ok"); setEdit(false); onDone(); } catch (e: any) { toast(e.message, "err"); }
  };
  return (
    <li className="flex min-h-[3.4667rem] items-start gap-3 px-4 py-3">
      <span className="tag mt-0.5 shrink-0 gap-1"><RoleIcon role={r.domain} size={16} />{DOMAIN_LABEL[r.domain] ?? r.domain}</span>
      {edit ? (
        <div className="flex min-w-0 flex-1 flex-wrap gap-2">
          <select className="input w-36" value={domain} onChange={(e) => setDomain(e.target.value)}>
            {DOMAINS.map((d) => <option key={d} value={d}>{DOMAIN_LABEL[d]}</option>)}
          </select>
          <input className="input min-w-[16rem] flex-1" value={text} onChange={(e) => setText(e.target.value)} />
          <button className="btn-primary" onClick={() => act(() => api.editRule(r.rule_id, { domain, rule_text: text }), "기준을 고쳤습니다.")}>저장</button>
          <button className="btn-ghost" onClick={() => setEdit(false)}>취소</button>
        </div>
      ) : (
        <div className="min-w-0 flex-1">
          <div className="text-sm leading-relaxed text-fg-strong">{r.rule_text}</div>
          <div className="mt-0.5 text-xs text-fg-muted">
            {(r.evidence_count ?? 1) > 1 && <span className="text-warn">근거 {r.evidence_count}회 · </span>}
            {r.source_project_id ? `출처: ${projName(r.source_project_id)} · ` : ""}{fmtTime(r.created_at)}
          </div>
        </div>
      )}
      {lead && !edit && (
        <div className="flex shrink-0 items-center gap-1.5">
          {r.status !== "approved" && (
            <button className="btn-primary py-1 text-xs" onClick={() => act(() => api.approveRule(r.rule_id), "팀 공용 기준으로 확정했습니다. 다음 실행부터 AI 분석에 반영됩니다.")}>
              <Check className="h-3.5 w-3.5" />공용 확정</button>
          )}
          <button aria-label="수정" className="rounded-md p-1.5 text-fg-muted hover:bg-surface-subtle hover:text-fg-strong" title="수정" onClick={() => setEdit(true)}><IconEdit className="h-4 w-4" /></button>
          <button aria-label={r.status === "approved" ? "적용 중지(보관)" : "보류(보관)"} className="rounded-md p-1.5 text-fg-muted hover:bg-surface-subtle hover:text-danger" title={r.status === "approved" ? "적용 중지(보관)" : "보류(보관)"}
            onClick={() => act(() => api.rejectRule(r.rule_id), r.status === "approved" ? "적용을 멈추고 보관했습니다." : "보류(보관)했습니다.")}><X className="h-4 w-4" /></button>
          <button aria-label="삭제" className="rounded-md p-1.5 text-fg-muted hover:bg-surface-subtle hover:text-danger" title="삭제"
            onClick={async () => { if (await ask({ title: "이 기준을 완전히 삭제할까요?", body: r.rule_text, ok: "삭제", danger: true })) act(() => api.deleteRule(r.rule_id), "삭제했습니다."); }}><Trash2 className="h-4 w-4" /></button>
        </div>
      )}
    </li>
  );
}

export default function DesignRules({ tick, projects, toast }: { tick: number; projects: Project[];
  toast: (t: string, tone?: "info" | "ok" | "err") => void }) {
  const { can } = useAuth();
  const [rules, setRules] = useState<Rule[]>([]);
  const [form, setForm] = useState({ domain: "general", text: "", project: "" });
  const [domain, setDomain] = useState("");
  const load = useCallback(() => api.rules().then(setRules).catch(() => undefined), []);
  useEffect(() => { load(); }, [load, tick]);
  const projName = (id: string) => projects.find((p) => p.project_id === id)?.project_name ?? "제목 미정 과제";
  const byDomain = (r: Rule) => !domain || r.domain === domain;
  const proposed = rules.filter((r) => (r.status === "proposed" || (r.status as string) === "pending") && byDomain(r));
  const approved = rules.filter((r) => r.status === "approved" && byDomain(r));

  const propose = async () => {
    if (!form.text.trim()) return;
    try {
      await api.addRule(form.domain, form.text.trim(), form.project);
      toast(can("manage_rules") ? "제안 목록에 올렸습니다. [공용 확정] 을 눌러 적용하세요." : "제안했습니다. 팀장 확정 후 팀 공용 기준이 됩니다.", "ok");
      setForm({ ...form, text: "" });
      load();
    } catch (e: any) { toast(e.message, "err"); }
  };

  return (
    <div className="border border-line bg-surface">
      <SectionHead title={`팀 공용 설계·검토 기준 (${approved.length})`}
        desc="확정 기준은 AI 분석 · 기술 검토에 자동 반영"
        right={<SegChoice label="분야 거르기" size="sm" value={domain} onChange={setDomain} items={["", ...DOMAINS].map((d) => ({ id: d, label: d ? DOMAIN_LABEL[d] : "전체" }))} />} />
      {approved.length === 0 ? <Empty>아직 확정된 기준이 없습니다.</Empty>
        : <ul className="divide-y divide-line">{approved.map((r) => <RuleRow key={r.rule_id} r={r} projName={projName} onDone={load} toast={toast} />)}</ul>}

      <div className="border-t border-line" />
      <SectionHead title={`제안된 기준 (${proposed.length})`}
        desc="누구나 제안 · 팀장이 확정" />
      {can("propose_rules") && (
        <div className="flex flex-wrap gap-2 border-b border-line px-4 py-3">
          <select className="input w-36" value={form.domain} onChange={(e) => setForm({ ...form, domain: e.target.value })}>
            {DOMAINS.map((d) => <option key={d} value={d}>{DOMAIN_LABEL[d]}</option>)}
          </select>
          <select className="input w-56" aria-label="적용 과제" value={form.project} onChange={(e) => setForm({ ...form, project: e.target.value })}>
            <option value="">출처 과제 (선택)</option>
            {projects.map((p) => <option key={p.project_id} value={p.project_id}>{p.project_name}</option>)}
          </select>
          <input className="input min-w-[18rem] flex-1" placeholder="예: RF 전극 표면 온도는 42℃ 를 넘기지 않는다" value={form.text}
            onChange={(e) => setForm({ ...form, text: e.target.value })} onKeyDown={(e) => { if (e.key === "Enter") propose(); }} />
          <button className="btn-ghost" disabled={!form.text.trim()} onClick={propose}><Plus className="h-4 w-4" />신규 기준 제안</button>
        </div>
      )}
      {proposed.length === 0 ? <Empty art="done">검토를 기다리는 제안이 없습니다.</Empty>
        : <ul className="divide-y divide-line">{proposed.map((r) => <RuleRow key={r.rule_id} r={r} projName={projName} onDone={load} toast={toast} />)}</ul>}
    </div>
  );
}

// 탭: AX 두뇌 — 경험 규칙 승격함 + 팀 영구 규칙
// (v0.6: RAG 문서 관리·비용 차트는 🔒 관리자 모드로 이동. 승인/보관 버튼은 manage_rules 권한일 때만)
import { useCallback, useEffect, useState } from "react";
import { BookOpen, Check, Lightbulb, Plus, X } from "lucide-react";
import { api, fmtTime, type Project, type Rule } from "../api/client";
import { Card, Empty } from "../components/ui";
import { useAuth } from "../context/AuthContext";

interface Props {
  tick: number;
  projects: Project[];
  toast: (t: string, tone?: "info" | "ok" | "err") => void;
}

const DOMAINS = ["general", "hw", "fw", "me", "regulatory"];
const DOMAIN_LABEL: Record<string, string> = { general: "공통", hw: "HW", fw: "FW", me: "기구(ME)", regulatory: "규제" };

export default function BrainAndCost({ tick, projects, toast }: Props) {
  const { can } = useAuth();
  const [rules, setRules] = useState<Rule[]>([]);
  const [newRule, setNewRule] = useState({ domain: "general", text: "", project: "" });

  const loadRules = useCallback(() => api.rules().then(setRules).catch(() => undefined), []);
  useEffect(() => { loadRules(); }, [loadRules, tick]);

  // v0.62: 리뷰 반려 · 사람 교정에서 자동 제안된 규칙 (근거 많은 순)
  const pending = rules.filter((r) => r.status === "proposed" || (r.status as string) === "pending");
  const approved = rules.filter((r) => r.status === "approved");

  const act = async (fn: () => Promise<unknown>, ok: string) => {
    try {
      await fn();
      toast(ok, "ok");
      loadRules();
    } catch (e: any) {
      toast(e.message, "err");
    }
  };

  const addRule = async () => {
    if (!newRule.text.trim()) return;
    await act(() => api.addRule(newRule.domain, newRule.text.trim(), newRule.project), "승격 대기함에 등록했습니다.");
    setNewRule({ ...newRule, text: "" });
  };

  const projName = (id: string) => projects.find((p) => p.project_id === id)?.project_name ?? id;

  return (
    <div className="space-y-5">
      <div className="grid gap-5 xl:grid-cols-2">
        <Card title={`경험 규칙 승격함 (대기 ${pending.length})`} icon={<Lightbulb className="h-4 w-4 text-amber-300" />}>
          <div className="space-y-3 p-4">
            <div className="grid grid-cols-[120px_1fr_auto] gap-2">
              <select className="input" value={newRule.domain} onChange={(e) => setNewRule({ ...newRule, domain: e.target.value })}>
                {DOMAINS.map((d) => <option key={d} value={d}>{DOMAIN_LABEL[d]}</option>)}
              </select>
              <input className="input" placeholder="예: RF 전극 표면 온도는 42℃ 를 넘기지 않는다" value={newRule.text}
                onChange={(e) => setNewRule({ ...newRule, text: e.target.value })} onKeyDown={(e) => e.key === "Enter" && addRule()} />
              <button className="btn-ghost" onClick={addRule} disabled={!newRule.text.trim()}><Plus className="h-4 w-4" />제안</button>
            </div>
            {pending.length === 0 ? (
              <div className="rounded-lg border border-dashed border-slate-700 py-6 text-center text-sm text-slate-500">
                승격 대기 중인 규칙이 없습니다. 리뷰 반려 · Slack 교정 피드백에서 자동으로 제안되고, 팀장 Antigravity 의 rd_blackboard.propose_learned_rule 로도 올라옵니다.
              </div>
            ) : pending.map((r) => (
              <div key={r.rule_id} className="rounded-lg border border-amber-700/40 bg-amber-950/20 p-3">
                <div className="flex items-start gap-2">
                  <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[11px] text-slate-300">{DOMAIN_LABEL[r.domain] ?? r.domain}</span>
                  <div className="flex-1 text-sm text-slate-100">{r.rule_text}</div>
                  {(r.evidence_count ?? 1) > 1 && <span className="rounded bg-amber-900/60 px-1.5 py-0.5 text-[11px] text-amber-200"
                    title="같은 교훈이 반복해서 나온 횟수">근거 {r.evidence_count}회</span>}
                </div>
                <div className="mt-2 flex items-center gap-2 text-xs text-slate-500">
                  <span>{r.source_project_id ? `출처: ${projName(r.source_project_id)} · ` : ""}{fmtTime(r.created_at)}</span>
                  {can("manage_rules") && <div className="ml-auto flex gap-2">
                    <button className="btn-ok py-1 text-xs" onClick={() => act(() => api.approveRule(r.rule_id), "팀 영구 규칙으로 승격했습니다. 다음 실행부터 모든 에이전트에 주입됩니다.")}>
                      <Check className="h-3.5 w-3.5" />팀 영구 규칙으로 승격
                    </button>
                    <button className="btn-danger py-1 text-xs" onClick={() => act(() => api.rejectRule(r.rule_id), "규칙을 거절(보관)했습니다.")}>
                      <X className="h-3.5 w-3.5" />거절
                    </button>
                  </div>}
                </div>
              </div>
            ))}
          </div>
        </Card>

        <Card title={`팀 영구 규칙 (${approved.length})`} icon={<BookOpen className="h-4 w-4 text-emerald-400" />}
          right={<span className="text-xs font-normal text-slate-500">에이전트·리뷰어 시스템 프롬프트에 자동 주입</span>}>
          {approved.length === 0 ? <Empty>아직 승격된 규칙이 없습니다.</Empty> : (
            <ul className="max-h-[420px] divide-y divide-slate-800 overflow-y-auto">
              {approved.map((r) => (
                <li key={r.rule_id} className="flex items-start gap-2 px-4 py-2.5 text-sm">
                  <span className="rounded bg-emerald-950 px-1.5 py-0.5 text-[11px] text-emerald-300">{DOMAIN_LABEL[r.domain] ?? r.domain}</span>
                  <span className="flex-1 text-slate-200">{r.rule_text}</span>
                  {(r.evidence_count ?? 1) > 1 && <span className="text-[11px] text-slate-500">근거 {r.evidence_count}회</span>}
                  {can("manage_rules") && <button className="text-slate-500 hover:text-rose-400" title="보관(비활성)"
                    onClick={() => act(() => api.rejectRule(r.rule_id), "규칙을 보관했습니다. 더 이상 주입되지 않습니다.")}>
                    <X className="h-4 w-4" />
                  </button>}
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

    </div>
  );
}

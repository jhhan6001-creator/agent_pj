// v0.7 파이프라인 개선 (팀장 전용) — 개선 추세 KPI · 4대 버킷 개선 대기함 · 모범 과제 · 경험 규칙 · RAG/비용/권한
import { useCallback, useEffect, useState } from "react";
import { api, fmtAgo, type GoldenCase, type ImproveKpis, type Improvement, type Project } from "../api/client";
import { Card, Empty, Kpi } from "../components/ui";
import { useAuth } from "../context/AuthContext";
import AdminConsole from "./AdminConsole";
import BrainAndCost from "./BrainAndCost";

type Sec = "inbox" | "golden" | "rules" | "ops";
const BUCKETS: { id: string; label: string; hint: string }[] = [
  { id: "RETRIEVAL", label: "RAG 검색", hint: "문서를 못 찾았거나 잘못된 청크 → 동의어·약어 사전 확장" },
  { id: "RESEARCH", label: "근거 빈약", hint: "Grade C 남발·핵심 논문/데이터시트 누락 → 필수 검색 기준 강화" },
  { id: "PLANNING", label: "기획·일정", hint: "불필요한 작업·일정 과소추정 → 트랙 WBS 주의점·일정 보정" },
  { id: "ENGINEERING", label: "설계 조건", hint: "기생 성분·온도 한계 누락 → 직군별 영구 체크리스트 규칙" },
];
const pct = (v: number | null | undefined) => (v === null || v === undefined ? "-" : `${Math.round(v * 100)}%`);

function ActionDetail({ imp }: { imp: Improvement }) {
  const a = imp.proposed_action ?? {};
  if (imp.bucket === "RETRIEVAL") {
    return <div className="space-y-0.5">{Object.entries(a.synonyms ?? {}).map(([k, v]) => (
      <div key={k}><span className="text-zinc-200">{k}</span> <span className="text-zinc-500">→</span> {(v as string[]).join(", ")}</div>))}</div>;
  }
  if (imp.bucket === "RESEARCH") return <div>{a.research_query_hint}</div>;
  if (imp.bucket === "PLANNING") {
    return <div>{a.wbs_note}{a.schedule_factor ? <span className="num ml-2 text-zinc-500">일정 보정 ×{a.schedule_factor}</span> : null}</div>;
  }
  return <div><span className="tag mr-1.5">{a.rule_domain}</span>{a.rule_text}</div>;
}

export default function PipelineImprovePage({ projects, tick, toast, reloadProjects }: {
  projects: Project[]; tick: number; toast: (t: string, tone?: "info" | "ok" | "err") => void; reloadProjects: () => void;
}) {
  const { can } = useAuth();
  const [sec, setSec] = useState<Sec>("inbox");
  const [bucket, setBucket] = useState("RETRIEVAL");
  const [items, setItems] = useState<Improvement[]>([]);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [kpis, setKpis] = useState<ImproveKpis | null>(null);
  const [golden, setGolden] = useState<GoldenCase[]>([]);
  const [gPid, setGPid] = useState("");
  const [gLessons, setGLessons] = useState("");
  const names = Object.fromEntries(projects.map((p) => [p.project_id, p.project_name]));

  const load = useCallback(() => {
    if (!can("manage_rules")) return;
    api.improvements("proposed", bucket).then((r) => { setItems(r.items); setCounts(r.counts); }).catch(() => undefined);
    api.improveKpis(30).then(setKpis).catch(() => undefined);
    api.goldenCases().then(setGolden).catch(() => undefined);
  }, [bucket, can]);
  useEffect(() => { load(); }, [load, tick]);

  const act = async (fn: () => Promise<any>, ok: string) => {
    try {
      const r = await fn();
      toast(r?.applied?.length ? `${ok}: ${r.applied.join(" / ")}` : ok, "ok");
      load();
    } catch (e: any) { toast(e.message, "err"); }
  };
  const secs: { id: Sec; label: string; show: boolean }[] = [
    { id: "inbox", label: "재귀적 개선 대기함", show: can("manage_rules") },
    { id: "golden", label: "모범 과제", show: can("manage_rules") },
    { id: "rules", label: "경험 규칙", show: true },
    { id: "ops", label: "RAG DB · 비용 · 권한", show: can("view_rag_map") || can("view_api_costs") || can("manage_users_permissions") },
  ];
  const cur = secs.find((s) => s.id === sec && s.show)?.id ?? secs.find((s) => s.show)?.id ?? "rules";
  const ev = kpis?.evidence;

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-zinc-100">파이프라인 개선</h1>
        <p className="mt-1 text-sm text-zinc-500">리뷰어 반려와 Slack 교정을 4대 오류 버킷으로 나눠 개선안을 제안합니다. 승인하면 RAG 검색 · 리서치 기준 · 기획/일정 · 체크리스트에 바로 반영됩니다.</p>
      </div>
      {kpis && (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <Kpi label="리뷰어 1차 통과율 (30일)" value={pct(kpis.first_pass_rate)} sub={`리뷰 ${kpis.reviewed_tasks}건 기준`} />
          <Kpi label="근거 등급 A/B 비율" value={pct(ev?.ab_ratio)} sub={`A ${ev?.A ?? 0} · B ${ev?.B ?? 0} · C ${ev?.C ?? 0}`} />
          <Kpi label="RAG 검색 인용률" value={pct(kpis.rag_citation_rate)} sub={`에이전트 작업 ${kpis.agent_tasks}건 중`} />
          <Kpi label="승인된 개선 규칙" value={kpis.approved_improvements + kpis.approved_rules}
            sub={`개선안 ${kpis.approved_improvements} · 경험 규칙 ${kpis.approved_rules}`} />
        </div>
      )}
      <div className="flex flex-wrap gap-1 border-b border-line pb-2">
        {secs.filter((s) => s.show).map((s) => (
          <button key={s.id} className={`seg ${cur === s.id ? "seg-on" : ""}`} onClick={() => setSec(s.id)}>{s.label}</button>
        ))}
      </div>

      {cur === "inbox" && (
        <Card>
          <div className="flex flex-wrap gap-1 border-b border-line px-3 py-2">
            {BUCKETS.map((b) => (
              <button key={b.id} className={`seg text-xs ${bucket === b.id ? "seg-on" : ""}`} onClick={() => setBucket(b.id)} title={b.hint}>
                {b.id} <span className="text-zinc-500">{b.label}</span> <span className="num ml-1 text-zinc-400">{counts[b.id] ?? 0}</span>
              </button>
            ))}
          </div>
          <div className="border-b border-line px-4 py-2 text-xs text-zinc-500">{BUCKETS.find((b) => b.id === bucket)?.hint}</div>
          {items.length === 0 ? <Empty>대기 중인 개선안이 없습니다.</Empty> : (
            <ul className="divide-y divide-line">
              {items.map((imp) => (
                <li key={imp.id} className="grid gap-3 px-4 py-3 md:grid-cols-[minmax(0,1fr)_auto]">
                  <div className="min-w-0 space-y-1 text-[13px]">
                    <div className="text-zinc-100">{imp.symptom}</div>
                    <div className="text-zinc-300"><ActionDetail imp={imp} /></div>
                    <div className="text-[11px] text-zinc-600">
                      {names[imp.project_id] ?? "과제"} · {imp.source.startsWith("review") ? "리뷰어 반려" : "사람 교정"} · {fmtAgo(imp.created_at)}
                    </div>
                  </div>
                  <div className="flex items-start gap-2">
                    <button className="btn-primary py-1 text-xs" onClick={() => act(() => api.approveImprovement(imp.id), "반영했습니다")}>승인 및 파이프라인 반영</button>
                    <button className="btn-ghost py-1 text-xs" onClick={() => act(() => api.dismissImprovement(imp.id), "무시했습니다")}>무시</button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}

      {cur === "golden" && (
        <div className="grid gap-5 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
          <Card title="모범 과제 (Golden Case)">
            {golden.length === 0 ? <Empty>등록된 모범 과제가 없습니다. 완료된 과제를 등록하면 다음 탐색방 개요서의 기준선이 됩니다.</Empty> : (
              <table className="w-full text-sm">
                <thead className="border-b border-line">
                  <tr><th className="th">과제</th><th className="th">트랙</th><th className="th text-right">실제 소요</th><th className="th">핵심 교훈</th><th className="th" /></tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {golden.map((g) => (
                    <tr key={g.id}>
                      <td className="td text-zinc-100">{g.title}</td>
                      <td className="td text-[13px] text-zinc-400">{projects.find((p) => p.track_type === g.track_type)?.track_name ?? g.track_type}</td>
                      <td className="td num text-right text-zinc-300">{g.actual_duration_days}일</td>
                      <td className="td max-w-[360px] text-[13px] text-zinc-400">{g.key_lessons || "-"}</td>
                      <td className="td text-right">
                        <button className="btn-ghost py-0.5 text-xs" onClick={() => act(() => api.deleteGolden(g.id), "삭제했습니다")}>삭제</button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Card>
          <Card title="모범 과제 등록">
            <div className="space-y-2 px-4 py-3">
              <select className="input" value={gPid} onChange={(e) => setGPid(e.target.value)}>
                <option value="">과제 선택</option>
                {projects.filter((p) => p.lifecycle_stage !== "INCUBATING").map((p) => (
                  <option key={p.project_id} value={p.project_id}>{p.project_code ? `${p.project_code} ` : ""}{p.project_name}</option>
                ))}
              </select>
              <textarea className="input h-24" placeholder="핵심 교훈" value={gLessons} onChange={(e) => setGLessons(e.target.value)} />
              <button className="btn-primary" disabled={!gPid}
                onClick={() => act(() => api.addGolden(gPid, gLessons), "모범 과제로 등록했습니다").then(() => { setGLessons(""); setGPid(""); })}>
                등록
              </button>
            </div>
          </Card>
        </div>
      )}

      {cur === "rules" && <BrainAndCost tick={tick} projects={projects} toast={toast} />}
      {cur === "ops" && <AdminConsole tick={tick} projects={projects} toast={toast} reloadProjects={reloadProjects} />}
    </div>
  );
}

// v0.85 지식·기준 관리 (팀장 전용, 구 '파이프라인 개선'): 품질 추세 · 네 갈래 개선 대기함 · 관제 · 자료 · 비용 · 권한
//   설계·검토 기준 · 표준 레퍼런스 과제는 공용 '리서치·근거 DB' 하위 탭으로 이동 (팀원 열람·제안 가능)
//  4.30.0 (ADR 050): 품질은 숫자 띠 한 줄, 대기함은 무게가 같은 줄이라 줄마다 채운 단추를 두지 않는다
import { useEffect, useRef, useState } from "react";
import { api, fmtAgo, type Improvement, type Project } from "../api/client";
import useLoad from "../hooks/useLoad";
import LoadState from "../components/LoadState";
import { Card, Dots, Empty, PageHeader } from "../components/ui";
import { useAuth } from "../context/AuthContext";
import AdminConsole from "./AdminConsole";
import { SegTabs } from "../components/SegTabs";
import StatStrip, { type Stat } from "../components/StatStrip";
import { PageTabs, pageTabPanelProps } from "../components/PageTabs";
import { ask } from "../lib/ask";

type Sec = "inbox" | "ops";
const BUCKETS: { id: string; label: string; hint: string }[] = [
  { id: "RETRIEVAL", label: "문헌 검색", hint: "필요한 문서가 나오지 않았거나 엉뚱한 자료가 나왔습니다. 승인하면 동의어 · 약어 사전에 넣습니다." },
  { id: "RESEARCH", label: "근거 빈약", hint: "C등급이 많거나 핵심 논문 · 데이터시트가 빠졌습니다. 승인하면 조사할 때 꼭 확인할 기준에 넣습니다." },
  { id: "PLANNING", label: "기획·일정", hint: "필요 없는 작업이 섞였거나 일정을 짧게 잡았습니다. 승인하면 트랙별 주의점과 일정 보정에 넣습니다." },
  { id: "ENGINEERING", label: "설계 조건", hint: "기생 성분 · 온도 한계 같은 조건이 빠졌습니다. 승인하면 직군별 점검 기준에 넣습니다." },
];
const DOMAIN: Record<string, string> = { general: "공통", hw: "회로", fw: "펌웨어", me: "기구", regulatory: "규제" };
/** 비율 칸 하나. 기록이 없으면 숫자 자리를 비우고 말로 적는다 */
const rate = (key: string, label: string, v: number | null | undefined, note: string): Stat =>
  v === null || v === undefined ? { key, label, value: "", note: "기록 없음" } : { key, label, value: Math.round(v * 100), unit: "%", note };

function ActionDetail({ imp }: { imp: Improvement }) {
  const a = imp.proposed_action ?? {};
  if (imp.bucket === "RETRIEVAL") {
    return <>{Object.entries(a.synonyms ?? {}).map(([k, v]) => <p key={k}><b>{k}</b> 검색에 함께 넣을 말: {(v as string[]).join(" · ")}</p>)}</>;
  }
  if (imp.bucket === "RESEARCH") return <p>{a.research_query_hint}</p>;
  if (imp.bucket === "PLANNING") return <p>{a.wbs_note}{a.schedule_factor ? <span className="num"> 일정은 {a.schedule_factor}배로 잡습니다.</span> : null}</p>;
  return <p>{DOMAIN[a.rule_domain] && <b>{DOMAIN[a.rule_domain]} 기준 </b>}{a.rule_text}</p>;
}

export default function PipelineImprovePage({ projects, tick, toast, reloadProjects }: {
  projects: Project[]; tick: number; toast: (t: string, tone?: "info" | "ok" | "err") => void; reloadProjects: () => void;
}) {
  const { can } = useAuth();
  const [sec, setSec] = useState<Sec>("inbox");
  const [bucket, setBucket] = useState("RETRIEVAL");
  const seen = can("manage_rules");
  const box = useLoad(() => (seen ? api.improvements("proposed", bucket) : Promise.resolve({ items: [], counts: {} })), [bucket, seen], tick);
  const quality = useLoad(() => (seen ? api.improveKpis(30) : Promise.resolve(null)), [seen], tick);
  const items = box.stale ? null : box.data?.items ?? null, counts: Record<string, number> = box.data?.counts ?? {}, kpis = quality.data;
  // 10.10 audit 「Apply only the choice. Update open counts」: 처리한 뒤 같은 자리의 다음 행에 초점
  const listRef = useRef<HTMLUListElement>(null);
  const focusAt = useRef<number | null>(null);
  useEffect(() => {
    if (focusAt.current === null) return;
    const rows = listRef.current?.querySelectorAll<HTMLButtonElement>("[data-approve]");
    if (rows?.length) rows[Math.min(focusAt.current, rows.length - 1)].focus();
    focusAt.current = null;
  }, [items]);
  const names = Object.fromEntries(projects.map((p) => [p.project_id, p.project_name]));

  const act = async (fn: () => Promise<any>, ok: string) => {
    try {
      const r = await fn();
      toast(r?.applied?.length ? `${ok}: ${r.applied.join(" / ")}` : ok, "ok");
      void box.load(); void quality.load();
    } catch (e: any) { toast(e.message, "err"); }
  };
  const secs: { id: Sec; label: string; show: boolean }[] = [
    { id: "inbox", label: "AI 품질 개선 대기함", show: can("manage_rules") },
    { id: "ops", label: "시스템 관제 · 자료 · 비용 · 권한", show: can("view_rag_map") || can("view_api_costs") || can("manage_users_permissions") },
  ];
  const cur = secs.find((s) => s.id === sec && s.show)?.id ?? secs.find((s) => s.show)?.id ?? "inbox";
  const ev = kpis?.evidence;
  const waiting = Object.values(counts).reduce((a, n) => a + n, 0);

  return (
    <div className="space-y-5">
      <PageHeader title="지식·기준 관리" desc="되풀이된 보완 요청을 기준에 반영하고, 시스템 · 자료 · 비용 · 권한을 관리합니다." />
      {/* 4.15.0 10.10: 페이지 구역은 PageTabs, KPI는 품질 지표라서 대기함 구역에서만 */}
      <PageTabs label="지식·기준 관리 구역" idBase="kb" value={cur} onChange={setSec}
        items={secs.filter((s) => s.show).map((s) => ({ id: s.id, label: s.label }))} />
      <div {...pageTabPanelProps("kb", cur)} className="space-y-5 focus:outline-none">
      {cur === "inbox" && !kpis && <Card title="지난 30일 품질"><LoadState what="품질 기록을" lost={quality.lost} retry={quality.load} rows={1} cols={[10, 10, 10]} /></Card>}
      {cur === "inbox" && kpis && (
        <Card title={`지난 ${kpis.days}일 품질`}>
          <StatStrip label={`지난 ${kpis.days}일 품질`} band items={[
            rate("first", "한 번에 통과한 기술 검토", kpis.first_pass_rate, `검토 ${kpis.reviewed_tasks}건 가운데`),
            rate("grade", "A · B등급 근거", ev?.ab_ratio, `A ${ev?.A ?? 0} · B ${ev?.B ?? 0} · C ${ev?.C ?? 0}`),
            rate("cite", "사내 문헌을 인용한 작업", kpis.rag_citation_rate, `AI 작업 ${kpis.agent_tasks}건 가운데`),
            { key: "applied", label: "지금까지 반영한 개선", value: kpis.approved_improvements + kpis.approved_rules, unit: "건", note: `개선안 ${kpis.approved_improvements} · 설계·검토 기준 ${kpis.approved_rules}` },
          ]} />
        </Card>
      )}

      {cur === "inbox" && (
        <Card title={<>개선 대기함 {waiting > 0 && <span className="sec-n num">{waiting}</span>}</>}>
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-b border-line px-5 pb-3 pt-3.5 max-md:px-4">
            <SegTabs label="개선안 분류" value={bucket} onChange={setBucket}
              items={BUCKETS.map((b) => ({ id: b.id, label: b.label, title: b.hint, badge: <span className="num text-fg-muted">{counts[b.id] ?? 0}</span> }))} />
            <p className="min-w-0 flex-1 basis-80 text-sm text-fg-muted">{BUCKETS.find((b) => b.id === bucket)?.hint}</p>
          </div>
          {!items ? <LoadState what="개선안을" lost={box.lost} retry={box.load} cols={[20, 8]} /> : items.length === 0 ? <Empty art="done" compact>이 갈래에 기다리는 개선안이 없습니다.</Empty> : (
            <ul ref={listRef} className="finds" data-plain>
              {items.map((imp, idx) => (
                <li key={imp.id}>
                  <div className="min-w-0">
                    <h4>{imp.symptom}</h4>
                    <ActionDetail imp={imp} />
                    <small><Dots items={[names[imp.project_id] ?? "과제", imp.source.startsWith("review") ? "기술 검토에서 보완 필요" : "사람이 고친 내용", fmtAgo(imp.created_at)]} /></small>
                  </div>
                  <div className="find-acts">
                    <button data-approve className="btn-ghost" onClick={async () => {
                      // 되돌리기 API가 없으므로 확인 문구에 그 사실을 적는다(10.10)
                      if (!(await ask({ title: "이 개선안을 기준에 반영할까요?", body: `${imp.symptom}\n반영 후 되돌릴 수 없음.`, ok: "승인 및 반영" }))) return;
                      focusAt.current = idx; void act(() => api.approveImprovement(imp.id), "반영했습니다");
                    }}>승인 및 반영</button>
                    <button className="btn-quiet" onClick={() => { focusAt.current = idx; void act(() => api.dismissImprovement(imp.id), "넘겼습니다"); }}>넘기기</button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}

      {cur === "ops" && <AdminConsole tick={tick} projects={projects} toast={toast} reloadProjects={reloadProjects} openInbox={() => setSec("inbox")} />}
      </div>
    </div>
  );
}

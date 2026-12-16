// v0.85 리서치 · 근거 DB — 공용 하위 탭: 문헌·자료 | 설계·검토 기준 | 표준 레퍼런스 과제
//   문헌·자료: Researcher 서브에이전트가 수집·검증한 문헌·특허·데이터시트·사내 RAG 근거 (근거 등급 필터)
//   설계·검토 기준 · 표준 레퍼런스 과제: 팀원 전원 열람·제안, 최종 확정/삭제는 팀장
import { useEffect, useState } from "react";
import { Search } from "lucide-react";
import { api, type EvidenceList, type Project, projectLabel } from "../api/client";
import DesignRules from "../components/DesignRules";
import ReferenceCases from "../components/ReferenceCases";
import { EvidenceTable, SOURCE_LABEL } from "../components/Workspace";
import { Card, Kpi, PageHeader } from "../components/ui";

type Tab = "docs" | "rules" | "reference";
const TABS: { id: Tab; label: string; desc: string }[] = [
  { id: "docs", label: "문헌·자료", desc: "AI가 모으고 등급을 매긴 근거" },
  { id: "rules", label: "설계·검토 기준", desc: "팀 설계 제약 · 체크리스트" },
  { id: "reference", label: "표준 레퍼런스 과제", desc: "완료 과제 기준선" },
];
const tabFromHash = (): Tab => {
  const sub = location.hash.replace(/^#research\/?/, "");
  return sub === "rules" || sub === "reference" ? sub : "docs";
};

export default function ResearchDbPage({ projects, tick, onOpen, toast }: {
  projects: Project[]; tick: number; onOpen: (id: string) => void; toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const [tab, setTabState] = useState<Tab>(tabFromHash);
  const setTab = (t: Tab) => { setTabState(t); history.replaceState(null, "", `#research${t === "docs" ? "" : "/" + t}`); };
  const cur = TABS.find((t) => t.id === tab)!;
  return (
    <div className="space-y-5">
      <PageHeader title="리서치 · 근거 DB" desc={cur.desc} />
      <div className="flex gap-1 border-b border-line" role="tablist">
        {TABS.map((t) => (
          <button key={t.id} role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)}
            className={`-mb-px border-b-2 px-4 py-2.5 text-base transition ${tab === t.id ? "border-brand font-semibold text-zinc-100" : "border-transparent text-zinc-400 hover:text-zinc-200"}`}>
            {t.label}
          </button>
        ))}
      </div>
      {tab === "docs" && <EvidenceTab projects={projects} tick={tick} onOpen={onOpen} />}
      {tab === "rules" && <DesignRules tick={tick} projects={projects} toast={toast} />}
      {tab === "reference" && <ReferenceCases tick={tick} projects={projects} onOpen={onOpen} toast={toast} />}
    </div>
  );
}

const GRADES = ["", "A", "B", "C"];

function EvidenceTab({ projects, tick, onOpen }: {
  projects: Project[]; tick: number; onOpen: (id: string) => void;
}) {
  const [pid, setPid] = useState("");
  const [grade, setGrade] = useState("");
  const [stype, setStype] = useState("");
  const [q, setQ] = useState("");
  const [qInput, setQInput] = useState("");
  const [verified, setVerified] = useState(true);
  const [data, setData] = useState<EvidenceList | null>(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    api.evidences({ project_id: pid, grade, source_type: stype, q, verified_only: verified })
      .then((d) => { setData(d); setErr(""); }).catch((e) => setErr(e.message));
  }, [pid, grade, stype, q, verified, tick]);

  const s = data?.summary ?? {};
  // 1.21: 같은 이름 자료 — 이전 결과 정정 / 별도 측정
  const decide = async (id: string, d: "correction" | "separate") => {
    try {
      await api.decideEvidenceRevision(id, d);
      const r = await api.evidences({ project_id: pid, grade, source_type: stype, q, verified_only: verified });
      setData(r);
    } catch (e: any) { setErr(e.message); }
  };
  return (
    <div className="space-y-5">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi label="A등급" value={s.A ?? 0} sub="논문 · 데이터시트 · 규제 문서" />
        <Kpi label="B등급" value={s.B ?? 0} sub="특허 · App Note · 사내 리포트" />
        <Kpi label="C등급" value={s.C ?? 0} tone={(s.C ?? 0) > 0 ? "text-amber-300/90" : "text-zinc-100"} sub="일반 웹 · 추정치, 검토 시 주의" />
        <Kpi label="출처 미확인" value={s.unverified ?? 0} sub={verified ? "검증 통과만 보는 중" : "목록에 흐리게 표시"} />
      </div>
      <Card>
        <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-3">
          <select className="input w-60" value={pid} onChange={(e) => setPid(e.target.value)}>
            <option value="">전체 과제</option>
            {projects.map((p) => <option key={p.project_id} value={p.project_id}>{projectLabel(p)}</option>)}
          </select>
          <div className="flex rounded-md border border-line p-0.5">
            {GRADES.map((g) => (
              <button key={g || "all"} onClick={() => setGrade(g)} className={`seg px-2.5 py-1 text-xs ${grade === g ? "seg-on" : ""}`}>{g ? `${g}등급` : "전체 등급"}</button>
            ))}
          </div>
          <select className="input w-36" value={stype} onChange={(e) => setStype(e.target.value)}>
            <option value="">모든 출처</option>
            {Object.entries(SOURCE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          <div className="relative min-w-[220px] flex-1">
            <Search className="absolute left-2.5 top-2 h-4 w-4 text-zinc-400" />
            <input className="input pl-8" placeholder="주장 · RQ · 출처 검색" value={qInput}
              onChange={(e) => setQInput(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") setQ(qInput.trim()); }}
              onBlur={() => setQ(qInput.trim())} />
          </div>
          <label className="flex cursor-pointer items-center gap-1.5 text-xs text-zinc-400">
            <input type="checkbox" checked={verified} onChange={(e) => setVerified(e.target.checked)} />검증 통과만
          </label>
        </div>
        {err ? <div className="px-4 py-6 text-sm text-rose-300">{err}</div>
          : <EvidenceTable items={data?.items ?? []} showProject={!pid} onOpenProject={onOpen} onDecide={decide} />}
      </Card>
    </div>
  );
}

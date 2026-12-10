// v0.7 리서치 · 근거 DB — Researcher 서브에이전트가 수집·검증한 문헌·특허·데이터시트·사내 RAG 근거 (Evidence Grade 필터)
import { useEffect, useState } from "react";
import { Search } from "lucide-react";
import { api, type EvidenceList, type Project } from "../api/client";
import { EvidenceTable, SOURCE_LABEL } from "../components/Workspace";
import { Card, Kpi } from "../components/ui";

const GRADES = ["", "A", "B", "C"];

export default function ResearchDbPage({ projects, tick, onOpen }: {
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
  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-zinc-100">리서치 · 근거 DB</h1>
        <p className="mt-1 text-sm text-zinc-500">
          Researcher 서브에이전트(학술·문헌 / 특허·규제 / 배경·시장 / 부품·기술)가 모으고 근거 검증 에이전트가 등급을 매긴 근거입니다.
          A 는 동료심사 논문·공식 데이터시트·공식 규제 문서, B 는 특허·App Note·사내 검증 리포트, C 는 일반 웹·추정치입니다.
        </p>
      </div>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi label="Grade A" value={s.A ?? 0} sub="논문 · 공식 데이터시트 · 규제 문서" />
        <Kpi label="Grade B" value={s.B ?? 0} sub="특허 · App Note · 사내 리포트" />
        <Kpi label="Grade C" value={s.C ?? 0} tone={(s.C ?? 0) > 0 ? "text-amber-300/90" : "text-zinc-100"} sub="리뷰어 주의" />
        <Kpi label="출처 미확인" value={s.unverified ?? 0} sub={verified ? "검증 통과만 보는 중" : "목록에 흐리게 표시"} />
      </div>
      <Card>
        <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-3">
          <select className="input w-60" value={pid} onChange={(e) => setPid(e.target.value)}>
            <option value="">전체 과제</option>
            {projects.map((p) => <option key={p.project_id} value={p.project_id}>{p.project_code ? `${p.project_code} ` : ""}{p.project_name}</option>)}
          </select>
          <div className="flex rounded-md border border-line p-0.5">
            {GRADES.map((g) => (
              <button key={g || "all"} onClick={() => setGrade(g)} className={`seg px-2.5 py-1 text-xs ${grade === g ? "seg-on" : ""}`}>{g || "전체"}</button>
            ))}
          </div>
          <select className="input w-36" value={stype} onChange={(e) => setStype(e.target.value)}>
            <option value="">모든 출처</option>
            {Object.entries(SOURCE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          <div className="relative min-w-[220px] flex-1">
            <Search className="absolute left-2.5 top-2 h-4 w-4 text-zinc-600" />
            <input className="input pl-8" placeholder="주장 · RQ · 출처 검색" value={qInput}
              onChange={(e) => setQInput(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") setQ(qInput.trim()); }}
              onBlur={() => setQ(qInput.trim())} />
          </div>
          <label className="flex cursor-pointer items-center gap-1.5 text-xs text-zinc-400">
            <input type="checkbox" checked={verified} onChange={(e) => setVerified(e.target.checked)} />검증 통과만
          </label>
        </div>
        {err ? <div className="px-4 py-6 text-sm text-rose-300">{err}</div>
          : <EvidenceTable items={data?.items ?? []} showProject={!pid} onOpenProject={onOpen} />}
      </Card>
    </div>
  );
}

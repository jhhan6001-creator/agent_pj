// v0.85 리서치 · 근거 DB — 공용 하위 탭: 문헌·자료 | 설계·검토 기준 | 표준 레퍼런스 과제
//   문헌·자료: Researcher 서브에이전트가 수집·검증한 문헌·특허·데이터시트·사내 RAG 근거 (근거 등급 필터)
//   설계·검토 기준 · 표준 레퍼런스 과제: 팀원 전원 열람·제안, 최종 확정/삭제는 팀장
import { useEffect, useState } from "react";
import { useEntryState } from "../lib/viewState";
import { IconResearch } from "../components/icons/AxIcons";
import { api, type EvidenceList, type Project, projectLabel } from "../api/client";
import DesignRules from "../components/DesignRules";
import ReferenceCases from "../components/ReferenceCases";
import { EvidenceTable, SOURCE_LABEL } from "../components/Workspace";
import { Card, Led, PageHeader } from "../components/ui";
import { PageTabs, pageTabPanelProps } from "../components/PageTabs";
import { SegTabs } from "../components/SegTabs";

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
  const setTab = (t: Tab) => { setTabState(t); history.replaceState(history.state, "", `#research${t === "docs" ? "" : "/" + t}`); };
  const cur = TABS.find((t) => t.id === tab)!;
  return (
    <div className="space-y-5">
      <PageHeader title="리서치 · 근거 DB" desc={cur.desc} />
      {/* 4.15.0 10.6: 직접 구현 밑줄 탭 → 공통 PageTabs */}
      <PageTabs label="리서치 · 근거 DB 구역" idBase="rs" value={tab} onChange={setTab} items={TABS.map((t) => ({ id: t.id, label: t.label }))} />
      <div {...pageTabPanelProps("rs", tab)} className="focus:outline-none">
      {tab === "docs" && <EvidenceTab projects={projects} tick={tick} onOpen={onOpen} />}
      {tab === "rules" && <DesignRules tick={tick} projects={projects} toast={toast} />}
      {tab === "reference" && <ReferenceCases tick={tick} projects={projects} onOpen={onOpen} toast={toast} />}
      </div>
    </div>
  );
}

const GRADES = ["", "A", "B", "C"] as const;

function EvidenceTab({ projects, tick, onOpen }: {
  projects: Project[]; tick: number; onOpen: (id: string) => void;
}) {
  // 4.19.0: 과제에 다녀오면 고른 필터가 그대로다(검색어는 저장하지 않는다)
  const [pid, setPid] = useEntryState<string>("ev.project", "");
  const [grade, setGrade] = useEntryState<string>("ev.grade", "");
  const [stype, setStype] = useEntryState<string>("ev.type", "");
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
      {/* 4.15.0 10.6: KPI 4칸을 지우고 같은 숫자를 등급 분할 선택의 개수로 */}
      <div className="space-y-1.5">
        <div className="flex flex-wrap items-center gap-3">
          <SegTabs label="근거 등급" value={grade || "all"} onChange={(v) => setGrade(v === "all" ? "" : v)}
            items={GRADES.map((g) => {
              const n = g ? s[g] ?? 0 : (s.A ?? 0) + (s.B ?? 0) + (s.C ?? 0);
              return { id: g || "all", label: g ? `${g}등급` : "전체", badge: <span className="num inline-flex items-center gap-1 text-fg-muted">{g === "C" && n > 0 && <Led tone="warn" />}{n}</span> };
            })} />
          <span className="inline-flex items-center gap-1.5 text-sm text-fg-muted">{(s.unverified ?? 0) > 0 && <Led tone="warn" />}출처 미확인 <span className="num">{s.unverified ?? 0}</span></span>
        </div>
        <p className="text-t5 text-fg-muted">A등급 논문 · 데이터시트 · 규제 문서 · B등급 특허 · App Note · 사내 리포트 · C등급 일반 웹 · 추정치</p>
      </div>
      <Card>
        <div className="sticky top-0 z-sticky flex flex-wrap items-center gap-2 border-b border-line bg-surface px-4 py-3">
          <select className="input w-60" value={pid} onChange={(e) => setPid(e.target.value)} aria-label="과제 필터">
            <option value="">전체 과제</option>
            {projects.map((p) => <option key={p.project_id} value={p.project_id}>{projectLabel(p)}</option>)}
          </select>
          <select className="input w-36" value={stype} onChange={(e) => setStype(e.target.value)} aria-label="출처 종류">
            <option value="">모든 출처</option>
            {Object.entries(SOURCE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          <div className="relative min-w-[220px] flex-1">
            <IconResearch className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-fg-subtle" />
            <input className="input pl-8" placeholder="주장 · RQ · 출처 검색" value={qInput} aria-label="근거 검색"
              onChange={(e) => setQInput(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") setQ(qInput.trim()); }}
              onBlur={() => setQ(qInput.trim())} />
          </div>
          <label className="flex cursor-pointer items-center gap-1.5 text-xs text-fg-muted">
            <input type="checkbox" checked={verified} onChange={(e) => setVerified(e.target.checked)} />검증 통과만
          </label>
        </div>
        {err ? <div className="px-4 py-6 text-sm text-danger">{err}</div>
          : <EvidenceTable items={data?.items ?? []} showProject={!pid} onOpenProject={onOpen} onDecide={decide} />}
      </Card>
    </div>
  );
}

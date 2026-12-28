// v0.85 리서치 · 근거 DB — 공용 하위 탭: 문헌·자료 | 설계·검토 기준 | 표준 레퍼런스 과제
//   문헌·자료: 리서치 에이전트가 모으고 확인한 문헌 · 특허 · 데이터시트 · 사내 자료. 4.30.0: 근거 눈금(A등급 · B등급 · C등급 · 정정 확인 · 출처 미확인)으로 거른다
//   설계·검토 기준 · 표준 레퍼런스 과제: 팀원 전원 열람·제안, 최종 확정/삭제는 팀장
import { useMemo, useState } from "react";
import { X } from "lucide-react";
import { useEntryState } from "../lib/viewState";
import { IconResearch } from "../components/icons/AxIcons";
import { api, pickLabel, type Evidence, type Project } from "../api/client";
import useLoad from "../hooks/useLoad";
import EvidenceBench from "../components/EvidenceBench";
import DesignRules from "../components/DesignRules";
import ReferenceCases from "../components/ReferenceCases";
import { EvidenceTable, SOURCE_LABEL } from "../components/Workspace";
import LoadState, { NotFresh } from "../components/LoadState";
import { Empty, PageHeader } from "../components/ui";
import { PageTabs, pageTabPanelProps } from "../components/PageTabs";
import { flashHighlight } from "../lib/copilotBus";
import { BEAUTY_MED_SPOTS } from "../lib/beautyMedAssets";
import { EVIDENCE_GROUPS, evidenceGroup, evidenceRows, groupEvidence, replaced } from "../lib/evidence";
import { useFlip } from "../lib/flip";

type Tab = "docs" | "rules" | "reference";
const TABS: { id: Tab; label: string; desc: string }[] = [
  { id: "docs", label: "문헌·자료", desc: "AI가 모으고 등급을 매긴 근거" },
  { id: "rules", label: "설계·검토 기준", desc: "AI가 분석하고 검토할 때 지키는 팀의 기준" },
  { id: "reference", label: "표준 레퍼런스 과제", desc: "새 과제의 일정을 잡을 때 견주는 끝난 과제" },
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
      <PageTabs className="research-tabs" label="리서치 · 근거 DB 구역" idBase="rs" value={tab} onChange={setTab} items={TABS.map((t) => ({ id: t.id, label: t.label }))} />
      <div {...pageTabPanelProps("rs", tab)} className="focus:outline-none">
      {tab === "docs" && <EvidenceTab projects={projects} tick={tick} onOpen={onOpen} toast={toast} />}
      {tab === "rules" && <DesignRules tick={tick} projects={projects} toast={toast} />}
      {tab === "reference" && <ReferenceCases tick={tick} projects={projects} onOpen={onOpen} toast={toast} />}
      </div>
    </div>
  );
}

// 등급 · 미확인 거르기는 받은 자료 안에서 바로 한다(누를 때마다 서버를 다시 부르지 않고, 눈금 수와 줄 수가 어긋나지 않는다)
const ROWS = 1000;

function EvidenceTab({ projects, tick, onOpen, toast }: {
  projects: Project[]; tick: number; onOpen: (id: string) => void; toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  // 4.19.0: 과제에 다녀오면 고른 필터가 그대로다(검색어는 저장하지 않는다)
  const [pid, setPid] = useEntryState<string>("ev.project", "");
  const [picked, setPicked] = useEntryState<string>("ev.grade", "");
  const [stype, setStype] = useEntryState<string>("ev.type", "");
  const [q, setQ] = useState("");
  const [qInput, setQInput] = useState("");
  const [reveal, setReveal] = useState("");
  const flip = useFlip<HTMLDivElement>();

  const { data, lost, load } = useLoad(() => api.evidences({ project_id: pid, source_type: stype, q, limit: ROWS }), [pid, stype, q], tick);
  const items = data?.items ?? null;

  const groups = useMemo(() => groupEvidence(items ?? []), [items]);
  const group = EVIDENCE_GROUPS.find((g) => g.id === picked && (groups[g.id].length > 0 || !items));
  const rows = useMemo(() => evidenceRows(items ?? [], group?.id ?? ""), [items, group?.id]);
  // 정정되어 쓰지 않는 값은 등급을 고르지 않았을 때만 맨 아래에 붙는다
  const old = useMemo(() => (group ? [] : (items ?? []).filter(replaced)), [items, group]);
  const total = groups.A.length + groups.B.length + groups.C.length + groups.decide.length;
  const pick = (g: string) => { flip.capture(); setReveal(""); setPicked(g); };
  const narrowed = !!(pid || stype || q);
  const clear = () => { setPid(""); setStype(""); setQ(""); setQInput(""); };
  const blank = !!items && !items.length && !narrowed; // 하나도 없을 때는 셀 것도 거를 것도 없다

  // 1.21: 같은 이름 자료 — 이전 결과 정정 / 별도 측정
  const decide = async (id: string, d: "correction" | "separate") => {
    try { await api.decideEvidenceRevision(id, d); await load(); } catch (e: any) { toast(e.message, "err"); }
  };
  const open = (e: Evidence) => {
    const g = evidenceGroup(e);
    if (g === "open" ? group?.id !== "open" : group && group.id !== g) setPicked(g === "open" ? "open" : "");
    setReveal(e.id);
    flashHighlight(e.id);
  };
  return (
    <section className="card" aria-labelledby="ev-h">
      {blank ? <h2 id="ev-h" className="sr-only">모은 근거</h2> : <>
      <div className="bench-head">
        <div className="bench-grid">
          <div className="bench-lead">
            <h2 id="ev-h" className="t-section">모은 근거</h2>
            {total > 0 && <span className="bench-num"><span className="num">{total}</span>건</span>}
          </div>
          {(items || !lost) && <EvidenceBench groups={groups} loaded={!!items} filter={group?.id ?? ""} onFilter={pick} onOpen={open} />}
          <div className="bench-tools">
            {items && <NotFresh lost={lost} />}
            <span className={group ? "num text-sm text-fg-muted" : "sr-only"} role="status">{group ? `${group.name} ${rows.length}건만 보는 중` : `근거 ${rows.length}건`}</span>
            {group && <button type="button" className="btn-ghost" onClick={() => pick("")}>전체 보기<X className="h-4 w-4" aria-hidden /></button>}
          </div>
        </div>
      </div>
      <div className="ev-filter md:sticky top-0 z-sticky">
        <select className="input" value={pid} onChange={(e) => setPid(e.target.value)} aria-label="과제 필터">
          <option value="">전체 과제</option>
          {projects.map((p) => <option key={p.project_id} value={p.project_id}>{pickLabel(p, projects)}</option>)}
        </select>
        <select className="input" value={stype} onChange={(e) => setStype(e.target.value)} aria-label="출처 종류">
          <option value="">모든 출처</option>
          {Object.entries(SOURCE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <div className="relative min-w-0">
          <IconResearch className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-fg-subtle" />
          <input className="input pl-8" placeholder="주장 · 연구 질문 · 출처 검색" value={qInput} aria-label="근거 검색"
            onChange={(e) => setQInput(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") setQ(qInput.trim()); }}
            onBlur={() => setQ(qInput.trim())} />
        </div>
      </div>
      </>}
      {blank && (
        <div className="studio-spot-card" aria-hidden="true">
          <div className="studio-spot-media"><img src={BEAUTY_MED_SPOTS.clinicalPrismResearch.url} alt="" loading="lazy" decoding="async" draggable={false} /></div>
          <div className="min-w-0 space-y-1">
            <p className="text-t4 font-semibold text-fg-strong">{BEAUTY_MED_SPOTS.clinicalPrismResearch.title}</p>
            <p className="break-keep text-t4-sub text-fg-muted">{BEAUTY_MED_SPOTS.clinicalPrismResearch.caption}</p>
          </div>
        </div>
      )}
      {!items ? <LoadState what="근거를" lost={lost} retry={load} rows={6} cols={[2, 20, 6, 10]} />
        : narrowed && !rows.length && !old.length ? (
          <Empty art="search" title="조건에 맞는 근거가 없습니다" action={<button type="button" className="btn-ghost" onClick={clear}>조건 지우기</button>}>
            {groups.open.length > 0 ? `출처 미확인 ${groups.open.length}건은 위 「출처 미확인」에서 볼 수 있습니다.` : "과제나 출처 종류를 바꿔 보세요."}
          </Empty>
        ) : <div ref={flip.ref}><EvidenceTable items={[...rows, ...old]} showProject={!pid} onOpenProject={onOpen} onDecide={decide} reveal={reveal} /></div>}
    </section>
  );
}

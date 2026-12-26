// v0.85 표준 레퍼런스 과제 (구 '모범 과제' golden_cases): 팀원 모두 읽고, 지정 · 해제는 팀장이 한다
//  4.30.0 (ADR 050): 새 과제의 일정을 잡을 때 견주는 기준선이라 걸린 날을 한 자로 재고, 계획이 있던 과제에는 계획 자리에 눈금을 놓는다.
//   줄을 펼치면 그 과제가 실제로 어떤 작업을 몇 주에 했는지가 나온다(지금까지는 개수만 보였다)
import { useCallback, useEffect, useMemo, useState, type CSSProperties } from "react";
import { ChevronDown, Plus } from "lucide-react";
import { api, fmtDay, type GoldenCase, type Project, type TrackInfo } from "../api/client";
import { useArmed } from "../hooks/useArmed";
import { againstPlan } from "../lib/rules";
import { TrackLabel } from "./Glyphs";
import { Fold, SkeletonRows } from "./motion";
import { ProjectThumb } from "./ProjectThumb";
import { Empty } from "./ui";
import WorkWeeks, { weeksOf } from "./WorkWeeks";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

function CaseRow({ g, track, top, manage, onOpen, onRemove }: {
  g: GoldenCase; track: string; /** 이 판의 가장 긴 날 수 */ top: number; manage: boolean; onOpen: () => void; onRemove: () => void;
}) {
  const [open, setOpen] = useState(false);
  const { armed, twice } = useArmed<"remove">();
  const brief = g.brief ?? {};
  const plan = weeksOf(brief.work_packages, brief.total_weeks);
  const weeks = brief.total_weeks || (plan.works.length ? plan.weeks : 0);
  const proofs = (brief as { evidence_matrix?: unknown[] }).evidence_matrix?.length ?? 0;
  const note = againstPlan(g.actual_duration_days, weeks);
  return (
    <li data-open={open || undefined}>
      <button type="button" className="case-row" aria-expanded={open} aria-controls={`case-${g.id}`} onClick={() => setOpen(!open)}>
        <ProjectThumb id={g.project_id} size={40} />
        <span className="case-name"><b>{g.title}</b><TrackLabel type={g.track_type} name={track} /></span>
        <span className="case-days">
          <span><b className="num">{g.actual_duration_days}</b>일{note && <small>{note}</small>}</span>
          <span className="weeks-bar" style={{ "--from": "0%", "--wide": `${(g.actual_duration_days / top) * 100}%` } as CSSProperties} aria-hidden><i />{weeks > 0 && <b style={{ left: `${(weeks * 7 / top) * 100}%` }} />}</span>
        </span>
        <span className="case-lesson">{g.key_lessons || <span className="text-fg-subtle">적어 둔 시사점이 없습니다</span>}</span>
        <ChevronDown className="roster-turn h-4 w-4 text-fg-subtle" strokeWidth={1.75} aria-hidden />
      </button>
      <Fold open={open} id={`case-${g.id}`} lazy>
        <div className="case-more">
          {plan.works.length > 0 ? <WorkWeeks {...plan} /> : <p className="part-note">작업 일정이 기록되지 않은 과제입니다.</p>}
          <dl className="facts">
            {brief.final_deliverable && <div><dt>최종 산출물</dt><dd>{brief.final_deliverable}</dd></div>}
            {proofs > 0 && <div><dt>확인한 근거</dt><dd className="num">{proofs}건</dd></div>}
            {g.created_at && <div><dt>지정한 날</dt><dd className="num">{fmtDay(g.created_at)}</dd></div>}
          </dl>
          <div className="roster-end">
            <button type="button" className="btn-ghost" onClick={onOpen}>과제 열기</button>
            {manage && <button type="button" className={`btn-quiet ${armed === "remove" ? "is-armed" : ""}`} onClick={twice("remove", onRemove)}>{armed === "remove" ? <span role="status">한 번 더 누르면 해제</span> : "지정 해제"}</button>}
          </div>
        </div>
      </Fold>
    </li>
  );
}

/** 팀장이 끝난 과제를 고르고 시사점 한 줄을 적는다. 이미 지정한 과제면 지금 자료로 바뀐다(서버는 과제마다 하나만 둔다) */
function AddCase({ projects, taken, onAdd, onClose }: { projects: Project[]; taken: Set<string>; onAdd: (pid: string, lessons: string) => Promise<boolean>; onClose: () => void }) {
  const [pid, setPid] = useState("");
  const [lessons, setLessons] = useState("");
  const [busy, setBusy] = useState(false);
  const add = async () => { if (!pid || busy) return; setBusy(true); if (await onAdd(pid, lessons.trim())) onClose(); else setBusy(false); };
  return (
    <form className="case-new" onSubmit={(e) => { e.preventDefault(); void add(); }}>
      <label><span className="label">끝난 과제</span>
        <select className="input" autoFocus value={pid} onChange={(e) => setPid(e.target.value)}>
          <option value="">과제 고르기</option>
          {projects.filter((p) => p.lifecycle_stage !== "IDEA").map((p) => <option key={p.project_id} value={p.project_id}>{p.project_name}</option>)}
        </select></label>
      <label><span className="label">핵심 시사점 <span>선택</span></span>
        <input className="input" value={lessons} onChange={(e) => setLessons(e.target.value)} placeholder="예: 기구 협의를 착수 1주 차에 잡아야 일정이 맞는다" /></label>
      <div className="roster-end">
        <p className="part-note">{taken.has(pid) ? "이미 지정한 과제입니다. 지금 자료로 바꿉니다." : "개요서와 작업 일정, 확인한 근거를 그대로 옮겨 둡니다."}</p>
        <span><button type="button" className="btn-ghost" onClick={onClose}>닫기</button><button type="submit" className="btn-primary" disabled={!pid || busy}>{busy ? "지정하는 중" : "지정"}</button></span>
      </div>
    </form>
  );
}

export default function ReferenceCases({ tick, projects, onOpen, toast }: { tick: number; projects: Project[]; onOpen: (id: string) => void; toast: Toast }) {
  const [items, setItems] = useState<GoldenCase[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [canManage, setCanManage] = useState(false);
  const [adding, setAdding] = useState(false);
  const [tracks, setTracks] = useState<TrackInfo[]>([]);
  const load = useCallback(() => api.goldenPublic()
    .then((d) => { setItems(d.items ?? []); setCanManage(!!d.can_manage); setFailed(false); }).catch(() => setFailed(true)), []);
  useEffect(() => { void load(); }, [load, tick]);
  useEffect(() => { api.tracks().then((t) => setTracks(Array.isArray(t) ? t : [])).catch(() => undefined); }, []);
  const act = async (run: () => Promise<unknown>, ok: string) => {
    try { await run(); toast(ok, "ok"); await load(); return true; } catch (e: any) { toast(e.message, "err"); return false; }
  };
  const trackName = (t: string) => tracks.find((x) => x.track_type === t)?.name ?? projects.find((p) => p.track_type === t)?.track_name ?? "";
  // 한 자로 잰다: 걸린 날과 계획 가운데 가장 긴 것이 자의 끝
  const top = useMemo(() => Math.max(1, ...(items ?? []).flatMap((g) => [g.actual_duration_days, (g.brief?.total_weeks ?? 0) * 7])), [items]);
  const planned = !!items?.some((g) => g.brief?.total_weeks);

  if (!items) return failed
    ? <section className="card"><Empty art="offline" title="표준 레퍼런스 과제를 불러오지 못했습니다" action={<button type="button" className="btn-ghost" onClick={() => void load()}>다시 불러오기</button>}>잠시 뒤 다시 시도하세요.</Empty></section>
    : <section className="card" role="status" aria-label="표준 레퍼런스 과제를 불러오는 중입니다"><SkeletonRows rows={3} cols={[3, 14, 14, 20]} /></section>;
  return (
    <section className="card" aria-labelledby="cases-h">
      <div className="sec-h">
        <h2 id="cases-h">표준 레퍼런스 과제</h2>{items.length > 0 && <span className="sec-n num">{items.length}</span>}
        {planned && <p className="sec-note case-key"><span className="weeks-bar" aria-hidden><i /><b /></span>막대는 걸린 날, 눈금은 계획</p>}
        {canManage && !adding && items.length > 0 && <div className="sec-acts"><button type="button" className="btn-quiet" onClick={() => setAdding(true)}><Plus className="h-4 w-4" strokeWidth={1.75} />끝난 과제 지정</button></div>}
      </div>
      <Fold open={adding} lazy><AddCase projects={projects} taken={new Set(items.map((g) => g.project_id))} onClose={() => setAdding(false)}
        onAdd={(pid, lessons) => act(() => api.addGolden(pid, lessons), "표준 레퍼런스 과제로 지정했습니다.")} /></Fold>
      {items.length === 0 && !adding && (
        <Empty art="track" title="지정한 과제가 없습니다" action={canManage ? <button type="button" className="btn-ghost" onClick={() => setAdding(true)}>끝난 과제 지정</button> : undefined}>
          끝난 과제를 지정하면 걸린 날과 작업 일정이 새 과제를 짤 때의 기준선이 됩니다.
        </Empty>
      )}
      {items.length > 0 && (
        <ul className="cases">
          {items.map((g) => <CaseRow key={g.id} g={g} track={trackName(g.track_type)} top={top} manage={canManage} onOpen={() => onOpen(g.project_id)}
            onRemove={() => void act(() => api.deleteGolden(g.id), "지정을 해제했습니다.")} />)}
        </ul>
      )}
    </section>
  );
}

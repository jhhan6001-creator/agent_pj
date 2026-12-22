// Platform 1.7.0 일정 달력 「연간(간트)」 — 유료 라이선스 없이 그린 경량 12개월 타임라인
//  - 요약 헤더: [◀ 2026년 ▶] [오늘로 이동] · 트랙 필터 · 전체 · 진행 중 · 완료 · 병목·지연 카운터(누르면 필터)
//  - 행: 과제명 + 트랙 + 진행률 / 막대: 시작(첫 기록일) ~ 목표 종료(마지막 마일스톤 또는 헌장 목표 기간)
//    완료 구간(진행률만큼 채움) · 잔여 구간(테두리) · 병목·지연 구간 앰버/레드 해칭 · 마일스톤 ◆ · 오늘 세로선
//  - 모바일: 과제명 열 고정 + 12개월 가로 스크롤 + [1분기]…[4분기] [오늘] 점프
//  - 1.11.0: PC에서 타임라인을 끌면 그 기간 요약(RangeSummary)을 연다 — 월간 · 주간과 같은 동작
import { useCallback, useEffect, useMemo, useRef, useState, type MouseEvent as RMouseEvent } from "react";
import { ArrowUpRight, ChevronLeft, ChevronRight } from "lucide-react";
import { api, type AnnualPlan, type AnnualRow, type ProjectSegments } from "../api/client";
import AdaptiveInspector from "./AdaptiveInspector";
import { TrackIcon } from "./Glyphs";
import { whenText } from "../lib/when";
import { OwnerSelect, personName, PersonTag, useTeamPeople } from "./People";
import { ProjectThumb } from "./ProjectThumb";
import { bottleneckSpan } from "../lib/measure";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
type Filter = "" | "active" | "done" | "delayed";
const MONTHS = ["1월", "2월", "3월", "4월", "5월", "6월", "7월", "8월", "9월", "10월", "11월", "12월"];
const STATUS_LABEL: Record<AnnualRow["status"], string> = { active: "진행 중", done: "완료", delayed: "병목·지연" };

const daysIn = (y: number) => ((y % 4 === 0 && y % 100 !== 0) || y % 400 === 0 ? 366 : 365);
/** 'YYYY-MM-DD' → 해당 연도 안의 위치(0~1). 연도 밖이면 0 또는 1로 자른다 — 순수 함수 */
export function yearFrac(iso: string, year: number): number {
  const d = Date.UTC(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10));
  const f = (d - Date.UTC(year, 0, 1)) / 86400000 / daysIn(year);
  return Math.min(1, Math.max(0, f));
}
/** 막대 위치(%) — 끝 날짜는 그날 하루를 포함한다 */
export function barSpan(start: string, end: string, year: number): { left: number; width: number } {
  const a = yearFrac(start, year);
  const b = Math.min(1, yearFrac(end, year) + 1 / daysIn(year));
  return { left: a * 100, width: Math.max(0.6, (b - a) * 100) };
}

/** 연도 안 위치(0~1) → 'YYYY-MM-DD' (순수 함수) */
export function fracDate(frac: number, year: number): string {
  const day = Math.min(daysIn(year) - 1, Math.max(0, Math.floor(frac * daysIn(year))));
  return new Date(Date.UTC(year, 0, 1 + day)).toISOString().slice(0, 10);
}
const nextDay = (iso: string) => new Date(Date.parse(iso + "T00:00:00Z") + 86400000).toISOString().slice(0, 10);

export default function AnnualGanttView({ tick, onOpen, mobile, toast, onRange }: {
  tick: number; onOpen: (id: string) => void; mobile: boolean; toast: Toast;
  onRange?: (start: string, end: string, x: number, y: number) => void;
}) {
  const [year, setYear] = useState(new Date().getFullYear());
  const [plan, setPlan] = useState<AnnualPlan | null>(null);
  const [segs, setSegs] = useState<ProjectSegments[]>([]);
  const [filter, setFilter] = useState<Filter>("");
  const [track, setTrack] = useState("");
  const [sel, setSel] = useState<AnnualRow | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const sheet = useRef<HTMLDivElement>(null);
  const [span, setSpan] = useState<{ a: number; b: number; x: number; y: number } | null>(null);
  const swallowClick = useRef(false);
  const team = useTeamPeople(!!plan?.can_edit);
  const who = (email?: string) => personName(plan?.people, email);
  const setOwner = async (pid: string, email: string) => {
    try {
      await api.setProjectOwner(pid, email);
      toast(email ? "과제 담당자를 정했습니다." : "과제 담당자를 비웠습니다.", "ok");
      setSel((cur) => (cur && cur.project_id === pid ? { ...cur, owner_email: email } : cur));
      load();
    } catch (e: any) { toast(e.message, "err"); }
  };

  const load = useCallback(() => {
    api.annual(year).then(setPlan).catch((e) => toast(e.message, "err"));
    api.segments().then(setSegs).catch(() => undefined);
  }, [year, toast]);
  useEffect(() => { load(); }, [load, tick]);

  const pct = (pid: string) => segs.find((s) => s.project_id === pid)?.progress_pct;
  const tracks = useMemo(() => Array.from(new Set((plan?.rows ?? []).map((r) => r.track_name).filter(Boolean))), [plan]);
  const rows = (plan?.rows ?? []).filter((r) => (!filter || r.status === filter) && (!track || r.track_name === track));
  const todayFrac = plan && plan.today.startsWith(String(year)) ? yearFrac(plan.today, year) : null;
  const monthW = mobile ? 84 : 0; // 모바일은 달마다 84px 고정 → 가로 스크롤
  const nameW = mobile ? 152 : 320; // 4.26.0: 긴 과제명을 줄바꿈으로 다 보이게 넓힘(이전 132 · 220)

  const jump = (frac: number) => {
    const el = scroller.current;
    if (!el) return;
    const timeline = el.scrollWidth - nameW;
    el.scrollTo({ left: Math.max(0, frac * timeline - 16), behavior: "smooth" });
  };
  const goToday = () => {
    const y = new Date().getFullYear();
    if (y !== year) setYear(y);
    window.setTimeout(() => jump(yearFrac(new Date().toLocaleDateString("sv-SE"), y) - 0.04), y !== year ? 400 : 0);
  };

  // 1.11.0: 타임라인 끌기 → 기간 요약
  const fracAt = (clientX: number) => {
    const r = sheet.current?.getBoundingClientRect();
    if (!r) return 0;
    return Math.min(1, Math.max(0, (clientX - r.left - nameW) / Math.max(1, r.width - nameW)));
  };
  const startDrag = (e: RMouseEvent) => {
    if (mobile || !onRange || e.button !== 0) return;
    const r = sheet.current?.getBoundingClientRect();
    if (!r || e.clientX < r.left + nameW) return;
    const a = fracAt(e.clientX);
    const sx = e.clientX;
    let moved = false;
    let cur = { a, b: a, x: e.clientX, y: e.clientY };
    const move = (ev: MouseEvent) => {
      if (!moved && Math.abs(ev.clientX - sx) < 6) return;
      moved = true;
      cur = { a, b: fracAt(ev.clientX), x: ev.clientX, y: ev.clientY };
      setSpan(cur);
    };
    const up = () => {
      window.removeEventListener("mousemove", move);
      window.removeEventListener("mouseup", up);
      document.documentElement.classList.remove("cal-span-dragging");
      setSpan(null);
      if (!moved) return;
      swallowClick.current = true;
      window.setTimeout(() => { swallowClick.current = false; }, 0);
      const s0 = fracDate(Math.min(cur.a, cur.b), year);
      const s1 = fracDate(Math.max(cur.a, cur.b), year);
      onRange(s0, nextDay(s1), cur.x, cur.y);
    };
    e.preventDefault();
    document.documentElement.classList.add("cal-span-dragging");
    window.addEventListener("mousemove", move);
    window.addEventListener("mouseup", up);
  };
  const s = plan?.summary;
  const counter = (f: Filter, label: string, n: number | undefined, tone = "text-fg-strong") => (
    <button onClick={() => setFilter(filter === f ? "" : f)} aria-pressed={filter === f}
      className={`flex min-w-[6.5rem] flex-1 flex-col justify-center border-r border-line px-4 py-2.5 text-left transition-colors max-md:min-w-[25%] max-md:px-3 ${filter === f ? "bg-surface" : "hover:bg-surface"}`}>
      <span className="text-xs text-fg-muted">{label}</span>
      <span className={`mono text-xl font-semibold tabular-nums ${n ? tone : "text-fg-subtle"}`}>{n ?? "-"}</span>
    </button>
  );

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-stretch border border-line bg-surface">
        <div className="flex items-center gap-1 border-r border-line px-2 py-2 max-md:w-full max-md:border-b max-md:border-r-0">
          <button className="touch-icon text-fg-secondary" onClick={() => setYear(year - 1)} aria-label="이전 연도"><ChevronLeft className="h-5 w-5" /></button>
          <span className="mono min-w-[4.5rem] text-center text-lg font-semibold text-fg-strong">{year}년</span>
          <button className="touch-icon text-fg-secondary" onClick={() => setYear(year + 1)} aria-label="다음 연도"><ChevronRight className="h-5 w-5" /></button>
          <button className="btn-ghost ml-1 px-2.5 py-1 text-sm max-md:ml-auto" onClick={goToday}>오늘로 이동</button>
        </div>
        {counter("", "전체 과제", s?.total)}
        {counter("active", "진행 중", s?.active)}
        {counter("done", "완료", s?.done)}
        {counter("delayed", "병목·지연", s?.delayed, "text-warn")}
        {tracks.length > 1 && (
          <div className="flex items-center px-3 py-2 max-md:w-full max-md:border-t max-md:border-line">
            <select className="input h-9 w-48 py-0 max-md:w-full" value={track} onChange={(e) => setTrack(e.target.value)} aria-label="트랙 필터">
              <option value="">전체 트랙</option>
              {tracks.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
          </div>
        )}
      </div>

      {mobile && (
        <div className="grid grid-cols-5 gap-1" role="group" aria-label="분기 이동">
          {[0, 1, 2, 3].map((q) => <button key={q} className="btn-ghost min-h-[44px] justify-center px-0 text-sm" onClick={() => jump(q * 0.25)}>{q + 1}분기</button>)}
          <button className="btn-ghost min-h-[44px] justify-center px-0 text-sm" onClick={goToday}>오늘</button>
        </div>
      )}

      <div ref={scroller} className="relative overflow-x-auto border border-line bg-canvas" role="region" aria-label={`${year}년 연간 일정`}>
        <div ref={sheet} className="relative" style={mobile ? { width: nameW + monthW * 12 } : { minWidth: 1040 }}
          onMouseDown={startDrag} onClickCapture={(e) => { if (swallowClick.current) { e.stopPropagation(); e.preventDefault(); } }}>
          {span && (() => {
            const lo = Math.min(span.a, span.b), hi = Math.max(span.a, span.b);
            const d0 = fracDate(lo, year), d1 = fracDate(hi, year);
            return <>
              {/* design-lint-disable-next-line L15: 연간 표 안 국소 층(머리 · 이름 칸 · 오늘 선) */}
              <div className="pointer-events-none absolute inset-y-0 z-[4] border-x border-accent-line bg-accent-softer/60" aria-hidden
                style={{ left: `calc(${nameW}px + (100% - ${nameW}px) * ${lo})`, width: `calc((100% - ${nameW}px) * ${hi - lo})` }} />
              <div className="span-drag-tip mono" style={{ position: "fixed", left: Math.min(span.x + 14, window.innerWidth - 240), top: span.y + 16 }} role="status" aria-live="polite">
                <span className="text-fg-strong">{d0.slice(5).replace("-", "/")} ~ {d1.slice(5).replace("-", "/")}</span>
                <span className="text-fg-muted"> · {Math.round((Date.parse(d1) - Date.parse(d0)) / 86400000) + 1}일</span>
              </div>
            </>;
          })()}
          {/* 월 머리글 */}
          {/* design-lint-disable-next-line L15: 연간 표 안 국소 층(머리 · 이름 칸 · 오늘 선) */}
          <div className="sticky top-0 z-[2] flex h-9 border-b border-line bg-surface text-xs text-fg-muted">
            {/* design-lint-disable-next-line L15: 연간 표 안 국소 층(머리 · 이름 칸 · 오늘 선) */}
            <div className="sticky left-0 z-[3] flex shrink-0 items-center border-r border-line bg-surface px-3" style={{ width: nameW }}>과제</div>
            <div className="relative flex flex-1">
              {MONTHS.map((m, i) => (
                <div key={m} className={`flex flex-1 items-center border-r border-line/60 px-2 last:border-r-0 ${i % 3 === 0 ? "border-l border-l-line-strong" : ""}`}
                  style={mobile ? { width: monthW, flex: "none" } : undefined}>{m}</div>
              ))}
            </div>
          </div>
          {!plan && <div className="px-4 py-8 text-center text-sm text-fg-muted">불러오는 중…</div>}
          {plan && rows.length === 0 && <div className="px-4 py-8 text-center text-sm text-fg-muted">{year}년에 표시할 과제가 없습니다.</div>}
          {rows.map((r) => {
            const span = barSpan(r.start, r.end, year);
            const p = r.status === "done" ? 100 : pct(r.project_id) ?? 0;
            return (
              <div key={r.project_id} className="group flex min-h-[52px] border-b border-line last:border-b-0">
                {/* design-lint-disable-next-line L15: 연간 표 안 국소 층(머리 · 이름 칸 · 오늘 선) */}
                <button className="sticky left-0 z-[1] flex shrink-0 items-center gap-2.5 border-r border-line bg-canvas px-3 py-1.5 text-left group-hover:bg-surface"
                  style={{ width: nameW }} onClick={() => setSel(r)}>
                  <ProjectThumb id={r.project_id} size={28} className="max-md:hidden" />
                  <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                  <span className="w-full break-keep text-sm font-semibold leading-snug text-fg-strong [overflow-wrap:anywhere]">{r.project_name}</span>
                  <span className="flex w-full items-center gap-1.5 text-xs text-fg-muted">
                    <TrackIcon type={r.track_type} name={r.track_name} size={14} />
                    <span className="min-w-0 truncate max-md:hidden">{r.track_name}</span>
                    {r.owner_email && <span className="shrink-0 truncate text-fg-secondary" title={`담당 ${who(r.owner_email)}`}>· {who(r.owner_email)}</span>}
                    <span className="mono ml-auto shrink-0 whitespace-nowrap tabular-nums text-fg-secondary">{p}%</span>
                  </span>
                  </span>
                </button>
                <div className="relative flex-1 group-hover:bg-surface/60">
                  {/* 분기 구분선 */}
                  {[1, 2, 3].map((q) => <div key={q} className="absolute inset-y-0 w-px bg-surface-subtle" style={{ left: `${q * 25}%` }} aria-hidden />)}
                  {/* 4.15.0 10.4: 막대 반경 4 · 높이 16. 진행 accent-soft + accent-line 50%, 완료 surface-press */}
                  <button className="absolute top-1/2 h-4 -translate-y-1/2 overflow-hidden rounded text-left" style={{ left: `${span.left}%`, width: `${span.width}%` }}
                    onClick={() => setSel(r)} aria-label={`${r.project_name} ${r.start} ~ ${r.end}${r.estimated ? " (종료일 추정)" : ""} · ${STATUS_LABEL[r.status]} · 진행률 ${p}%`}
                    title={`${r.project_name}\n${r.start} ~ ${r.end}${r.estimated ? " (종료일 추정: 시작 후 12주)" : ""}\n${STATUS_LABEL[r.status]} · 진행률 ${p}%`}>
                    <span className={`absolute inset-0 rounded border ${r.status === "done" ? "border-line bg-surface-press" : r.estimated ? "border-dashed border-accent-line/50 bg-accent-softer" : "border-accent-line/50 bg-accent-softer"}`} />
                    {r.status !== "done" && <span className="absolute inset-y-0 left-0 bg-accent-soft" style={{ width: `${p}%` }} />}
                  </button>
                  {r.bottlenecks.map((b) => {
                    const bs = barSpan(b.start, b.end, year);
                    if (bs.left >= 100 || (b.end < `${year}-01-01`)) return null;
                    return <span key={b.id} className={`pointer-events-none absolute top-1/2 h-4 -translate-y-1/2 rounded border ${b.alert === "red" ? "gantt-hatch-red border-danger-icon" : "gantt-hatch-amber border-warn-icon"} ${b.open ? "" : "opacity-50"}`}
                      style={{ left: `${bs.left}%`, width: `${bs.width}%` }} title={`병목: ${b.title}${plan ? ` · ${bottleneckSpan(b, plan.today)}` : ""}`} aria-hidden />;
                  })}
                  {r.milestones.filter((m) => m.date.startsWith(String(year))).map((m) => (
                    <span key={m.id || m.date + m.title} className={`absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rotate-45 border ${m.done ? "border-fg-muted" : "border-accent-icon bg-accent-icon"}`}
                      style={{ left: `${yearFrac(m.date, year) * 100}%`, marginTop: -11 }}
                      title={`◆ ${m.title} (${m.date})${m.done ? " · 완료" : ""}`} aria-hidden />
                  ))}
                  {todayFrac !== null && <div className="pointer-events-none absolute inset-y-0 w-px bg-accent-line" style={{ left: `${todayFrac * 100}%` }} aria-hidden />}
                </div>
              </div>
            );
          })}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-fg-muted">
        <span className="inline-flex items-center gap-1.5"><span className="inline-block h-3 w-6 bg-fg-secondary" />완료 구간</span>
        <span className="inline-flex items-center gap-1.5"><span className="inline-block h-3 w-6 border border-fg-strong" />남은 구간</span>
        <span className="inline-flex items-center gap-1.5"><span className="inline-block h-3 w-6 border border-dashed border-line-control" />종료일 추정</span>
        <span className="inline-flex items-center gap-1.5"><span className="gantt-hatch-amber inline-block h-3 w-6 border border-warn-icon" />병목·지연</span>
        <span className="inline-flex items-center gap-1.5"><span className="gantt-hatch-red inline-block h-3 w-6 border border-danger-icon" />경보</span>
        <span className="inline-flex items-center gap-1.5"><span className="inline-block h-2.5 w-2.5 rotate-45 border border-fg-strong bg-fg-strong" />마일스톤</span>
        <span className="inline-flex items-center gap-1.5"><span className="inline-block h-3 w-px bg-brand" />오늘</span>
      </div>

      <AdaptiveInspector open={!!sel} onClose={() => setSel(null)} label="과제 일정 상세" kicker="연간 일정" bodyClass=""
        title={sel?.project_name ?? ""}
        footer={sel ? <button className="btn-primary" onClick={() => { const id = sel.project_id; setSel(null); onOpen(id); }}>과제 열기<ArrowUpRight className="h-4 w-4" /></button> : undefined}>
        {sel && (
          <div className="space-y-4 px-5 py-4 text-sm">
            <dl className="grid grid-cols-[7rem_1fr] gap-x-3 gap-y-2">
              <dt className="text-fg-muted">트랙</dt><dd className="text-fg">{sel.track_name || "-"}</dd>
              <dt className="text-fg-muted">기간</dt><dd className="mono text-fg">{sel.start} ~ {sel.end}{sel.estimated ? " (종료일 추정)" : ""}</dd>
              <dt className="text-fg-muted">상태</dt><dd className="text-fg">{STATUS_LABEL[sel.status]}</dd>
              <dt className="text-fg-muted">진행률</dt><dd className="mono text-fg">{sel.status === "done" ? 100 : pct(sel.project_id) ?? 0}%</dd>
              <dt className="text-fg-muted">과제 담당</dt>
              <dd>{plan?.can_edit
                ? <OwnerSelect className="h-9 py-0" value={sel.owner_email || ""} people={team} label="과제 담당자" onChange={(e) => setOwner(sel.project_id, e)} />
                : sel.owner_email ? <PersonTag email={sel.owner_email} name={who(sel.owner_email)} className="text-fg-strong" /> : <span className="text-fg-muted">지정 안 됨</span>}</dd>
              {sel.owner_set_by && <><dt className="text-fg-muted">담당 지정</dt><dd className="text-fg-secondary"><PersonTag email={sel.owner_set_by} name={who(sel.owner_set_by)} /> <span className="num text-xs text-fg-muted">{whenText(String(sel.owner_set_at || ""))}</span></dd></>}
              <dt className="text-fg-muted">만든 사람</dt><dd className="text-fg-secondary">{sel.created_by ? <PersonTag email={sel.created_by} name={who(sel.created_by)} /> : <span className="text-fg-muted">기록 없음 (이전 과제)</span>}</dd>
            </dl>
            <div>
              <div className="label">마일스톤 ({sel.milestones.length})</div>
              {sel.milestones.length ? <ul className="divide-y divide-line border-y border-line">{sel.milestones.map((m) => (
                <li key={m.id || m.date + m.title} className="flex items-center gap-2 py-1.5"><span className="mono w-24 shrink-0 text-fg-muted">{m.date}</span>
                  <span className={`min-w-0 flex-1 ${m.done ? "text-fg-subtle line-through" : "text-fg"}`}>{m.title}</span></li>))}</ul>
                : <p className="text-fg-muted">등록된 마일스톤이 없습니다.</p>}
            </div>
            {sel.bottlenecks.length > 0 && (
              <div>
                <div className="label">병목·지연 ({sel.bottlenecks.length})</div>
                <ul className="divide-y divide-line border-y border-line">{sel.bottlenecks.map((b) => (
                  <li key={b.id} className="flex flex-wrap items-center gap-x-2 gap-y-0.5 py-1.5"><span className="mono w-44 shrink-0 text-fg-muted">{b.start} ~ {b.end}</span>
                    <span className={`min-w-0 flex-1 ${b.open ? "text-warn" : "text-fg-subtle"}`}>{b.title}{b.open ? "" : " (해소)"}</span>
                    {plan && <span className={`num shrink-0 text-meta ${b.open ? "text-warn" : "text-fg-subtle"}`}>{bottleneckSpan(b, plan.today)}</span>}</li>))}</ul>
              </div>
            )}
          </div>
        )}
      </AdaptiveInspector>
    </div>
  );
}

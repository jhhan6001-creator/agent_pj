// Platform 1.7.0 일정 달력 「연간」 — 유료 라이선스 없이 그린 경량 12개월 타임라인
//  - 1.11.0: PC에서 타임라인을 끌면 그 기간 요약(RangeSummary)을 연다 — 월간 · 주간과 같은 동작
//  4.30.0 (ADR 050): 모든 과제의 경로를 같은 한 해 눈금 위에 놓는다. 과제 화면 머리의 경로와 같은 모양이다
//   · 홈 = 시작 ~ 목표 종료(점선은 종료일 추정), 빛 = 진행률만큼, 빛의 끝 = 지금 위치. 「오늘」 선보다 뒤에 있으면 늦고 있다는 뜻
//   · ◆ 마일스톤, ▲ ■ 열린 병목. 다음 마일스톤과 병목은 막대 아래에 글로 적어 가리키지 않아도 읽힌다
//   · 상태 거르기는 개수가 적힌 단추 한 줄. 해를 옮기는 단추는 달력 머리에 있다
//   · 휴대폰: 옆으로 밀지 않는다. 과제마다 이름 아래에 한 해가 화면 폭 그대로 들어간다
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type MouseEvent as RMouseEvent } from "react";
import { IconOpen } from "./icons/AxIcons";
import { api, dayWord, fmtDay, type AnnualPlan, type AnnualRow, type ProjectSegments } from "../api/client";
import { addDays, barSpan, dayGap, dueState, fillEnd, fracDate, nextStop, openOf, rowState, yearFrac } from "../lib/calendar";
import { bottleneckSpan } from "../lib/measure";
import { dateText, whenText } from "../lib/when";
import AdaptiveInspector from "./AdaptiveInspector";
import { EventMark } from "./Agenda";
import { TrackIcon } from "./Glyphs";
import { SkeletonRows } from "./motion";
import { PersonTag, personName, useTeamPeople, OwnerSelect } from "./People";
import { ProjectThumb } from "./ProjectThumb";
import { SegChoice } from "./SegTabs";
import { Dots, Empty, Word } from "./ui";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
type Filter = "all" | AnnualRow["status"];
type Bn = AnnualRow["bottlenecks"][number];
const FILTERS: { id: Filter; label: string; short?: string }[] = [{ id: "all", label: "전체" }, { id: "active", label: "진행 중" }, { id: "delayed", label: "병목 · 지연", short: "병목" }, { id: "done", label: "완료" }];
const MONTHS = Array.from({ length: 12 }, (_, i) => i + 1);

const heldText = (b: Bn, today: string) => dayWord(`D+${Math.max(0, dayGap(b.start, today))}`, true);
const RowWord = ({ r }: { r: AnnualRow }) => { const s = rowState(r); return <Word tone={s.tone} shape={s.shape}>{s.word}</Word>; };

/** 한 과제의 한 해. 자리는 모두 그 해 안의 비율(%)이라 폭이 바뀌어도 달 눈금과 어긋나지 않는다 */
function YearRail({ r, year, today, pct }: { r: AnnualRow; year: number; today: string; pct: number }) {
  const bar = barSpan(r.start, r.end, year), at = fillEnd(r.start, r.end, pct), next = nextStop(r), stuck = openOf(r), worst = stuck[0];
  const [y0, y1] = [`${year}-01-01`, `${year}-12-31`];
  const lit = Math.max(0, yearFrac(at, year) * 100 - bar.left);
  const inYear = (d: string) => d >= y0 && d <= y1;
  /** 자리가 오른쪽 절반이면 글을 왼쪽으로 뻗는다 */
  const label = (d: string) => { const f = yearFrac(d, year) * 100; return f > 55 ? { right: true, style: { paddingRight: `${100 - f}%` } } : { right: false, style: { paddingLeft: `${f}%` } }; };
  return (
    <span className="year-plane" aria-hidden>
      <span className="year-rail">
        <span className="year-bar" style={{ left: `${bar.left}%`, width: `${bar.width}%` }} data-est={r.estimated || undefined} data-from={r.start < y0 || undefined} data-on={r.end > y1 || undefined} />
        {lit > 0 && <span className="year-lit" style={{ left: `${bar.left}%`, width: `${lit}%` }} data-from={r.start < y0 || undefined} data-done={r.status === "done" || undefined} />}
        {stuck.map((b) => { const s = barSpan(b.start, b.end, year); return b.end < y0 || b.start > y1 ? null : <span key={b.id} className="year-stuck" data-tone={b.alert === "red" ? "danger" : "warn"} style={{ left: `${s.left}%`, width: `${s.width}%` }} />; })}
        {r.milestones.filter((m) => inYear(m.date)).map((m) => (
          <span key={m.id || m.date + m.title} className="year-stop" data-state={m.done || r.status === "done" ? "done" : m.date < today ? "late" : m === next ? "next" : "todo"} style={{ left: `${yearFrac(m.date, year) * 100}%` }} />
        ))}
        {r.status !== "done" && inYear(at) && <span className="year-light" data-tone={worst ? (worst.alert === "red" ? "danger" : "warn") : undefined} style={{ left: `${yearFrac(at, year) * 100}%` }} />}
      </span>
      {next && inYear(next.date) && (() => { const l = label(next.date), s = dueState(next.date, today); return (
        <span className="year-label" data-right={l.right || undefined} style={l.style}><span><b className="num">{fmtDay(next.date)}</b> {next.title} <em data-tone={s.tone}>{s.word}</em></span></span>); })()}
      {worst && inYear(worst.start) && (() => { const l = label(worst.start), tone = worst.alert === "red" ? "danger" : "warn"; return (
        <span className="year-label" data-right={l.right || undefined} style={l.style}><span><EventMark state={{ shape: tone === "danger" ? "stop" : "warn", tone }} /> <em data-tone={tone}>{heldText(worst, today)}</em> {worst.title}{stuck.length > 1 && ` 외 ${stuck.length - 1}건`}</span></span>); })()}
    </span>
  );
}

export default function AnnualGanttView({ year, tick, onOpen, mobile, toast, onRange }: {
  year: number; tick: number; onOpen: (id: string) => void; mobile: boolean; toast: Toast;
  onRange?: (start: string, end: string, x: number, y: number) => void;
}) {
  const [plan, setPlan] = useState<AnnualPlan | null>(null);
  const [failed, setFailed] = useState("");
  const [segs, setSegs] = useState<ProjectSegments[]>([]);
  const [filter, setFilter] = useState<Filter>("all");
  const [track, setTrack] = useState("");
  const [owner, setOwnerFilter] = useState("");
  const [selId, setSelId] = useState("");
  const plane = useRef<HTMLDivElement>(null);
  const [span, setSpan] = useState<{ a: number; b: number; x: number; y: number } | null>(null);
  const swallowClick = useRef(false);
  const team = useTeamPeople(!!plan?.can_edit);
  const who = (email?: string) => personName(plan?.people, email);
  const wanted = useRef(year);
  wanted.current = year;

  const load = useCallback(() => {
    api.annual(year).then((p) => { if (wanted.current === year) { setPlan(p); setFailed(""); } }).catch((e) => { if (wanted.current === year) setFailed(e.message); });
    api.segments().then(setSegs).catch(() => undefined);
  }, [year]);
  useEffect(() => { load(); }, [load, tick]);
  const setOwner = async (pid: string, email: string) => {
    try { await api.setProjectOwner(pid, email); toast(email ? `과제 담당자를 ${who(email) || email.split("@")[0]}님으로 정했습니다.` : "과제 담당자를 비웠습니다.", "ok"); load(); }
    catch (e: any) { toast(e.message, "err"); }
  };

  const ready = plan?.year === year;
  const all = ready ? plan.rows : [];
  const today = plan?.today ?? "";
  const pct = (r: AnnualRow) => (r.status === "done" ? 100 : segs.find((s) => s.project_id === r.project_id)?.progress_pct ?? 0);
  const tracks = useMemo(() => Array.from(new Set(all.map((r) => r.track_name).filter(Boolean))), [plan, ready]); // eslint-disable-line react-hooks/exhaustive-deps
  const owners = useMemo(() => Array.from(new Set(all.map((r) => r.owner_email ?? "").filter(Boolean))).sort(), [plan, ready]); // eslint-disable-line react-hooks/exhaustive-deps
  const pool = all.filter((r) => (!track || r.track_name === track) && (!owner || r.owner_email === owner));
  const rows = pool.filter((r) => filter === "all" || r.status === filter);
  const sel = all.find((r) => r.project_id === selId) ?? null;
  const now = today.startsWith(String(year)) ? yearFrac(today, year) * 100 : null;

  // 1.11.0: 타임라인 끌기 → 기간 요약
  const fracAt = (clientX: number) => {
    const r = plane.current?.getBoundingClientRect();
    return r ? Math.min(1, Math.max(0, (clientX - r.left) / Math.max(1, r.width))) : 0;
  };
  const startDrag = (e: RMouseEvent) => {
    const r = plane.current?.getBoundingClientRect();
    if (mobile || !onRange || e.button !== 0 || !r || e.clientX < r.left || e.clientX > r.right) return;
    const a = fracAt(e.clientX), sx = e.clientX;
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
      onRange(fracDate(Math.min(cur.a, cur.b), year), addDays(fracDate(Math.max(cur.a, cur.b), year), 1), cur.x, cur.y);
    };
    document.documentElement.classList.add("cal-span-dragging");
    window.addEventListener("mousemove", move);
    window.addEventListener("mouseup", up);
  };
  const picked = span && { from: fracDate(Math.min(span.a, span.b), year), to: fracDate(Math.max(span.a, span.b), year), left: Math.min(span.a, span.b) * 100, width: Math.abs(span.a - span.b) * 100 };

  /** 줄 하나를 말로: 막대는 보는 사람에게만 뜻이 있으므로 단추 이름에 같은 내용을 적는다 */
  const spoken = (r: AnnualRow) => {
    const next = nextStop(r), stuck = openOf(r);
    return [r.project_name, r.status === "done" ? "완료" : stuck.length ? "병목 · 지연" : "진행 중", `${dateText(r.start)}부터 ${dateText(r.end)}까지${r.estimated ? "(종료일 추정)" : ""}`, `진행률 ${pct(r)}%`,
      next && `다음 마일스톤 ${dateText(next.date)} ${next.title}`, stuck[0] && `병목 ${stuck[0].title} ${heldText(stuck[0], today)}`].filter(Boolean).join(", ");
  };

  return (
    <>
      <div className="cal-tools">
        <SegChoice<Filter> label="과제 상태" size="sm" value={filter} onChange={setFilter} grow={mobile}
          items={FILTERS.map((f) => ({ id: f.id, label: mobile && f.short ? f.short : f.label, badge: ready ? <span className="num text-fg-muted">{f.id === "all" ? pool.length : pool.filter((r) => r.status === f.id).length}</span> : undefined }))} />
        {(tracks.length > 1 || owners.length > 1) && <div className="cal-side">
          {tracks.length > 1 && <select className="input" value={track} onChange={(e) => setTrack(e.target.value)} aria-label="트랙 필터">
            <option value="">전체 트랙</option>{tracks.map((t) => <option key={t} value={t}>{t}</option>)}
          </select>}
          {owners.length > 1 && <select className="input" value={owner} onChange={(e) => setOwnerFilter(e.target.value)} aria-label="담당 필터">
            <option value="">전체 담당</option>{owners.map((o) => <option key={o} value={o}>{who(o) || o}</option>)}
          </select>}
        </div>}
      </div>
      {failed && <div className="cal-line" role="alert"><Word tone="warn" shape="warn">새로 불러오지 못했습니다</Word><span className="cal-line-sub">{failed}</span><button type="button" className="btn-quiet" onClick={load}>다시 불러오기</button></div>}

      {!ready ? !failed && <SkeletonRows rows={5} cols={[14, 30, 4]} />
        : rows.length === 0 ? <Empty art="schedule" compact title={all.length ? "조건에 맞는 과제가 없습니다" : `${year}년에 걸친 과제가 없습니다`}
            action={all.length ? <button type="button" className="btn-ghost" onClick={() => { setFilter("all"); setTrack(""); setOwnerFilter(""); }}>모두 보기</button> : undefined}>
            {all.length ? "거르기를 풀면 다른 과제가 보입니다." : "과제에 기록이나 마일스톤이 생기면 여기에 한 줄로 그려집니다."}</Empty>
        : <div className="year" style={{ "--now": now ?? -99 } as CSSProperties} onMouseDown={startDrag} onClickCapture={(e) => { if (swallowClick.current) { e.stopPropagation(); e.preventDefault(); } }}>
          <div className="year-axis" aria-hidden>
            <span className="year-name">과제</span>
            <div className="year-plane" ref={plane}>
              {MONTHS.map((m) => <span key={m} data-q={m % 3 === 1 || undefined} style={{ left: `${yearFrac(`${year}-${String(m).padStart(2, "0")}-01`, year) * 100}%` }}>{m}월</span>)}
              {now !== null && <b className="num" style={{ left: `${now}%` }} data-end={now > 90 || undefined}>오늘 {fmtDay(today)}</b>}
            </div>
          </div>
          <div className="year-body">
            <div className="year-lines" aria-hidden><div className="year-plane">
              {MONTHS.slice(1).map((m) => <i key={m} data-q={m % 3 === 1 || undefined} style={{ left: `${yearFrac(`${year}-${String(m).padStart(2, "0")}-01`, year) * 100}%` }} />)}
              {now !== null && <i data-now style={{ left: `${now}%` }} />}
              {picked && <span className="year-pick" style={{ left: `${picked.left}%`, width: `${picked.width}%` }} />}
            </div></div>
            <ul>{rows.map((r) => (
              <li key={r.project_id}>
                <button type="button" className="year-row" aria-label={spoken(r)} data-on={r.project_id === selId || undefined} onClick={() => setSelId(r.project_id)}>
                  <span className="year-name">
                    <ProjectThumb id={r.project_id} size={32} />
                    <span className="min-w-0">
                      <span className="year-title break-keep">{r.project_name}</span>
                      <span className="year-sub"><RowWord r={r} />{r.owner_email && !owner && <span>{who(r.owner_email)}</span>}</span>
                    </span>
                    <b className="year-pct num">{pct(r)}%</b>
                  </span>
                  <YearRail r={r} year={year} today={today} pct={pct(r)} />
                </button>
              </li>
            ))}</ul>
          </div>
          <ul className="year-key" aria-label="표시 읽는 법">
            <li><i className="year-key-rail" data-lit />진행한 만큼</li>
            <li><i className="year-key-rail" />남은 기간</li>
            {rows.some((r) => r.estimated) && <li><i className="year-key-rail" data-est />종료일 추정(시작 후 12주)</li>}
            <li><i className="year-stop" data-state="todo" />마일스톤</li>
            <li><i className="year-stop" data-state="done" />끝난 마일스톤</li>
            {rows.some((r) => openOf(r).length) && <li><i className="year-key-rail" data-stuck />막힌 구간</li>}
          </ul>
        </div>}
      {span && picked && (
        <div className="span-drag-tip num" style={{ left: Math.min(span.x + 14, window.innerWidth - 240), top: span.y + 16 }} role="status" aria-live="polite">
          <b>{fmtDay(picked.from)} ~ {fmtDay(picked.to)}</b> {dayGap(picked.from, picked.to) + 1}일
        </div>
      )}

      <AdaptiveInspector open={!!sel} onClose={() => setSelId("")} label="과제 일정 상세" bodyClass="" title={sel?.project_name ?? ""}
        kicker={sel ? <Dots items={[<RowWord r={sel} />, `진행률 ${pct(sel)}%`]} /> : ""}
        footer={sel ? <button className="btn-primary" onClick={() => { const id = sel.project_id; setSelId(""); onOpen(id); }}>과제 열기<IconOpen className="h-4 w-4" /></button> : undefined}>
        {sel && plan && (
          <div className="cal-detail">
            <dl className="facts">
              <div><dt>트랙</dt><dd>{sel.track_name ? <span className="inline-flex items-center gap-1.5"><TrackIcon type={sel.track_type} name={sel.track_name} size={16} />{sel.track_name}</span> : <span className="text-fg-muted">정하지 않음</span>}</dd></div>
              <div><dt>기간</dt><dd>{dateText(sel.start)} ~ {dateText(sel.end)}{sel.estimated && <span className="block text-fg-muted">종료일은 추정입니다. 마일스톤이나 목표 기간을 정하면 바뀝니다.</span>}</dd></div>
              <div><dt>과제 담당</dt><dd>{plan.can_edit
                ? <OwnerSelect value={sel.owner_email || ""} people={team} label="과제 담당자" onChange={(e) => setOwner(sel.project_id, e)} />
                : sel.owner_email ? <PersonTag email={sel.owner_email} name={who(sel.owner_email)} /> : <span className="text-fg-muted">정하지 않음</span>}</dd></div>
              {sel.owner_set_by && <div><dt>담당 지정</dt><dd><PersonTag email={sel.owner_set_by} name={who(sel.owner_set_by)} /> <small className="num">{whenText(String(sel.owner_set_at || ""))}</small></dd></div>}
              <div><dt>만든 사람</dt><dd>{sel.created_by ? <PersonTag email={sel.created_by} name={who(sel.created_by)} /> : <span className="text-fg-muted">기록 없음</span>}</dd></div>
            </dl>
            <section aria-label="마일스톤">
              <header><h3>마일스톤 <span className="sec-n num">{sel.milestones.length}</span></h3></header>
              {sel.milestones.length ? <ul className="year-list">{sel.milestones.map((m) => { const s = dueState(m.date, plan.today), done = m.done || sel.status === "done"; return (
                <li key={m.id || m.date + m.title} data-done={done || undefined}><EventMark state={done ? { shape: "check", tone: "muted" } : { shape: "run", tone: s.tone === "muted" ? "accent" : s.tone }} />
                  <span>{m.title}</span><small className="num">{fmtDay(m.date)}</small>{!done && <Word tone={s.tone}>{s.word}</Word>}</li>); })}</ul>
                : <p className="cal-memo" data-none>등록된 마일스톤이 없습니다.</p>}
            </section>
            {sel.bottlenecks.length > 0 && <section aria-label="병목 · 지연">
              <header><h3>병목 · 지연 <span className="sec-n num">{sel.bottlenecks.length}</span></h3></header>
              <ul className="year-list">{sel.bottlenecks.map((b) => (
                <li key={b.id} data-done={!b.open || undefined}><EventMark state={!b.open ? { shape: "check", tone: "muted" } : b.alert === "red" ? { shape: "stop", tone: "danger" } : { shape: "warn", tone: "warn" }} />
                  <span>{b.title}</span><small className="num">{fmtDay(b.start)} ~ {fmtDay(b.end)}</small><Word tone={!b.open ? "muted" : b.alert === "red" ? "danger" : "warn"}>{b.open ? heldText(b, plan.today) : `해소 · ${bottleneckSpan(b, plan.today)}`}</Word></li>))}</ul>
            </section>}
          </div>
        )}
      </AdaptiveInspector>
    </>
  );
}

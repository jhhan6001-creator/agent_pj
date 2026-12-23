// Platform 1.8.0 · 일정 달력 기간 요약
//  달력에서 날짜를 끌어 기간을 잡으면, 그 기간에 남은 일정과 열린 병목, 걸친 과제를 모아 보여 준다.
//  데이터는 기존 /api/calendar(기간 이벤트)와 /api/calendar/annual(과제별 기간 막대)을 그대로 쓴다. 서버 변경 없음.
//  4.30.0 (ADR 050): 목록 보기와 같은 줄을 쓴다. 일정을 누르면 그 일정의 상세가, 과제를 누르면 과제가 열린다
import { useEffect, useMemo, useRef, useState } from "react";
import { api, fmtDay, type AnnualRow, type CalEvent } from "../api/client";
import { addDays, dayGap, openBottlenecks, rowState } from "../lib/calendar";
import { dateText, dayOf } from "../lib/when";
import { Agenda } from "./Agenda";
import { SkeletonRows } from "./motion";
import { ProjectThumb } from "./ProjectThumb";
import { CloseButton, Dots, Word } from "./ui";

export default function RangeSummary({ start, end, x, y, pid, mobile, onClose, onOpen, onEvent }: {
  /** end 는 FullCalendar 와 같이 다음 날(미포함) */
  start: string; end: string; x: number; y: number; pid: string; mobile: boolean;
  onClose: () => void; onOpen: (projectId: string) => void; onEvent: (e: CalEvent) => void;
}) {
  const last = addDays(end, -1), days = dayGap(start, end), today = dayOf(Date.now());
  const [events, setEvents] = useState<CalEvent[] | null>(null);
  const [rows, setRows] = useState<AnnualRow[]>([]);
  const [error, setError] = useState("");
  const [people, setPeople] = useState<Record<string, string>>({});
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let live = true;
    const y0 = Number(start.slice(0, 4)), y1 = Number(last.slice(0, 4));
    const years = Array.from({ length: Math.min(5, y1 - y0 + 1) }, (_, i) => y0 + i); // 여러 해에 걸친 기간도 해마다 불러온다(최대 5년)
    Promise.all([
      api.calendar(start, end, ["milestone", "meeting", "bottleneck"], pid),
      Promise.all(years.map((yr) => api.annual(yr))),
    ]).then(([cal, plans]) => {
      if (!live) return;
      setEvents(cal.events);
      setPeople(Object.assign({}, cal.people ?? {}, ...plans.map((p) => p.people ?? {})));
      const seen = new Map<string, AnnualRow>();
      plans.flatMap((p) => p.rows).forEach((r) => seen.set(r.project_id, r));
      setRows([...seen.values()]);
    }).catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, [start, end, last, pid]);

  useEffect(() => {
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    const down = (e: MouseEvent) => {
      const target = e.target as Element | null;
      if (box.current && target && !box.current.contains(target) && !target.closest?.(".fc-daygrid-day, .fc-timegrid-slot")) onClose();
    };
    window.addEventListener("keydown", key);
    window.addEventListener("mousedown", down);
    box.current?.focus();
    return () => { window.removeEventListener("keydown", key); window.removeEventListener("mousedown", down); };
  }, [onClose]);

  const left = useMemo(() => (events ?? []).filter((e) => !["done", "dismissed", "resolved"].includes(e.extendedProps.status)), [events]);
  const stuck = useMemo(() => openBottlenecks(left), [left]);
  const projects = useMemo(() => rows
    .filter((r) => r.start <= last && r.end >= start && (!pid || r.project_id === pid))
    .sort((a, b) => (a.status === "done" ? 1 : 0) - (b.status === "done" ? 1 : 0) || a.end.localeCompare(b.end)), [rows, start, last, pid]);

  const W = 460;
  // 끌어서 놓은 지점 아래에 열고, 화면 아래가 모자라면 위쪽으로 올려 선택한 줄을 가리지 않게 한다.
  const H = Math.min(500, window.innerHeight * 0.8);
  const below = y + 24 + H <= window.innerHeight;
  const from = Math.max(12, Math.min(x - W / 2, window.innerWidth - W - 12));
  // 4.13.0 M-06: 놓은 지점 쪽 모서리에서 커진다(--popover-origin)
  const style = mobile ? undefined : {
    left: from,
    top: below ? y + 24 : Math.max(12, y - H - 96),
    width: W,
    ["--popover-origin" as string]: `${Math.round(Math.max(0, Math.min(W, x - from)))}px ${below ? "top" : "bottom"}`,
  } as React.CSSProperties;
  return (
    <div ref={box} tabIndex={-1} role="dialog" aria-label={`${dateText(start)}부터 ${dateText(last)}까지 기간 요약`} style={style} data-state="open"
      className={`popover range fixed z-popover border border-line-strong bg-surface outline-none ${mobile ? "inset-x-0 bottom-0 rounded-t-lg" : "rounded-md"}`}>
      <header>
        <div className="min-w-0">
          <h2>{dateText(start)}{days > 1 && <> ~ {dateText(last)}</>}</h2>
          {events && <p><Dots items={[`${days}일`, `남은 일정 ${left.length - stuck.length}건`, stuck.length > 0 && <Word tone="warn" shape="warn">병목 {stuck.length}건</Word>, `과제 ${projects.length}개`]} /></p>}
        </div>
        <CloseButton label="기간 요약 닫기" onClick={onClose} />
      </header>
      <div className="range-body">
        {error ? <p className="range-none"><Word tone="warn" shape="warn">불러오지 못했습니다</Word> {error}</p> : !events ? <SkeletonRows rows={4} cols={[3, 16, 5]} /> : <>
          <Agenda events={left} period={{ start, end }} today={today} people={people} onOpen={onEvent} hide={{ project: !!pid }}
            empty={<p className="range-none">이 기간에 남은 일정이 없습니다.</p>} />
          {projects.length > 0 && <section>
            <h3>이 기간에 걸친 과제</h3>
            <ul>{projects.map((r) => { const s = rowState(r), n = r.milestones.filter((m) => !m.done && m.date >= start && m.date <= last).length; return (
              <li key={r.project_id}><button type="button" className="range-row" onClick={() => onOpen(r.project_id)}>
                <ProjectThumb id={r.project_id} size={24} />
                <span className="min-w-0"><b>{r.project_name}</b><small><Dots items={[<span className="num">{fmtDay(r.start)} ~ {fmtDay(r.end)}{r.estimated ? "(추정)" : ""}</span>, n > 0 && `이 기간 마일스톤 ${n}개`]} /></small></span>
                <Word tone={s.tone} shape={s.shape}>{s.word}</Word>
              </button></li>); })}</ul>
          </section>}
        </>}
      </div>
    </div>
  );
}

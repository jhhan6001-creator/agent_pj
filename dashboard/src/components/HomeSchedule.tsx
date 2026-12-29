// Platform 4.69.0 · 첫 화면 「일정」 판과 축약 달력 (UX-01, ADR 070 · 계획안 02장 2~4 · 6절)
//  · 모양은 판의 폭으로 정한다(lib/compactCal.ts): 넓으면 칸마다 「14:00 합동 검토 +1」, 보통이면 날짜 · 표시 점 · 건수,
//    7칸이 들어가지 않으면(좁은 판 · 큰 확대) 한 주 목록. 어느 모양이든 고른 날의 일정은 판 아래에 시간 순으로 이어진다
//  · 키보드: 칸에서 화살표 · Home · End · PageUp · PageDown 으로 날을 옮기고, Enter 로 그날 목록에 들어간다.
//    목록에서 Esc 를 누르면 고른 날짜 칸으로 돌아온다. 고른 날 · 보기는 이 탭에 남아 과제에 다녀와도 그대로다
//  · 이달이 아닌 날은 「12/1」처럼 달을 붙이고, 오늘은 「오늘」 글자, 고른 날은 테두리로 가른다(색만으로 가르지 않는다)
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { api, type CalEvent, type CalFeed } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { askCopilot } from "../lib/copilotBus";
import { calTitle, gridOf, isDay, ownerOf, periodOf, periodText, shiftPeriod, weekdayOf, WEEKDAYS, eventState } from "../lib/calendar";
import { cellSpeech, compactMode, dayItems, keyMove, leadText, monthCells, weekCells, whenLine, type CompactMode, type DayCell } from "../lib/compactCal";
import { useSessionState } from "../lib/viewState";
import { dateText, dayOf } from "../lib/when";
import { EventMark, KIND_LABEL } from "./Agenda";
import { LoadFail, STALE } from "./LoadState";
import { Fold } from "./motion";
import { personName } from "./People";
import { SegTabs } from "./SegTabs";
import { Word } from "./ui";

const ALL = ["milestone", "meeting", "bottleneck"];
const WEEK_ORDER = [...WEEKDAYS.slice(1), WEEKDAYS[0]]; // 한 주는 월요일부터
type Who = "mine" | "team";

/** 상자의 안쪽 폭. 창 크기가 아니라 판이 실제로 받은 폭이다 */
function useBoxWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [w, setW] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current; if (!el) return;
    const read = () => setW(Math.round(el.clientWidth));
    read();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(read); ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

export default function HomeSchedule({ tick, onOpen }: { tick: number; onOpen: (projectId: string) => void }) {
  const { me } = useAuth();
  const today = dayOf(Date.now());
  const [stored, setStored] = useSessionState("rdax.home.calDay", "");
  const day = isDay(stored) ? stored : today;
  const setDay = useCallback((d: string) => setStored(d === today ? "" : d), [setStored, today]);
  const [whoRaw, setWho] = useSessionState("rdax.home.calWho", "mine");
  const who: Who = whoRaw === "team" ? "team" : "mine";
  const [boxRef, width] = useBoxWidth<HTMLDivElement>();
  const mode: CompactMode = compactMode(width);

  // 받는 범위는 고른 날이 든 달의 표 전체. 한 주 목록도 그 안에 든다
  const { start, end } = gridOf("month", day);
  const key = `${start}|${end}`;
  const [feed, setFeed] = useState<{ key: string; data: CalFeed } | null>(null);
  const [bad, setBad] = useState<{ key: string; why: string } | null>(null);
  const wanted = useRef(key);
  wanted.current = key;
  const load = useCallback(async () => {
    try { const data = await api.calendar(start, end, ALL, ""); if (wanted.current === key) { setFeed({ key, data }); setBad(null); } }
    catch (e: any) { if (wanted.current === key) setBad({ key, why: e?.message || "서버가 답하지 않습니다." }); }
  }, [key, start, end]);
  useEffect(() => { void load(); }, [load, tick]);
  const current = feed?.key === key ? feed.data : null;
  const ready = !!current;
  const failed = bad?.key === key ? bad.why : "";
  const mine = (me?.email || "").toLowerCase();
  const events = useMemo<CalEvent[]>(() => {
    const all = current?.events ?? [];
    return who === "team" ? all : all.filter((e) => ownerOf(e).toLowerCase() === mine);
  }, [current, who, mine]);
  const people = current?.people ?? {};

  const month = useMemo(() => monthCells(events, day, today), [events, day, today]);
  const week = useMemo(() => weekCells(events, day, today), [events, day, today]);
  const items = useMemo(() => dayItems(events, day), [events, day]);
  const unit = mode === "list" ? "week" : "month";

  // ---------------------------------------------------------------- 키보드: 고른 날 칸 하나만 Tab 으로 들어온다
  const gridRef = useRef<HTMLDivElement>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const wantFocus = useRef(false);
  const focusCell = (d: string) => gridRef.current?.querySelector<HTMLElement>(`[data-day="${d}"]`)?.focus({ preventScroll: false });
  useEffect(() => { if (wantFocus.current) { wantFocus.current = false; focusCell(day); } }, [day, mode, ready]);
  const onGridKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const from = (e.target as HTMLElement).closest<HTMLElement>("[data-day]")?.dataset.day;
    if (!from) return;
    if (e.key === "Enter" || e.key === " ") { // 그날 목록으로 들어간다. 일정이 없으면 그 자리에 머문다
      e.preventDefault();
      setDay(from);
      requestAnimationFrame(() => listRef.current?.querySelector<HTMLElement>("button")?.focus());
      return;
    }
    const to = keyMove(from, e.key, e.shiftKey, mode);
    if (!to) return;
    e.preventDefault();
    wantFocus.current = true;
    if (to === from) focusCell(to); else setDay(to);
  };
  const onListKey = (e: KeyboardEvent<HTMLElement>) => {
    if (e.key !== "Escape") return;
    e.preventDefault(); e.stopPropagation();
    focusCell(day);
  };

  const [openId, setOpenId] = useState("");
  useEffect(() => { setOpenId(""); }, [day]);
  const atNow = periodOf(unit, day).start <= today && today < periodOf(unit, day).end;
  const step = (n: 1 | -1) => setDay(shiftPeriod(unit, day, n, today));
  const title = mode === "list" ? periodText("week", day, today) : periodText("month", day, today);

  const cell = (c: DayCell) => {
    const sel = c.day === day;
    return (
      <div key={c.day} role="gridcell" aria-selected={sel} className="hcal-cell">
        <button type="button" data-day={c.day} tabIndex={sel ? 0 : -1} aria-label={cellSpeech(c, sel, ready)}
          className="hcal-btn" data-out={!c.inMonth || undefined} data-today={c.today || undefined} data-sel={sel || undefined} data-n={c.count || undefined}
          onClick={() => setDay(c.day)}>
          <span className="hcal-n num" aria-hidden>{c.label}{c.today && <span className="hcal-now">오늘</span>}</span>
          {mode === "rich" && c.lead && (
            <span className="hcal-lead" aria-hidden>
              <span className="hcal-title">{c.lead.when && <span className="hcal-when num">{c.lead.when} </span>}{c.lead.title}</span>
              {c.rest > 0 && <span className="hcal-more num">+{c.rest}</span>}
            </span>
          )}
          {mode === "dots" && c.count > 0 && (
            <span className="hcal-dots" aria-hidden>
              <span className="hcal-marks">{c.marks.map((m, i) => <EventMark key={i} state={m} />)}</span>
              <span className="num">{c.count}</span>
            </span>
          )}
        </button>
      </div>
    );
  };

  return (
    <section className="panel overflow-hidden" data-desk="schedule" aria-labelledby="hcal-h">
      <div className="sec-h">
        <h2 id="hcal-h">일정</h2>
        {ready && <span className="sec-n num">{mode === "list" ? `이번 주 ${new Set(week.flatMap((c) => c.ids)).size}건` : `${Number(day.slice(5, 7))}월 ${month.total}건`}</span>}
        <div className="sec-acts">
          <SegTabs<Who> label="일정 범위" size="sm" value={who} onChange={setWho} items={[{ id: "mine", label: "내 일정" }, { id: "team", label: "팀 전체" }]} />
        </div>
      </div>
      <div ref={boxRef} className="hcal" data-mode={mode}>
        <div className="hcal-top">
          <h3 className="hcal-period num" aria-live="polite">{title}</h3>
          <div className="cal-step" role="group" aria-label="기간 옮기기">
            <button type="button" aria-label={mode === "list" ? "이전 주" : "이전 달"} onClick={() => step(-1)}><ChevronLeft className="h-5 w-5" aria-hidden /></button>
            <button type="button" aria-disabled={(atNow && day === today) || undefined} onClick={() => setDay(today)}>오늘</button>
            <button type="button" aria-label={mode === "list" ? "다음 주" : "다음 달"} onClick={() => step(1)}><ChevronRight className="h-5 w-5" aria-hidden /></button>
          </div>
        </div>
        {failed && <LoadFail flush word={ready ? STALE : "일정을 불러오지 못했습니다"} retry={load}>{failed}</LoadFail>}

        <div ref={gridRef} role="grid" aria-label={`${title} 축약 달력. 화살표로 날짜를 옮기고 Enter 로 그날 일정에 들어갑니다`}
          aria-readonly className="hcal-grid" onKeyDown={onGridKey} aria-busy={!ready && !failed || undefined}>
          {mode === "list" ? week.map((c) => (
            <div key={c.day} role="row" className="hcal-row">
              <div role="gridcell" aria-selected={c.day === day} className="hcal-cell">
                <button type="button" data-day={c.day} tabIndex={c.day === day ? 0 : -1} aria-label={cellSpeech(c, c.day === day, ready)}
                  className="hcal-btn" data-out={!c.inMonth || undefined} data-today={c.today || undefined} data-sel={c.day === day || undefined} onClick={() => setDay(c.day)}>
                  <span className="hcal-n num" aria-hidden>{c.label}<span className="hcal-wd">{weekdayOf(c.day)}</span>{c.today && <span className="hcal-now">오늘</span>}</span>
                  <span className="hcal-title" aria-hidden>{ready ? (c.count ? leadText(c) : "일정 없음") : ""}</span>
                </button>
              </div>
            </div>
          )) : <>
            <div role="row" className="hcal-row hcal-head">{WEEK_ORDER.map((w) => <span key={w} role="columnheader" aria-label={`${w}요일`}>{w}</span>)}</div>
            {month.weeks.map((w) => <div key={w[0].day} role="row" className="hcal-row">{w.map(cell)}</div>)}
          </>}
        </div>

        <section className="hcal-day" aria-labelledby="hcal-day-h" onKeyDown={onListKey}>
          <h3 id="hcal-day-h" aria-live="polite">
            {dateText(day)}{day === today && <Word tone="accent">오늘</Word>}{ready && <span className="sec-n num">{items.length}건</span>}
          </h3>
          {!ready ? <p className="hcal-note">{failed ? "일정을 읽지 못해 이날 일정을 알 수 없습니다." : "불러오는 중입니다."}</p>
            : items.length === 0 ? <p className="hcal-note">{who === "mine" ? "이날 내 일정은 없습니다." : "이날은 일정이 없습니다."}</p>
            : <ul ref={listRef}>{items.map((e) => (
              <DayRow key={e.id} e={e} day={day} today={today} people={people} open={openId === e.id}
                onToggle={() => setOpenId(openId === e.id ? "" : e.id)} onOpen={onOpen} />
            ))}</ul>}
          <div className="hcal-acts">
            <button type="button" className="btn-quiet" onClick={() => askCopilot(`${dateText(day)} 일정 ${items.length}건을 확인하고 겹치거나 준비할 일을 정리해줘`)}>이날 일정 AI에게 묻기</button>
            <a className="btn-quiet" href={`#calendar?date=${day}`}>달력에서 보기</a>
          </div>
        </section>
      </div>
    </section>
  );
}

/** 고른 날의 일정 한 줄. 누르면 원문(메모) · 참석 · 과제가 그 자리에서 열린다 */
function DayRow({ e, day, today, people, open, onToggle, onOpen }: {
  e: CalEvent; day: string; today: string; people: Record<string, string>; open: boolean; onToggle: () => void; onOpen: (pid: string) => void;
}) {
  const p = e.extendedProps, s = eventState(e, today);
  const who = personName(people, ownerOf(e));
  const id = `hcal-ev-${e.id.replace(/[^a-zA-Z0-9_-]/g, "")}`;
  const span = e.start.slice(0, 10) < day ? "계속" : "";
  return (
    <li className="hcal-ev">
      <button type="button" className="hcal-ev-btn" aria-expanded={open} aria-controls={id} onClick={onToggle}>
        <EventMark state={s} />
        <span className="hcal-ev-when num">{span || whenLine(e)}</span>
        <span className="hcal-ev-title"><span className="sr-only">{KIND_LABEL[p.kind]} </span>{calTitle(e.title)}</span>
        {s.word && s.shape !== "check" && <Word tone={s.tone}>{s.word}</Word>}
      </button>
      <Fold id={id} open={open} lazy>
        <dl className="facts hcal-facts">
          <div><dt>언제</dt><dd className="num">{whenLine(e)}</dd></div>
          <div><dt>종류</dt><dd>{KIND_LABEL[p.kind]}</dd></div>
          {who && <div><dt>담당</dt><dd>{who}</dd></div>}
          {p.attendees && <div><dt>참석</dt><dd className="break-keep">{String(p.attendees)}</dd></div>}
          {(p.notes || p.impact_summary) && <div><dt>원문</dt><dd className="whitespace-pre-line break-words">{String(p.notes || p.impact_summary)}</dd></div>}
        </dl>
        {p.project_id && <button type="button" className="btn-quiet" onClick={() => onOpen(p.project_id)}>{p.project_name || "과제"} 열기</button>}
      </Fold>
    </li>
  );
}

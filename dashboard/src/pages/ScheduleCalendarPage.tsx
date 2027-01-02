// v0.85 일정 및 달력 · FullCalendar(MIT 코어)는 월간 · 주간 칸만 그리고, 목록 · 연간은 직접 그린다
//  4.26.0: 넓은 칸과 상세에서는 제목을 다 보여 준다. 좁은 월간은 한눈에 읽히도록 요약한다.
//  4.30.0 (ADR 050): 네 보기가 한 판이다. 기간(제목 · 이전 · 오늘 · 다음) · 표시(◆ ● ▲) · 거르기가 늘 같은 자리에 있다
//   · 표시가 곧 범례이고 켜고 끄는 단추다. 세 층을 늘 함께 받아 화면에서 거르므로 누르면 바로 바뀐다
//   · 일정마다 두르던 상자와 병목 빗금을 걷었다. 병목은 모양(▲ ■)과 「7일째」로, 기한이 지난 마일스톤은 「2일 지남」으로 읽는다
//   · 빈 날짜를 끌면 그 기간의 요약(RangeSummary), 마일스톤을 끌면 날짜 옮기기
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import FullCalendar from "@fullcalendar/react";
import dayGridPlugin from "@fullcalendar/daygrid";
import timeGridPlugin from "@fullcalendar/timegrid";
import interactionPlugin from "@fullcalendar/interaction";
import type { DateSelectArg, DatesSetArg, DayCellContentArg, DayHeaderContentArg, EventClickArg, EventContentArg, EventDropArg, EventInput } from "@fullcalendar/core";
import type { DateClickArg } from "@fullcalendar/interaction";
import koLocale from "@fullcalendar/core/locales/ko";
import { ChevronLeft, ChevronRight, ListFilter, Plus } from "lucide-react";
import { IconBottleneck, IconOpen, IconUrgent } from "../components/icons/AxIcons";
import AdaptiveInspector from "../components/AdaptiveInspector";
import { Agenda, AgendaRow, EventFace, EventMark, KIND_LABEL } from "../components/Agenda";
import { useIsMobile } from "../hooks/useIsMobile";
import { useSessionState } from "../lib/viewState";
import { api, pickLabel, fmtDay, type Bottleneck, type CalEvent, type CalFeed, type Project } from "../api/client";
import BottleneckModal from "../components/BottleneckModal";
import { SegTabs } from "../components/SegTabs";
import { Dots, Empty, PageHeader, Word } from "../components/ui";
import { Fold, SkeletonRows } from "../components/motion";
import { LoadFail, STALE } from "../components/LoadState";
import { useAuth } from "../context/AuthContext";
import AnnualGanttView from "../components/AnnualGanttView";
import RangeSummary from "../components/RangeSummary";
import { useMonthSpanDrag } from "../hooks/useMonthSpanDrag";
import { HistoryButton } from "../components/ChangeHistory";
import { PersonTag, personName, useTeamPeople, OwnerSelect } from "../components/People";
import { flashHighlight } from "../lib/copilotBus";
import { addDays, calTitle, dayGap, eventClock, eventEndDay, eventRank, eventState, gridOf, inDay, isDay, isUrgent, openBottlenecks, ownerOf, periodOf, periodText, shiftPeriod, sortDay, weekdayOf, within, type CalView, type Unit } from "../lib/calendar";
import { dateText, dayOf, whenText } from "../lib/when";
import { ProjectThumb } from "../components/ProjectThumb";
import NewItemModal from "../components/NewItemModal";
import { ask } from "../lib/ask";
import { SWIPE_SKIP_LOOSE, useSwipeTabs } from "../hooks/useSwipeTabs";
import { tie } from "../lib/text";
import FindTimeDialog from "../components/assistant/FindTimeDialog";
import AssistantCardDialog from "../components/assistant/AssistantCardDialog";
import { PaEventActions, PaEventFacts } from "../components/assistant/PaEventPanel";
import type { AssistantHome } from "../api/client";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
type Layer = CalEvent["extendedProps"]["kind"];
const TABS: { id: CalView; label: string }[] = [{ id: "month", label: "월간" }, { id: "week", label: "주간" }, { id: "list", label: "목록" }, { id: "annual", label: "연간" }];
const MOBILE_TABS: { id: CalView; label: string }[] = [{ id: "list", label: "주간목록" }, { id: "month", label: "월간" }, { id: "annual", label: "연간" }];
const LAYERS: { id: Layer; label: string; more?: string; mark: Parameters<typeof EventMark>[0]["state"] }[] = [
  { id: "milestone", label: "마일스톤", mark: { shape: "run", tone: "accent" } },
  { id: "meeting", label: "미팅", more: " · 리뷰", mark: { shape: "ok", tone: "neutral" } },
  { id: "bottleneck", label: "병목", more: " · 지연", mark: { shape: "warn", tone: "warn" } },
];
const ALL_LAYERS = LAYERS.map((l) => l.id);
const NO_EVENTS: CalEvent[] = [];
const LAYER_KEY = "rdax.calLayers";
const STEP_NAME: Record<Unit, string> = { week: "주", month: "달", year: "해" };
const STATUS_LABEL: Record<string, string> = { open: "예정", in_progress: "진행 중", done: "완료", dismissed: "취소" };
const ymd = (d: Date) => d.toLocaleDateString("sv-SE");

const Fact = ({ name, children }: { name: string; children: ReactNode }) => (
  <div><dt>{name}</dt><dd>{children || <span className="text-fg-muted">기록 없음</span>}</dd></div>
);

export default function ScheduleCalendarPage({ projects, tick, onOpen, toast }: {
  projects: Project[]; tick: number; onOpen: (id: string) => void; toast: Toast;
}) {
  const { can, me } = useAuth();
  const mobile = useIsMobile();
  const today = dayOf(Date.now());
  // 4.19.0: 보기 · 기준일 · 거르기는 이 탭에서 기억한다. 과제에 다녀와도 보던 달과 담당이 그대로다
  const [stored, setStored] = useSessionState("rdax.cal.view", "");
  const tabs = mobile ? MOBILE_TABS : TABS;
  const view: CalView = tabs.find((t) => t.id === stored)?.id ?? tabs[0].id;
  const unit: Unit = view === "annual" ? "year" : view === "week" || (view === "list" && mobile) ? "week" : "month";
  const [baseDate, setBaseDate] = useSessionState("rdax.cal.date", "");
  const cursor = isDay(baseDate) ? baseDate : today;
  const setDay = (d: string) => setBaseDate(d === today ? "" : d); // 오늘을 보고 있었다면 내일은 내일의 오늘에서
  const period = periodOf(unit, cursor);
  const atToday = within(period, today);
  const [layers, setLayers] = useState<Layer[]>(() => {
    try { const v = JSON.parse(localStorage.getItem(LAYER_KEY) || "null"); return Array.isArray(v) ? ALL_LAYERS.filter((l) => v.includes(l)) : ALL_LAYERS; }
    catch { return ALL_LAYERS; }
  });
  const [pid, setPid] = useSessionState("rdax.cal.project", "");
  const [owner, setOwner] = useSessionState("rdax.cal.owner", ""); // 4.15.0 10.4 담당 선택(화면에서 거른다)
  useEffect(() => {
    const sync = (e: StorageEvent) => {
      if (e.key !== LAYER_KEY) return;
      try {
        const v = JSON.parse(localStorage.getItem(LAYER_KEY) || "null");
        if (Array.isArray(v)) setLayers(ALL_LAYERS.filter(l => v.includes(l)));
      } catch { /* keep the current filters */ }
    };
    window.addEventListener("storage", sync);
    return () => window.removeEventListener("storage", sync);
  }, []);
  const [filterOpen, setFilterOpen] = useState(false);

  // 받는 범위는 보고 있는 칸 전체다. 월간과 목록은 같은 범위라 오가도 다시 받지 않는다
  const { start, end } = gridOf(unit, cursor);
  const key = view === "annual" ? "" : `${start}|${end}|${pid}`;
  const [feed, setFeed] = useState<{ key: string; data: CalFeed } | null>(null);
  const [bad, setBad] = useState<{ key: string; why: string } | null>(null);
  const failed = bad?.key === key ? bad.why : "";
  const wanted = useRef(key);
  wanted.current = key;
  const sequence = useRef(0);
  const load = useCallback(async () => {
    if (!key) return;
    const request = ++sequence.current;
    const here = () => wanted.current === key && sequence.current === request;
    try { const data = await api.calendar(start, end, ALL_LAYERS, pid); if (here()) { setFeed({ key, data }); setBad(null); } }
    catch (e: any) { if (here()) { setFeed((f) => (f?.key === key ? f : null)); setBad({ key, why: e.message }); } } // 다른 기간 · 과제의 일정을 이 기간인 척 두지 않는다
  }, [key, start, end, pid]);
  useEffect(() => { void load(); }, [load, tick]);
  useEffect(() => { localStorage.setItem(LAYER_KEY, JSON.stringify(layers)); }, [layers]);
  const currentFeed = feed?.key === key ? feed.data : null;
  const ready = !!currentFeed;
  const events = currentFeed?.events ?? NO_EVENTS;
  const people = currentFeed?.people ?? {};
  const canEdit = !!currentFeed?.can_edit;
  const team = useTeamPeople(canEdit);

  const [selId, setSelId] = useState("");
  const sel = events.find((e) => e.id === selId) ?? null;
  const [memo, setMemo] = useState<string | null>(null);
  const openEvent = (e: CalEvent) => { setMemo(null); setSelId(e.id); };
  // 4.52.0: Slack 알림의 항목 링크(#calendar?item=<id>&date=YYYY-MM-DD) → 그 날로 옮기고 일정 시트를 연다
  const [wantItem, setWantItem] = useState("");
  useEffect(() => {
    const read = () => {
      const [page, qs] = location.hash.replace(/^#/, "").split("?");
      if (page !== "calendar" || !qs) return;
      const q = new URLSearchParams(qs);
      const item = q.get("item") || "", date = q.get("date") || "";
      // 4.69.0: 첫 화면 「일정」 판의 「달력에서 보기」는 날짜만 넘긴다(#calendar?date=YYYY-MM-DD)
      const okItem = /^[a-zA-Z0-9_-]+$/.test(item);
      if (!okItem && !isDay(date)) return;
      if (view === "annual") setStored("");
      if (isDay(date)) setDay(date);
      if (okItem) setWantItem(item);
    };
    read();
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { // 옮긴 기간의 일정이 도착할 때까지 기다린다. 끝내 없으면(이미 지운 항목 등) 조용히 그만둔다
    if (!wantItem) return;
    const hit = ready ? events.find((e) => e.extendedProps.ref_id === wantItem) : undefined;
    if (hit) { openEvent(hit); setWantItem(""); return; }
    const t = window.setTimeout(() => setWantItem(""), 8000);
    return () => window.clearTimeout(t);
  }, [wantItem, ready, events]); // eslint-disable-line react-hooks/exhaustive-deps
  const [newDate, setNewDate] = useState("");
  // 4.71.0 (ADR 072): 시간 찾기 · 비서 설정. 일정 권한이 없어도 본인 일정은 잡을 수 있다
  const [pa, setPa] = useState<{ home: AssistantHome; open: "find" | "card" } | null>(null);
  const openPa = async (open: "find" | "card") => {
    try { setPa({ home: await api.assistantHome(), open }); } catch (e: any) { toast(e.message, "err"); }
  };
  const reloadPa = async () => { try { const home = await api.assistantHome(); setPa((x) => (x ? { ...x, home } : x)); } catch { /* 창은 그대로 둔다 */ } };
  const [bnModal, setBnModal] = useState<(Partial<Bottleneck> & { mode?: "create" | "resolve" }) | null>(null);
  const dayPick = mobile && view === "month";
  const todayDisabled = dayPick ? cursor === today : atToday;

  const calRef = useRef<FullCalendar>(null);
  const [span, setSpan] = useState<{ start: string; end: string; x: number; y: number } | null>(null);
  const closeSpan = useCallback(() => { setSpan(null); calRef.current?.getApi().unselect(); }, []);
  // 1.8.1: PC 월간 보기는 직접 끌기를 따라가 여러 달에 걸친 기간도 잡는다 (가장자리에 0.7초 머물면 다음 · 이전 달로)
  const calBox = useRef<HTMLDivElement>(null);
  const grid = view === "month" || view === "week";
  const monthDrag = !mobile && grid; // 1.11.0: 주간도 직접 끌기
  const { drag, suppressClick } = useMonthSpanDrag(calRef, calBox, monthDrag,
    useCallback((s: string, e: string, x: number, y: number) => setSpan({ start: s, end: e, x, y }), []));

  const shown = useMemo(() => (owner ? events.filter((e) => ownerOf(e) === owner) : events), [events, owner]);
  const visible = useMemo(() => shown.filter((e) => layers.includes(e.extendedProps.kind)), [shown, layers]);
  const compactDays = useMemo(() => {
    const days = new Map<string, CalEvent[]>();
    if (dayPick) {
      for (let date = start; date < end; date = addDays(date, 1)) {
        days.set(date, sortDay(visible.filter((event) => inDay(event, date))));
      }
    }
    return days;
  }, [dayPick, start, end, visible]);
  // 4.15.0 10.4 「Mark conflicting entries」: 같은 담당이 같은 시각(시각이 있는 일정)에 둘 이상이면 겹침
  const overlaps = useMemo(() => {
    const by = new Map<string, CalEvent[]>();
    for (const e of shown) {
      const who = ownerOf(e);
      if (!who || e.allDay || !/T\d{2}:\d{2}/.test(e.start)) continue;
      const k = `${who}|${e.start.slice(0, 16)}`;
      by.set(k, [...(by.get(k) ?? []), e]);
    }
    const out = new Map<string, CalEvent[]>();
    by.forEach((list) => { if (list.length > 1) list.forEach((e) => out.set(e.id, list.filter((x) => x.id !== e.id))); });
    return out;
  }, [shown]);
  // 시각이 있는 일정이 있는 주만 시간표로 그린다. 없으면 하루가 한 칸이라 제목이 다 보인다
  const timed = useMemo(() => visible.some((e) => !e.allDay), [visible]);
  const fcView = view === "week" ? (timed ? "timeGridWeek" : "dayGridWeek") : "dayGridMonth";
  useEffect(() => {
    const c = calRef.current?.getApi();
    if (!c) return;
    if (c.view.type !== fcView) c.changeView(fcView, cursor);
    else if (!within(periodOf(unit, cursor), ymd(c.getDate()))) c.gotoDate(cursor);
  }, [fcView, cursor, unit]);
  const fcEvents = useMemo<EventInput[]>(() => visible.map((e) => ({
    ...e, title: calTitle(e.title), rank: eventRank(e),
    classNames: [`ev-${e.extendedProps.kind}`, `ev-tone-${eventState(e, today).tone}`, ...(overlaps.has(e.id) ? ["ev-overlap"] : [])],
  })), [visible, overlaps, today]);

  const hide = { project: !!pid, owner: !!owner };
  const byId = (id: string) => events.find((e) => e.id === id);
  const eventContent = (a: EventContentArg) => {
    const e = byId(a.event.id);
    if (!e) return <span className="sr-only">{a.event.title}</span>;
    return <EventFace e={e} today={today} people={people} time={eventClock(e)} rich={a.view.type === "dayGridWeek"} hide={hide} />;
  };
  const canPlan = can("manage_milestones_meetings"), canReport = can("report_bottlenecks");
  const canAdd = canPlan || canReport;
  const addOn = (d: string) => {
    if (canPlan) setNewDate(d);
    else if (canReport) setBnModal({ project_id: pid, reported_date: d }); // 팀원: 병목 보고만
  };
  const headContent = (a: DayHeaderContentArg) => {
    const d = ymd(a.date);
    return view === "week" ? <span className="cal-wd"><span>{weekdayOf(d)}</span><b className="num">{Number(d.slice(8))}</b></span> : weekdayOf(d);
  };
  const cellContent = (a: DayCellContentArg) => {
    const d = ymd(a.date);
    if (dayPick) {
      const items = compactDays.get(d) ?? NO_EVENTS;
      return <>
        <span className="sr-only">{dateText(d)}{d === cursor ? " 선택됨" : ""}{ready && <>, 일정 {items.length}건</>}</span>
        <span className="cal-n num" aria-hidden>{Number(d.slice(8))}</span>
        {items.length > 0 && <span className="cal-day-summary num" aria-hidden>
          <span className="cal-day-marks">{items.slice(0, 3).map((event) => <EventMark key={event.id} state={eventState(event, today)} />)}</span>
          <span>{items.length}</span>
        </span>}
      </>;
    }
    return <>
      {view === "month" && <span className="cal-n num">{d.endsWith("-01") ? `${Number(d.slice(5, 7))}/1` : Number(d.slice(8))}</span>}
      {canAdd && !mobile && <Plus className="cal-add" aria-hidden />}
    </>;
  };
  // 끌기로 달이 넘어가면 기준일도 따라간다. 단추로 옮긴 때는 이미 같은 기간이다
  const onDates = (a: DatesSetArg) => {
    const d = ymd(a.view.calendar.getDate());
    if (!within(period, d)) setDay(within(periodOf(unit, d), today) ? today : periodOf(unit, d).start);
  };
  const onClick = (a: EventClickArg) => { a.jsEvent.preventDefault(); const e = byId(a.event.id); if (e) openEvent(e); };
  const onDateClick = (a: DateClickArg) => {
    if (suppressClick.current) return; // 끌기 끝에 같은 칸으로 돌아와 놓은 경우
    const d = a.dateStr.slice(0, 10);
    if (dayPick) setDay(d); else addOn(d);
  };
  const onSelect = (a: DateSelectArg) => {
    if (monthDrag) return; // PC 월간 보기는 useMonthSpanDrag 가 처리한다
    const ev = a.jsEvent as MouseEvent | null;
    const rect = (ev?.target as Element | null)?.getBoundingClientRect?.();
    const s = a.startStr.slice(0, 10), e = a.endStr.slice(0, 10);
    setSpan({ start: s, end: e > s ? e : addDays(s, 1), x: ev?.clientX ?? rect?.left ?? 200, y: ev?.clientY ?? rect?.bottom ?? 200 });
  };
  const onDrop = async (a: EventDropArg) => {
    const p = a.event.extendedProps as CalEvent["extendedProps"];
    if (p.kind !== "milestone") { a.revert(); return; }
    const to = a.event.startStr.slice(0, 10);
    if (p.collab) { // 4.20.0: 합의한 기한은 달력에서 바로 바꾸지 않는다. 받는 사람이 옮기면 조율 제안으로 보낸다
      a.revert();
      const c = p.collab, now = c.confirmed_due || "";
      if (c.assignee_email.toLowerCase() !== (me?.email || "").toLowerCase()) {
        toast(`협조 요청으로 합의한 기한(${dateText(now)})이라 옮기지 않았습니다. 과제 계획의 협조 요청에서 ${c.assignee_name}님과 조율해 주세요.`, "info");
        return;
      }
      if (!(await ask({ title: `기한을 ${dateText(to)}로 바꾸자고 제안할까요?`, body: `요청자가 답할 때까지 합의한 기한 ${dateText(now)}을 유지합니다.`, ok: "제안 보내기" }))) return;
      try {
        await api.respondCollab(c.id, { action: "propose", proposed_due_date: to, expected_version: c.version });
        toast(`${dateText(to)}로 조율을 제안했습니다. 답이 올 때까지 ${dateText(now)} 기한을 유지합니다.`, "ok");
        load();
      } catch (e: any) { toast(e.message, "err"); }
      return;
    }
    try {
      await api.updateItem(p.ref_id, { due_date: to });
      toast(`'${a.event.title}' 일정을 ${dateText(a.oldEvent.startStr.slice(0, 10))}에서 ${dateText(to)}로 옮겼습니다.`, "ok");
      load();
    } catch (e: any) { a.revert(); toast(e.message, "err"); }
  };
  /** close: 끝난 일은 창을 닫고, 칸 하나를 고친 일은 열어 둔 채 새 값을 보여 준다 */
  const act = async (fn: () => Promise<unknown>, ok: string, close = false) => {
    try { await fn(); toast(ok, "ok"); setMemo(null); if (close) setSelId(""); load(); } catch (e: any) { toast(e.message, "err"); }
  };

  const openBns = useMemo(() => openBottlenecks(events), [events]);
  const worst = openBns[0];
  const owners = useMemo(() => Array.from(new Set(events.map(ownerOf).filter(Boolean))).sort(), [events]);
  const toggle = (l: Layer) => setLayers((cur) => (cur.includes(l) ? cur.filter((x) => x !== l) : [...cur, l]));
  const count = (l: Layer) => shown.filter((e) => e.extendedProps.kind === l && e.start.slice(0, 10) < period.end && eventEndDay(e) > period.start).length;
  const sp = sel?.extendedProps;
  const dayEvents = compactDays.get(cursor) ?? NO_EVENTS;
  const nothing = !ready ? !failed && <SkeletonRows rows={6} cols={[3, 18, 8]} /> : (
    <Empty art="schedule" compact title={visible.length || !shown.length ? "이 기간에는 일정이 없습니다" : "켜 둔 종류의 일정이 없습니다"}
      action={canAdd ? <button type="button" className="btn-ghost" onClick={() => addOn(atToday ? today : period.start)}><Plus className="h-4 w-4" />{canPlan ? "일정 등록" : "병목 보고"}</button> : undefined}>
      {pid || owner ? "고른 과제 · 담당의 일정만 보고 있습니다." : "마일스톤과 미팅, 병목이 날짜 순서로 모입니다."}</Empty>);

  const filters = (
    <>
      <select className="input" data-w="wide" value={pid} onChange={(e) => setPid(e.target.value)} aria-label="과제 필터">
        <option value="">전체 과제</option>
        {projects.map((p) => <option key={p.project_id} value={p.project_id}>{pickLabel(p, projects)}</option>)}
      </select>
      <select className="input" value={owner} onChange={(e) => setOwner(e.target.value)} aria-label="담당 필터">
        <option value="">전체 담당</option>
        {owner && !owners.includes(owner) && <option value={owner}>{personName(people, owner) || "선택한 담당 · 이 기간에 일정 없음"}</option>}
        {owners.map((o) => <option key={o} value={o}>{personName(people, o) || o}</option>)}
      </select>
    </>
  );
  const picked = Number(!!pid) + Number(!!owner);

  const swipeCal = useSwipeTabs(mobile && view !== "annual", (dir) => setDay(shiftPeriod(unit, cursor, dir, today)), SWIPE_SKIP_LOOSE);
  return (
    <div className="md:space-y-4">
      <PageHeader title="일정 및 달력" desc={mobile ? undefined : "날짜를 누르면 그날에 등록하고, 끌면 그 기간을 요약합니다."}
        right={!mobile && <>
          <button type="button" className="btn-ghost" onClick={() => openPa("card")}>비서 설정</button>
          <button type="button" className="btn-ghost" onClick={() => openPa("find")}>시간 찾기</button>
          {canAdd && canReport && <button type="button" className="btn-ghost" onClick={() => setBnModal({ project_id: pid })}><IconBottleneck className="h-4 w-4" />병목 · 지연 보고</button>}
          {canAdd && canPlan && <button type="button" className="btn-primary" onClick={() => setNewDate(atToday ? today : period.start)}><Plus className="h-4 w-4" />일정 등록</button>}
        </>} />
      {mobile && <div className="pa-mobile-tools"><button type="button" className="btn-ghost" onClick={() => openPa("find")}>시간 찾기</button>
        <button type="button" className="btn-quiet" onClick={() => openPa("card")}>비서 설정</button></div>}

      {/* 4.55.0: 휴대폰은 달력을 좌우로 밀어 이전 · 다음 주(달)로. 연간은 막대를 끌어 기간을 고르므로 받지 않는다 */}
      <section className="panel cal" data-view={view} aria-label="일정 및 달력" aria-busy={(!!key && !ready && !failed) || undefined} {...swipeCal}>
        <header className="cal-top">
          <h2 className="cal-title num" aria-live="polite">{periodText(unit, cursor, today)}</h2>
          <div className="cal-step" role="group" aria-label="기간 옮기기">
            <button type="button" aria-label={`이전 ${STEP_NAME[unit]}`} onClick={() => setDay(shiftPeriod(unit, cursor, -1, today))}><ChevronLeft className="h-5 w-5" aria-hidden /></button>
            <button type="button" aria-disabled={todayDisabled || undefined} onClick={() => { if (!todayDisabled) setDay(today); }}>오늘</button>
            <button type="button" aria-label={`다음 ${STEP_NAME[unit]}`} onClick={() => setDay(shiftPeriod(unit, cursor, 1, today))}><ChevronRight className="h-5 w-5" aria-hidden /></button>
          </div>
          <SegTabs label="달력 보기" value={view} onChange={setStored} grow={mobile} items={tabs} />
        </header>

        {view === "annual" ? <AnnualGanttView year={Number(period.start.slice(0, 4))} tick={tick} onOpen={onOpen} mobile={mobile} toast={toast}
          onRange={(s, e, x, y) => setSpan({ start: s, end: e, x, y })} /> : <>

        {/* 표시가 곧 범례이고, 누르면 그 층을 켜고 끈다. 거르기는 오른쪽에 모은다 */}
        <div className="cal-tools">
          <div className="cal-layers" role="group" aria-label="보이는 일정 종류">
            {LAYERS.map((l) => {
              const on = layers.includes(l.id);
              return (
                <button key={l.id} type="button" onClick={() => toggle(l.id)} aria-pressed={on}>
                  <EventMark state={on ? l.mark : { ...l.mark, tone: "muted" }} /><span>{l.label}<span className="max-md:hidden">{l.more}</span></span>{ready && <b className="num">{count(l.id)}</b>}
                </button>
              );
            })}
          </div>
          {mobile ? <div className="cal-side">
            <button type="button" className="btn-quiet is-icon" aria-label={`거르기${picked ? ` · ${picked}개 켜짐` : ""}`} aria-expanded={filterOpen} aria-controls="cal-filters" data-on={!!picked || undefined}
              onClick={() => setFilterOpen(!filterOpen)}><ListFilter className="h-5 w-5" aria-hidden /></button>
            {canAdd && <button type="button" className="btn-quiet is-icon" aria-label={canPlan ? "일정 등록" : "병목 · 지연 보고"} onClick={() => addOn(dayPick ? cursor : atToday ? today : period.start)}><Plus className="h-5 w-5" aria-hidden /></button>}
          </div> : <div className="cal-side">{filters}</div>}
        </div>
        {mobile && <Fold id="cal-filters" open={filterOpen}><div className="cal-filters">{filters}</div></Fold>}

        {failed && <LoadFail word={ready ? STALE : "일정을 불러오지 못했습니다"} retry={load}>{failed}</LoadFail>}
        {worst && !(view === "list" && worst.start.slice(0, 10) < period.start) && (() => { const s = eventState(worst, today), w = worst.extendedProps; return (
          <div className="cal-line">
            <Word tone={s.tone} shape={s.shape === "check" ? undefined : s.shape}>{s.word}</Word>
            <span className="cal-line-text"><b>{calTitle(worst.title)}</b>
              <Dots items={[w.status === "escalated" ? w.status_label : w.overdue ? "해소 예정일이 지났습니다" : "", !pid && w.project_name, openBns.length > 1 && `열린 병목 ${openBns.length}건 중 가장 급함`]} /></span>
            <button type="button" className="btn-quiet" onClick={() => openEvent(worst)}>열기</button>
          </div>); })()}

        {grid ? <div ref={calBox} className={`cal-grid ${dayPick ? "cal-daypick" : ""}`}>
          <FullCalendar ref={calRef}
            plugins={[dayGridPlugin, timeGridPlugin, interactionPlugin]}
            locale={koLocale} initialView={fcView} initialDate={cursor} height="auto" firstDay={1} headerToolbar={false}
            fixedWeekCount={false} dayMaxEvents={4} views={{ dayGridWeek: { dayMaxEvents: false }, timeGridWeek: { dayMaxEvents: false, eventMaxStack: 2 } }} longPressDelay={350}
            navLinks={dayPick} navLinkDayClick={(date) => { if (!suppressClick.current) setDay(ymd(date)); }}
            eventInteractive={!dayPick} slotEventOverlap={false} eventMinHeight={52}
            slotMinTime={timed ? "00:00:00" : "08:00:00"} slotMaxTime={timed ? "24:00:00" : "20:00:00"} allDayText="종일"
            dayHeaderContent={headContent} dayCellContent={cellContent} dayCellClassNames={(a) => (dayPick && ymd(a.date) === cursor ? ["cal-picked"] : [])}
            eventContent={eventContent} events={dayPick ? NO_EVENTS : fcEvents} eventOrder="start,-duration,rank,title" datesSet={onDates} eventClick={onClick} dateClick={onDateClick}
            moreLinkContent={(a) => `${a.num}건 더`} moreLinkDidMount={(a) => a.el.setAttribute("role", "button") /* 달력 도구가 주소 없는 a 에 펼침 상태만 적는다 */} dayPopoverFormat={(a) => dateText(ymd(new Date(a.date.year, a.date.month, a.date.day)))}
            selectable={!monthDrag} selectMinDistance={mobile ? 0 : 6} select={onSelect} unselectAuto={false}
            selectAllow={(info) => !mobile || info.end.getTime() - info.start.getTime() > 86400000}
            editable={canEdit} eventDurationEditable={false} eventDrop={onDrop} />
        </div> : <Agenda events={visible} period={period} today={today} people={people} onOpen={openEvent} hide={hide} empty={nothing} />}
        {dayPick && (
          <section className="cal-day" aria-label={`${dateText(cursor)} 일정`}>
            <h3 aria-live="polite">{dateText(cursor)}{cursor === today && <Word tone="accent">오늘</Word>}{ready && <span className="sec-n num">{dayEvents.length}</span>}</h3>
            {dayEvents.length === 0 ? <p>{ready ? "이날은 일정이 없습니다." : failed ? "일정을 읽지 못해 이날 일정을 알 수 없습니다." : "불러오는 중입니다."}</p>
              : <ul>{dayEvents.map((e) => <li key={e.id}><AgendaRow e={e} today={today} people={people} onOpen={openEvent} hide={hide} /></li>)}</ul>}
          </section>
        )}
        </>}
      </section>

      <AdaptiveInspector open={!!(sel && sp) && !(mobile && bnModal)} onClose={() => setSelId("")} label="일정 상세" bodyClass=""
        title={sel ? calTitle(sel.title) : ""}
        kicker={sel && sp ? (() => { const s = eventState(sel, today); return <Dots items={[isUrgent(sel) ? "긴급업무" : KIND_LABEL[sp.kind], s.word && <Word tone={s.tone} shape={s.shape === "check" || sp.kind !== "bottleneck" ? undefined : s.shape}>{s.word}</Word>]} />; })() : ""}
        footer={!sel || !sp ? undefined : sp.source === "assistant" ? <PaEventActions e={sel} toast={toast} onDone={() => { setSelId(""); load(); }} /> : isUrgent(sel)
          ? <button className="btn-primary" onClick={() => { location.hash = "urgent"; flashHighlight(sp.ref_id); }}><IconUrgent className="h-4 w-4" />긴급업무에서 열기</button>
          : sp.kind === "bottleneck" ? (canReport ? (sp.status === "resolved"
            ? <button className="btn-ghost" onClick={() => act(() => api.updateBottleneck(sp.ref_id, { status: "open" }), "다시 열었습니다.")}>다시 열기</button>
            : <>
                {sp.status !== "escalated" && <button className="btn-danger mr-auto"
                  onClick={() => act(() => api.updateBottleneck(sp.ref_id, { status: "escalated" }), "팀장 개입을 요청했습니다.")}>팀장 개입 요청</button>}
                <button className="btn-primary" onClick={() => setBnModal({ mode: "resolve", id: sp.ref_id, title: calTitle(sel.title),
                  category_label: sp.category_label, counterparty: sp.counterparty, d_label: sp.d_label,
                  expected_resolve_date: sp.expected_resolve_date, status: sp.status as Bottleneck["status"] })}>병목 해소 처리</button>
              </>) : undefined)
          : canPlan ? (sp.status === "done"
            ? <button className="btn-ghost" onClick={() => act(() => api.updateItem(sp.ref_id, { status: "open" }), "완료를 취소했습니다.")}>완료 취소</button>
            : <button className="btn-primary" onClick={() => act(() => api.updateItem(sp.ref_id, { status: "done" }), "완료 처리했습니다.", true)}>완료 처리</button>) : undefined}>
        {sel && sp && sp.source === "assistant" && <PaEventFacts e={sel} people={people} />}
        {sel && sp && sp.source !== "assistant" && <div className="cal-detail">
          {overlaps.has(sel.id) && (
            <p className="cal-clash"><Word tone="warn" shape="warn">일정 겹침</Word> 겹침: {overlaps.get(sel.id)!.map((o) => `${fmtDay(o.start.slice(0, 10))} ${o.start.slice(11, 16)} ${o.title}`).join(" · ")}</p>
          )}
          <dl className="facts">
            <Fact name="과제">{sp.project_id
              ? <button type="button" className="cal-link" onClick={() => onOpen(sp.project_id)}><ProjectThumb id={sp.project_id} size={24} /><span>{sp.project_name || "제목 미정 과제"}</span><IconOpen className="h-4 w-4 shrink-0" /></button>
              : isUrgent(sel) ? "과제에 묶이지 않은 긴급업무" : "공통 일정"}</Fact>
            {sp.kind === "bottleneck" ? <>
              <Fact name="분류">{sp.category_label}</Fact>
              <Fact name="관련 부서 · 업체">{sp.counterparty}</Fact>
              <Fact name="상태">{sp.status_label}</Fact>
              <Fact name="처음 보고한 날">{dateText(sel.start.slice(0, 10))}</Fact>
              <Fact name="해소 예정일">{sp.expected_resolve_date ? <>{dateText(sp.expected_resolve_date)}{sp.overdue && <Word tone="danger" className="ml-2">{dayGap(sp.expected_resolve_date, today)}일 지남</Word>}</> : "정하지 않음"}</Fact>
              <Fact name="영향 범위">{sp.impact_summary}</Fact>
              <Fact name="담당">{sp.owner_email && <PersonTag email={sp.owner_email} name={personName(people, sp.owner_email)} />}</Fact>
              <Fact name="보고한 사람">{sp.reported_by && <><PersonTag email={sp.reported_by} name={personName(people, sp.reported_by)} /> <small className="num">{whenText(sp.created_at)}</small></>}</Fact>
            </> : <>
              <Fact name="날짜">{sel.editable && !sp.collab
                ? <input key={sel.id + sel.start} type="date" className="input" defaultValue={sel.start.slice(0, 10)} aria-label="날짜 바꾸기" onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }}
                    onBlur={(e) => { const to = e.target.value; if (to && to !== sel.start.slice(0, 10)) act(() => api.updateItem(sp.ref_id, { due_date: to }), `${dateText(to)}로 옮겼습니다.`, !within({ start, end }, to)); }} />
                : <>{dateText(sel.start.slice(0, 10))}{eventClock(sel) && <span className="num"> · {eventClock(sel)}</span>}</>}</Fact>
              <Fact name="상태">{STATUS_LABEL[sp.status] ?? sp.status}</Fact>
              {sp.collab && <Fact name="협조 요청">{sp.collab.status_label} · 확정 기한 {sp.collab.confirmed_due ? dateText(sp.collab.confirmed_due) : "없음"}
                {sp.collab.proposed_due_date && <span className="block text-fg-secondary">{sp.collab.turn_text}</span>}</Fact>}
              {sp.attendees?.length > 0 && <Fact name="참석">{sp.attendees.join(", ")}</Fact>}
              <Fact name="담당자">{canEdit && !isUrgent(sel)
                ? <OwnerSelect value={sp.owner_email || ""} people={team}
                    onChange={(email) => act(() => api.updateItem(sp.ref_id, { owner_email: email }), email ? `담당자를 ${personName(people, email) || email.split("@")[0]}님으로 정했습니다.` : "담당자를 비웠습니다.")} />
                : sp.owner_email ? <PersonTag email={sp.owner_email} name={personName(people, sp.owner_email)} /> : "정하지 않음"}</Fact>
              {sp.owner_discipline && <Fact name="담당 직군">{sp.owner_discipline}</Fact>}
              {sp.project_owner && sp.project_owner !== sp.owner_email && <Fact name="과제 담당"><PersonTag email={sp.project_owner} name={personName(people, sp.project_owner)} /></Fact>}
            </>}
          </dl>
          {sp.kind !== "bottleneck" && !isUrgent(sel) && <section aria-label="메모">
            <header><h3>메모</h3>{canEdit && memo === null && <button type="button" className="btn-quiet" onClick={() => setMemo(sp.notes || "")}>{sp.notes ? "고치기" : "메모 쓰기"}</button>}</header>
            {memo === null ? <>
              <p className="cal-memo" data-none={!sp.notes || undefined}>{sp.notes ? tie(sp.notes) : "아직 메모가 없습니다."}</p>
              {sp.notes && sp.notes_by && <p className="cal-by"><PersonTag email={sp.notes_by} name={personName(people, sp.notes_by)} /> <span className="num">{whenText(sp.notes_at)}</span></p>}
            </> : <>
              <textarea autoFocus className="input min-h-[6rem]" value={memo} maxLength={4000} onChange={(e) => setMemo(e.target.value)} aria-label="메모 내용" />
              <div className="mt-2 flex items-center justify-end gap-2">
                <button type="button" className="btn-ghost" onClick={() => setMemo(null)}>취소</button>
                <button type="button" className="btn-primary" onClick={() => act(() => api.updateItem(sp.ref_id, { agenda_or_notes: memo }), "메모를 저장했습니다.")}>저장</button>
              </div>
            </>}
          </section>}
          {!isUrgent(sel) && <section aria-label="기록">
            <header><h3>기록</h3><HistoryButton entity={sp.kind === "bottleneck" ? "bottleneck" : "item"} id={sp.ref_id} title={calTitle(sel.title)} className="btn-quiet" /></header>
            {sp.kind !== "bottleneck" && <dl className="facts">
              <Fact name="등록">{sp.created_by ? <PersonTag email={sp.created_by} name={personName(people, sp.created_by)} />
                : sp.source === "manual" ? "작성자 기록 없음" : sp.source === "collab" ? "협조 요청 합의로 자동 등록" : sp.source === "slack_extracted" ? "Slack 대화에서 자동 추출" : "자동 등록"} <small className="num">{whenText(sp.created_at)}</small></Fact>
              {sp.updated_by && <Fact name="마지막 수정"><PersonTag email={sp.updated_by} name={personName(people, sp.updated_by)} /> <small className="num">{whenText(sp.updated_at)}</small></Fact>}
            </dl>}
          </section>}
        </div>}
      </AdaptiveInspector>

      {drag && (
        <div className="span-drag-tip num" style={{ left: Math.min(drag.x + 14, window.innerWidth - 240), top: drag.y + 76 > window.innerHeight ? drag.y - 64 : drag.y + 16 }} role="status" aria-live="polite">
          <b>{fmtDay(drag.start)} ~ {fmtDay(drag.last)}</b> {dayGap(drag.start, drag.last) + 1}일
          {drag.edge && <span className="span-drag-edge">{drag.edge === "next" ? `계속 두면 다음 ${drag.unit}로` : `계속 두면 이전 ${drag.unit}로`}</span>}
        </div>
      )}
      {span && (
        <RangeSummary key={span.start + span.end} start={span.start} end={span.end} x={span.x} y={span.y} pid={pid} mobile={mobile}
          onClose={closeSpan} onOpen={(id) => { closeSpan(); onOpen(id); }}
          onEvent={(e) => { closeSpan(); if (!byId(e.id)) { if (view === "annual") setStored("month"); setDay(e.start.slice(0, 10)); } openEvent(e); }} />
      )}
      {pa?.open === "find" && <FindTimeDialog home={pa.home} projects={projects} initialDate={cursor} onClose={() => setPa(null)}
        onSaved={(say, d) => { toast(say, "ok"); setDay(d); load(); }} />}
      {pa?.open === "card" && <AssistantCardDialog home={pa.home} toast={toast} onClose={() => setPa(null)} onChanged={reloadPa} />}
      {newDate && (
        <NewItemModal date={newDate} pid={pid} projects={projects} toast={toast} onClose={() => setNewDate("")}
          onDone={() => { setNewDate(""); load(); }}
          onBottleneck={canReport ? () => { setBnModal({ project_id: pid, reported_date: newDate }); setNewDate(""); } : undefined} />
      )}
      {bnModal && (
        <BottleneckModal projects={projects} initial={bnModal} toast={toast} onClose={() => setBnModal(null)}
          onSaved={() => { setBnModal(null); setSelId(""); load(); }} />
      )}
    </div>
  );
}

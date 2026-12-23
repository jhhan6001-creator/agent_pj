// v0.91: 모바일(<768px)은 listWeek(주간 목록) 기본 + [주간목록 | 월간] 토글 · 상세는 바텀 시트(AdaptiveInspector)
// v0.85 일정 및 달력 — FullCalendar(MIT 코어). 4.15.0 10.4 화이트 톤
//  레이어: 과제 마일스톤(선 + ◆) · 회의 · 리뷰(accent-softer) · 병목·지연 구간(warn 빗금 + 아이콘, reported_at ~ 해소 예정일)
//  상단 병목 요약 스트립 · 이벤트 클릭 → 우측 480px 인스펙터 · 날짜 클릭 → 새 마일스톤/미팅/병목 · 마일스톤 드래그 → PATCH
//  4.26.0: 일정 제목을 자르지 않고 줄을 바꿔 다 보이고, 아래 줄에 담당 · 과제명. 휴대폰 월간은 색 막대 + 고른 날의 일정 목록
//  1.8.0: 빈 날짜를 끌어 기간을 잡으면 그 기간의 남은 업무 · 진행 과제 · 병목 요약표(RangeSummary)
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useModalPresence } from "../lib/motion";
import FullCalendar from "@fullcalendar/react";
import dayGridPlugin from "@fullcalendar/daygrid";
import timeGridPlugin from "@fullcalendar/timegrid";
import listPlugin from "@fullcalendar/list";
import interactionPlugin from "@fullcalendar/interaction";
import type { DateSelectArg, DatesSetArg, EventClickArg, EventContentArg, EventDropArg, EventInput } from "@fullcalendar/core";
import type { DateClickArg } from "@fullcalendar/interaction";
import koLocale from "@fullcalendar/core/locales/ko";
import { Check, Plus, X } from "lucide-react";
import { IconBottleneck, IconOpen } from "../components/icons/AxIcons";
import AdaptiveInspector from "../components/AdaptiveInspector";
import { useIsMobile } from "../hooks/useIsMobile";
import { useSessionState } from "../lib/viewState";
import { api, dayWord, fmtDay, type BnSummary, type Bottleneck, type CalEvent, type Project, projectLabel } from "../api/client";
import BottleneckModal, { BnDot } from "../components/BottleneckModal";
import { SegChoice, SegTabs } from "../components/SegTabs";
import { Led, PageHeader } from "../components/ui";
import { EmptySchedule } from "../components/EmptyArt";
import { useAuth } from "../context/AuthContext";
import AnnualGanttView from "../components/AnnualGanttView";
import RangeSummary from "../components/RangeSummary";
import { addDays, useMonthSpanDrag } from "../hooks/useMonthSpanDrag";
import { HistoryButton } from "../components/ChangeHistory";
import { PersonTag, personName, useTeamPeople, OwnerSelect } from "../components/People";
import { dateText, whenText } from "../lib/when";
import { ProjectThumb } from "../components/ProjectThumb";
import { useDialogFocus } from "../hooks/useDialogFocus";
import { ask } from "../lib/ask";

type Layer = "milestone" | "meeting" | "bottleneck";
type CalView = "dayGridMonth" | "timeGridWeek" | "listWeek" | "annual";
const TABS: [CalView, string][] = [["dayGridMonth", "월간"], ["timeGridWeek", "주간"], ["listWeek", "목록"], ["annual", "연간(간트)"]];
const MOBILE_TABS: [CalView, string][] = [["listWeek", "주간목록"], ["dayGridMonth", "월간"], ["annual", "연간"]];
// 4.15.0 10.4: 층 토글 칩 3개(「일정」 「마일스톤」 「병목」), aria-pressed
const LAYERS: { id: Layer; label: string }[] = [
  { id: "meeting", label: "일정" },
  { id: "milestone", label: "마일스톤" },
  { id: "bottleneck", label: "병목" },
];
const LAYER_KEY = "rdax.calLayers";
const ownerOf = (e: CalEvent): string => { const p = e.extendedProps; return (p.kind === "bottleneck" ? p.owner_email : p.owner_email || p.project_owner) || ""; };
/** 달력 칸에 쓰는 제목: 긴급업무 머리표는 아래 줄(과제명 자리)에 이미 있으므로 뺀다 */
const calTitle = (t: string) => t.replace(/^\[#긴급업무\]\s*/, "");
const dayText = (d: string) => new Date(d + "T00:00:00").toLocaleDateString("ko-KR", { month: "long", day: "numeric", weekday: "short" });
const inDay = (e: CalEvent, d: string) => { const s = e.start.slice(0, 10), x = (e.end ?? "").slice(0, 10); return x > s ? s <= d && d < x : s === d; };
const KIND_LABEL: Record<string, string> = { milestone: "과제 마일스톤", meeting: "필요 미팅 · 리뷰", bottleneck: "병목·지연" };
const STATUS_LABEL: Record<string, string> = { open: "예정", in_progress: "진행 중", done: "완료", dismissed: "취소" };

function NewItemModal({ date, projects, onClose: closeNow, onDone, onBottleneck, toast }: {
  date: string; projects: Project[]; onClose: () => void; onDone: () => void; onBottleneck: () => void;
  toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const { state: presence, close: onClose } = useModalPresence(closeNow); // 4.13.0 M-06: 닫힘 전환 180ms
  const [kind, setKind] = useState<"milestone" | "meeting">("milestone");
  const dialogRef = useRef<HTMLDivElement>(null);
  useDialogFocus(dialogRef, { onEscape: onClose });
  const [title, setTitle] = useState("");
  const [pid, setPid] = useState("");
  const [due, setDue] = useState(date);
  const [owner, setOwner] = useState("");
  const people = useTeamPeople(true);
  const save = async () => {
    try { await api.createItem({ item_type: kind, title: title.trim(), project_id: pid, due_date: due, owner_email: owner }); toast("등록했습니다.", "ok"); onDone(); }
    catch (e: any) { toast(e.message, "err"); }
  };
  return (
    <div data-state={presence} className="scrim fixed inset-0 z-modal flex items-center justify-center bg-scrim/60 p-6" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={dialogRef} role="dialog" aria-modal="true" aria-label="일정 등록" data-state={presence} className="modal w-[520px] max-w-full border border-line-inspect bg-surface">
        <div className="flex min-h-[3.2rem] items-center border-b border-line px-5">
          <span className="text-base font-semibold text-fg-strong">{date} 에 등록</span>
          <button className="ml-auto rounded-md p-1 text-fg-muted hover:bg-surface-subtle" onClick={onClose} aria-label="닫기"><X className="h-4 w-4" /></button>
        </div>
        <div className="space-y-3 px-5 py-4">
          <div className="flex items-center gap-2">
            <SegChoice label="일정 종류" value={kind} onChange={setKind} items={[{ id: "milestone", label: "마일스톤" }, { id: "meeting", label: "미팅 · 리뷰" }]} />
            <button type="button" className="btn-quiet ml-auto" onClick={onBottleneck}><IconBottleneck className="h-4 w-4" />병목 보고로 바꾸기</button>
          </div>
          <label className="block"><span className="label">과제</span>
            <select className="input" value={pid} onChange={(e) => setPid(e.target.value)}>
              <option value="">과제 선택 (공통 일정이면 비움)</option>
              {projects.map((p) => <option key={p.project_id} value={p.project_id}>{projectLabel(p)}</option>)}
            </select></label>
          <label className="block"><span className="label">제목</span>
            <input autoFocus className="input" value={title} onChange={(e) => setTitle(e.target.value)}
              placeholder={kind === "milestone" ? "예: 1차 목업 조립 완료" : "예: 기구·회로 인터페이스 협의"} /></label>
          <div className="grid grid-cols-2 gap-3 max-sm:grid-cols-1">
            <label className="block"><span className="label">날짜</span>
              <input type="date" className="input" value={due} onChange={(e) => setDue(e.target.value)} /></label>
            <label className="block"><span className="label">담당자</span>
              <OwnerSelect value={owner} onChange={setOwner} people={people} /></label>
          </div>
          <p className="text-xs text-fg-muted">등록하면 작성자(나)와 시각이 함께 기록됩니다.</p>
        </div>
        <div className="flex justify-end gap-2 border-t border-line px-5 py-3">
          <button className="btn-ghost" onClick={onClose}>취소</button>
          <button className="btn-primary" disabled={!title.trim()} onClick={save}>등록</button>
        </div>
      </div>
    </div>
  );
}

export default function ScheduleCalendarPage({ projects, tick, onOpen, toast }: {
  projects: Project[]; tick: number; onOpen: (id: string) => void; toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const { can, me } = useAuth();
  const mobile = useIsMobile();
  // 1.7.0: 상단 탭 [월간] [주간] [목록] [연간(간트)] — 모바일은 [주간목록] [월간] [연간]
  // 4.19.0: 보기 · 기준일 · 필터는 이 탭에서 기억한다. 과제에 다녀와도 보던 달과 담당이 그대로다
  const [viewRaw, setViewRaw] = useSessionState("rdax.cal.view", "");
  const view: CalView = (["dayGridMonth", "timeGridWeek", "listWeek", "annual"] as string[]).includes(viewRaw) ? viewRaw as CalView : mobile ? "listWeek" : "dayGridMonth";
  const setView = (v: CalView) => setViewRaw(v);
  const [baseDate, setBaseDate] = useSessionState("rdax.cal.date", "");
  const [layers, setLayers] = useState<Layer[]>(() => {
    try { const v = JSON.parse(localStorage.getItem(LAYER_KEY) || "null"); return Array.isArray(v) && v.length ? v : ["milestone", "meeting", "bottleneck"]; }
    catch { return ["milestone", "meeting", "bottleneck"]; }
  });
  const [pid, setPid] = useSessionState("rdax.cal.project", "");
  const [owner, setOwner] = useSessionState("rdax.cal.owner", ""); // 4.15.0 10.4 담당 선택(화면에서 거른다)
  const [range, setRange] = useState<{ start: string; end: string } | null>(null);
  const [events, setEvents] = useState<CalEvent[]>([]);
  const [summary, setSummary] = useState<BnSummary | null>(null);
  const [canEdit, setCanEdit] = useState(false);
  const [people, setPeopleMap] = useState<Record<string, string>>({});
  const [memo, setMemo] = useState<string | null>(null);
  const team = useTeamPeople(canEdit);
  const [sel, setSel] = useState<CalEvent | null>(null);
  const [newDate, setNewDate] = useState("");
  const [bnModal, setBnModal] = useState<(Partial<Bottleneck> & { mode?: "create" | "resolve" }) | null>(null);
  const [day, setDay] = useState(() => new Date().toLocaleDateString("sv-SE")); // 휴대폰 월간에서 고른 날
  const dayPick = mobile && view === "dayGridMonth";
  const calRef = useRef<FullCalendar>(null);
  const [span, setSpan] = useState<{ start: string; end: string; x: number; y: number } | null>(null);
  const closeSpan = useCallback(() => { setSpan(null); calRef.current?.getApi().unselect(); }, []);
  // 1.8.1: PC 월간 보기는 직접 끌기를 따라가 여러 달에 걸친 기간도 잡는다 (가장자리에 0.7초 머물면 다음 · 이전 달로)
  const calBox = useRef<HTMLDivElement>(null);
  const monthDrag = !mobile && (view === "dayGridMonth" || view === "timeGridWeek"); // 1.11.0: 주간도 직접 끌기
  const { drag, suppressClick } = useMonthSpanDrag(calRef, calBox, monthDrag,
    useCallback((start: string, end: string, x: number, y: number) => setSpan({ start, end, x, y }), []));

  const load = useCallback(() => {
    if (!range) return;
    api.calendar(range.start, range.end, layers, pid)
      .then((d) => { setEvents(d.events); setSummary(d.summary); setCanEdit(d.can_edit); setPeopleMap(d.people ?? {}); })
      .catch((e) => toast(e.message, "err"));
  }, [range, layers, pid, toast]);
  useEffect(() => { load(); }, [load, tick]);
  useEffect(() => { localStorage.setItem(LAYER_KEY, JSON.stringify(layers)); }, [layers]);
  // 탭 · 모바일 전환 시 FullCalendar 보기 변경 (모바일에는 주간 시간표가 없다)
  useEffect(() => {
    if (view === "annual") return;
    const api_ = calRef.current?.getApi();
    if (!api_) return;
    const want = mobile && view === "timeGridWeek" ? "listWeek" : view;
    if (api_.view.type !== want) api_.changeView(want);
  }, [mobile, view]);

  const shown = useMemo(() => (owner ? events.filter((e) => ownerOf(e) === owner) : events), [events, owner]);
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
  const fcEvents = useMemo<EventInput[]>(() => shown.map((e) => {
    return { ...e, title: calTitle(e.title), classNames: overlaps.has(e.id) ? [...(e.classNames ?? []), "ev-overlap"] : e.classNames };
  }), [shown, overlaps]);
  // 1.9.0 담당 이름을 먼저, 이어서 과제명 전체
  const metaOf = (p: CalEvent["extendedProps"]) => [personName(people, (p.kind === "bottleneck" ? p.owner_email : p.owner_email || p.project_owner) || ""), p.project_name].filter(Boolean).join(" · ");
  const eventContent = (a: EventContentArg) => {
    if (mobile && a.view.type === "dayGridMonth") return <span className="sr-only">{a.event.title}</span>; // 글자는 아래 목록에서 읽는다
    const meta = metaOf(a.event.extendedProps as CalEvent["extendedProps"]);
    const body = <>
      {a.timeText && !a.view.type.startsWith("list") && <span className="num cal-ev-meta">{a.timeText}</span>}
      <span className="fc-event-title">{a.event.title}</span>
      {meta && <span className="cal-ev-meta">{meta}</span>}
    </>;
    // 목록 보기는 줄(tr)에 초점이 가지 않으므로 단추로 감싼다. 누르면 줄의 eventClick 으로 이어진다
    return a.view.type.startsWith("list") ? <button type="button" className="cal-ev">{body}</button>
      : <div className="cal-ev" title={meta ? `${a.event.title}\n${meta}` : a.event.title}>{body}</div>;
  };
  const timed = useMemo(() => shown.some((e) => !e.allDay), [shown]);
  // 긴급 띠: 열린 병목 중 빨강 먼저, 그다음 이른 순
  const openBns = useMemo(() => events.filter((e) => e.extendedProps.kind === "bottleneck" && e.extendedProps.status !== "resolved")
    .sort((a, b) => Number(!!b.extendedProps.alert) - Number(!!a.extendedProps.alert) || a.start.localeCompare(b.start)), [events]);
  const owners = useMemo(() => Array.from(new Set(events.map(ownerOf).filter(Boolean))).sort(), [events]);
  const toggle = (l: Layer) => setLayers((cur) => (cur.includes(l) ? cur.filter((x) => x !== l) : [...cur, l]));
  const onDates = (a: DatesSetArg) => {
    setRange({ start: a.startStr.slice(0, 10), end: a.endStr.slice(0, 10) });
    const d = a.view.calendar.getDate().toLocaleDateString("sv-SE");
    setBaseDate(d === new Date().toLocaleDateString("sv-SE") ? "" : d); // 오늘을 보고 있었다면 내일은 내일의 오늘에서
    if (a.view.type === "dayGridMonth") { // 달을 넘기면 고른 날도 그 달로: 이번 달이면 오늘, 아니면 1일
      const s = a.view.currentStart.toLocaleDateString("sv-SE"), e = a.view.currentEnd.toLocaleDateString("sv-SE");
      const today = new Date().toLocaleDateString("sv-SE");
      setDay((cur) => (cur >= s && cur < e ? cur : today >= s && today < e ? today : s));
    }
    // 1.16.0: FullCalendar 이전 · 다음 화살표 아이콘(role=img, 이름 없음)은 단추 title 이 이름을 대신하므로 낭독기에서 숨긴다
    requestAnimationFrame(() => calBox.current?.querySelectorAll(".fc-icon").forEach((i) => i.setAttribute("aria-hidden", "true")));
  };
  const onClick = (a: EventClickArg) => { a.jsEvent.preventDefault(); setMemo(null); setSel(events.find((e) => e.id === a.event.id) ?? null); };
  const onDateClick = (a: DateClickArg) => {
    if (suppressClick.current) return; // 끌기 끝에 같은 칸으로 돌아와 놓은 경우
    const d = a.dateStr.slice(0, 10);
    if (dayPick) setDay(d); else addOn(d);
  };
  const canAdd = can("manage_milestones_meetings") || can("report_bottlenecks");
  const addOn = (d: string) => {
    if (can("manage_milestones_meetings")) setNewDate(d);
    else if (can("report_bottlenecks")) setBnModal({ project_id: pid, reported_date: d }); // 팀원: 병목 보고만
  };
  const onSelect = (a: DateSelectArg) => {
    if (monthDrag) return; // PC 월간 보기는 useMonthSpanDrag 가 처리한다
    const ev = a.jsEvent as MouseEvent | null;
    const rect = (ev?.target as Element | null)?.getBoundingClientRect?.();
    const start = a.startStr.slice(0, 10);
    let end = a.endStr.slice(0, 10);
    if (end <= start) { const t = new Date(start + "T00:00:00"); t.setDate(t.getDate() + 1); end = t.toLocaleDateString("sv-SE"); }
    setSpan({ start, end,
      x: ev?.clientX ?? rect?.left ?? 200, y: ev?.clientY ?? rect?.bottom ?? 200 });
  };
  const onDrop = async (a: EventDropArg) => {
    const p = a.event.extendedProps as CalEvent["extendedProps"];
    if (p.kind !== "milestone") { a.revert(); return; }
    const to = a.event.startStr.slice(0, 10);
    if (p.collab) { // 4.20.0: 합의한 기한은 달력에서 바로 바꾸지 않는다. 받는 사람이 옮기면 조율 제안으로 보낸다
      a.revert();
      const c = p.collab, now = c.confirmed_due || "";
      if (c.assignee_email.toLowerCase() !== (me?.email || "").toLowerCase()) {
        toast(`협조 요청으로 합의한 기한(${now})이라 옮기지 않았습니다. 과제 계획의 협조 요청에서 ${c.assignee_name}님과 조율해 주세요.`, "info");
        return;
      }
      if (!(await ask({ title: `기한을 ${dateText(to)}로 바꾸자고 제안할까요?`, body: `요청자가 답할 때까지 합의한 기한 ${dateText(now)}을 유지합니다.`, ok: "제안 보내기" }))) return;
      try {
        await api.respondCollab(c.id, { action: "propose", proposed_due_date: to, expected_version: c.version });
        toast(`${to}로 조율을 제안했습니다. 답이 올 때까지 ${now} 기한을 유지합니다.`, "ok");
        load();
      } catch (e: any) { toast(e.message, "err"); }
      return;
    }
    try {
      await api.updateItem(p.ref_id, { due_date: to });
      toast(`'${a.event.title}' 일정을 ${a.oldEvent.startStr.slice(0, 10)}에서 ${to}로 옮겼습니다.`, "ok");
      load();
    } catch (e: any) { a.revert(); toast(e.message, "err"); }
  };
  const act = async (fn: () => Promise<unknown>, ok: string) => {
    try { await fn(); toast(ok, "ok"); setSel(null); load(); } catch (e: any) { toast(e.message, "err"); }
  };

  const sp = sel?.extendedProps;
  const dayEvents = dayPick ? shown.filter((e) => inDay(e, day)) : [];

  return (
    <div className="space-y-4">
      <PageHeader title="일정 및 달력"
        desc="마일스톤 · 미팅 · 병목 일정 · 끌어서 기간 요약"
        right={can("report_bottlenecks") && !mobile && (
          <button className="btn-ghost" onClick={() => setBnModal({ project_id: pid })}><IconBottleneck className="h-4 w-4" />병목·지연 보고</button>)} />

      <SegTabs label="달력 보기" value={view} onChange={setView} grow={mobile}
        items={(mobile ? MOBILE_TABS : TABS).map(([id, label]) => ({ id, label: <span className="md:min-w-[5rem]">{label}</span> }))} />

      {view === "annual" ? <AnnualGanttView tick={tick} onOpen={onOpen} mobile={mobile} toast={toast}
        onRange={(start, end, x, y) => setSpan({ start, end, x, y })} /> : <>

      {/* 4.15.0 10.4: 필터를 도구 줄 한 곳에. 층 토글 칩 · 과제 · 담당 */}
      <div className="flex flex-wrap items-center gap-2">
        {LAYERS.map((l) => {
          const on = layers.includes(l.id);
          return (
            <button key={l.id} type="button" onClick={() => toggle(l.id)} aria-pressed={on}
              className={`press inline-flex h-9 items-center gap-1.5 rounded-full border px-3 text-sm max-md:h-11 ${
                on ? "border-transparent bg-accent-soft font-medium text-accent" : "border-line-strong bg-surface text-fg-muted hover:text-fg"}`}>
              {on && <Check className="h-3.5 w-3.5" aria-hidden />}{l.label}
            </button>
          );
        })}
        <select className="input ml-auto h-9 w-80 py-0 max-md:ml-0 max-md:h-11 max-md:w-full" value={pid} onChange={(e) => setPid(e.target.value)} aria-label="과제 필터">
          <option value="">전체 과제</option>
          {projects.map((p) => <option key={p.project_id} value={p.project_id}>{projectLabel(p)}</option>)}
        </select>
        <select className="input h-9 w-40 py-0 max-md:h-11 max-md:w-full" value={owner} onChange={(e) => setOwner(e.target.value)} aria-label="담당 필터">
          <option value="">전체 담당</option>
          {owner && !owners.includes(owner) && <option value={owner}>{personName(people, owner) || "선택한 담당 · 이 기간에 일정 없음"}</option>}
          {owners.map((o) => <option key={o} value={o}>{personName(people, o) || o}</option>)}
        </select>
      </div>

      {/* 긴급 띠: 열린 병목이 있을 때만 한 줄 */}
      {openBns.length > 0 && (
        <div className={`flex items-center gap-2.5 rounded-lg px-4 py-2.5 text-sm ${openBns[0].extendedProps.alert ? "bg-danger-tint text-danger" : "bg-warn-tint text-warn"}`} role="status">
          <Led tone={openBns[0].extendedProps.alert ? "danger" : "warn"} />
          <span className="min-w-0 flex-1 break-keep">가장 급한 병목 · <b className="font-semibold">{openBns[0].title}</b>
            {openBns[0].extendedProps.project_name ? ` · ${openBns[0].extendedProps.project_name}` : ""}
            {openBns.length > 1 && <span className="text-fg-muted"> 외 {openBns.length - 1}건</span>}
            {!!summary?.escalated && <span className="text-fg-muted"> · 팀장 개입 {summary.escalated}</span>}</span>
          <button type="button" className="btn-ghost h-8 shrink-0 px-3 text-sm" onClick={() => { setMemo(null); setSel(openBns[0]); }}>열기</button>
        </div>
      )}

      <div ref={calBox} data-impeccable-ignore="repeating-stripes-gradient" className={`rounded-2xl border border-line bg-surface p-4 shadow-surface max-md:p-2 ${dayPick ? "cal-daypick" : ""}`}>
        <FullCalendar ref={calRef}
          plugins={[dayGridPlugin, timeGridPlugin, listPlugin, interactionPlugin]}
          locale={koLocale} initialView={mobile && view === "timeGridWeek" ? "listWeek" : view} height="auto" firstDay={1}
          initialDate={/^\d{4}-\d{2}-\d{2}$/.test(baseDate) ? baseDate : undefined}
          headerToolbar={mobile ? { left: "prev,next", center: "title", right: "today" }
            : { left: "prev,next today", center: "title", right: "" }}
          fixedWeekCount={false} dayMaxEvents={mobile ? 3 : 4} views={{ timeGridWeek: { dayMaxEvents: false } }} longPressDelay={350}
          slotMinTime={timed ? "00:00:00" : "08:00:00"} slotMaxTime={timed ? "24:00:00" : "20:00:00"}
          eventContent={eventContent} dayCellClassNames={(a) => (dayPick && a.date.toLocaleDateString("sv-SE") === day ? ["cal-picked"] : [])}
          buttonText={{ today: "오늘", month: "월간", week: "주간", list: "일정 목록" }}
          events={fcEvents} datesSet={onDates} eventClick={onClick} dateClick={onDateClick}
          selectable={!monthDrag} selectMinDistance={mobile ? 0 : 6} select={onSelect} unselectAuto={false}
          selectAllow={(info) => !mobile || info.end.getTime() - info.start.getTime() > 86400000}
          editable={canEdit} eventDurationEditable={false} eventDrop={onDrop}
          allDayText="종일" noEventsContent={() => (
            <div className="py-6 text-center text-sm text-fg-muted"><div className="mb-3"><EmptySchedule /></div>이 기간에 표시할 일정이 없습니다.</div>)} />
      </div>
      {dayPick && (
        <section className="rounded-2xl border border-line bg-surface p-4 shadow-surface" aria-label={`${dayText(day)} 일정`}>
          <div className="flex items-center gap-2">
            <h2 className="flex-1 text-base font-semibold text-fg-strong" aria-live="polite">{dayText(day)} <span className="num text-sm font-normal text-fg-muted">{dayEvents.length}건</span></h2>
            {canAdd && <button type="button" className="btn-ghost text-sm" onClick={() => addOn(day)}><Plus className="h-4 w-4" />등록</button>}
          </div>
          {dayEvents.length === 0 ? <p className="mt-2 text-sm text-fg-muted">이 날은 일정이 없습니다.</p> :
            <ul className="mt-2 divide-y divide-line">{dayEvents.map((e) => (
              <li key={e.id}><button type="button" className="flex w-full items-start gap-3 py-3 text-left" onClick={() => { setMemo(null); setSel(e); }}>
                <span className={`cal-key ${e.classNames.join(" ")}`} aria-hidden />
                <span className="min-w-0 flex-1 break-keep">
                  <span className={`block font-semibold ${e.extendedProps.status === "done" ? "text-fg-muted line-through" : "text-fg-strong"}`}>{calTitle(e.title)}</span>
                  <span className="block text-sm text-fg-muted">{[KIND_LABEL[e.extendedProps.kind], metaOf(e.extendedProps)].filter(Boolean).join(" · ")}</span>
                </span>
              </button></li>))}
            </ul>}
        </section>
      )}
      </>}

      <AdaptiveInspector open={!!(sel && sp) && !(mobile && bnModal)} onClose={() => setSel(null)} label="일정 상세" bodyClass=""
        kicker={sp ? <span className="inline-flex items-center gap-2">{sp.kind === "bottleneck" && <BnDot alert={sp.alert} />}{KIND_LABEL[sp.kind]}</span> : ""}
        title={sel && sp ? (sp.kind === "bottleneck" ? sel.title.replace(/ D\+\d+$/, "") : sel.title) : ""}
        footer={sel && sp ? <>
            {sp.kind === "bottleneck" && sp.status !== "resolved" && can("report_bottlenecks") && (
              <>
                {sp.status !== "escalated" && <button className="btn-danger mr-auto"
                  onClick={() => act(() => api.updateBottleneck(sp.ref_id, { status: "escalated" }), "팀장 개입을 요청했습니다.")}>팀장 개입 요청</button>}
                <button className="btn-primary" onClick={() => setBnModal({ mode: "resolve", id: sp.ref_id, title: sel.title.replace(/ D\+\d+$/, ""),
                  category_label: sp.category_label, counterparty: sp.counterparty, d_label: sp.d_label,
                  expected_resolve_date: sp.expected_resolve_date, status: sp.status as Bottleneck["status"] })}>병목 해소 처리</button>
              </>
            )}
            {sp.kind === "bottleneck" && sp.status === "resolved" && can("report_bottlenecks") && (
              <button className="btn-ghost" onClick={() => act(() => api.updateBottleneck(sp.ref_id, { status: "open" }), "다시 열었습니다.")}>다시 열기</button>
            )}
            {sp.kind !== "bottleneck" && can("manage_milestones_meetings") && (
              sp.status === "done"
                ? <button className="btn-ghost" onClick={() => act(() => api.updateItem(sp.ref_id, { status: "open" }), "되돌렸습니다.")}>완료 취소</button>
                : <button className="btn-primary" onClick={() => act(() => api.updateItem(sp.ref_id, { status: "done" }), "완료 처리했습니다.")}>완료 처리</button>
            )}
          </> : undefined}>
        {sel && sp && <div className="space-y-4 px-5 py-4">
            <div className="text-t2 font-semibold leading-snug text-fg-strong">{sp.kind === "bottleneck" ? sel.title.replace(/ D\+\d+$/, "") : sel.title}</div>
            {overlaps.has(sel.id) && (
              <p className="flex items-center gap-2 rounded-lg bg-danger-tint px-3 py-2 text-sm text-danger"><Led tone="danger" />
                겹침: {overlaps.get(sel.id)!.map((o) => `${fmtDay(o.start.slice(0, 10))} ${o.start.slice(11, 16)} ${o.title}`).join(" · ")}</p>
            )}
            <dl className="grid grid-cols-[7rem_1fr] gap-x-3 gap-y-2.5 text-sm">
              <dt className="text-fg-muted">과제</dt>
              <dd>{sp.project_id ? <button className="inline-flex items-center gap-1.5 text-left text-fg-strong hover:underline" onClick={() => onOpen(sp.project_id)}>
                <ProjectThumb id={sp.project_id} size={24} />{sp.project_name || "제목 미정 과제"}<IconOpen className="h-3.5 w-3.5 shrink-0" /></button> : <span className="text-fg-muted">공통</span>}</dd>
              {sp.kind === "bottleneck" ? (
                <>
                  <dt className="text-fg-muted">분류</dt><dd className="text-fg">{sp.category_label}</dd>
                  <dt className="text-fg-muted">관련 부서·업체</dt><dd className="text-fg">{sp.counterparty || "-"}</dd>
                  <dt className="text-fg-muted">지연 경과</dt><dd className="num text-fg-strong">{dayWord(sp.d_label ?? "", true)} · {sp.status_label}</dd>
                  <dt className="text-fg-muted">최초 보고</dt><dd className="mono text-fg">{sel.start}</dd>
                  <dt className="text-fg-muted">해소 예정일</dt>
                  <dd className={`mono ${sp.overdue ? "text-danger" : "text-fg"}`}>{sp.expected_resolve_date || "미정"}{sp.overdue ? " (초과)" : ""}</dd>
                  <dt className="text-fg-muted">영향 범위</dt><dd className="text-fg">{sp.impact_summary || "-"}</dd>
                  <dt className="text-fg-muted">팔로업 담당</dt><dd className="text-fg">{sp.owner_email ? <PersonTag email={sp.owner_email} name={personName(people, sp.owner_email)} /> : "-"}</dd>
                  <dt className="text-fg-muted">보고한 사람</dt><dd className="text-fg">{sp.reported_by ? <><PersonTag email={sp.reported_by} name={personName(people, sp.reported_by)} /> <span className="num text-xs text-fg-muted">{whenText(sp.created_at)}</span></> : <span className="text-fg-muted">기록 없음</span>}</dd>
                </>
              ) : (
                <>
                  <dt className="text-fg-muted">날짜</dt>
                  <dd className="mono text-fg">{sel.editable && !sp.collab
                    ? <input key={sel.id} type="date" className="input h-9 py-0" defaultValue={sel.start.slice(0, 10)} aria-label="날짜 바꾸기"
                        onBlur={(e) => { const to = e.target.value; if (to && to !== sel.start.slice(0, 10)) act(() => api.updateItem(sp.ref_id, { due_date: to }), `일정을 ${to}로 옮겼습니다.`); }} />
                    : sel.start}</dd>
                  <dt className="text-fg-muted">상태</dt><dd className="text-fg">{STATUS_LABEL[sp.status] ?? sp.status}</dd>
                  {sp.collab && <><dt className="text-fg-muted">협조 요청</dt>
                    <dd className="break-keep text-fg">{sp.collab.status_label} · 확정 기한 <span className="num">{sp.collab.confirmed_due || "없음"}</span>
                      {sp.collab.proposed_due_date && <span className="block text-fg-secondary">{sp.collab.turn_text}</span>}</dd></>}
                  {sp.owner_discipline && <><dt className="text-fg-muted">담당 직군</dt><dd className="text-fg">{sp.owner_discipline}</dd></>}
                  {sp.attendees?.length > 0 && <><dt className="text-fg-muted">참석</dt><dd className="text-fg">{sp.attendees.join(", ")}</dd></>}
                  <dt className="text-fg-muted">담당자</dt>
                  <dd>{canEdit
                    ? <OwnerSelect className="h-9 py-0" value={sp.owner_email || ""} people={team}
                        onChange={(email) => act(() => api.updateItem(sp.ref_id, { owner_email: email }), email ? `담당자를 ${personName(people, email) || email.split("@")[0]} 님으로 정했습니다.` : "담당자를 비웠습니다.")} />
                    : sp.owner_email ? <PersonTag email={sp.owner_email} name={personName(people, sp.owner_email)} className="text-fg-strong" /> : <span className="text-fg-muted">지정 안 됨</span>}</dd>
                  {sp.project_owner && <><dt className="text-fg-muted">과제 담당</dt><dd className="text-fg"><PersonTag email={sp.project_owner} name={personName(people, sp.project_owner)} /></dd></>}
                </>
              )}
            </dl>
            {sp.kind !== "bottleneck" && <section className="space-y-2 border-t border-line pt-4" aria-label="메모">
              <div className="flex items-baseline gap-2">
                <h3 className="text-base font-semibold text-fg-strong">메모</h3>
                {sp.notes && <span className="text-xs text-fg-muted">{sp.notes_by ? <><PersonTag email={sp.notes_by} name={personName(people, sp.notes_by)} className="font-medium text-fg" /> <span className="num">{whenText(sp.notes_at)}</span> 작성</> : "작성자 기록 없음 (이전 데이터)"}</span>}
              </div>
              {memo === null
                ? <>{sp.notes ? <p className="whitespace-pre-wrap rounded-md border border-line bg-canvas p-3 text-sm text-fg">{sp.notes}</p> : <p className="text-sm text-fg-muted">메모가 없습니다.</p>}
                    {canEdit && <button className="btn-ghost text-sm" onClick={() => setMemo(sp.notes || "")}>{sp.notes ? "메모 수정" : "메모 쓰기"}</button>}</>
                : <>
                    <textarea autoFocus className="input min-h-[6rem]" value={memo} maxLength={4000} onChange={(e) => setMemo(e.target.value)} aria-label="메모 내용" />
                    <div className="flex items-center gap-2">
                      <span className="text-xs text-fg-muted">저장하면 내 이름과 시각이 함께 남습니다.</span>
                      <button className="btn-ghost ml-auto text-sm" onClick={() => setMemo(null)}>취소</button>
                      <button className="btn-primary text-sm" onClick={() => act(() => api.updateItem(sp.ref_id, { agenda_or_notes: memo }), "메모를 저장했습니다.")}>저장</button>
                    </div>
                  </>}
            </section>}
            <section className="space-y-1.5 border-t border-line pt-4 text-sm" aria-label="기록">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-base font-semibold text-fg-strong">기록</h3>
                <HistoryButton entity={sp.kind === "bottleneck" ? "bottleneck" : "item"} id={sp.ref_id} title={sel.title.replace(/ D\+\d+$/, "")} className="btn-ghost text-sm" />
              </div>
              {sp.kind !== "bottleneck" && <dl className="grid grid-cols-[7rem_1fr] gap-x-3 gap-y-1.5">
                <dt className="text-fg-muted">등록</dt>
                <dd className="text-fg">{sp.created_by ? <><PersonTag email={sp.created_by} name={personName(people, sp.created_by)} /> <span className="num text-xs text-fg-muted">{whenText(sp.created_at)}</span></>
                  : <span className="text-fg-muted">{sp.source === "manual" ? "작성자 기록 없음 (이전 데이터)" : sp.source === "collab" ? "협조 요청 합의로 자동 등록" : sp.source === "slack_extracted" ? "Slack 대화에서 자동 추출" : "AI 자동 감지"} <span className="num text-xs">{whenText(sp.created_at)}</span></span>}</dd>
                {sp.updated_by && <><dt className="text-fg-muted">마지막 수정</dt><dd className="text-fg"><PersonTag email={sp.updated_by} name={personName(people, sp.updated_by)} /> <span className="num text-xs text-fg-muted">{whenText(sp.updated_at)}</span></dd></>}
              </dl>}
            </section>
            {sp.kind === "milestone" && canEdit && <div className="text-xs text-fg-muted">날짜는 위 칸에서 바꾸거나, PC 달력에서 일정을 끌어 옮길 수 있습니다.</div>}
          </div>}
      </AdaptiveInspector>

      {drag && (
        <div className="span-drag-tip mono" style={{ left: Math.min(drag.x + 14, window.innerWidth - 240), top: drag.y + 76 > window.innerHeight ? drag.y - 64 : drag.y + 16 }} role="status" aria-live="polite">
          <span className="text-fg-strong">{fmtDay(drag.start)} ~ {fmtDay(drag.last)}</span>
          <span className="text-fg-muted"> · {Math.round((new Date(addDays(drag.last, 1) + "T00:00:00").getTime() - new Date(drag.start + "T00:00:00").getTime()) / 86400000)}일</span>
          {drag.edge && <span className="span-drag-edge">{drag.edge === "next" ? `잠시 후 다음 ${drag.unit}로 →` : `← 잠시 후 이전 ${drag.unit}로`}</span>}
        </div>
      )}
      {span && (
        <RangeSummary key={span.start + span.end} start={span.start} end={span.end} x={span.x} y={span.y} pid={pid} mobile={mobile}
          onClose={closeSpan} onOpen={(id) => { closeSpan(); onOpen(id); }} />
      )}
      {newDate && (
        <NewItemModal date={newDate} projects={projects} toast={toast} onClose={() => setNewDate("")}
          onDone={() => { setNewDate(""); load(); }}
          onBottleneck={() => { setBnModal({ project_id: pid, reported_date: newDate }); setNewDate(""); }} />
      )}
      {bnModal && (
        <BottleneckModal projects={projects} initial={bnModal} toast={toast} onClose={() => setBnModal(null)}
          onSaved={() => { setBnModal(null); setSel(null); load(); }} />
      )}
    </div>
  );
}

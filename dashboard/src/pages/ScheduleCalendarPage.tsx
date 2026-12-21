// v0.91: 모바일(<768px)은 listWeek(주간 목록) 기본 + [주간목록 | 월간] 토글 · 상세는 바텀 시트(AdaptiveInspector)
// v0.85 일정 및 달력 — FullCalendar(MIT 코어) Monochrome Dark
//  레이어: 과제 마일스톤(화이트 보더) · 필요 미팅·리뷰(블루) · 병목·지연 구간(앰버/레드 점선, reported_at ~ 해소 예정일)
//  상단 병목 요약 스트립 · 이벤트 클릭 → 우측 480px 인스펙터 · 날짜 클릭 → 새 마일스톤/미팅/병목 · 마일스톤 드래그 → PATCH
//  1.8.0: 빈 날짜를 끌어 기간을 잡으면 그 기간의 남은 업무 · 진행 과제 · 병목 요약표(RangeSummary)
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useModalPresence } from "../lib/motion";
import FullCalendar from "@fullcalendar/react";
import dayGridPlugin from "@fullcalendar/daygrid";
import timeGridPlugin from "@fullcalendar/timegrid";
import listPlugin from "@fullcalendar/list";
import interactionPlugin from "@fullcalendar/interaction";
import type { DateSelectArg, DatesSetArg, EventClickArg, EventDropArg, EventInput } from "@fullcalendar/core";
import type { DateClickArg } from "@fullcalendar/interaction";
import koLocale from "@fullcalendar/core/locales/ko";
import { ArrowUpRight, Plus, X } from "lucide-react";
import AdaptiveInspector from "../components/AdaptiveInspector";
import { useIsMobile } from "../hooks/useIsMobile";
import { api, type BnSummary, type Bottleneck, type CalEvent, type Project, projectLabel } from "../api/client";
import BottleneckModal, { BnDot } from "../components/BottleneckModal";
import { SegTabs } from "../components/SegTabs";
import { PageHeader } from "../components/ui";
import { AnimatedNumber } from "../components/motion";
import { EmptySchedule } from "../components/EmptyArt";
import { useAuth } from "../context/AuthContext";
import AnnualGanttView from "../components/AnnualGanttView";
import RangeSummary from "../components/RangeSummary";
import { addDays, useMonthSpanDrag } from "../hooks/useMonthSpanDrag";
import { OwnerSelect, personName, stampText, useTeamPeople } from "../components/People";
import { useDialogFocus } from "../hooks/useDialogFocus";

type Layer = "milestone" | "meeting" | "bottleneck";
type CalView = "dayGridMonth" | "timeGridWeek" | "listWeek" | "annual";
const TABS: [CalView, string][] = [["dayGridMonth", "월간"], ["timeGridWeek", "주간"], ["listWeek", "목록"], ["annual", "연간(간트)"]];
const MOBILE_TABS: [CalView, string][] = [["listWeek", "주간목록"], ["dayGridMonth", "월간"], ["annual", "연간"]];
const LAYERS: { id: Layer; label: string; swatch: string }[] = [
  { id: "milestone", label: "과제 마일스톤", swatch: "border border-fg-strong" },
  { id: "meeting", label: "필요 미팅 · 리뷰", swatch: "bg-brand" },
  { id: "bottleneck", label: "병목·지연 구간", swatch: "border border-dashed border-warn-icon bg-warn-led/20" },
];
const LAYER_KEY = "rdax.calLayers";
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
          <div className="flex rounded-md border border-line p-0.5">
            <button className={`seg flex-1 ${kind === "milestone" ? "seg-on" : ""}`} onClick={() => setKind("milestone")}>마일스톤</button>
            <button className={`seg flex-1 ${kind === "meeting" ? "seg-on" : ""}`} onClick={() => setKind("meeting")}>미팅 · 리뷰</button>
            <button className="seg flex-1 text-warn" onClick={onBottleneck}>병목 보고</button>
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
  const { can } = useAuth();
  const mobile = useIsMobile();
  // 1.7.0: 상단 탭 [월간] [주간] [목록] [연간(간트)] — 모바일은 [주간목록] [월간] [연간]
  const [view, setView] = useState<CalView>(() => (window.matchMedia?.("(max-width: 767px)").matches ? "listWeek" : "dayGridMonth"));
  const [layers, setLayers] = useState<Layer[]>(() => {
    try { const v = JSON.parse(localStorage.getItem(LAYER_KEY) || "null"); return Array.isArray(v) && v.length ? v : ["milestone", "meeting", "bottleneck"]; }
    catch { return ["milestone", "meeting", "bottleneck"]; }
  });
  const [pid, setPid] = useState("");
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

  // 1.9.0: 달력 칸에도 담당자 이름을 붙여 누구 일정인지 바로 보이게 한다
  const fcEvents = useMemo<EventInput[]>(() => events.map((e) => {
    const p = e.extendedProps;
    const who = personName(people, p.kind === "bottleneck" ? p.owner_email : p.owner_email || p.project_owner);
    return { ...e, title: who && p.kind !== "bottleneck" ? `${e.title} · ${who}` : e.title };
  }), [events, people]);
  const toggle = (l: Layer) => setLayers((cur) => (cur.includes(l) ? cur.filter((x) => x !== l) : [...cur, l]));
  const onDates = (a: DatesSetArg) => {
    setRange({ start: a.startStr.slice(0, 10), end: a.endStr.slice(0, 10) });
    // 1.16.0: FullCalendar 이전 · 다음 화살표 아이콘(role=img, 이름 없음)은 단추 title 이 이름을 대신하므로 낭독기에서 숨긴다
    requestAnimationFrame(() => calBox.current?.querySelectorAll(".fc-icon").forEach((i) => i.setAttribute("aria-hidden", "true")));
  };
  const onClick = (a: EventClickArg) => { a.jsEvent.preventDefault(); setMemo(null); setSel(events.find((e) => e.id === a.event.id) ?? null); };
  const onDateClick = (a: DateClickArg) => {
    if (suppressClick.current) return; // 끌기 끝에 같은 칸으로 돌아와 놓은 경우
    const d = a.dateStr.slice(0, 10);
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
    try {
      await api.updateItem(p.ref_id, { due_date: a.event.startStr.slice(0, 10) });
      toast(`'${a.event.title}' 일정을 ${a.event.startStr.slice(0, 10)} 로 옮겼습니다.`, "ok");
      load();
    } catch (e: any) { a.revert(); toast(e.message, "err"); }
  };
  const act = async (fn: () => Promise<unknown>, ok: string) => {
    try { await fn(); toast(ok, "ok"); setSel(null); load(); } catch (e: any) { toast(e.message, "err"); }
  };

  const sp = sel?.extendedProps;
  const cats = (summary?.by_category ?? []).filter((c) => ["cross_team", "vendor", "parts"].includes(c.category) || c.count > 0);

  return (
    <div className="space-y-4">
      <PageHeader title="일정 및 달력"
        desc="마일스톤 · 미팅 · 병목 일정 · 끌어서 기간 요약"
        right={can("report_bottlenecks") && !mobile && (
          <button className="btn-ghost" onClick={() => setBnModal({ project_id: pid })}><Plus className="h-4 w-4" />병목·지연 보고</button>)} />

      <SegTabs label="달력 보기" value={view} onChange={setView} grow={mobile}
        items={(mobile ? MOBILE_TABS : TABS).map(([id, label]) => ({ id, label: <span className="md:min-w-[5rem]">{label}</span> }))} />

      {view === "annual" ? <AnnualGanttView tick={tick} onOpen={onOpen} mobile={mobile} toast={toast}
        onRange={(start, end, x, y) => setSpan({ start, end, x, y })} /> : <>

      {/* 상단 병목 요약 스트립 */}
      <div className="flex flex-wrap items-stretch overflow-hidden rounded-2xl border border-line bg-surface shadow-surface">
        <div className="flex min-w-[11rem] flex-col justify-center border-r border-line px-5 py-3 max-md:min-w-[50%] max-md:px-4">
          <div className="text-xs text-fg-muted">미해소 병목</div>
          <div className="flex items-baseline gap-2">
            <AnimatedNumber value={summary?.open ?? 0} className={`kpi-num transition-colors duration-panel ${summary?.alert ? "!text-danger" : summary?.open ? "!text-warn" : ""}`} />
            {!!summary?.escalated && <span className="text-xs text-danger">팀장 개입 {summary.escalated}</span>}
            {!!summary?.overdue && <span className="text-xs text-danger">예정일 초과 {summary.overdue}</span>}
          </div>
        </div>
        {cats.map((c) => (
          <div key={c.category} className="flex min-w-[9rem] flex-col justify-center border-r border-line px-5 py-3 max-md:min-w-[50%] max-md:border-b max-md:px-4">
            <div className="text-xs text-fg-muted">{c.label}</div>
            <AnimatedNumber value={c.count} className={`mono block !text-xl font-semibold transition-colors duration-panel ${c.count ? "text-warn" : "text-fg-muted"}`} />
          </div>
        ))}
        <div className="ml-auto flex flex-wrap items-center gap-2 px-4 py-3 max-md:ml-0 max-md:w-full max-md:border-t max-md:border-line">
          {LAYERS.map((l) => (
            <button key={l.id} onClick={() => toggle(l.id)} aria-pressed={layers.includes(l.id)}
              className={`inline-flex items-center gap-2 rounded-lg border px-2.5 py-1.5 text-sm transition duration-tab ${
                layers.includes(l.id) ? "border-line-strong text-fg-strong" : "border-line text-fg-muted line-through opacity-60"}`}>
              <span className={`inline-block h-3 w-5 rounded-[2px] ${l.swatch}`} />{l.label}
            </button>
          ))}
          <select className="input h-9 w-56 py-0 max-md:h-11 max-md:w-full" value={pid} onChange={(e) => setPid(e.target.value)} aria-label="과제 필터">
            <option value="">전체 과제</option>
            {projects.map((p) => <option key={p.project_id} value={p.project_id}>{projectLabel(p)}</option>)}
          </select>
        </div>
      </div>

      <div ref={calBox} className="rounded-2xl border border-line bg-surface p-4 shadow-surface max-md:p-2">
        <FullCalendar ref={calRef}
          plugins={[dayGridPlugin, timeGridPlugin, listPlugin, interactionPlugin]}
          locale={koLocale} initialView={mobile && view === "timeGridWeek" ? "listWeek" : view} height="auto" firstDay={1}
          headerToolbar={mobile ? { left: "prev,next", center: "title", right: "today" }
            : { left: "prev,next today", center: "title", right: "" }}
          dayMaxEvents={mobile ? 2 : 4} longPressDelay={350}
          buttonText={{ today: "오늘", month: "월간", week: "주간", list: "일정 목록" }}
          events={fcEvents} datesSet={onDates} eventClick={onClick} dateClick={onDateClick}
          selectable={!monthDrag} selectMinDistance={mobile ? 0 : 6} select={onSelect} unselectAuto={false}
          selectAllow={(info) => !mobile || info.end.getTime() - info.start.getTime() > 86400000}
          editable={canEdit} eventDurationEditable={false} eventDrop={onDrop}
          allDayText="종일" noEventsContent={() => (
            <div className="py-6 text-center text-sm text-fg-muted"><div className="mb-3"><EmptySchedule /></div>이 기간에 표시할 일정이 없습니다.</div>)} />
      </div>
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
            <div className="text-lg font-semibold leading-snug text-fg-strong">{sp.kind === "bottleneck" ? sel.title.replace(/ D\+\d+$/, "") : sel.title}</div>
            <dl className="grid grid-cols-[7rem_1fr] gap-x-3 gap-y-2.5 text-sm">
              <dt className="text-fg-muted">과제</dt>
              <dd>{sp.project_id ? <button className="inline-flex items-center gap-1 text-fg-strong hover:underline" onClick={() => onOpen(sp.project_id)}>
                {sp.project_name || "제목 미정 과제"}<ArrowUpRight className="h-3.5 w-3.5" /></button> : <span className="text-fg-muted">공통</span>}</dd>
              {sp.kind === "bottleneck" ? (
                <>
                  <dt className="text-fg-muted">분류</dt><dd className="text-fg">{sp.category_label}</dd>
                  <dt className="text-fg-muted">관련 부서·업체</dt><dd className="text-fg">{sp.counterparty || "-"}</dd>
                  <dt className="text-fg-muted">지연 경과</dt><dd className="mono text-fg-strong">{sp.d_label} · {sp.status_label}</dd>
                  <dt className="text-fg-muted">최초 보고</dt><dd className="mono text-fg">{sel.start}</dd>
                  <dt className="text-fg-muted">해소 예정일</dt>
                  <dd className={`mono ${sp.overdue ? "text-danger" : "text-fg"}`}>{sp.expected_resolve_date || "미정"}{sp.overdue ? " (초과)" : ""}</dd>
                  <dt className="text-fg-muted">영향 범위</dt><dd className="text-fg">{sp.impact_summary || "-"}</dd>
                  <dt className="text-fg-muted">팔로업 담당</dt><dd className="text-fg">{sp.owner_email ? personName(people, sp.owner_email) : "-"}</dd>
                  <dt className="text-fg-muted">보고한 사람</dt><dd className="text-fg">{sp.reported_by ? <>{personName(people, sp.reported_by)} <span className="mono text-xs text-fg-muted">{stampText(sp.created_at)}</span></> : <span className="text-fg-muted">기록 없음</span>}</dd>
                </>
              ) : (
                <>
                  <dt className="text-fg-muted">날짜</dt><dd className="mono text-fg">{sel.start}</dd>
                  <dt className="text-fg-muted">상태</dt><dd className="text-fg">{STATUS_LABEL[sp.status] ?? sp.status}</dd>
                  {sp.owner_discipline && <><dt className="text-fg-muted">담당 직군</dt><dd className="text-fg">{sp.owner_discipline}</dd></>}
                  {sp.attendees?.length > 0 && <><dt className="text-fg-muted">참석</dt><dd className="text-fg">{sp.attendees.join(", ")}</dd></>}
                  <dt className="text-fg-muted">담당자</dt>
                  <dd>{canEdit
                    ? <OwnerSelect className="h-9 py-0" value={sp.owner_email || ""} people={team}
                        onChange={(email) => act(() => api.updateItem(sp.ref_id, { owner_email: email }), email ? `담당자를 ${personName(people, email) || email.split("@")[0]} 님으로 정했습니다.` : "담당자를 비웠습니다.")} />
                    : <span className="text-fg-strong">{personName(people, sp.owner_email) || <span className="text-fg-muted">지정 안 됨</span>}</span>}</dd>
                  {sp.project_owner && <><dt className="text-fg-muted">과제 담당</dt><dd className="text-fg">{personName(people, sp.project_owner)}</dd></>}
                </>
              )}
            </dl>
            {sp.kind !== "bottleneck" && <section className="space-y-2 border-t border-line pt-4" aria-label="메모">
              <div className="flex items-baseline gap-2">
                <h3 className="text-base font-semibold text-fg-strong">메모</h3>
                {sp.notes && <span className="text-xs text-fg-muted">{sp.notes_by ? <>마지막 작성 <b className="font-medium text-fg">{personName(people, sp.notes_by)}</b> · <span className="mono">{stampText(sp.notes_at)}</span></> : "작성자 기록 없음 (이전 데이터)"}</span>}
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
            {sp.kind !== "bottleneck" && <section className="space-y-1.5 border-t border-line pt-4 text-sm" aria-label="기록">
              <h3 className="text-base font-semibold text-fg-strong">기록</h3>
              <dl className="grid grid-cols-[7rem_1fr] gap-x-3 gap-y-1.5">
                <dt className="text-fg-muted">등록</dt>
                <dd className="text-fg">{sp.created_by ? <>{personName(people, sp.created_by)} <span className="mono text-xs text-fg-muted">{stampText(sp.created_at)}</span></>
                  : <span className="text-fg-muted">{sp.source === "manual" ? "작성자 기록 없음 (이전 데이터)" : sp.source === "collab" ? "협조 요청 합의로 자동 등록" : sp.source === "slack_extracted" ? "Slack 대화에서 자동 추출" : "AI 자동 감지"} <span className="mono text-xs">{stampText(sp.created_at)}</span></span>}</dd>
                {sp.updated_by && <><dt className="text-fg-muted">마지막 수정</dt><dd className="text-fg">{personName(people, sp.updated_by)} <span className="mono text-xs text-fg-muted">{stampText(sp.updated_at)}</span></dd></>}
              </dl>
            </section>}
            {sp.kind === "milestone" && canEdit && <div className="text-xs text-fg-muted">달력에서 끌어 날짜 변경</div>}
          </div>}
      </AdaptiveInspector>

      {drag && (
        <div className="span-drag-tip mono" style={{ left: Math.min(drag.x + 14, window.innerWidth - 240), top: drag.y + 76 > window.innerHeight ? drag.y - 64 : drag.y + 16 }} role="status" aria-live="polite">
          <span className="text-fg-strong">{drag.start.slice(5).replace("-", "/")} ~ {drag.last.slice(5).replace("-", "/")}</span>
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

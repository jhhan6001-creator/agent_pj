// Platform 1.8.0 · 일정 달력 기간 요약
// 달력에서 날짜를 끌어 기간을 잡으면, 그 기간에 남은 업무(마일스톤 · 미팅)와 진행 중인 과제, 열린 병목을 표로 보여 준다.
// 데이터는 기존 /api/calendar(기간 이벤트)와 /api/calendar/annual(과제별 기간 막대)을 그대로 쓴다. 서버 변경 없음.
import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowUpRight, X } from "lucide-react";
import { personName } from "./People";
import { api, type AnnualRow, type CalEvent } from "../api/client";
import { StatusMark } from "./Glyphs";

const DOW = ["일", "월", "화", "수", "목", "금", "토"];
const fmt = (d: string) => { const t = new Date(d + "T00:00:00"); return `${t.getMonth() + 1}/${t.getDate()}(${DOW[t.getDay()]})`; };
const addDays = (d: string, n: number) => { const t = new Date(d + "T00:00:00"); t.setDate(t.getDate() + n); return t.toLocaleDateString("sv-SE"); };
const STATE: Record<AnnualRow["status"], { label: string; cls: string; shape: "run" | "warn" | "ok" }> = {
  active: { label: "진행 중", cls: "text-[#73B956]", shape: "run" },
  delayed: { label: "병목·지연", cls: "text-amber-300", shape: "warn" },
  done: { label: "완료", cls: "text-zinc-400", shape: "ok" },
};

export default function RangeSummary({ start, end, x, y, pid, mobile, onClose, onOpen }: {
  /** end 는 FullCalendar 와 같이 다음 날(미포함) */
  start: string; end: string; x: number; y: number; pid: string; mobile: boolean;
  onClose: () => void; onOpen: (projectId: string) => void;
}) {
  const last = addDays(end, -1);
  const days = Math.round((new Date(end + "T00:00:00").getTime() - new Date(start + "T00:00:00").getTime()) / 86400000);
  const [events, setEvents] = useState<CalEvent[] | null>(null);
  const [rows, setRows] = useState<AnnualRow[] | null>(null);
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

  const tasks = useMemo(() => (events ?? [])
    .filter((e) => e.extendedProps.kind !== "bottleneck" && !["done", "dismissed"].includes(e.extendedProps.status))
    .filter((e) => e.start.slice(0, 10) >= start && e.start.slice(0, 10) <= last)
    .sort((a, b) => a.start.localeCompare(b.start)), [events, start, last]);
  const blocks = useMemo(() => (events ?? [])
    .filter((e) => e.extendedProps.kind === "bottleneck" && e.extendedProps.status !== "resolved"), [events]);
  const projects = useMemo(() => (rows ?? [])
    .filter((r) => r.start <= last && r.end >= start && (!pid || r.project_id === pid))
    .sort((a, b) => (a.status === "done" ? 1 : 0) - (b.status === "done" ? 1 : 0) || a.end.localeCompare(b.end)), [rows, start, last, pid]);
  const running = projects.filter((r) => r.status !== "done").length;

  const W = 460;
  // 끌어서 놓은 지점 아래에 열고, 화면 아래가 모자라면 위쪽으로 올려 선택한 줄을 가리지 않게 한다.
  const H = Math.min(500, window.innerHeight * 0.8);
  const below = y + 24 + H <= window.innerHeight;
  const style = mobile ? undefined : {
    left: Math.max(12, Math.min(x - W / 2, window.innerWidth - W - 12)),
    top: below ? y + 24 : Math.max(12, y - H - 96),
    width: W,
  };
  return (
    <div ref={box} tabIndex={-1} role="dialog" aria-label={`${fmt(start)}부터 ${fmt(last)}까지 기간 요약`} style={style}
      className={`range-pop fixed z-50 flex max-h-[min(500px,80vh)] flex-col border border-line-strong bg-ink-900 shadow-2xl outline-none ${
        mobile ? "inset-x-0 bottom-0 max-h-[70vh] rounded-t-lg" : "rounded-md"}`}>
      <div className="flex items-start gap-2 border-b border-line px-4 py-3">
        <div className="min-w-0 flex-1">
          <div className="text-base font-semibold text-zinc-100">
            <span className="mono">{fmt(start)}{days > 1 ? ` ~ ${fmt(last)}` : ""}</span>
            <span className="ml-2 text-sm font-normal text-zinc-400">{days}일</span>
          </div>
          <div className="mt-0.5 text-sm text-zinc-300">
            남은 업무 <b className="mono text-zinc-100">{tasks.length}</b> · 진행 과제 <b className="mono text-zinc-100">{running}</b>
            {blocks.length > 0 && <> · 병목 <b className="mono text-amber-300">{blocks.length}</b></>}
          </div>
        </div>
        <button className="touch-icon rounded-sm p-1.5 text-zinc-400 hover:bg-ink-800 hover:text-zinc-100" aria-label="기간 요약 닫기" onClick={onClose}><X className="h-4 w-4" /></button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {error && <p className="px-4 py-3 text-sm text-[#E94F45]">{error}</p>}
        {!error && (!events || !rows) && <p className="px-4 py-3 text-sm text-zinc-400">기간 정보를 모으는 중…</p>}
        {events && rows && <>
          <h4 className="px-4 pb-1 pt-3 text-xs font-medium text-zinc-400">남은 업무</h4>
          {tasks.length === 0 ? <p className="px-4 pb-2 text-sm text-zinc-400">이 기간에 남은 마일스톤 · 미팅이 없습니다.</p> :
            <table className="w-full text-sm">
              <tbody>{tasks.map((t) => (
                <tr key={t.id} className="border-t border-line">
                  <td className="mono w-[5.5rem] whitespace-nowrap py-1.5 pl-4 align-top text-zinc-300">{fmt(t.start.slice(0, 10))}</td>
                  <td className="py-1.5 pr-4 align-top">
                    <div className="text-zinc-100">{t.title}</div>
                    <div className="text-xs text-zinc-400">{t.extendedProps.kind === "meeting" ? "미팅 · 리뷰" : "마일스톤"}{t.extendedProps.project_name ? ` · ${t.extendedProps.project_name}` : ""}{t.extendedProps.owner_email ? <> · 담당 <span className="text-zinc-200">{personName(people, t.extendedProps.owner_email)}</span></> : ""}</div>
                  </td>
                </tr>))}
              </tbody>
            </table>}

          <h4 className="px-4 pb-1 pt-4 text-xs font-medium text-zinc-400">이 기간에 걸친 과제</h4>
          {projects.length === 0 ? <p className="px-4 pb-2 text-sm text-zinc-400">이 기간에 걸친 정식 과제가 없습니다.</p> :
            <table className="w-full text-sm">
              <tbody>{projects.map((r) => {
                const st = STATE[r.status];
                const inRange = r.milestones.filter((m) => !m.done && m.date >= start && m.date <= last).length;
                return (
                  <tr key={r.project_id} className="border-t border-line">
                    <td className="py-1.5 pl-4 align-top">
                      <button className="inline-flex max-w-full items-center gap-1 text-left text-zinc-100 hover:underline" onClick={() => onOpen(r.project_id)}>
                        <span className="truncate">{r.project_code ? `${r.project_code} ` : ""}{r.project_name}</span><ArrowUpRight className="h-3.5 w-3.5 shrink-0" />
                      </button>
                      <div className="mono text-xs text-zinc-400">{r.start} ~ {r.end}{r.estimated ? " (추정)" : ""}{inRange ? ` · 기간 내 마일스톤 ${inRange}` : ""}{r.owner_email ? ` · 담당 ${personName(people, r.owner_email)}` : ""}</div>
                    </td>
                    <td className={`w-24 whitespace-nowrap py-1.5 pr-4 text-right align-top ${st.cls}`}>
                      <span className="inline-flex items-center gap-1.5"><StatusMark shape={st.shape} />{st.label}</span>
                    </td>
                  </tr>);
              })}</tbody>
            </table>}

          {blocks.length > 0 && <>
            <h4 className="px-4 pb-1 pt-4 text-xs font-medium text-zinc-400">열린 병목·지연</h4>
            <ul className="pb-2">{blocks.map((b) => (
              <li key={b.id} className="flex items-start gap-2 border-t border-line px-4 py-1.5 text-sm">
                <StatusMark shape="warn" className={`mt-1.5 ${b.extendedProps.alert === "red" ? "text-[#E94F45]" : "text-amber-300"}`} />
                <span className="min-w-0 flex-1 text-zinc-200">{b.title}{b.extendedProps.project_name ? <span className="text-xs text-zinc-400"> · {b.extendedProps.project_name}</span> : null}</span>
              </li>))}
            </ul>
          </>}
        </>}
      </div>
      <p className="border-t border-line px-4 py-2 text-xs text-zinc-400">날짜를 한 번 누르면 기존처럼 그 날에 일정을 등록합니다. Esc 로 닫기.</p>
    </div>
  );
}

// Platform 1.8.1 · 월간 달력에서 여러 달에 걸친 기간 끌기 (PC 마우스)
//  FullCalendar 기본 선택은 보이는 한 달 안에서만 끌 수 있다. 이 훅은 월간 보기의 날짜 칸에서 시작한 끌기를 직접 따라가며
//  · 마우스가 이달 마지막 날(또는 다음 달 칸 · 달력 오른쪽 · 아래 바깥)에 0.7초 머물면 다음 달로 넘기고
//  · 이달 첫날(또는 이전 달 칸 · 달력 위 · 왼쪽 바깥)에 머물면 이전 달로 넘긴다.
//  넘긴 뒤에도 시작 날짜는 그대로 두고 선택을 이어 간다. 놓으면 onDone(start, end) — end 는 다음 날(미포함).
//  한 번 클릭(움직임 6px 미만)은 건드리지 않아 기존 「날짜 클릭 → 등록 창」이 그대로 동작한다.
//  1.11.0: 주간 보기(timeGridWeek)에서도 같은 끌기를 쓴다. 날짜 열(시간 칸 · 종일 칸)을 따라가고, 가장자리에 머물면 다음 · 이전 주로.
import { useEffect, useRef, useState, type RefObject } from "react";
import type FullCalendar from "@fullcalendar/react";

export const DWELL_MS = 700;
const MOVE_PX = 6;
const ymd = (d: Date) => d.toLocaleDateString("sv-SE");
export const addDays = (d: string, n: number) => { const t = new Date(d + "T00:00:00"); t.setDate(t.getDate() + n); return ymd(t); };

export interface SpanDrag { start: string; last: string; x: number; y: number; edge: "next" | "prev" | null; unit: "달" | "주" }
const VIEWS = ["dayGridMonth", "timeGridWeek"];
const CELL = "td.fc-daygrid-day[data-date], td.fc-timegrid-col[data-date], th.fc-col-header-cell[data-date]";

/** 마우스 위치 → 이 달 기준 가장자리 판정 (순수 함수 · 테스트용으로 분리) */
export function edgeOf(hovered: string | null, monthFirst: string, monthLast: string, anchor: string, moved: boolean,
  outside: "right" | "left" | "above" | "below" | null): "next" | "prev" | null {
  if (outside === "right" || outside === "below") return "next";
  if (outside === "left" || outside === "above") return "prev";
  if (!hovered || !moved) return null;
  if (hovered >= monthLast && hovered !== anchor) return "next";
  if (hovered <= monthFirst && hovered !== anchor) return "prev";
  return null;
}

export function useMonthSpanDrag(cal: RefObject<FullCalendar | null>, box: RefObject<HTMLElement | null>, enabled: boolean,
  onDone: (start: string, end: string, x: number, y: number) => void) {
  const [drag, setDrag] = useState<SpanDrag | null>(null);
  const suppressClick = useRef(false);
  const done = useRef(onDone);
  done.current = onDone;

  useEffect(() => {
    const el = box.current;
    if (!enabled || !el) return;
    let anchor = "", hovered = "", moved = false, sx = 0, sy = 0, px = 0, py = 0;
    let timer = 0, frame = 0, edge: SpanDrag["edge"] = null, active = false;
    const api = () => cal.current?.getApi();

    const cellAt = (x: number, y: number) => {
      const c = document.elementFromPoint(x, y)?.closest?.(CELL) as HTMLElement | null;
      if (c && el.contains(c)) return c.dataset.date || "";
      return columnAt(x, y);
    };
    // 주간 보기: 시간 칸(slot lane)이 날짜 열 위에 깔려 있어 좌표로 날짜 열을 찾는다
    const columnAt = (x: number, y: number) => {
      for (const td of Array.from(el.querySelectorAll<HTMLElement>("td.fc-timegrid-col[data-date]"))) {
        const r = td.getBoundingClientRect();
        if (x >= r.left && x < r.right && y >= r.top && y < r.bottom) return td.dataset.date || "";
      }
      return "";
    };
    const outsideOf = (x: number, y: number) => {
      const body = el.querySelector(".fc-daygrid-body, .fc-timegrid") as HTMLElement | null;
      if (!body) return null;
      const r = body.getBoundingClientRect();
      if (x > r.right) return "right" as const;
      if (y > r.bottom) return "below" as const;
      if (x < r.left) return "left" as const;
      if (y < r.top) return "above" as const;
      return null;
    };
    const monthBounds = () => {
      const v = api()?.view;
      if (!v) return null;
      const first = ymd(v.currentStart);
      return { first, last: addDays(ymd(v.currentEnd), -1) };
    };
    const paint = () => {
      frame = 0;
      const s = hovered && hovered < anchor ? hovered : anchor;
      const l = hovered && hovered > anchor ? hovered : anchor;
      if (moved) api()?.select({ start: s, end: addDays(l, 1), allDay: true });
      setDrag(moved ? { start: s, last: l, x: px, y: py, edge, unit: api()?.view.type === "timeGridWeek" ? "주" : "달" } : null);
    };
    const schedule = () => { if (!frame) frame = requestAnimationFrame(paint); };
    const clearDwell = () => { if (timer) window.clearTimeout(timer); timer = 0; };
    const evaluate = () => {
      const cell = cellAt(px, py);
      if (cell) hovered = cell;
      const b = monthBounds();
      const next = b ? edgeOf(cell || null, b.first, b.last, anchor, moved, cell ? null : outsideOf(px, py)) : null;
      if (next !== edge) {
        edge = next;
        clearDwell();
        if (edge) timer = window.setTimeout(flip, DWELL_MS);
      }
      schedule();
    };
    function flip() {
      timer = 0;
      const a = api();
      if (!a || !active) return;
      if (edge === "next") a.next(); else if (edge === "prev") a.prev();
      edge = null;
      // 새 달이 그려진 뒤 같은 마우스 위치로 다시 판정 → 계속 머물면 한 달 더 넘어간다
      requestAnimationFrame(() => requestAnimationFrame(() => { if (active) evaluate(); }));
    }
    const move = (e: MouseEvent) => {
      px = e.clientX; py = e.clientY;
      if (!moved && Math.hypot(px - sx, py - sy) >= MOVE_PX) { moved = true; document.documentElement.classList.add("cal-span-dragging"); }
      if (moved) evaluate();
    };
    const stop = (commit: boolean) => {
      active = false;
      clearDwell();
      if (frame) cancelAnimationFrame(frame);
      frame = 0;
      window.removeEventListener("mousemove", move);
      window.removeEventListener("mouseup", up);
      window.removeEventListener("keydown", key);
      document.documentElement.classList.remove("cal-span-dragging");
      setDrag(null);
      if (moved) {
        suppressClick.current = true;
        window.setTimeout(() => { suppressClick.current = false; }, 0);
        const s = hovered && hovered < anchor ? hovered : anchor;
        const l = hovered && hovered > anchor ? hovered : anchor;
        if (commit) { api()?.select({ start: s, end: addDays(l, 1), allDay: true }); done.current(s, addDays(l, 1), px, py); }
        else api()?.unselect();
      }
    };
    const up = () => stop(true);
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") stop(false); };
    const down = (e: MouseEvent) => {
      if (e.button !== 0 || !VIEWS.includes(api()?.view.type ?? "")) return;
      const t = e.target as Element;
      if (t.closest(".fc-event, .fc-daygrid-more-link, .fc-timegrid-more-link, .fc-popover, a, button")) return;
      const c = t.closest(CELL) as HTMLElement | null;
      anchor = hovered = c?.dataset.date || (t.closest(".fc-timegrid-body") ? columnAt(e.clientX, e.clientY) : "");
      if (!anchor) return;
      e.preventDefault(); // 글자 선택 방지
      sx = px = e.clientX; sy = py = e.clientY; moved = false; edge = null; active = true;
      window.addEventListener("mousemove", move);
      window.addEventListener("mouseup", up);
      window.addEventListener("keydown", key);
    };
    el.addEventListener("mousedown", down);
    return () => { el.removeEventListener("mousedown", down); if (active) stop(false); };
  }, [cal, box, enabled]);

  return { drag, suppressClick };
}

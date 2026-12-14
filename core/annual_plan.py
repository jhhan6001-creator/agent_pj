"""Platform 1.7.0: 일정 달력 「연간(간트)」 보기용 데이터.

FullCalendar 무료 코어에는 연간 타임라인이 없어, 서버가 과제별 막대 하나로 묶어 준다.
- 시작: 과제의 첫 기록일(대화·산출물). 없으면 가장 이른 마일스톤.
- 종료: 가장 늦은 마일스톤과 헌장 목표 기간(target_demo_weeks) 중 늦은 날. 둘 다 없으면 시작+12주로 두고 estimated=True.
- 상태: 보관(ARCHIVED)이거나 종료일이 지났고 마일스톤을 모두 끝냈으면 완료, 열린 병목이 있으면 병목·지연.
- 병목·지연 구간과 마일스톤(◆)을 함께 싣는다. 진행률은 화면에서 /api/overview/segments 값을 쓴다.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Iterable, Optional

DEFAULT_SPAN = timedelta(weeks=12)


def _d(value: Any) -> Optional[date]:
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def build_annual(year: int, projects: Iterable[dict[str, Any]], first_dates: dict[str, str],
                 milestones: Iterable[dict[str, Any]], bottlenecks: Iterable[dict[str, Any]],
                 today: Optional[date] = None) -> dict[str, Any]:
    """projects: {project_id, project_name, project_code, track_type, track_name, lifecycle_stage, target_demo_weeks}
    milestones: ops 항목(item_type=milestone) · bottlenecks: 병목 행(+span_end ISO)."""
    today = today or date.today()
    y0, y1 = date(year, 1, 1), date(year, 12, 31)
    ms_by: dict[str, list[dict[str, Any]]] = {}
    for m in milestones:
        if m.get("item_type", "milestone") == "milestone" and _d(m.get("due_date")) and m.get("project_id"):
            ms_by.setdefault(m["project_id"], []).append(m)
    bn_by: dict[str, list[dict[str, Any]]] = {}
    for b in bottlenecks:
        if b.get("project_id") and _d(b.get("reported_date")):
            bn_by.setdefault(b["project_id"], []).append(b)

    rows: list[dict[str, Any]] = []
    for p in projects:
        pid = p["project_id"]
        if p.get("lifecycle_stage", "ACTIVE") == "IDEA":
            continue
        ms = sorted(ms_by.get(pid, []), key=lambda m: m["due_date"])
        dues = [_d(m["due_date"]) for m in ms]
        start = _d(first_dates.get(pid)) or (dues[0] if dues else None)
        if start is None:
            continue
        if dues and dues[0] < start:
            start = dues[0]
        ends = [x for x in [dues[-1] if dues else None] if x]
        weeks = p.get("target_demo_weeks")
        if isinstance(weeks, (int, float)) and weeks > 0:
            ends.append(start + timedelta(weeks=int(weeks)))
        estimated = not ends
        end = max(ends) if ends else start + DEFAULT_SPAN
        if end < y0 or start > y1:
            continue
        bns = bn_by.get(pid, [])
        open_bn = [b for b in bns if b.get("status") in ("open", "escalated")]
        archived = p.get("lifecycle_stage") == "ARCHIVED"
        all_done = bool(ms) and all(m.get("status") == "done" for m in ms) and end < today
        status = "done" if archived or all_done else ("delayed" if open_bn else "active")
        rows.append({
            "project_id": pid, "project_name": p.get("project_name") or pid, "project_code": p.get("project_code", ""),
            "track_type": p.get("track_type", ""), "track_name": p.get("track_name", ""),
            "start": start.isoformat(), "end": end.isoformat(), "estimated": estimated, "status": status,
            "milestones": [{"id": m.get("id", ""), "title": m.get("title", ""), "date": m["due_date"][:10],
                            "done": m.get("status") == "done"} for m in ms],
            "bottlenecks": [{"id": b.get("id", ""), "title": b.get("title", ""), "start": b["reported_date"][:10],
                             "end": str(b.get("span_end") or b.get("expected_resolve_date") or today.isoformat())[:10],
                             "alert": b.get("alert") or "amber", "open": b.get("status") in ("open", "escalated")}
                            for b in bns],
        })
    rows.sort(key=lambda r: (r["start"], r["project_name"]))
    summary = {"total": len(rows), "active": sum(r["status"] == "active" for r in rows),
               "done": sum(r["status"] == "done" for r in rows), "delayed": sum(r["status"] == "delayed" for r in rows)}
    return {"year": year, "today": today.isoformat(), "rows": rows, "summary": summary}

"""Platform 4.26.0: 달력 일정이 잘리지 않고, 회사 로고가 크게 보인다. 파일만 읽는 정적 검사다."""
from __future__ import annotations

import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "dashboard" / "src"


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def test_event_text_wraps_and_names_project():
    page, css = read("pages/ScheduleCalendarPage.tsx"), read("index.css")
    assert "eventContent={eventContent}" in page and "p.project_name" in page
    assert ".fc .fc-daygrid-event { white-space: normal;" in css
    meta = re.search(r"\.cal-ev-meta \{[^}]*\}", css).group(0)
    assert "line-clamp" not in meta and "nowrap" not in meta


def test_annual_project_name_not_truncated():
    s = read("components/AnnualGanttView.tsx")
    line = next(x for x in s.splitlines() if "{r.project_name}</span>" in x)
    assert "truncate" not in line and "break-keep" in line


def test_mobile_month_lists_picked_day():
    page = read("pages/ScheduleCalendarPage.tsx")
    assert "if (dayPick) setDay(d); else addOn(d);" in page
    assert "dayEvents.map" in page and "cal-picked" in page
    # 합의한 기한은 상세에서도 바로 바꾸지 않는다(4.20.0)
    assert "sel.editable && !sp.collab" in page


def test_company_logo_is_large():
    shell = read("layouts/AppShell.tsx")
    assert shell.index("easytem-logo-horizontal-color.svg") < shell.index("<BrandNameplate onClick")
    assert "w-[200px]" in shell and "h-[14px] w-auto" not in shell

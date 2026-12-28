"""Platform 4.47.0 · Slack 알림의 AX 항목 링크 한 곳 (모바일 검토 1단계 3번).

Slack 메시지의 [AX에서 보기]는 첫 화면이 아니라 그 과제 · 항목으로 바로 연다. 대시보드는 주소 뒤의 값을 읽어
해당 화면 · 시트를 연다(layouts/AppShell.tsx, pages/ScheduleCalendarPage.tsx, components/UrgentTaskPanel.tsx).

  과제        /#p/<과제 id>                    협조 요청은 ?collab=<id> (과제 계획 탭에서 그 요청을 강조)
  일정 · 병목  /#calendar?item=<id>&date=<날짜>  그 날짜의 달력으로 옮기고 일정 시트를 연다
  긴급업무     /#urgent?task=<id>               그 일을 열고 강조한다

외부 주소(PUBLIC_URL)가 없으면 빈 문자열을 돌려주고, 부르는 쪽은 링크 단추를 달지 않는다.
"""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote, urlencode

_ID = re.compile(r"^[A-Za-z0-9_-]+$")
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def base(settings: Any) -> str:
    """settings 또는 외부 주소 문자열."""
    url = settings if isinstance(settings, str) else getattr(settings, "public_url", "")
    return (url or "").rstrip("/")


def home(settings: Any) -> str:
    url = base(settings)
    return f"{url}/" if url else ""


def project(settings: Any, project_id: str, **query: str) -> str:
    url = base(settings)
    if not url or not project_id:
        return ""
    q = {k: v for k, v in query.items() if v and _ID.match(str(v))}
    return f"{url}/#p/{quote(project_id, safe='')}" + (f"?{urlencode(q)}" if q else "")


def calendar(settings: Any, item_id: str = "", date: str = "") -> str:
    url = base(settings)
    if not url:
        return ""
    q: dict[str, str] = {}
    if item_id and _ID.match(item_id):
        q["item"] = item_id
        if date and _DAY.match(date[:10]):
            q["date"] = date[:10]
    return f"{url}/#calendar" + (f"?{urlencode(q)}" if q else "")


def urgent(settings: Any, task_id: str = "") -> str:
    url = base(settings)
    if not url:
        return ""
    return f"{url}/#urgent" + (f"?task={task_id}" if task_id and _ID.match(task_id) else "")


def mrkdwn(url: str, label: str) -> str:
    """Slack 글 안의 링크. 주소가 없으면 글만."""
    safe = label.replace("|", "｜").replace(">", "›")
    return f"<{url}|{safe}>" if url else label

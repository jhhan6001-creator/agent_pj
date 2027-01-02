"""RD-AX 5.0 단위 16 · Slack 후속 질문 (ADR 097). 03 의 조회 분기(core/project_lookup.py) 위에 얹는다.

설계 기준: 통합설계안 v1.2 10.4 실제 질문별 처리
  「이 스레드에서 지난주보다 달라진 건?」 → 연결된 원본 과제와 당시 변경 이력을 조회한다. 이전 근거가 없으면 비교 불가로 표시한다.
  「막힌 것 해소해 줘.」 → 병목 번호 · 현재 상태 · 담당 · 해소 사유 확인 후 기존 권한 처리로 연결한다. 이미 해소됐으면 그 결과만 반환한다.
그리고 16장 단위 16 「Slack 후속 질문 · 검토안 · 기존 승인 동기화」: 「내가 처리할 거 있어?」 → 그 사람이 지금 결정할 수 있는 승인 대기 ·
검토할 제안 · 협조 요청 · 맡은 병목을 웹과 같은 처리 단추로 본인에게만 보인다.

- 규칙으로만 가른다(모델 0회). 이 모듈은 질문 종류와 대상 낱말만 뽑고, 읽기는 부르는 쪽(adapters/slack_lookup.py)이 권한을 확인한 뒤 한다.
- 어떤 후속 질문도 상태를 바꾸지 않는다. 「해소해 줘」도 단추를 보일 뿐이고, 해소는 사람이 단추 · 창에서 사유를 적어야 된다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Optional

from . import project_lookup as pl
from .work_calendar import KST

MAX_LEN = 100
CHANGE_LIMIT = 8

CHANGES = re.compile(r"(달라진|바뀐|변경된|변경\s*사항|변경\s*내역|뭐가\s*(바뀌|달라)|업데이트\s*(된|사항)|새로\s*생긴)")
DECISIONS = re.compile(
    r"(내가\s*(처리|결정|승인|검토|답)\s*(할|해야)|내\s*차례|나한테\s*(온|남은|걸린)|승인\s*(대기|할\s*(거|것|게))|"
    r"결정할\s*(거|것|게|일)|처리할\s*(거|것|게|일)|검토할\s*(거|것|게|제안))")
RESOLVE = re.compile(r"(막힌\s*(거|것|게)?\s*(좀\s*)?|병목\s*(좀\s*)?)(해소|풀어|해결)(?!\s*(됐|되었|됨|된))")
# 만들기 · 보내기 같은 다른 일과 섞였으면 후속 질문으로 보지 않는다(03 과 같은 원칙)
OTHER_WORK = re.compile(r"(만들|작성|올려|등록|보내|삭제|지워|초안|요약|분석|조사|설계해)")

_WINDOWS = (
    (re.compile(r"오늘"), "오늘", "today"),
    (re.compile(r"어제"), "어제부터", "yesterday"),
    (re.compile(r"이번\s*주"), "이번 주", "this_week"),
    (re.compile(r"(지난|저번)\s*주|일주일|한\s*주"), "지난 7일", "7d"),
)
_STRIP = re.compile(
    r"(달라진|바뀐|변경된|변경\s*사항|변경\s*내역|뭐가\s*(바뀌|달라)\S*|업데이트\s*(된|사항)|새로\s*생긴|오늘|어제|이번\s*주|"
    r"(지난|저번)\s*주\S*|일주일|한\s*주|보다|대비|이후|부터|건|거|것|게|있어|있나|뭐야|뭐|알려\s*줘|보여\s*줘|"
    r"막힌|병목|해소|풀어|해결|좀|해\s*줘|해줘|주세요|이\s*스레드|여기|여기서|에서)")


@dataclass
class FollowUp:
    kind: str                                   # changes · decisions · resolve
    codes: list[str] = field(default_factory=list)
    terms: list[str] = field(default_factory=list)
    window: str = "7d"                          # changes: today · yesterday · this_week · 7d
    window_label: str = "지난 7일"

    def intent(self) -> pl.Intent:
        """대상 과제 찾기는 03 의 resolve 를 그대로 쓴다(볼 수 있는 과제만, 코드 → 이름 → 직전 → 스레드)."""
        return pl.Intent("project", codes=list(self.codes), terms=list(self.terms), strong=True)


def classify(text: str) -> Optional[FollowUp]:
    t = pl._clean(text)
    if not t or "\n" in t or len(t) > MAX_LEN or OTHER_WORK.search(t):
        return None
    if DECISIONS.search(t):
        return FollowUp("decisions")
    kind = "resolve" if RESOLVE.search(t) else "changes" if CHANGES.search(t) else ""
    if not kind:
        return None
    codes = [f"{a.upper()}-{b}-{c}" for a, b, c in pl.CODE.findall(t)]
    terms = pl._terms(_STRIP.sub(" ", t))
    out = FollowUp(kind, codes=codes, terms=terms)
    if kind == "changes":
        for rx, label, key in _WINDOWS:
            if rx.search(t):
                out.window, out.window_label = key, label
                break
    return out


def since_of(window: str, now: Optional[datetime] = None) -> datetime:
    now = (now or datetime.now(KST)).astimezone(KST)
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if window == "today":
        return day
    if window == "yesterday":
        return day - timedelta(days=1)
    if window == "this_week":
        return day - timedelta(days=day.weekday())
    return now - timedelta(days=7)


# ---------------------------------------------------------------- 읽기 (권한은 부르는 쪽이 이미 확인)
def changes_since(engine: Any, project_id: str, viewer: Any, since: datetime) -> dict[str, Any]:
    """그 사람이 볼 수 있는 변경 이력에서 since 뒤의 것. 이력이 그 시점보다 늦게 시작했으면 비교 불가로 본다."""
    allowed = [k for k, v in (getattr(viewer.ctx, "permissions", {}) or {}).items() if v]
    started = engine.changes.started_at()
    rows, _ = engine.changes.list(project_id=project_id, limit=60, allowed=allowed)
    cut = since.astimezone(KST).isoformat()
    picked = [r for r in rows if _kst(r.get("at", "")) >= cut]
    comparable = bool(started) and _kst(started) <= cut
    return {"items": picked, "count": len(picked), "comparable": comparable, "since": cut}


def _kst(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).astimezone(KST).isoformat()
    except (TypeError, ValueError):
        return ""


def _clock(iso: str) -> str:
    try:
        d = datetime.fromisoformat(iso).astimezone(KST)
    except (TypeError, ValueError):
        return ""
    return f"{d.month}/{d.day} {d:%H:%M}"


def _esc(text: Any) -> str:
    return str(text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def changes_text(name: str, res: dict[str, Any], label: str, link: str = "") -> str:
    head = f"*{_esc(name)}*　{label} 변경 {res['count']}건"
    if not res["comparable"]:
        head += "\n변경 이력이 그 시점 뒤에 시작되어 그 이전과는 비교할 수 없습니다. 아래는 기록이 있는 변경만입니다."
    lines = [head]
    for r in res["items"][:CHANGE_LIMIT]:
        who = (r.get("actor") or {}).get("name") or ("AI" if r.get("by_ai") else "")
        what = " · ".join(x for x in (r.get("label"), r.get("title")) if x)
        lines.append(f"• {_clock(r.get('at', ''))} #{r['id']} {_esc(what)} {_esc(r.get('verb', ''))}"
                     + (f" · {_esc(who)}" if who else ""))
    if res["count"] > CHANGE_LIMIT:
        lines.append(f"외 {res['count'] - CHANGE_LIMIT}건은 대시보드 변경 이력에서 볼 수 있습니다.")
    if not res["count"]:
        lines.append("이 기간에 기록된 변경이 없습니다.")
    if link:
        lines.append(f"<{link}|대시보드에서 열기>")
    return "\n".join(lines)

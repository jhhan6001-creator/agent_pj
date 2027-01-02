"""v0.85 병목·지연 사유 보고 (명세서 v0.85 3장).

타 부서 협조(기구설계 도면 지연), 외주업체 회신, 부품·시편 수급, 내부 기술 이슈, 의사결정 대기를
project_bottlenecks 표에 기록하고, 지연 경과일(D+N) · 해소 예정일 초과 여부를 계산한다.

- BottleneckStore             : CRUD + 목록(D+N 큰 순) + 카테고리별 요약
- parse_bottleneck_report()   : Slack 자연어 보고 → category · counterparty · expected_resolve_date (LLM 없이 규칙 기반)
- parse_korean_date()         : '다음 주 화요일', '12/20', '12월 20일', 'D-3', '3일 뒤', '내일' → YYYY-MM-DD
"""
from __future__ import annotations

import re
import threading
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from .change_log import Entity, Field, Target, tracking
from .db_utils import connect as db_connect, retry_locked
from .db_v085_migration import migrate

CATEGORIES = ("cross_team", "vendor", "parts", "internal", "approval")
CATEGORY_LABELS = {"cross_team": "타 부서 협조", "vendor": "외주·업체 회신", "parts": "부품·시편 수급",
                   "internal": "내부 기술 이슈", "approval": "의사결정 대기"}
STATUSES = ("open", "escalated", "resolved")
STATUS_LABELS = {"open": "진행 중", "escalated": "팀장 개입 필요", "resolved": "해소됨"}
SOURCES = ("manual", "slack", "dashboard", "calendar")
OPEN_STATUSES = ("open", "escalated")
BOTTLENECK = Entity("bottleneck", "병목", "work", "project_bottlenecks", (
    Field("title", "제목"), Field("category", "구분", "choice", CATEGORY_LABELS), Field("counterparty", "상대"),
    Field("impact_summary", "영향", "long"), Field("owner_email", "담당자", "person"),
    Field("expected_resolve_date", "해소 예정일", "date"), Field("status", "상태", "choice", STATUS_LABELS, first="open"),
    Field("resolution_note", "해소 내용", "long"), Field("project_id", "과제", "project")))


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _to_date(value: str) -> Optional[date]:
    v = (value or "").strip()
    if not v:
        return None
    try:
        return date.fromisoformat(v[:10])
    except ValueError:
        return None


KST = timezone(timedelta(hours=9))


def _today() -> date:
    """오늘(서울). 서버 PC 의 시간대와 상관없이 다른 화면(데스크 · 계획 · 브리핑)과 같은 날을 쓴다."""
    return datetime.now(KST).date()


def _local_date(iso: str) -> Optional[date]:
    """저장된 UTC 시각 → 서울 날짜."""
    try:
        dt = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return _to_date(iso)
    if dt.tzinfo is not None:
        dt = dt.astimezone(KST)
    return dt.date()


# ================================================================ 자연어 날짜
_WEEKDAYS = {"월": 0, "화": 1, "수": 2, "목": 3, "금": 4, "토": 5, "일": 6}


def parse_korean_date(text: str, today: Optional[date] = None) -> str:
    """문장 안의 첫 날짜 표현 → 'YYYY-MM-DD' (없으면 '')."""
    t = text or ""
    today = today or _today()
    m = re.search(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})", t)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            return ""
    m = re.search(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일", t) or re.search(r"(?<![\d.])(\d{1,2})[/.](\d{1,2})(?![\d.])", t)
    if m:
        try:
            d = date(today.year, int(m.group(1)), int(m.group(2)))
        except ValueError:
            return ""
        if d < today - timedelta(days=60):  # 연말에 1월 날짜를 쓰면 내년
            d = date(today.year + 1, d.month, d.day)
        return d.isoformat()
    m = re.search(r"[dD]\s*-\s*(\d{1,3})", t)
    if m:
        return (today + timedelta(days=int(m.group(1)))).isoformat()
    m = re.search(r"(\d{1,3})\s*일\s*(?:뒤|후|정도|가량|이상)", t)
    if m:
        return (today + timedelta(days=int(m.group(1)))).isoformat()
    m = re.search(r"(\d{1,2})\s*주\s*(?:뒤|후|정도|가량|이상)", t)
    if m:
        return (today + timedelta(weeks=int(m.group(1)))).isoformat()
    m = re.search(r"(이번|다음|다다음|담)\s*주\s*([월화수목금토일])\s*요?일?", t)
    if m:
        weeks = {"이번": 0, "다음": 1, "담": 1, "다다음": 2}[m.group(1)]
        monday = today - timedelta(days=today.weekday()) + timedelta(weeks=weeks)
        return (monday + timedelta(days=_WEEKDAYS[m.group(2)])).isoformat()
    m = re.search(r"(이번|다음|다다음|담)\s*주", t)
    if m:  # '다음 주까지' → 그 주 금요일
        weeks = {"이번": 0, "다음": 1, "담": 1, "다다음": 2}[m.group(1)]
        monday = today - timedelta(days=today.weekday()) + timedelta(weeks=weeks)
        return (monday + timedelta(days=4)).isoformat()
    m = re.search(r"(?<![가-힣])([월화수목금])요일", t)
    if m:  # '금요일까지' → 다가오는 그 요일
        ahead = (_WEEKDAYS[m.group(1)] - today.weekday()) % 7 or 7
        return (today + timedelta(days=ahead)).isoformat()
    if "모레" in t:
        return (today + timedelta(days=2)).isoformat()
    if "내일" in t:
        return (today + timedelta(days=1)).isoformat()
    if "오늘" in t:
        return today.isoformat()
    if re.search(r"이번\s*달\s*(말|안|중)", t):
        nxt = date(today.year + (today.month == 12), today.month % 12 + 1, 1)
        return (nxt - timedelta(days=1)).isoformat()
    return ""


# ================================================================ 자연어 병목 보고 파서
_PREFIX = re.compile(r"^\s*(?:병목|지연|블로커|blocker)\s*(?:·\s*지연\s*)?(?:보고|등록)?\s*[:：]\s*", re.I)
_CATEGORY_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("approval", re.compile(r"결재|승인\s*대기|의사\s*결정|결정\s*대기|품의|컨펌|confirm", re.I)),
    ("parts", re.compile(r"부품|시편|자재|샘플|납기|수급|입고|발주|재고|소재|원자재|칩\s*수급|BOM", re.I)),
    ("vendor", re.compile(r"외주|업체|벤더|vendor|견적|협력사|공급사|제작사|회신|(?:[가-힣A-Za-z]+)(?:전자|산업|테크|정밀|화학)", re.I)),
    ("cross_team", re.compile(r"[가-힣A-Za-z]+(?:팀|부서|파트|본부|센터|랩)|타\s*부서|타팀|협조|도면|기구\s*설계|기구개발|디자인팀", re.I)),
    ("internal", re.compile(r"내부|불량|재현|버그|발열|노이즈|오류|원인\s*분석|기술\s*이슈|측정\s*실패", re.I)),
]
_COUNTERPARTY = [
    re.compile(r"((?:[A-Za-z0-9가-힣]{1,12})(?:개발팀|설계팀|팀|부서|파트|본부|센터|연구소|랩))"),
    re.compile(r"((?:[A-Za-z0-9가-힣]{1,12}|OO|○○)(?:전자|산업|테크|정밀|화학|코리아|주식회사|㈜))"),
    re.compile(r"((?:외주\s*)?[A-Za-z0-9]{2,12}\s*(?:업체|벤더))"),
]
_IMPACT = re.compile(r"(?:으로|로\s*인해|때문에|으로\s*인해|여파로)\s*(.+)$")


def parse_bottleneck_report(text: str, today: Optional[date] = None) -> dict[str, Any]:
    """'기구개발팀 도면 전달 지연으로 목업 조립이 다음 주 화요일까지 밀릴 예정' →
    {title, category, counterparty, impact_summary, expected_resolve_date}."""
    body = _PREFIX.sub("", (text or "").strip()).strip()
    body = re.sub(r"<@[A-Z0-9]+>", "", body).strip()
    category = next((c for c, pat in _CATEGORY_RULES if pat.search(body)), "internal")
    counterparty = ""
    for pat in _COUNTERPARTY:
        m = pat.search(body)
        if m:
            counterparty = m.group(1).strip()
            break
    if counterparty in ("타팀", "타 부서", "우리팀", "선행연구팀"):
        counterparty = ""
    expected = parse_korean_date(body, today)
    first = re.split(r"[\n.。]", body, maxsplit=1)[0].strip()
    impact = ""
    m = _IMPACT.search(first)
    if m:
        impact = m.group(1).strip()
        title = first[:m.start()].strip(" ,")
    else:
        title = first
    title = re.sub(r"\s+", " ", title).strip()[:80] or "병목·지연"
    if not re.search(r"지연|대기|늦|밀림|미정|부족|불가|중단|안\s*옴|오지\s*않", title):
        title = f"{title} 지연" if len(title) < 70 else title
    return {"title": title, "category": category, "counterparty": counterparty,
            "impact_summary": (impact or (body if body != first else ""))[:200],
            "expected_resolve_date": expected, "raw": body[:500]}


# ================================================================ 저장소
class BottleneckStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        migrate(self.db_path)
        self._lock = threading.RLock()
        self._conn = db_connect(self.db_path)

    def close(self) -> None:
        self._conn.close()

    def _rows(self, sql: str, args: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, tuple(args)).fetchall()]

    @retry_locked
    def _exec(self, sql: str, args: Any = (), change: Optional[Target] = None) -> int:
        """change: 앞뒤 값을 변경 이력에 남길 행 (같은 거래에 함께 적는다)."""
        with self._lock, self._conn, tracking(self._conn, change):
            return self._conn.execute(sql, args).rowcount

    @staticmethod
    def decorate(r: dict[str, Any], today: Optional[date] = None) -> dict[str, Any]:
        """D+N · 해소 예정일 초과 · 강조(앰버/레드) 표시값을 붙인다."""
        today = today or _today()
        start = _local_date(r.get("reported_at") or "") or today
        end = _local_date(r.get("resolved_at") or "") if r.get("status") == "resolved" else today
        days = max(0, ((end or today) - start).days)
        exp = _to_date(r.get("expected_resolve_date") or "")
        overdue = r.get("status") in OPEN_STATUSES and exp is not None and exp < today
        out = dict(r)
        out.update({
            "category_label": CATEGORY_LABELS.get(r.get("category", ""), r.get("category", "")),
            "status_label": STATUS_LABELS.get(r.get("status", ""), r.get("status", "")),
            "days_open": days, "d_label": f"D+{days}", "overdue": overdue,
            "days_to_resolve": (exp - today).days if exp else None,
            "alert": "red" if (r.get("status") == "escalated" or overdue) else (
                "amber" if r.get("status") in OPEN_STATUSES and (days >= 3 or (exp and (exp - today).days <= 1)) else ""),
            "reported_date": start.isoformat(),
        })
        return out

    def get(self, bid: str) -> Optional[dict[str, Any]]:
        rows = self._rows("SELECT * FROM project_bottlenecks WHERE id = ?", (bid,))
        return self.decorate(rows[0]) if rows else None

    def create(self, *, project_id: str, title: str, category: str = "cross_team", counterparty: str = "",
               impact_summary: str = "", owner_email: str = "", expected_resolve_date: str = "",
               milestone_id: Optional[str] = None, reported_by: str = "", source: str = "manual",
               reported_at: Optional[str] = None, status: str = "open") -> dict[str, Any]:
        title = (title or "").strip()
        if not title:
            raise ValueError("병목 제목이 필요합니다.")
        if category not in CATEGORIES:
            raise ValueError(f"category 는 {', '.join(CATEGORIES)} 중 하나입니다.")
        if status not in OPEN_STATUSES:
            status = "open"
        exp = _to_date(expected_resolve_date)
        if expected_resolve_date and exp is None:
            exp_s = parse_korean_date(expected_resolve_date)
        else:
            exp_s = exp.isoformat() if exp else ""
        rep = reported_at or now_iso()
        if len(rep) == 10:  # 날짜만 오면 그날 정오(현지)로
            rep = datetime.fromisoformat(rep + "T12:00:00").astimezone().astimezone(timezone.utc).isoformat()
        bid = f"bn_{uuid.uuid4().hex[:10]}"
        self._exec(
            "INSERT INTO project_bottlenecks(id, project_id, milestone_id, category, title, counterparty, impact_summary, "
            "owner_email, reported_by, source, reported_at, expected_resolve_date, status, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (bid, project_id or "", milestone_id or None, category, title[:200], (counterparty or "").strip()[:80],
             (impact_summary or "").strip()[:500], (owner_email or "").strip().lower(), reported_by or "",
             source if source in SOURCES else "manual", rep, exp_s, status, now_iso()), BOTTLENECK.at(bid))
        return self.get(bid)  # type: ignore[return-value]

    def update(self, bid: str, **fields: Any) -> Optional[dict[str, Any]]:
        cur = self.get(bid)
        if cur is None:
            return None
        allowed = {"title", "category", "counterparty", "impact_summary", "owner_email", "expected_resolve_date",
                   "milestone_id", "status", "resolution_note", "project_id"}
        sets: dict[str, Any] = {}
        for k, v in fields.items():
            if k not in allowed or v is None:
                continue
            if k == "category" and v not in CATEGORIES:
                raise ValueError(f"category 는 {', '.join(CATEGORIES)} 중 하나입니다.")
            if k == "status" and v not in STATUSES:
                raise ValueError(f"status 는 {', '.join(STATUSES)} 중 하나입니다.")
            if k == "expected_resolve_date" and v:
                d = _to_date(v)
                v = d.isoformat() if d else parse_korean_date(v)
            if k == "title" and not str(v).strip():
                raise ValueError("병목 제목이 필요합니다.")
            sets[k] = v
        if sets.get("status") == "resolved" and cur["status"] != "resolved":
            sets["resolved_at"] = now_iso()
        elif sets.get("status") in OPEN_STATUSES and cur["status"] == "resolved":
            sets["resolved_at"] = ""
        if not sets:
            return cur
        sets["updated_at"] = now_iso()
        cols = ", ".join(f"{k} = ?" for k in sets)
        self._exec(f"UPDATE project_bottlenecks SET {cols} WHERE id = ?", (*sets.values(), bid), BOTTLENECK.at(bid))
        return self.get(bid)

    def resolve(self, bid: str, note: str = "") -> Optional[dict[str, Any]]:
        return self.update(bid, status="resolved", resolution_note=(note or "").strip()[:500])

    def resolve_once(self, bid: str, note: str = "") -> tuple[Optional[dict[str, Any]], bool]:
        """5.0 단위 16: 열린 병목만 해소한다. (행, 이번에 해소했는가).
        웹 · 과제 스레드 · DM 에서 같은 병목을 동시에 눌러도 해소 전환 · 변경 이력 · 알림은 한 번이다. 이미 해소됐으면 그대로 돌려준다."""
        cur = self.get(bid)
        if cur is None:
            return None, False
        if cur["status"] == "resolved":
            return cur, False
        now = now_iso()
        n = self._exec("UPDATE project_bottlenecks SET status='resolved', resolution_note=?, resolved_at=?, updated_at=? "
                       "WHERE id=? AND status IN ('open','escalated')",
                       ((note or "").strip()[:500], now, now, bid), BOTTLENECK.at(bid))
        return self.get(bid), bool(n)

    def delete(self, bid: str) -> bool:
        return self._exec("DELETE FROM project_bottlenecks WHERE id = ?", (bid,), BOTTLENECK.at(bid)) > 0

    def list(self, *, project_id: str = "", statuses: Optional[Iterable[str]] = None,
             since: str = "", until: str = "", limit: int = 500) -> list[dict[str, Any]]:
        sql = "SELECT * FROM project_bottlenecks WHERE 1=1"
        args: list[Any] = []
        if project_id:
            sql += " AND project_id = ?"
            args.append(project_id)
        st = [s for s in (statuses or []) if s in STATUSES]
        if st:
            sql += f" AND status IN ({','.join('?' * len(st))})"
            args += st
        sql += " ORDER BY reported_at ASC LIMIT ?"
        args.append(limit)
        rows = [self.decorate(r) for r in self._rows(sql, args)]
        if since or until:  # 달력 구간과 겹치는 것만 (reported ~ max(expected, 오늘/해소일))
            s, u = _to_date(since), _to_date(until)
            out = []
            for r in rows:
                a = _to_date(r["reported_date"]) or _today()
                b = _span_end(r)
                if (s is None or b >= s) and (u is None or a <= u):
                    out.append(r)
            rows = out
        # 지연 경과일 큰 순 (팀장 개입 필요 → 예정일 초과 먼저)
        rows.sort(key=lambda r: (r["status"] == "resolved", r["alert"] != "red", -r["days_open"]))
        return rows

    def open_by_project(self) -> dict[str, list[dict[str, Any]]]:
        out: dict[str, list[dict[str, Any]]] = {}
        for r in self.list(statuses=OPEN_STATUSES):
            out.setdefault(r["project_id"], []).append(r)
        return out

    def summary(self, rows: Optional[list[dict[str, Any]]] = None) -> dict[str, Any]:
        rows = rows if rows is not None else self.list(statuses=OPEN_STATUSES)
        open_rows = [r for r in rows if r["status"] in OPEN_STATUSES]
        by_cat = {c: 0 for c in CATEGORIES}
        for r in open_rows:
            by_cat[r["category"]] = by_cat.get(r["category"], 0) + 1
        return {"open": len(open_rows), "escalated": sum(1 for r in open_rows if r["status"] == "escalated"),
                "overdue": sum(1 for r in open_rows if r["overdue"]),
                "alert": sum(1 for r in open_rows if r["alert"] == "red"),
                "by_category": [{"category": c, "label": CATEGORY_LABELS[c], "count": by_cat[c]} for c in CATEGORIES],
                "max_days": max((r["days_open"] for r in open_rows), default=0)}


def _span_end(r: dict[str, Any]) -> date:
    """달력에 칠할 병목 구간의 마지막 날 (해소됐으면 해소일, 아니면 max(예정일, 오늘))."""
    today = _today()
    if r.get("status") == "resolved":
        return _local_date(r.get("resolved_at") or "") or today
    exp = _to_date(r.get("expected_resolve_date") or "")
    return max(exp, today) if exp else today


def inline_tag(rows: list[dict[str, Any]]) -> str:
    """과제 목록 인라인 태그: '병목 1건 (기구설계 지연 D+4)'."""
    if not rows:
        return ""
    top = rows[0]
    short = re.sub(r"\s*(전달|회신|입고)?\s*(지연|대기)$", "", top.get("title", "")).strip()[:14]
    short = short or top.get("counterparty") or top.get("category_label") or "병목"
    return f"병목 {len(rows)}건 ({short} 지연 {top['d_label']})"

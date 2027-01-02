"""Engine 4.19.0 · 개인 비서 일정: 가용 시간 · 개인 카드 · 제안 숨김 · 일정 저장과 취소 (PA-01, ADR 072).

전 분야 통합 상세실행계획안 09장 2 ~ 6절 가운데 일정 부분만 구현한다. 장비 예약은 이번 범위에서 뺐다(2027-01-02 결정).

- 가용 시간: 근무 시간(개인 카드) − 휴일 − 팀 일정표의 휴무 · 반차 · 출장 · 시각 있는 회의 − AX 에 저장한 일정.
  다른 사람은 빈 시간과 「비어 있지 않음」만 쓰고 제목을 보이지 않는다. 읽을 수 없는 사람은 「확인 전」으로 둔다.
- 후보: 모두의 빈 시간이 겹치는 구간마다 가장 이른 자리 하나. 준비 시간은 시작 앞에 모두가 비어 있어야 한다.
  개인화가 켜져 있으면 선호 시간대 → 집중 시간과 겹치지 않음 → 이른 순, 꺼져 있으면 이른 순.
- 숨김: [이번만 닫기] 같은 근거가 바뀔 때까지 · [내일 다시] 지정 시각까지 · [이 종류 숨기기] 해제할 때까지.
  서버에 사람별로 남기므로 웹 · Slack 어디서 받은 제안이든 같은 기한이 적용된다.
- 습관: 최근 저장한 일정의 시간대가 한쪽으로 모이면 제안만 한다. 받아들인 뒤에만 선호로 저장한다.
- 일정: 저장 직전에 빈 시간을 다시 조회하고, 같은 확인 번호(idem_key) · 같은 내용은 새로 만들지 않는다.
  변경 · 취소는 원래 일정 번호로 한다. 반복 일정은 이번만 · 이후 회차 · 전체를 고르고, 따로 바꾼 회차(예외)는 그대로 둔다.
  취소한 일정은 지우지 않고 기록으로 남긴다. 참석자에게 메일 · Slack 으로 보내는 초대는 이번 범위 밖이다.

규칙 경로만 쓰므로 모델 호출이 없다.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import threading
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from .db_utils import connect as db_connect, retry_locked

KST = timezone(timedelta(hours=9))
WEEKDAYS = "월화수목금토일"
HOLIDAY_FILE = Path(__file__).resolve().parents[1] / "config/holidays_kr.yaml"

DEFAULT_PREFS: dict[str, Any] = {
    "work": [["09:00", "12:00"], ["13:00", "18:00"]],   # 근무 시간(점심 제외)
    "workdays": [0, 1, 2, 3, 4],                        # 월 ~ 금
    "focus": [],                                        # 집중 시간 [[요일(-1=매일), "HH:MM", "HH:MM"]]
    "prefer": [],                                       # 먼저 볼 시간대 [["HH:MM", "HH:MM"]]
    "quiet": [],                                        # 조용한 시간 ["HH:MM", "HH:MM"] (알림만, 일정 계산에는 쓰지 않음)
    "personal": True,                                   # 개인화 켜짐
}
PREF_FIELDS = frozenset(DEFAULT_PREFS)
PARTS = {"오전": ("09:00", "12:00"), "점심": ("12:00", "13:00"), "오후": ("13:00", "18:00"), "저녁": ("18:00", "21:00")}
MEETING_GUESS_MIN = 60           # 팀 일정표의 회의는 시작 시각만 있어 60분으로 본다
MAX_DURATION_MIN = 8 * 60
MAX_PREP_MIN = 120
MAX_REPEAT = 12
MAX_ATTENDEES = 20
HIDE_MODES = {"once": "이번만 닫기", "until": "내일 다시", "kind": "이 종류 숨기기"}
SCOPES = {"this": "이번만", "following": "이후 회차", "all": "전체"}
HABIT_MIN_EVENTS = 4             # 최근 일정이 이만큼 있어야 습관을 제안한다
HABIT_SHARE = 0.75               # 그중 이 비율이 같은 두 시간 띠에 있으면


class ScheduleConflict(Exception):
    """저장 직전 다시 본 빈 시간이 바뀌었다. alternatives 는 같은 날의 다른 후보."""

    def __init__(self, message: str, *, conflicts: list[dict[str, Any]], alternatives: list[dict[str, Any]]):
        super().__init__(message)
        self.conflicts = conflicts
        self.alternatives = alternatives


# ================================================================ 시각 · 구간
def hm(text: str) -> int:
    """'14:30' → 870 (하루의 분)."""
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", str(text or ""))
    if not m or int(m[1]) > 24 or int(m[2]) > 59 or (int(m[1]) == 24 and int(m[2])):
        raise ValueError(f"시각은 HH:MM 으로 적어 주세요: {text!r}")
    return int(m[1]) * 60 + int(m[2])


def clock(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def day_label(d: date) -> str:
    return f"{d.year}년 {d.month}월 {d.day}일 ({WEEKDAYS[d.weekday()]})"


def slot_label(d: date, s: int, e: int) -> str:
    return f"{day_label(d)} {clock(s)}~{clock(e)} 한국시간"


def subtract(free: list[tuple[int, int]], busy: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    out = list(free)
    for bs, be in busy:
        nxt = []
        for fs, fe in out:
            if be <= fs or bs >= fe:
                nxt.append((fs, fe))
                continue
            if bs > fs:
                nxt.append((fs, bs))
            if be < fe:
                nxt.append((be, fe))
        out = nxt
    return [(s, e) for s, e in out if e > s]


def intersect(a: list[tuple[int, int]], b: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out = []
    for s1, e1 in a:
        for s2, e2 in b:
            s, e = max(s1, s2), min(e1, e2)
            if e > s:
                out.append((s, e))
    return sorted(out)


def load_holidays() -> set[str]:
    try:
        return set(json.loads(HOLIDAY_FILE.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return set()


# ================================================================ 요청 문장 읽기
_WD = {ch: i for i, ch in enumerate(WEEKDAYS)}


def read_when(text: str, today: date) -> dict[str, Any]:
    """「다음 목요일 오후, … 30분 보자」 → 날짜 후보 · 시간 띠 · 길이.

    「다음 목요일」처럼 이번 주와 다음 주로 모두 읽히면 date 를 비우고 choices 에 둘을 둔다(한 번 묻는다).
    날짜 · 길이를 못 찾으면 비워 둔다. 짐작해서 채우지 않는다.
    """
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    out: dict[str, Any] = {"date": "", "choices": [], "part": "", "window": [], "duration_min": 0, "label": "", "ask": ""}
    m = re.search(r"(\d+(?:\.\d+)?)\s*시간(?!대)", s)
    mm = re.search(r"(\d+)\s*분", s)
    if m or mm or re.search(r"한\s*시간", s):
        mins = (float(m[1]) * 60 if m else (60 if re.search(r"한\s*시간", s) else 0)) + (int(mm[1]) if mm else 0)
        out["duration_min"] = int(mins)
    for part, (a, b) in PARTS.items():
        if part in s:
            out["part"], out["window"] = part, [a, b]
            break
    monday = today - timedelta(days=today.weekday())
    picked: list[date] = []
    if (d := re.search(r"(20\d\d)[-./](\d{1,2})[-./](\d{1,2})", s)):
        picked = [date(int(d[1]), int(d[2]), int(d[3]))]
    elif (d := re.search(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일", s)) or (d := re.search(r"(?<!\d)(\d{1,2})/(\d{1,2})(?!\d)", s)):
        y = today.year if (int(d[1]), int(d[2])) >= (today.month, today.day) else today.year + 1
        picked = [date(y, int(d[1]), int(d[2]))]
    elif "모레" in s:
        picked = [today + timedelta(days=2)]
    elif "내일" in s:
        picked = [today + timedelta(days=1)]
    elif "오늘" in s:
        picked = [today]
    elif (w := re.search(r"(이번\s*주|다음\s*주|담주|다다음\s*주|다음)?\s*([월화수목금토일])요일", s)):
        wd, which = _WD[w[2]], re.sub(r"\s", "", w[1] or "")
        this_week = monday + timedelta(days=wd)
        if which == "이번주":
            picked = [this_week]
        elif which in ("다음주", "담주"):
            picked = [this_week + timedelta(days=7)]
        elif which == "다다음주":
            picked = [this_week + timedelta(days=14)]
        elif which == "다음":
            # 이번 주의 그 요일이 아직 오지 않았으면 이번 주 · 다음 주 둘 다로 읽힌다 → 한 번 묻는다
            picked = [this_week, this_week + timedelta(days=7)] if this_week > today else [this_week + timedelta(days=7)]
        else:
            picked = [this_week if this_week > today else this_week + timedelta(days=7)]
    if len(picked) == 1:
        out["date"] = picked[0].isoformat()
        out["label"] = day_label(picked[0]) + (f" {out['part']}" if out["part"] else "") + " · 한국시간"
    elif len(picked) > 1:
        out["choices"] = [{"date": p.isoformat(), "label": day_label(p)} for p in picked]
        out["ask"] = " 또는 ".join(day_label(p) for p in picked) + " 중 어느 날인가요?"
    return out


# ================================================================ 한 사람의 하루
def busy_from_sheet(entries: Iterable[dict[str, Any]], name: str) -> list[dict[str, Any]]:
    """팀 일정표(읽기 전용 원본)에서 이 사람의 그날 막힌 시간. 이름이 적힌 줄만 본다."""
    out = []
    for e in entries:
        names = e.get("names") or []
        if not name or name not in names:
            continue
        text = f"{e.get('title', '')} {e.get('raw', '')}"
        kind = e.get("kind")
        if kind == "leave":
            if "반차" in text and "오전" in text:
                out.append({"start": 0, "end": 13 * 60, "kind": "leave", "why": "오전 반차(팀 일정표)"})
            elif "반차" in text and "오후" in text:
                out.append({"start": 13 * 60, "end": 24 * 60, "kind": "leave", "why": "오후 반차(팀 일정표)"})
            else:
                out.append({"start": 0, "end": 24 * 60, "kind": "leave", "why": "휴무(팀 일정표)"})
        elif kind == "trip":
            out.append({"start": 0, "end": 24 * 60, "kind": "trip", "why": "출장 · 외근(팀 일정표)"})
        elif kind == "meeting" and e.get("at_time"):
            s = hm(e["at_time"])
            out.append({"start": s, "end": min(24 * 60, s + MEETING_GUESS_MIN), "kind": "meeting",
                        "why": f"회의(팀 일정표, 길이 미상이라 {MEETING_GUESS_MIN}분으로 봄)"})
    return out


def focus_on(prefs: dict[str, Any], d: date) -> list[tuple[int, int]]:
    out = []
    for wd, a, b in prefs.get("focus") or []:
        if int(wd) in (-1, d.weekday()):
            out.append((hm(a), hm(b)))
    return out


def person_day(d: date, prefs: dict[str, Any], busy: list[dict[str, Any]], holidays: set[str]) -> dict[str, Any]:
    """근무 시간 − 막힌 시간 → 빈 구간. 휴일 · 근무하지 않는 요일은 빈 시간이 없다."""
    if d.weekday() not in (prefs.get("workdays") or []) or d.isoformat() in holidays:
        return {"free": [], "off": "휴일" if d.isoformat() in holidays else "근무일 아님", "busy": busy}
    work = [(hm(a), hm(b)) for a, b in prefs.get("work") or []]
    return {"free": subtract(work, [(b["start"], b["end"]) for b in busy]), "off": "", "busy": busy}


# ================================================================ 공통 후보
def find_slots(d: date, people: list[dict[str, Any]], *, window: tuple[int, int], duration: int, prep: int = 0,
               prefer: Iterable[tuple[int, int]] = (), personal: bool = True, limit: int = 4) -> dict[str, Any]:
    """people: [{email, name, me, known, free, focus, off}] → 후보와 빠진 시간의 이유.

    후보는 겹친 구간마다 가장 이른 자리 하나다(10분 단위로 올림). 준비 시간은 시작 앞이 모두 비어 있어야 한다.
    """
    if duration <= 0 or duration > MAX_DURATION_MIN:
        raise ValueError("회의 길이는 1분 ~ 8시간으로 적어 주세요.")
    if prep < 0 or prep > MAX_PREP_MIN:
        raise ValueError("준비 시간은 0 ~ 120분으로 적어 주세요.")
    ws, we = window
    known = [p for p in people if p["known"]]
    common = [(ws, we)]
    for p in known:
        common = intersect(common, p["free"])
    cands, short = [], []
    for s, e in common:
        t = -(-(s + prep) // 10) * 10
        if t + duration <= e:
            cands.append((t, t + duration))
        else:
            short.append({"start": clock(s), "end": clock(e),
                          "why": f"{e - s}분이라 준비 {prep}분과 회의 {duration}분이 들어가지 않음" if prep else f"{e - s}분이라 회의 {duration}분이 들어가지 않음"})
    prefer = list(prefer)
    rows = []
    for s, e in cands:
        focus_who = [p["name"] for p in known if any(fs < e and fe > s for fs, fe in p.get("focus") or [])]
        preferred = personal and any(ps <= s and e <= pe for ps, pe in prefer)
        notes = []
        if preferred:
            notes.append("내가 먼저 보기로 한 시간대")
        if focus_who:
            notes.append("집중 시간과 겹침: " + ", ".join(focus_who))
        unknown = [p["name"] for p in people if not p["known"]]
        if unknown:
            notes.append("확인 전: " + ", ".join(unknown))
        rows.append({"date": d.isoformat(), "start": clock(s), "end": clock(e), "label": slot_label(d, s, e),
                     "preferred": preferred, "focus": focus_who,
                     "why": " · ".join(notes) or f"{len(known)}명 모두 비어 있음", "_s": s})
    if personal:
        rows.sort(key=lambda r: (not r["preferred"], bool(r["focus"]), r["_s"]))
    else:
        rows.sort(key=lambda r: r["_s"])
    for r in rows:
        r.pop("_s")
    # 빠진 시간: 띠 안에서 누군가 비어 있지 않은 구간과 그 사람(이유는 본인 것만 글로)
    gaps: list[dict[str, Any]] = []
    cuts = sorted({ws, we, *(x for p in known for fs, fe in p["free"] for x in (fs, fe) if ws < x < we)})
    for s, e in subtract([(ws, we)], common):
        pts = [s, *(c for c in cuts if s < c < e), e]
        for a, b in zip(pts, pts[1:]):
            who = [p["name"] for p in known if not any(fs <= a and b <= fe for fs, fe in p["free"])]
            if gaps and gaps[-1]["_e"] == a and gaps[-1]["who"] == who:
                gaps[-1]["_e"] = b
                gaps[-1]["end"] = clock(b)
                continue
            gaps.append({"start": clock(a), "end": clock(b), "_e": b, "who": who,
                         "why": (", ".join(who) + " 비어 있지 않음") if who else "근무 시간 밖"})
    for g in gaps:
        g.pop("_e")
    return {"date": d.isoformat(), "day_label": day_label(d), "window": [clock(ws), clock(we)], "duration_min": duration,
            "prep_min": prep, "candidates": rows[:max(1, limit)], "short": short, "gaps": gaps,
            "unknown": [p["name"] for p in people if not p["known"]],
            "off": [{"name": p["name"], "why": p["off"]} for p in known if p.get("off")]}


def evidence_of(*parts: Any) -> str:
    """제안의 근거 지문. 제목 · 이유 글이 바뀌면 지문도 바뀐다([이번만 닫기] 해제 조건)."""
    return hashlib.sha1("\u241f".join(str(p or "") for p in parts).encode("utf-8")).hexdigest()[:16]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def tomorrow_morning(now: datetime) -> datetime:
    """[내일 다시] 기본 기한: 한국시간 다음 날 09:00."""
    k = now.astimezone(KST)
    return datetime.combine(k.date() + timedelta(days=1), time(9), KST)


# ================================================================ 저장
class AssistantStore:
    def __init__(self, db_path: Path):
        self._lock = threading.RLock()
        self._conn = db_connect(Path(db_path))
        with self._lock, self._conn:
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS pa_prefs (
                    email TEXT PRIMARY KEY, prefs_json TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS pa_hides (
                    id TEXT PRIMARY KEY, email TEXT NOT NULL, mode TEXT NOT NULL,
                    suggestion_key TEXT NOT NULL DEFAULT '', suggestion_type TEXT NOT NULL DEFAULT '',
                    evidence TEXT NOT NULL DEFAULT '', until_at TEXT NOT NULL DEFAULT '', label TEXT NOT NULL DEFAULT '',
                    via TEXT NOT NULL DEFAULT 'web', created_at TEXT NOT NULL, released_at TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS idx_pa_hides_user ON pa_hides(email, released_at);
                CREATE TABLE IF NOT EXISTS pa_offers (
                    email TEXT NOT NULL, offer_key TEXT NOT NULL, text TEXT NOT NULL, band_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'offered', created_at TEXT NOT NULL, answered_at TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (email, offer_key)
                );
                CREATE TABLE IF NOT EXISTS pa_events (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL, project_id TEXT NOT NULL DEFAULT '',
                    day TEXT NOT NULL, start_min INTEGER NOT NULL, end_min INTEGER NOT NULL,
                    attendees_json TEXT NOT NULL DEFAULT '[]', place TEXT NOT NULL DEFAULT '', agenda TEXT NOT NULL DEFAULT '',
                    alarm_min INTEGER NOT NULL DEFAULT 10, status TEXT NOT NULL DEFAULT 'confirmed',
                    series_id TEXT NOT NULL DEFAULT '', seq INTEGER NOT NULL DEFAULT 0, exception INTEGER NOT NULL DEFAULT 0,
                    idem_key TEXT NOT NULL DEFAULT '', fingerprint TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, cancelled_at TEXT NOT NULL DEFAULT '',
                    cancelled_by TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS idx_pa_events_day ON pa_events(day, status);
                CREATE INDEX IF NOT EXISTS idx_pa_events_series ON pa_events(series_id, seq);
                CREATE UNIQUE INDEX IF NOT EXISTS idx_pa_events_idem ON pa_events(owner, idem_key, seq) WHERE idem_key <> '';
            """)

    def close(self) -> None:
        self._conn.close()

    def _rows(self, sql: str, args: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, tuple(args)).fetchall()]

    @retry_locked
    def _exec(self, sql: str, args: Iterable[Any] = ()) -> int:
        with self._lock, self._conn:
            return self._conn.execute(sql, tuple(args)).rowcount

    @staticmethod
    def _em(email: str) -> str:
        em = (email or "").strip().lower()
        if not em:
            raise ValueError("사용자를 확인할 수 없습니다.")
        return em

    # ------------------------------------------------------------ 개인 카드
    def prefs(self, email: str) -> dict[str, Any]:
        row = self._rows("SELECT prefs_json, updated_at FROM pa_prefs WHERE email=?", (self._em(email),))
        saved = json.loads(row[0]["prefs_json"]) if row else {}
        return {**json.loads(json.dumps(DEFAULT_PREFS)), **saved, "_saved": sorted(saved), "_updated_at": row[0]["updated_at"] if row else ""}

    @staticmethod
    def clean_prefs(patch: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in (patch or {}).items():
            if k not in PREF_FIELDS:
                raise ValueError(f"개인 카드에 없는 칸입니다: {k}")
            if k == "personal":
                out[k] = bool(v)
            elif k == "workdays":
                days = sorted({int(x) for x in v})
                if any(x < 0 or x > 6 for x in days):
                    raise ValueError("요일은 0(월) ~ 6(일)입니다.")
                out[k] = days
            elif k in ("work", "prefer"):
                spans = [[clock(hm(a)), clock(hm(b))] for a, b in v][:6]
                if any(hm(a) >= hm(b) for a, b in spans):
                    raise ValueError("시간대는 시작이 끝보다 앞서야 합니다.")
                if k == "work" and not spans:
                    raise ValueError("근무 시간을 하나 이상 남겨 주세요.")
                out[k] = spans
            elif k == "focus":
                rows = []
                for wd, a, b in list(v)[:10]:
                    if int(wd) < -1 or int(wd) > 6 or hm(a) >= hm(b):
                        raise ValueError("집중 시간은 요일(-1 은 매일)과 시작 < 끝으로 적어 주세요.")
                    rows.append([int(wd), clock(hm(a)), clock(hm(b))])
                out[k] = rows
            elif k == "quiet":
                out[k] = [clock(hm(v[0])), clock(hm(v[1]))] if v else []
        return out

    def set_prefs(self, email: str, patch: dict[str, Any]) -> dict[str, Any]:
        em = self._em(email)
        row = self._rows("SELECT prefs_json FROM pa_prefs WHERE email=?", (em,))
        saved = {**(json.loads(row[0]["prefs_json"]) if row else {}), **self.clean_prefs(patch)}
        self._exec("INSERT OR REPLACE INTO pa_prefs(email, prefs_json, updated_at) VALUES (?, ?, ?)",
                   (em, json.dumps(saved, ensure_ascii=False), now_iso()))
        return self.prefs(em)

    def reset_pref(self, email: str, field: str) -> dict[str, Any]:
        em = self._em(email)
        row = self._rows("SELECT prefs_json FROM pa_prefs WHERE email=?", (em,))
        saved = json.loads(row[0]["prefs_json"]) if row else {}
        saved.pop(field, None)
        self._exec("INSERT OR REPLACE INTO pa_prefs(email, prefs_json, updated_at) VALUES (?, ?, ?)",
                   (em, json.dumps(saved, ensure_ascii=False), now_iso()))
        return self.prefs(em)

    # ------------------------------------------------------------ 제안 숨김
    def hide(self, email: str, *, mode: str, key: str = "", stype: str = "", evidence: str = "", until: str = "",
             label: str = "", via: str = "web", now: Optional[datetime] = None) -> dict[str, Any]:
        em = self._em(email)
        now = now or datetime.now(timezone.utc)
        if mode not in HIDE_MODES:
            raise ValueError("숨김 방식은 이번만 닫기 · 내일 다시 · 이 종류 숨기기 중 하나입니다.")
        if mode in ("once", "until") and not key:
            raise ValueError("닫을 제안을 알 수 없습니다.")
        if mode == "kind" and not stype:
            raise ValueError("숨길 제안 종류를 알 수 없습니다.")
        if mode == "once" and not evidence:
            raise ValueError("이번만 닫기에는 제안의 근거 지문이 필요합니다.")
        if mode == "until":
            at = datetime.fromisoformat(until) if until else tomorrow_morning(now)
            if at.tzinfo is None:
                at = at.replace(tzinfo=KST)
            if at <= now:
                raise ValueError("다시 볼 때는 지금보다 뒤여야 합니다.")
            until = at.astimezone(timezone.utc).isoformat()
        else:
            until = ""
        # 같은 대상의 앞선 숨김은 새 숨김으로 바꾼다(한 제안에 하나)
        if mode == "kind":
            self._exec("UPDATE pa_hides SET released_at=? WHERE email=? AND mode='kind' AND suggestion_type=? AND released_at=''",
                       (now.isoformat(), em, stype[:60]))
        else:
            self._exec("UPDATE pa_hides SET released_at=? WHERE email=? AND mode IN ('once','until') AND suggestion_key=? AND released_at=''",
                       (now.isoformat(), em, key[:200]))
        hid = "hd_" + secrets.token_hex(6)
        self._exec("INSERT INTO pa_hides(id, email, mode, suggestion_key, suggestion_type, evidence, until_at, label, via, created_at)"
                   " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (hid, em, mode, key[:200] if mode != "kind" else "", stype[:60], evidence[:40] if mode == "once" else "",
                    until, (label or "")[:120], via if via in ("web", "slack", "mobile") else "web", now.isoformat()))
        return self._hide_out(self._rows("SELECT * FROM pa_hides WHERE id=?", (hid,))[0])

    @staticmethod
    def _hide_out(r: dict[str, Any]) -> dict[str, Any]:
        until = r["until_at"]
        if r["mode"] == "once":
            expires = "같은 제안의 근거가 바뀌면 다시 보입니다"
        elif r["mode"] == "until":
            expires = datetime.fromisoformat(until).astimezone(KST).strftime("%Y-%m-%d %H:%M 한국시간에 다시 보입니다")
        else:
            expires = "해제할 때까지 숨깁니다"
        return {"id": r["id"], "mode": r["mode"], "mode_label": HIDE_MODES[r["mode"]], "suggestion_key": r["suggestion_key"],
                "suggestion_type": r["suggestion_type"], "label": r["label"], "until": until, "via": r["via"],
                "created_at": r["created_at"], "expires": expires}

    def hidden(self, email: str, key: str, stype: str = "", evidence: str = "", *, now: Optional[datetime] = None) -> bool:
        """이 제안을 지금 보이지 않아야 하는가. 웹 · Slack · 휴대폰 모두 이 한 곳을 본다."""
        em = (email or "").strip().lower()
        if not em:
            return False
        now_s = (now or datetime.now(timezone.utc)).isoformat()
        for r in self._rows("SELECT mode, suggestion_key, suggestion_type, evidence, until_at FROM pa_hides "
                            "WHERE email=? AND released_at='' AND (suggestion_key=? OR (mode='kind' AND suggestion_type=?))",
                            (em, key or "\x00", stype or "\x00")):
            if r["mode"] == "kind":
                return True
            if r["mode"] == "until" and r["until_at"] > now_s:
                return True
            if r["mode"] == "once" and (not evidence or r["evidence"] == evidence):
                return True
        return False

    def hides(self, email: str, *, now: Optional[datetime] = None) -> list[dict[str, Any]]:
        """지금 효력이 있는 숨김. 기한이 지난 [내일 다시]는 목록에서 뺀다."""
        now_s = (now or datetime.now(timezone.utc)).isoformat()
        rows = self._rows("SELECT * FROM pa_hides WHERE email=? AND released_at='' ORDER BY created_at DESC", (self._em(email),))
        return [self._hide_out(r) for r in rows if r["mode"] != "until" or r["until_at"] > now_s]

    def release(self, email: str, hide_id: str) -> bool:
        return bool(self._exec("UPDATE pa_hides SET released_at=? WHERE id=? AND email=? AND released_at=''",
                               (now_iso(), hide_id, self._em(email))))

    # ------------------------------------------------------------ 습관 제안 (받아들인 뒤에만 선호)
    def habit_offer(self, email: str) -> Optional[dict[str, Any]]:
        em = self._em(email)
        rows = self._rows("SELECT start_min FROM pa_events WHERE owner=? AND status='confirmed' AND seq<=1 "
                          "ORDER BY created_at DESC LIMIT 8", (em,))
        if len(rows) < HABIT_MIN_EVENTS:
            return None
        bands: dict[int, int] = {}
        for r in rows:
            b = (r["start_min"] // 120) * 120
            bands[b] = bands.get(b, 0) + 1
        band, n = max(bands.items(), key=lambda kv: (kv[1], -kv[0]))
        if n / len(rows) < HABIT_SHARE:
            return None
        span = [clock(band), clock(min(band + 120, 24 * 60))]
        key = f"prefer:{span[0]}-{span[1]}"
        if span in (self.prefs(em).get("prefer") or []):
            return None
        old = self._rows("SELECT status FROM pa_offers WHERE email=? AND offer_key=?", (em, key))
        if old and old[0]["status"] != "offered":
            return None  # 이미 답했다(받아들임 · 거절). 같은 제안을 되풀이하지 않는다
        text = f"최근 {span[0]}~{span[1]}에 일정을 주로 잡았습니다. 앞으로 이 시간대를 먼저 볼까요?"
        if not old:
            self._exec("INSERT INTO pa_offers(email, offer_key, text, band_json, created_at) VALUES (?, ?, ?, ?, ?)",
                       (em, key, text, json.dumps(span), now_iso()))
        return {"key": key, "text": text, "span": span, "seen": f"최근 일정 {len(rows)}건 중 {n}건"}

    def answer_offer(self, email: str, key: str, accept: bool) -> dict[str, Any]:
        em = self._em(email)
        row = self._rows("SELECT * FROM pa_offers WHERE email=? AND offer_key=? AND status='offered'", (em, key))
        if not row:
            raise KeyError(key)
        self._exec("UPDATE pa_offers SET status=?, answered_at=? WHERE email=? AND offer_key=?",
                   ("accepted" if accept else "declined", now_iso(), em, key))
        if accept:
            span = json.loads(row[0]["band_json"])
            cur = self.prefs(em).get("prefer") or []
            self.set_prefs(em, {"prefer": [*cur, span]})
        return {"key": key, "accepted": accept, "prefs": self.prefs(em)}

    # ------------------------------------------------------------ 기억 보기 · 지우기
    def memory(self, email: str) -> list[dict[str, Any]]:
        """무엇을 기억했는지 / 어디에 쓰는지 / 언제 지워지는지."""
        em = self._em(email)
        p = self.prefs(em)
        out = []
        use = {"work": "빈 시간 계산", "workdays": "빈 시간 계산", "focus": "후보 순서(겹치면 뒤로)",
               "prefer": "후보 순서(먼저 보임)", "quiet": "알림", "personal": "개인화 켜기 · 끄기"}
        what = {"work": "근무 시간", "workdays": "근무 요일", "focus": "집중 시간", "prefer": "먼저 볼 시간대", "quiet": "조용한 시간",
                "personal": "개인화"}
        for k in p["_saved"]:
            out.append({"kind": "pref", "id": k, "what": f"{what[k]}: {json.dumps(p[k], ensure_ascii=False)}", "used_for": use[k],
                        "expires": "바꾸거나 지울 때까지", "source": "내가 정함"})
        for r in self._rows("SELECT * FROM pa_offers WHERE email=? AND status<>'offered'", (em,)):
            out.append({"kind": "offer", "id": r["offer_key"], "what": r["text"], "used_for": "같은 제안을 다시 묻지 않음",
                        "expires": "지우면 다시 물을 수 있음", "source": "받아들임" if r["status"] == "accepted" else "거절함"})
        for h in self.hides(em):
            out.append({"kind": "hide", "id": h["id"], "what": f"{h['mode_label']}: {h['label'] or h['suggestion_type'] or h['suggestion_key']}",
                        "used_for": "제안 거르기(웹 · Slack 같음)", "expires": h["expires"], "source": "내가 숨김"})
        return out

    def forget(self, email: str, kind: str, item_id: str) -> bool:
        em = self._em(email)
        if kind == "pref":
            if item_id not in PREF_FIELDS:
                raise KeyError(item_id)
            self.reset_pref(em, item_id)
            return True
        if kind == "offer":
            return bool(self._exec("DELETE FROM pa_offers WHERE email=? AND offer_key=?", (em, item_id)))
        if kind == "hide":
            return self.release(em, item_id)
        raise ValueError("지울 수 있는 기억은 개인 카드 · 습관 답 · 숨김입니다.")

    def forget_user(self, email: str) -> dict[str, int]:
        """개인 기억 삭제. 저장한 일정(공식 기록)은 지우지 않는다."""
        em = self._em(email)
        return {"pa_prefs": self._exec("DELETE FROM pa_prefs WHERE email=?", (em,)),
                "pa_offers": self._exec("DELETE FROM pa_offers WHERE email=?", (em,)),
                "pa_hides": self._exec("UPDATE pa_hides SET released_at=? WHERE email=? AND released_at=''", (now_iso(), em))}

    # ------------------------------------------------------------ 일정
    @staticmethod
    def _event_out(r: dict[str, Any]) -> dict[str, Any]:
        d = date.fromisoformat(r["day"])
        return {"id": r["id"], "owner": r["owner"], "title": r["title"], "project_id": r["project_id"], "date": r["day"],
                "start": clock(r["start_min"]), "end": clock(r["end_min"]), "label": slot_label(d, r["start_min"], r["end_min"]),
                "attendees": json.loads(r["attendees_json"]), "place": r["place"], "agenda": r["agenda"],
                "alarm_min": r["alarm_min"], "status": r["status"], "series_id": r["series_id"], "seq": r["seq"],
                "exception": bool(r["exception"]), "created_at": r["created_at"], "updated_at": r["updated_at"],
                "cancelled_at": r["cancelled_at"]}

    def event(self, event_id: str) -> Optional[dict[str, Any]]:
        rows = self._rows("SELECT * FROM pa_events WHERE id=?", (event_id,))
        return self._event_out(rows[0]) if rows else None

    def events_between(self, start: str, end: str, *, email: str = "", include_cancelled: bool = False) -> list[dict[str, Any]]:
        """[start, end) 날짜 안의 일정. email 을 주면 주인이거나 참석자인 것만."""
        rows = self._rows("SELECT * FROM pa_events WHERE day>=? AND day<? " + ("" if include_cancelled else "AND status='confirmed' ")
                          + "ORDER BY day, start_min", (start or "0000-00-00", end or "9999-99-99"))
        out = [self._event_out(r) for r in rows]
        if email:
            em = email.strip().lower()
            out = [e for e in out if e["owner"] == em or em in e["attendees"]]
        return out

    def busy_of(self, email: str, d: date, *, skip: Iterable[str] = ()) -> list[dict[str, Any]]:
        skip = set(skip)
        out = []
        for e in self.events_between(d.isoformat(), (d + timedelta(days=1)).isoformat(), email=email):
            if e["id"] in skip:
                continue
            out.append({"start": hm(e["start"]), "end": hm(e["end"]), "kind": "event", "why": e["title"], "event_id": e["id"],
                        "owner": e["owner"]})
        return out

    @staticmethod
    def clean_event(body: dict[str, Any], owner: str) -> dict[str, Any]:
        title = re.sub(r"\s+", " ", str(body.get("title") or "")).strip()[:120]
        if not title:
            raise ValueError("일정 제목을 적어 주세요.")
        d = date.fromisoformat(str(body.get("date") or ""))
        s, e = hm(body.get("start")), hm(body.get("end"))
        if e <= s or e - s > MAX_DURATION_MIN:
            raise ValueError("끝 시각이 시작보다 뒤여야 하고 8시간을 넘지 않아야 합니다.")
        people = sorted({str(x).strip().lower() for x in body.get("attendees") or [] if str(x).strip()} - {owner})
        if len(people) > MAX_ATTENDEES:
            raise ValueError(f"참석자는 {MAX_ATTENDEES}명까지입니다.")
        rep = body.get("repeat") or {}
        count = int(rep.get("count") or 1) if rep else 1
        if count < 1 or count > MAX_REPEAT:
            raise ValueError(f"반복은 1 ~ {MAX_REPEAT}회입니다.")
        skip = {str(x) for x in body.get("skip_dates") or []}
        alarm = int(body.get("alarm_min", 10))
        if alarm < 0 or alarm > 24 * 60:
            raise ValueError("알림은 0분 ~ 하루 전입니다.")
        return {"title": title, "date": d, "s": s, "e": e, "attendees": people, "project_id": str(body.get("project_id") or "")[:80],
                "place": str(body.get("place") or "")[:120], "agenda": str(body.get("agenda") or "")[:2000], "alarm_min": alarm,
                "count": count, "skip": skip, "idem_key": re.sub(r"[^A-Za-z0-9_-]", "", str(body.get("idem_key") or ""))[:64]}

    def create(self, owner: str, body: dict[str, Any], *, busy: Callable[[str, date, set[str]], list[dict[str, Any]]],
               suggest: Optional[Callable[[date], list[dict[str, Any]]]] = None) -> dict[str, Any]:
        """저장 직전 다시 조회하고 저장한다. 같은 확인 번호 · 같은 내용이면 있는 일정을 돌려준다(새로 만들지 않음).

        busy(email, day, skip_event_ids) 는 그 사람 그날의 막힌 시간(팀 일정표 + AX 일정)이다.
        """
        owner = self._em(owner)
        ev = self.clean_event(body, owner)
        with self._lock:
            if ev["idem_key"]:
                same = self._rows("SELECT * FROM pa_events WHERE owner=? AND idem_key=? ORDER BY seq", (owner, ev["idem_key"]))
                if same:
                    return {"created": False, "duplicate": "같은 확인으로 이미 저장했습니다.",
                            "events": [self._event_out(r) for r in same]}
            fp = evidence_of(owner, ev["title"], ev["date"], ev["s"], ev["e"], ",".join(ev["attendees"]), ev["count"])
            same = self._rows("SELECT * FROM pa_events WHERE owner=? AND fingerprint=? AND status='confirmed' ORDER BY seq", (owner, fp))
            if same:
                return {"created": False, "duplicate": "같은 제목 · 시각 · 참석자의 일정이 이미 있습니다.",
                        "events": [self._event_out(r) for r in same]}
            days = [ev["date"] + timedelta(days=7 * i) for i in range(ev["count"])]
            days = [d for d in days if d.isoformat() not in ev["skip"]]
            if not days:
                raise ValueError("저장할 회차가 없습니다.")
            conflicts = []
            for d in days:
                for who in [owner, *ev["attendees"]]:
                    for b in busy(who, d, set()):
                        if b["start"] < ev["e"] and b["end"] > ev["s"]:
                            conflicts.append({"date": d.isoformat(), "email": who,
                                              "why": b["why"] if who == owner else "비어 있지 않음"})
                            break
            if conflicts:
                first = date.fromisoformat(conflicts[0]["date"])
                raise ScheduleConflict("고른 사이에 빈 시간이 바뀌었습니다. 저장하지 않았습니다.", conflicts=conflicts,
                                       alternatives=suggest(first) if suggest else [])
            series = ("sr_" + secrets.token_hex(6)) if ev["count"] > 1 else ""
            now = now_iso()
            ids = []
            with self._conn:
                for i, d in enumerate(days, start=1):
                    eid = "pe_" + secrets.token_hex(6)
                    ids.append(eid)
                    self._conn.execute(
                        "INSERT INTO pa_events(id, owner, title, project_id, day, start_min, end_min, attendees_json, place, agenda,"
                        " alarm_min, series_id, seq, idem_key, fingerprint, created_at, updated_at) VALUES"
                        " (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (eid, owner, ev["title"], ev["project_id"], d.isoformat(), ev["s"], ev["e"],
                         json.dumps(ev["attendees"]), ev["place"], ev["agenda"], ev["alarm_min"], series, i if series else 0,
                         ev["idem_key"], fp, now, now))
        return {"created": True, "duplicate": "", "events": [self.event(i) for i in ids],
                "skipped": sorted(ev["skip"] & {(ev["date"] + timedelta(days=7 * i)).isoformat() for i in range(ev["count"])})}

    def _scope_rows(self, owner: str, event_id: str, scope: str) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
        """(고른 일정, 바꿀 회차, 건드리지 않은 예외 회차)."""
        if scope not in SCOPES:
            raise ValueError("범위는 이번만 · 이후 회차 · 전체 중 하나입니다.")
        rows = self._rows("SELECT * FROM pa_events WHERE id=?", (event_id,))
        if not rows:
            raise KeyError(event_id)
        me = rows[0]
        if me["owner"] != self._em(owner):
            raise PermissionError("일정을 만든 사람만 바꾸거나 취소할 수 있습니다.")
        if scope == "this" or not me["series_id"]:
            return me, [me], []
        sql = "SELECT * FROM pa_events WHERE series_id=? AND status='confirmed'" + (" AND seq>=?" if scope == "following" else "")
        args = (me["series_id"], me["seq"]) if scope == "following" else (me["series_id"],)
        rows = self._rows(sql + " ORDER BY seq", args)
        keep = [r for r in rows if r["exception"] and r["id"] != me["id"]]
        return me, [r for r in rows if r not in keep], keep

    def cancel(self, owner: str, event_id: str, scope: str = "this") -> dict[str, Any]:
        """원래 일정 번호로 취소한다. 기록은 남기고 상태만 바꾼다. 따로 바꾼 회차는 그대로 둔다."""
        me, rows, keep = self._scope_rows(owner, event_id, scope)
        if me["status"] == "cancelled":
            return {"cancelled": [], "already": True, "kept_exceptions": []}
        now = now_iso()
        done = []
        for r in rows:
            if self._exec("UPDATE pa_events SET status='cancelled', cancelled_at=?, cancelled_by=?, updated_at=? WHERE id=? AND status='confirmed'",
                          (now, me["owner"], now, r["id"], )):
                done.append(r["id"])
        return {"cancelled": [self.event(i) for i in done], "already": False,
                "kept_exceptions": [self._event_out(r) for r in keep]}

    def move(self, owner: str, event_id: str, body: dict[str, Any], scope: str,
             busy: Callable[[str, date, set[str]], list[dict[str, Any]]]) -> dict[str, Any]:
        """시각(과 이번만이면 날짜)을 바꾼다. 바꾸기 전에 빈 시간을 다시 본다. 이번만 바꾼 회차는 예외로 남는다."""
        me, rows, keep = self._scope_rows(owner, event_id, scope)
        if me["status"] != "confirmed":
            raise ValueError("취소한 일정은 바꿀 수 없습니다.")
        s, e = hm(body.get("start")), hm(body.get("end"))
        if e <= s or e - s > MAX_DURATION_MIN:
            raise ValueError("끝 시각이 시작보다 뒤여야 하고 8시간을 넘지 않아야 합니다.")
        new_day = str(body.get("date") or "")
        if new_day and scope != "this" and new_day != me["day"]:
            raise ValueError("날짜는 이번 회차만 옮길 수 있습니다. 여러 회차는 시각만 바꿉니다.")
        skip = {r["id"] for r in rows}
        conflicts = []
        for r in rows:
            d = date.fromisoformat(new_day if (new_day and r["id"] == me["id"]) else r["day"])
            for who in [r["owner"], *json.loads(r["attendees_json"])]:
                if any(b["start"] < e and b["end"] > s for b in busy(who, d, skip)):
                    conflicts.append({"date": d.isoformat(), "email": who, "why": "비어 있지 않음"})
                    break
        if conflicts:
            raise ScheduleConflict("옮길 시간에 비어 있지 않은 사람이 있습니다. 바꾸지 않았습니다.", conflicts=conflicts, alternatives=[])
        now = now_iso()
        for r in rows:
            day = new_day if (new_day and r["id"] == me["id"]) else r["day"]
            self._exec("UPDATE pa_events SET day=?, start_min=?, end_min=?, exception=?, updated_at=? WHERE id=?",
                       (day, s, e, 1 if (scope == "this" and r["series_id"]) else r["exception"], now, r["id"]))
        return {"moved": [self.event(r["id"]) for r in rows], "kept_exceptions": [self._event_out(r) for r in keep]}

"""Platform 4.41.0 · 연구소 일정 시트 읽기 전용 동기화 (ADR 053).

Google Sheet 「이지템 연구소」는 팀이 실제로 쓰는 일정 원천이다. AX 는 읽기 전용 서비스 계정으로 세 시트를 읽어
아침 브리핑의 재료로 쓴다. 시트를 고치는 기능은 두지 않는다.

  일정              주 단위 행, B~H 열 = 월~일. 칸 첫 줄은 날짜(「2026. 12. 28」), 다음 줄부터 일정.
                    「14:00 OEM 플랫폼 홈페이지 리뷰」(미팅), 「홍승희 조세희 임건혁 연차」(부재),
                    「중국 출장 (윤웅식)」(출장), 「신정」(행사 · 휴일). 일정이 없는 날은 날짜 값만 있다.
  선행연구팀 일정표  프로젝트명 · 업무항목 · 세부항목 · 시작일 · 종료일 · 완료확인 · 현재상태 · 비고.
                    프로젝트명 칸은 병합되어 첫 행에만 있다.
  주간 회의 내용     A 열 날짜(20261221), B 열 회의 이름, 다음 행 B 열에 결정 사항. 최신이 맨 위.

설정이 없거나(서비스 계정 키 · 시트 ID) 읽기에 실패하면 동기화를 건너뛰고 상태에 까닭을 남긴다. 이전 스냅샷은 지우지 않는다.
읽어 온 내용은 `sheet_entries` 표에 스냅샷으로 통째로 바꿔 넣는다(AX 일정 표와 섞지 않는다).
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time as _time
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Optional, Sequence

from .db_utils import connect as db_connect, retry_locked

log = logging.getLogger("rdax.sheet_sync")

SCHEDULE_SHEET = "일정"
PLAN_SHEET = "선행연구팀 일정표"
MEETING_SHEET = "주간 회의 내용"
RANGES = {SCHEDULE_SHEET: "A1:I600", PLAN_SHEET: "A1:H400", MEETING_SHEET: "A1:C120"}
SCOPE = "https://www.googleapis.com/auth/spreadsheets.readonly"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SHEETS_URL = "https://sheets.googleapis.com/v4/spreadsheets/{sid}/values:batchGet"

LEAVE_WORDS = ("오전반차", "오후반차", "오전 반차", "오후 반차", "반차", "연차", "휴가", "병가")
TRIP_WORDS = ("출장", "외근")
_DATE_RE = re.compile(r"(\d{4})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})")
_TIME_RE = re.compile(r"^(\d{1,2})\s*[:시]\s*(\d{2})?\s*(?:분)?\s*(.*)$")
_HANGUL_NAME = re.compile(r"^[가-힣]{2,4}$")
_STOP = {"오전", "오후", "전체", "연구소", "본사", "출장", "외근", "연차", "반차", "휴가", "중국", "미국", "일본", "독일",
         "고객", "고객사", "미팅", "회의", "교육", "대체", "건강검진"}


# ---------------------------------------------------------------------- 값 변환
def to_date(value: Any) -> Optional[date]:
    """시트 값 → 날짜. datetime · date · 일련번호(1899-12-30 기준) · 「2026. 12. 28」 · 20261221 을 받는다."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        n = int(value)
        if 19000101 <= n <= 21001231:
            try:
                return date(n // 10000, n // 100 % 100, n % 100)
            except ValueError:
                return None
        if 20000 < n < 80000:
            return date(1899, 12, 30) + timedelta(days=n)
        return None
    m = _DATE_RE.search(str(value))
    if m:
        try:
            return date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return None
    s = str(value).strip()
    if re.fullmatch(r"\d{8}(\.0)?", s):
        return to_date(int(float(s)))
    return None


def to_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().upper() in ("TRUE", "Y", "1", "완료", "O")


def cell(row: Sequence[Any], i: int) -> Any:
    return row[i] if i < len(row) else None


# ---------------------------------------------------------------------- 파싱
@dataclass
class SheetEntry:
    sheet: str
    kind: str                 # meeting · leave · trip · event · plan · decision
    entry_date: str           # YYYY-MM-DD (plan 은 종료일)
    title: str
    at_time: str = ""         # HH:MM
    names: list[str] = field(default_factory=list)
    start_date: str = ""      # plan 시작일
    done: bool = False
    state: str = ""           # plan 현재상태
    project: str = ""         # plan 프로젝트명 · decision 회의 이름
    raw: str = ""

    def row(self) -> dict[str, Any]:
        return asdict(self)


def split_names(text: str, known: Iterable[str] = ()) -> list[str]:
    """「한지호 김나윤 박순철 연차」 · 「(김회근, 한지호)」 · 「김주현,이원욱 반차」 에서 사람 이름만."""
    known = [k for k in known if k]
    found = [k for k in known if k in text]
    tokens = re.split(r"[\s,·/()\[\]]+", re.sub(r"\(.*?(건강검진|검진|예비군).*?\)", " ", text))
    for t in tokens:
        t = t.strip()
        for w in LEAVE_WORDS + TRIP_WORDS:
            t = t.replace(w.replace(" ", ""), "")
        if _HANGUL_NAME.match(t) and t not in _STOP and t not in found:
            found.append(t)
    return found


def classify_line(line: str, known: Iterable[str] = ()) -> tuple[str, str, str, list[str]]:
    """일정 한 줄 → (kind, at_time, title, names)."""
    s = re.sub(r"\s+", " ", line).strip()
    m = _TIME_RE.match(s)
    if m and m[3] and 0 <= int(m[1]) <= 23:
        hh, mm = int(m[1]), int(m[2] or 0)
        title = m[3].strip()
        # 미팅 괄호에는 장소 · 업체도 오므로(「(수원)」) 등록된 팀원 이름만 참석자로 본다
        names = [k for k in known if k and k in title]
        return "meeting", f"{hh:02d}:{mm:02d}", title, names
    compact = s.replace(" ", "")
    if any(w in s for w in TRIP_WORDS):  # 「해외 출장」 처럼 붙여 쓰면 휴가 낱말이 섞여 보일 수 있어 출장을 먼저 본다
        inner = re.findall(r"\(([^)]*)\)", s)
        names = split_names(" ".join(inner), known) or split_names(re.split("출장|외근", s)[0], known)
        return "trip", "", s, names
    if any(w.replace(" ", "") in compact for w in LEAVE_WORDS):
        return "leave", "", s, split_names(s, known)
    names = [k for k in known if k and k in s]
    return "event", "", s, names


def parse_schedule(rows: Iterable[Sequence[Any]], known: Iterable[str] = ()) -> list[SheetEntry]:
    known = list(known)
    out: list[SheetEntry] = []
    for row in rows:
        for col in range(1, 8):
            v = cell(row, col)
            if v is None or v == "" or not isinstance(v, str):
                continue  # 날짜 값만 있는 칸 = 일정 없음
            lines = [x for x in str(v).replace("\r", "").split("\n")]
            d = to_date(lines[0])
            if d is None:
                continue
            for line in lines[1:]:
                if not line.strip():
                    continue
                kind, at, title, names = classify_line(line, known)
                out.append(SheetEntry(SCHEDULE_SHEET, kind, d.isoformat(), title[:200], at_time=at, names=names,
                                      raw=line.strip()[:300]))
    return out


def parse_plan(rows: Iterable[Sequence[Any]]) -> list[SheetEntry]:
    out: list[SheetEntry] = []
    project = area = ""
    started = False
    for row in rows:
        if not started:
            started = str(cell(row, 0) or "").strip() == "프로젝트명"
            continue
        if cell(row, 0):
            project = re.sub(r"\s+", " ", str(cell(row, 0))).strip()
        if cell(row, 1):
            area = str(cell(row, 1)).strip()
        task = str(cell(row, 2) or "").strip()
        end = to_date(cell(row, 4))
        if not task or end is None:
            continue
        start = to_date(cell(row, 3))
        title = " · ".join(x for x in (area, task) if x)
        out.append(SheetEntry(PLAN_SHEET, "plan", end.isoformat(), title[:200], start_date=start.isoformat() if start else "",
                              done=to_bool(cell(row, 5)), state=str(cell(row, 6) or "").strip()[:40], project=project[:80],
                              raw=str(cell(row, 7) or "").strip()[:300]))
    return out


def parse_meetings(rows: Sequence[Sequence[Any]]) -> list[SheetEntry]:
    out: list[SheetEntry] = []
    rows = list(rows)
    for i, row in enumerate(rows):
        d = to_date(cell(row, 0))
        if d is None:
            continue
        name = str(cell(row, 1) or "").strip()
        body = ""
        if i + 1 < len(rows) and to_date(cell(rows[i + 1], 0)) is None:
            body = str(cell(rows[i + 1], 1) or "").strip()
        for line in [x.strip() for x in body.split("\n") if x.strip()] or [""]:
            out.append(SheetEntry(MEETING_SHEET, "decision", d.isoformat(), line[:300], project=name[:80]))
    return out


# ---------------------------------------------------------------------- Google 읽기
class SheetError(RuntimeError):
    pass


class GoogleSheetsReader:
    """서비스 계정 키(JSON)로 읽기 전용 토큰을 받아 values:batchGet 을 부른다. 새 의존성 없이 PyJWT + httpx."""

    def __init__(self, key_file: Path, sheet_id: str, *, timeout: float = 20.0):
        self.key_file = Path(key_file)
        self.sheet_id = sheet_id
        self.timeout = timeout
        self._token: tuple[str, float] = ("", 0.0)

    def _key(self) -> dict[str, Any]:
        try:
            data = json.loads(self.key_file.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise SheetError(f"서비스 계정 키를 읽지 못했습니다: {exc.__class__.__name__}") from exc
        if not data.get("client_email") or not data.get("private_key"):
            raise SheetError("서비스 계정 키에 client_email · private_key 가 없습니다.")
        return data

    async def token(self, client: Any) -> str:
        tok, exp = self._token
        if tok and exp - _time.time() > 120:
            return tok
        import jwt  # PyJWT[crypto]

        key = self._key()
        now = int(_time.time())
        assertion = jwt.encode({"iss": key["client_email"], "scope": SCOPE, "aud": key.get("token_uri") or TOKEN_URL,
                                "iat": now, "exp": now + 3600}, key["private_key"], algorithm="RS256")
        res = await client.post(key.get("token_uri") or TOKEN_URL, data={
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion})
        if res.status_code != 200:
            raise SheetError(f"Google 인증 실패 ({res.status_code})")
        body = res.json()
        self._token = (body["access_token"], now + int(body.get("expires_in", 3600)))
        return self._token[0]

    async def read(self) -> dict[str, list[list[Any]]]:
        import httpx

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            tok = await self.token(client)
            params = [("ranges", f"'{name}'!{rng}") for name, rng in RANGES.items()]
            params += [("valueRenderOption", "UNFORMATTED_VALUE"), ("dateTimeRenderOption", "SERIAL_NUMBER")]
            res = await client.get(SHEETS_URL.format(sid=self.sheet_id), params=params,
                                   headers={"Authorization": f"Bearer {tok}"})
            if res.status_code == 403:
                raise SheetError("시트 읽기 권한이 없습니다. 시트를 서비스 계정 이메일에 뷰어로 공유해 주세요.")
            if res.status_code != 200:
                raise SheetError(f"시트 읽기 실패 ({res.status_code})")
            out: dict[str, list[list[Any]]] = {}
            for vr in res.json().get("valueRanges") or []:
                name = vr.get("range", "").split("!")[0].strip("'")
                out[name] = vr.get("values") or []
            return out


# ---------------------------------------------------------------------- 저장 · 동기화
class SheetSchedule:
    def __init__(self, db_path: Path, *, key_file: str = "", sheet_id: str = "", reader: Any = None):
        self._lock = threading.RLock()
        self._conn = db_connect(Path(db_path))
        self.sheet_id = sheet_id
        self.reader = reader or (GoogleSheetsReader(Path(key_file), sheet_id) if key_file and sheet_id else None)
        with self._lock, self._conn:
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS sheet_entries (
                    sheet      TEXT NOT NULL,
                    kind       TEXT NOT NULL,
                    entry_date TEXT NOT NULL,
                    at_time    TEXT NOT NULL DEFAULT '',
                    title      TEXT NOT NULL,
                    names_json TEXT NOT NULL DEFAULT '[]',
                    start_date TEXT NOT NULL DEFAULT '',
                    done       INTEGER NOT NULL DEFAULT 0,
                    state      TEXT NOT NULL DEFAULT '',
                    project    TEXT NOT NULL DEFAULT '',
                    raw        TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS idx_sheet_entries_date ON sheet_entries(entry_date, kind);
                CREATE TABLE IF NOT EXISTS sheet_sync_state (
                    id         INTEGER PRIMARY KEY CHECK (id = 1),
                    last_try   TEXT NOT NULL DEFAULT '',
                    last_ok    TEXT NOT NULL DEFAULT '',
                    last_error TEXT NOT NULL DEFAULT '',
                    counts     TEXT NOT NULL DEFAULT '{}'
                );
                INSERT OR IGNORE INTO sheet_sync_state(id) VALUES (1);
            """)

    @property
    def configured(self) -> bool:
        return self.reader is not None

    def close(self) -> None:
        self._conn.close()

    def _rows(self, sql: str, args: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            rows = [dict(r) for r in self._conn.execute(sql, tuple(args)).fetchall()]
        for r in rows:
            r["names"] = json.loads(r.pop("names_json") or "[]")
            r["done"] = bool(r["done"])
        return rows

    def state(self) -> dict[str, Any]:
        with self._lock:
            row = dict(self._conn.execute("SELECT * FROM sheet_sync_state WHERE id=1").fetchone())
        row["counts"] = json.loads(row["counts"] or "{}")
        row["configured"] = self.configured
        return row

    @retry_locked
    def _set_state(self, **fields: Any) -> None:
        cols = ", ".join(f"{k}=?" for k in fields)
        with self._lock, self._conn:
            self._conn.execute(f"UPDATE sheet_sync_state SET {cols} WHERE id=1", tuple(fields.values()))

    @retry_locked
    def replace(self, entries: list[SheetEntry]) -> dict[str, int]:
        counts: dict[str, int] = {}
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM sheet_entries")
            self._conn.executemany(
                "INSERT INTO sheet_entries(sheet, kind, entry_date, at_time, title, names_json, start_date, done, state, "
                "project, raw) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [(e.sheet, e.kind, e.entry_date, e.at_time, e.title, json.dumps(e.names, ensure_ascii=False),
                  e.start_date, 1 if e.done else 0, e.state, e.project, e.raw) for e in entries])
        for e in entries:
            counts[e.kind] = counts.get(e.kind, 0) + 1
        return counts

    def ingest(self, values: dict[str, list[list[Any]]], known_names: Iterable[str] = ()) -> dict[str, int]:
        entries = (parse_schedule(values.get(SCHEDULE_SHEET) or [], known_names)
                   + parse_plan(values.get(PLAN_SHEET) or [])
                   + parse_meetings(values.get(MEETING_SHEET) or []))
        return self.replace(entries)

    async def sync(self, known_names: Iterable[str] = ()) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        self._set_state(last_try=now)
        if self.reader is None:
            self._set_state(last_error="일정 시트 미설정 (GOOGLE_SERVICE_ACCOUNT_FILE · LAB_SCHEDULE_SHEET_ID)")
            return {"ok": False, "skipped": True, "reason": "일정 시트 미설정"}
        try:
            values = await self.reader.read()
        except Exception as exc:  # noqa: BLE001  읽기 실패 시 이전 스냅샷을 그대로 둔다
            msg = str(exc) if isinstance(exc, SheetError) else f"시트 읽기 실패: {exc.__class__.__name__}"
            log.warning("일정 시트 동기화 실패: %s", msg)
            self._set_state(last_error=msg[:300])
            return {"ok": False, "skipped": False, "reason": msg}
        counts = self.ingest(values, known_names)
        self._set_state(last_ok=now, last_error="", counts=json.dumps(counts, ensure_ascii=False))
        return {"ok": True, "counts": counts}

    # ------------------------------------------------------------------ 조회
    def on(self, day: date, kinds: Iterable[str] = ("meeting", "leave", "trip", "event")) -> list[dict[str, Any]]:
        kinds = tuple(kinds)
        marks = ",".join("?" * len(kinds))
        return self._rows(f"SELECT * FROM sheet_entries WHERE sheet=? AND entry_date=? AND kind IN ({marks}) "
                          f"ORDER BY CASE WHEN at_time='' THEN 1 ELSE 0 END, at_time, rowid",
                          (SCHEDULE_SHEET, day.isoformat(), *kinds))

    def plan_due(self, start: date, end: date) -> list[dict[str, Any]]:
        """선행연구팀 일정표에서 종료일이 기간 안이고 완료되지 않은 항목."""
        return self._rows("SELECT * FROM sheet_entries WHERE kind='plan' AND done=0 AND entry_date BETWEEN ? AND ? "
                          "ORDER BY entry_date, rowid", (start.isoformat(), end.isoformat()))

    def plan_late(self, today: date) -> list[dict[str, Any]]:
        return self._rows("SELECT * FROM sheet_entries WHERE kind='plan' AND done=0 AND entry_date<? "
                          "ORDER BY entry_date, rowid", (today.isoformat(),))

    def decisions_since(self, since: date) -> list[dict[str, Any]]:
        return self._rows("SELECT * FROM sheet_entries WHERE kind='decision' AND entry_date>=? AND title<>'' "
                          "ORDER BY entry_date DESC, rowid", (since.isoformat(),))

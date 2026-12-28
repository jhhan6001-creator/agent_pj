"""Platform 4.42.0 · 주간업무보고 입력 수집 (ADR 054).

선행연구팀 주간업무보고는 사람별이 아니라 과제별(계획 / 실적 2단)이다. 팀장이 「보고 과제」와 담당자를 정해 두면,
목요일 15:00 에 담당자마다 Slack DM 으로 맡은 과제의 지난주 계획을 보여 주고 실적과 다음 주 계획을 받는다.
금요일 09:00 에 아직 내지 않은 사람에게 한 번 다시 알리고, 10:00 에 팀장에게 제출 현황을 보낸다.
과제별 PPT 초안(4.44.0, core/weekly_deck.py)은 이 입력을 그대로 쓴다.

  report_items    보고 과제: 이름 · 순서 · 담당자(이메일 목록) · 연결 AX 과제(선택) · 고객 꼬리표 · 사용 여부
  weekly_entries  (보고 주차 = 그 주 금요일, 과제, 작성자) 하나에 실적 · 다음 주 계획 한 벌. 고쳐 쓰면 덮어쓴다.

과제 이름과 입력 내용은 회사 자료다. 저장소 · 시험에는 합성 이름만 쓰고, 실제 과제는 운영 화면에서 등록한다.
"""
from __future__ import annotations

import json
import re
import threading
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from .db_utils import connect as db_connect, retry_locked

MAX_ITEMS = 30
MAX_TEXT = 2000


def report_week(d: date) -> date:
    """그 주의 보고일(금요일). 토 · 일은 다음 주 금요일로 본다."""
    if d.weekday() >= 5:
        d = d + timedelta(days=7 - d.weekday())
    return d + timedelta(days=4 - d.weekday())


def parse_item_lines(text: str) -> list[str]:
    """붙여 넣은 목록 → 과제 이름. 가장 덜 들여쓴 줄만 과제로 보고(세부 줄 제외), 번호 · 글머리표를 뗀다."""
    lines = [ln.rstrip().replace("\t", "    ") for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return []
    indent = lambda ln: len(ln) - len(ln.lstrip())  # noqa: E731
    top = min(indent(ln) for ln in lines)
    out: list[str] = []
    for ln in lines:
        if indent(ln) > top:
            continue
        title = re.sub(r"^\s*(?:\d+[.)]|[-•·*])\s*", "", ln).strip()
        if title and title not in out:
            out.append(title[:120])
    return out[:MAX_ITEMS]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class WeeklyReports:
    def __init__(self, db_path: Path):
        self._lock = threading.RLock()
        self._conn = db_connect(Path(db_path))
        with self._lock, self._conn:
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS report_items (
                    id          TEXT PRIMARY KEY,
                    title       TEXT NOT NULL,
                    sort_order  INTEGER NOT NULL DEFAULT 0,
                    owners_json TEXT NOT NULL DEFAULT '[]',
                    project_id  TEXT NOT NULL DEFAULT '',
                    tags        TEXT NOT NULL DEFAULT '',
                    active      INTEGER NOT NULL DEFAULT 1,
                    created_by  TEXT NOT NULL DEFAULT '',
                    created_at  TEXT NOT NULL,
                    updated_at  TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS weekly_entries (
                    week         TEXT NOT NULL,
                    item_id      TEXT NOT NULL,
                    email        TEXT NOT NULL,
                    result       TEXT NOT NULL DEFAULT '',
                    plan         TEXT NOT NULL DEFAULT '',
                    submitted_at TEXT NOT NULL,
                    via          TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (week, item_id, email)
                );
                CREATE INDEX IF NOT EXISTS idx_weekly_entries_person ON weekly_entries(email, week);
                CREATE TABLE IF NOT EXISTS weekly_locks (
                    week       TEXT PRIMARY KEY,
                    locked_by  TEXT NOT NULL DEFAULT '',
                    locked_at  TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS weekly_templates (
                    id            TEXT PRIMARY KEY,
                    filename      TEXT NOT NULL,
                    stored_path   TEXT NOT NULL,
                    sha256        TEXT NOT NULL,
                    analysis_json TEXT NOT NULL DEFAULT '{}',
                    uploaded_by   TEXT NOT NULL DEFAULT '',
                    uploaded_at   TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS weekly_drafts (
                    week          TEXT NOT NULL,
                    version       INTEGER NOT NULL,
                    stored_path   TEXT NOT NULL,
                    filename      TEXT NOT NULL,
                    template_id   TEXT NOT NULL DEFAULT '',
                    result_json   TEXT NOT NULL DEFAULT '{}',
                    created_by    TEXT NOT NULL DEFAULT '',
                    created_at    TEXT NOT NULL,
                    PRIMARY KEY (week, version)
                );
                CREATE TABLE IF NOT EXISTS weekly_asks (
                    week          TEXT NOT NULL,
                    email         TEXT NOT NULL,
                    slack_channel TEXT NOT NULL DEFAULT '',
                    slack_ts      TEXT NOT NULL DEFAULT '',
                    asked_at      TEXT NOT NULL,
                    reminded_at   TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (week, email)
                );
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

    # ------------------------------------------------------------------ 보고 과제
    @staticmethod
    def _item(row: dict[str, Any]) -> dict[str, Any]:
        row["owners"] = json.loads(row.pop("owners_json") or "[]")
        row["active"] = bool(row["active"])
        return row

    def items(self, *, include_inactive: bool = False) -> list[dict[str, Any]]:
        sql = "SELECT * FROM report_items" + ("" if include_inactive else " WHERE active=1")
        return [self._item(r) for r in self._rows(sql + " ORDER BY sort_order, created_at")]

    def get_item(self, item_id: str) -> Optional[dict[str, Any]]:
        rows = self._rows("SELECT * FROM report_items WHERE id=?", (item_id,))
        return self._item(rows[0]) if rows else None

    def add_items(self, titles: Iterable[str], *, by: str = "") -> list[dict[str, Any]]:
        existing = {i["title"] for i in self.items(include_inactive=True)}
        order = max([i["sort_order"] for i in self.items(include_inactive=True)] or [0])
        made = []
        for title in titles:
            title = (title or "").strip()[:120]
            if not title or title in existing:
                continue
            if len(existing) >= MAX_ITEMS:
                raise ValueError(f"보고 과제는 {MAX_ITEMS}개까지 둘 수 있습니다.")
            order += 10
            iid, now = f"ri_{uuid.uuid4().hex[:10]}", _now()
            self._exec("INSERT INTO report_items(id, title, sort_order, created_by, created_at, updated_at) "
                       "VALUES (?, ?, ?, ?, ?, ?)", (iid, title, order, by[:120], now, now))
            existing.add(title)
            made.append(self.get_item(iid))
        return made  # type: ignore[return-value]

    def update_item(self, item_id: str, *, title: Optional[str] = None, owners: Optional[list[str]] = None,
                    sort_order: Optional[int] = None, active: Optional[bool] = None, project_id: Optional[str] = None,
                    tags: Optional[str] = None) -> dict[str, Any]:
        item = self.get_item(item_id)
        if item is None:
            raise KeyError(item_id)
        fields: dict[str, Any] = {}
        if title is not None:
            if not title.strip():
                raise ValueError("과제 이름이 비었습니다.")
            fields["title"] = title.strip()[:120]
        if owners is not None:
            fields["owners_json"] = json.dumps(sorted({o.strip().lower() for o in owners if o and o.strip()}),
                                               ensure_ascii=False)
        if sort_order is not None:
            fields["sort_order"] = int(sort_order)
        if active is not None:
            fields["active"] = 1 if active else 0
        if project_id is not None:
            fields["project_id"] = project_id.strip()[:80]
        if tags is not None:
            fields["tags"] = tags.strip()[:80]
        if fields:
            fields["updated_at"] = _now()
            cols = ", ".join(f"{k}=?" for k in fields)
            self._exec(f"UPDATE report_items SET {cols} WHERE id=?", (*fields.values(), item_id))
        return self.get_item(item_id)  # type: ignore[return-value]

    def items_for(self, email: str) -> list[dict[str, Any]]:
        em = (email or "").strip().lower()
        return [i for i in self.items() if em in i["owners"]]

    def owners(self) -> list[str]:
        return sorted({o for i in self.items() for o in i["owners"]})

    # ------------------------------------------------------------------ 입력
    def is_locked(self, week: date) -> bool:
        return bool(self._rows("SELECT 1 FROM weekly_locks WHERE week=?", (week.isoformat(),)))

    def lock(self, week: date, by: str = "") -> None:
        self._exec("INSERT OR IGNORE INTO weekly_locks(week, locked_by, locked_at) VALUES (?, ?, ?)",
                   (week.isoformat(), by[:120], _now()))

    def unlock(self, week: date) -> None:
        self._exec("DELETE FROM weekly_locks WHERE week=?", (week.isoformat(),))

    def entries(self, week: date, *, email: str = "") -> list[dict[str, Any]]:
        sql, args = "SELECT * FROM weekly_entries WHERE week=?", [week.isoformat()]
        if email:
            sql += " AND email=?"
            args.append(email.strip().lower())
        return self._rows(sql + " ORDER BY item_id, email", args)

    def last_plan(self, item_id: str, email: str, week: date) -> str:
        """이 과제에서 이 사람이 지난 보고에 적은 「다음 주 계획」 (= 이번 주 계획)."""
        rows = self._rows("SELECT plan FROM weekly_entries WHERE item_id=? AND email=? AND week<? "
                          "ORDER BY week DESC LIMIT 1", (item_id, email.strip().lower(), week.isoformat()))
        return rows[0]["plan"] if rows else ""

    def submit(self, week: date, email: str, answers: dict[str, dict[str, str]], *, via: str = "") -> list[dict[str, Any]]:
        """answers: {item_id: {"result": .., "plan": ..}}. 맡은 과제만 받고, 확정된 주는 받지 않는다."""
        if self.is_locked(week):
            raise PermissionError("이번 주 보고는 이미 확정되었습니다. 팀장에게 수정을 요청해 주세요.")
        em = (email or "").strip().lower()
        mine = {i["id"] for i in self.items_for(em)}
        unknown = set(answers) - mine
        if unknown:
            raise ValueError("맡지 않은 보고 과제가 들어 있습니다.")
        now = _now()
        for item_id, a in answers.items():
            result = (a.get("result") or "").strip()[:MAX_TEXT]
            plan = (a.get("plan") or "").strip()[:MAX_TEXT]
            self._exec("INSERT INTO weekly_entries(week, item_id, email, result, plan, submitted_at, via) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(week, item_id, email) DO UPDATE SET "
                       "result=excluded.result, plan=excluded.plan, submitted_at=excluded.submitted_at, via=excluded.via",
                       (week.isoformat(), item_id, em, result, plan, now, via[:20]))
        return self.entries(week, email=em)

    # ------------------------------------------------------------------ 4.44.0 양식 · 초안 (계획안 4.43 단계)
    def add_template(self, *, filename: str, stored_path: str, sha256: str, analysis: dict[str, Any],
                     by: str = "") -> dict[str, Any]:
        tid = f"wt_{uuid.uuid4().hex[:10]}"
        self._exec("INSERT INTO weekly_templates(id, filename, stored_path, sha256, analysis_json, uploaded_by, uploaded_at) "
                   "VALUES (?, ?, ?, ?, ?, ?, ?)", (tid, filename[:200], stored_path, sha256,
                                                    json.dumps(analysis, ensure_ascii=False), by[:120], _now()))
        return self.template()  # type: ignore[return-value]

    def template(self) -> Optional[dict[str, Any]]:
        """지금 쓰는 양식 = 마지막으로 올린 것."""
        rows = self._rows("SELECT * FROM weekly_templates ORDER BY uploaded_at DESC, rowid DESC LIMIT 1")
        if not rows:
            return None
        row = rows[0]
        row["analysis"] = json.loads(row.pop("analysis_json") or "{}")
        return row

    def add_draft(self, week: date, *, stored_path: str, filename: str, template_id: str, result: dict[str, Any],
                  by: str = "") -> dict[str, Any]:
        rows = self._rows("SELECT COALESCE(MAX(version), 0) AS v FROM weekly_drafts WHERE week=?", (week.isoformat(),))
        version = int(rows[0]["v"]) + 1
        self._exec("INSERT INTO weekly_drafts(week, version, stored_path, filename, template_id, result_json, created_by, "
                   "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   (week.isoformat(), version, stored_path, filename, template_id,
                    json.dumps(result, ensure_ascii=False), by[:120], _now()))
        return self.draft(week)  # type: ignore[return-value]

    def draft(self, week: date) -> Optional[dict[str, Any]]:
        rows = self._rows("SELECT * FROM weekly_drafts WHERE week=? ORDER BY version DESC LIMIT 1", (week.isoformat(),))
        if not rows:
            return None
        row = rows[0]
        row["result"] = json.loads(row.pop("result_json") or "{}")
        return row

    # ------------------------------------------------------------------ 요청 기록 · 현황
    def record_ask(self, week: date, email: str, channel: str = "", ts: str = "") -> None:
        self._exec("INSERT INTO weekly_asks(week, email, slack_channel, slack_ts, asked_at) VALUES (?, ?, ?, ?, ?) "
                   "ON CONFLICT(week, email) DO UPDATE SET slack_channel=excluded.slack_channel, "
                   "slack_ts=excluded.slack_ts", (week.isoformat(), email.lower(), channel, ts, _now()))

    def ask_of(self, week: date, email: str) -> Optional[dict[str, Any]]:
        rows = self._rows("SELECT * FROM weekly_asks WHERE week=? AND email=?", (week.isoformat(), email.lower()))
        return rows[0] if rows else None

    def mark_reminded(self, week: date, email: str) -> None:
        self._exec("UPDATE weekly_asks SET reminded_at=? WHERE week=? AND email=?", (_now(), week.isoformat(), email.lower()))

    def status(self, week: date) -> dict[str, Any]:
        """과제별 · 사람별 제출 현황. 담당자가 모든 맡은 과제를 내야 「제출」."""
        done = {(e["item_id"], e["email"]) for e in self.entries(week)}
        people: dict[str, dict[str, Any]] = {}
        for item in self.items():
            for em in item["owners"]:
                p = people.setdefault(em, {"email": em, "items": 0, "submitted": 0})
                p["items"] += 1
                p["submitted"] += int((item["id"], em) in done)
        for p in people.values():
            p["done"] = p["items"] > 0 and p["submitted"] == p["items"]
        rows = sorted(people.values(), key=lambda p: (p["done"], p["email"]))
        unassigned = [i["title"] for i in self.items() if not i["owners"]]
        return {"week": week.isoformat(), "locked": self.is_locked(week), "people": rows,
                "submitted": sum(1 for p in rows if p["done"]), "total": len(rows), "unassigned": unassigned}

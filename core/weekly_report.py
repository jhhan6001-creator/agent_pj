"""Platform 4.42.0 · 주간업무보고 입력 수집 (ADR 054).

선행연구팀 주간업무보고는 사람별이 아니라 과제별(계획 / 실적 2단)이다. 팀장이 「보고 과제」와 담당자를 정해 두면,
목요일 15:00 에 담당자마다 Slack DM 으로 맡은 과제의 지난주 계획을 보여 주고 실적과 다음 주 계획을 받는다.
금요일 09:00 에 아직 내지 않은 사람에게 한 번 다시 알리고, 10:00 에 팀장에게 제출 현황을 보낸다.
과제별 PPT 초안(4.44.0, core/weekly_deck.py)은 이 입력을 그대로 쓴다.

  report_items    보고 과제: 이름 · 순서 · 담당자(이메일 목록) · 연결 AX 과제(선택) · 고객 꼬리표 · 사용 여부
  weekly_entries  (보고 주차 = 그 주 금요일, 과제, 작성자) 하나에 실적 · 다음 주 계획 한 벌. 고쳐 쓰면 덮어쓴다.

Engine 4.13.0 (계획안 「코파일럿 엔진 1차 · 주간보고」 PR 1):

  report_item_projects    보고 과제 ↔ AX 과제 연결(여러 개). 이름이 바뀌어도 연결은 유지한다.
  weekly_personal_drafts  (주차, 본인, 과제) 하나에 제출 전 개인 초안. 본인만 읽고, 제출 수 · 팀장 취합에 들어가지 않는다.
                          판본(version)으로 웹 · Slack 동시 수정을 가리고, 사용자가 고친 칸(edited)은 AI 응답이 덮지 않는다.
  weekly_submitted_refs   제출한 초안의 근거 ID. 다음 보고에서 같은 근거를 다시 넣지 않는다.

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
MAX_LINKS = 8


class DraftConflict(Exception):
    """웹 · Slack 이 서로 다른 판본에서 고쳤을 때. current = 지금 저장된 초안, mine = 보낸 값."""

    def __init__(self, current: dict[str, Any], mine: dict[str, Optional[str]]):
        super().__init__("다른 곳에서 먼저 고친 초안입니다. 바뀐 줄을 확인해 주세요.")
        self.current = current
        self.mine = mine

    def changed_lines(self) -> dict[str, dict[str, list[str]]]:
        """칸마다 내 값과 지금 값의 차이(줄 단위). 고르지 않은 칸은 빼고 보여 준다."""
        out: dict[str, dict[str, list[str]]] = {}
        for key in ("result", "plan"):
            mine = self.mine.get(key)
            if mine is None:
                continue
            a = [ln for ln in (self.current.get(key) or "").splitlines() if ln.strip()]
            b = [ln for ln in mine.splitlines() if ln.strip()]
            if a != b:
                out[key] = {"only_saved": [ln for ln in a if ln not in b], "only_mine": [ln for ln in b if ln not in a]}
        return out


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
                CREATE TABLE IF NOT EXISTS report_item_projects (
                    item_id     TEXT NOT NULL,
                    project_id  TEXT NOT NULL,
                    since       TEXT NOT NULL DEFAULT '',
                    until       TEXT NOT NULL DEFAULT '',
                    linked_by   TEXT NOT NULL DEFAULT '',
                    linked_at   TEXT NOT NULL,
                    PRIMARY KEY (item_id, project_id)
                );
                CREATE TABLE IF NOT EXISTS weekly_personal_drafts (
                    week          TEXT NOT NULL,
                    email         TEXT NOT NULL,
                    item_id       TEXT NOT NULL,
                    version       INTEGER NOT NULL DEFAULT 1,
                    result        TEXT NOT NULL DEFAULT '',
                    plan          TEXT NOT NULL DEFAULT '',
                    lines_json    TEXT NOT NULL DEFAULT '{}',
                    question_json TEXT NOT NULL DEFAULT '{}',
                    edited_json   TEXT NOT NULL DEFAULT '[]',
                    warnings_json TEXT NOT NULL DEFAULT '[]',
                    evidence_hash TEXT NOT NULL DEFAULT '',
                    source        TEXT NOT NULL DEFAULT '',
                    created_at    TEXT NOT NULL,
                    updated_at    TEXT NOT NULL,
                    PRIMARY KEY (week, email, item_id)
                );
                CREATE TABLE IF NOT EXISTS weekly_submitted_refs (
                    week         TEXT NOT NULL,
                    email        TEXT NOT NULL,
                    item_id      TEXT NOT NULL,
                    evidence_id  TEXT NOT NULL,
                    source       TEXT NOT NULL DEFAULT '',
                    ref          TEXT NOT NULL DEFAULT '',
                    occurred_at  TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (week, email, item_id, evidence_id)
                );
                CREATE INDEX IF NOT EXISTS idx_weekly_refs_person ON weekly_submitted_refs(email, week);
                CREATE TABLE IF NOT EXISTS weekly_ai_settings (
                    email        TEXT PRIMARY KEY,
                    enabled      INTEGER NOT NULL DEFAULT 0,
                    scheduled    INTEGER NOT NULL DEFAULT 1,
                    allow_switch INTEGER NOT NULL DEFAULT 0,
                    scope_json   TEXT NOT NULL DEFAULT '["activity","stage","schedule"]',
                    weekly_cap   INTEGER NOT NULL DEFAULT 3,
                    style        TEXT NOT NULL DEFAULT '',
                    updated_at   TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS weekly_runs (
                    week         TEXT NOT NULL,
                    email        TEXT NOT NULL,
                    state        TEXT NOT NULL DEFAULT 'queued',
                    attempts     INTEGER NOT NULL DEFAULT 0,
                    manual       INTEGER NOT NULL DEFAULT 0,
                    input_hash   TEXT NOT NULL DEFAULT '',
                    error_kind   TEXT NOT NULL DEFAULT '',
                    provider     TEXT NOT NULL DEFAULT '',
                    model        TEXT NOT NULL DEFAULT '',
                    started_at   TEXT NOT NULL DEFAULT '',
                    finished_at  TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (week, email)
                );
                CREATE TABLE IF NOT EXISTS weekly_flags (
                    key  TEXT PRIMARY KEY,
                    at   TEXT NOT NULL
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

    def submit(self, week: date, email: str, answers: dict[str, dict[str, str]], *, via: str = "",
               refs: Optional[dict[str, list[dict[str, Any]]]] = None) -> list[dict[str, Any]]:
        """answers: {item_id: {"result": .., "plan": ..}}. 맡은 과제만 받고, 확정된 주는 받지 않는다.

        Engine 4.13.0: 여러 과제를 한 트랜잭션으로 저장해 일부만 들어가지 않게 한다. 값이 같으면 접수 시각을 그대로 두어
        반복 클릭이 같은 접수 결과를 돌려준다. refs = {item_id: [근거]} 이면 다음 보고의 중복 제거용으로 남긴다."""
        if self.is_locked(week):
            raise PermissionError("이번 주 보고는 이미 확정되었습니다. 팀장에게 수정을 요청해 주세요.")
        em = (email or "").strip().lower()
        mine = {i["id"] for i in self.items_for(em)}
        unknown = set(answers) - mine
        if unknown:
            raise ValueError("맡지 않은 보고 과제가 들어 있습니다.")
        now, wk = _now(), week.isoformat()
        saved = {e["item_id"]: e for e in self.entries(week, email=em)}
        rows = []
        for item_id, a in answers.items():
            result = (a.get("result") or "").strip()[:MAX_TEXT]
            plan = (a.get("plan") or "").strip()[:MAX_TEXT]
            prev = saved.get(item_id)
            if prev and prev["result"] == result and prev["plan"] == plan:
                continue
            rows.append((wk, item_id, em, result, plan, now, via[:20]))
        self._write_entries(rows, wk, em, refs or {})
        return self.entries(week, email=em)

    @retry_locked
    def _write_entries(self, rows: list[tuple[Any, ...]], wk: str, em: str, refs: dict[str, list[dict[str, Any]]]) -> None:
        with self._lock, self._conn:
            self._conn.executemany(
                "INSERT INTO weekly_entries(week, item_id, email, result, plan, submitted_at, via) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(week, item_id, email) DO UPDATE SET "
                "result=excluded.result, plan=excluded.plan, submitted_at=excluded.submitted_at, via=excluded.via", rows)
            for item_id, evs in refs.items():
                self._conn.execute("DELETE FROM weekly_submitted_refs WHERE week=? AND email=? AND item_id=?",
                                   (wk, em, item_id))
                self._conn.executemany(
                    "INSERT OR IGNORE INTO weekly_submitted_refs(week, email, item_id, evidence_id, source, ref, occurred_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    [(wk, em, item_id, str(e.get("id") or "")[:40], str(e.get("source") or "")[:20],
                      str(e.get("ref") or "")[:120], str(e.get("occurred_at") or "")[:40]) for e in evs if e.get("id")])

    def submitted_evidence(self, email: str, before: date) -> set[str]:
        """이 사람이 지난 보고들(before 이전 주)에 이미 넣은 근거 ID."""
        return {r["evidence_id"] for r in self._rows(
            "SELECT evidence_id FROM weekly_submitted_refs WHERE email=? AND week<?",
            ((email or "").strip().lower(), before.isoformat()))}

    def submitted_refs(self, week: date, email: str) -> dict[str, set[str]]:
        """이번 주 제출에 넣은 근거 ID (과제별). 제출 뒤 새 근거를 가려 본인에게 차이만 보인다."""
        out: dict[str, set[str]] = {}
        for r in self._rows("SELECT item_id, evidence_id FROM weekly_submitted_refs WHERE week=? AND email=?",
                            (week.isoformat(), (email or "").strip().lower())):
            out.setdefault(r["item_id"], set()).add(r["evidence_id"])
        return out

    def last_submission(self, email: str, before: date) -> Optional[dict[str, Any]]:
        """before 이전 주 중 가장 최근 보고의 (주, 마지막 접수 시각)."""
        rows = self._rows("SELECT week, MAX(submitted_at) AS at FROM weekly_entries WHERE email=? AND week<? "
                          "GROUP BY week ORDER BY week DESC LIMIT 1", ((email or "").strip().lower(), before.isoformat()))
        return rows[0] if rows and rows[0]["at"] else None

    # ------------------------------------------------------------------ Engine 4.13.0 보고 과제 ↔ AX 과제
    def link_projects(self, item_id: str, project_ids: Iterable[str], *, by: str = "") -> list[str]:
        """한 보고 과제에 AX 과제 여러 개를 잇는다. 넘긴 목록이 곧 전체 연결이다."""
        if self.get_item(item_id) is None:
            raise KeyError(item_id)
        pids = list(dict.fromkeys(p.strip()[:80] for p in project_ids if p and p.strip()))[:MAX_LINKS]
        now = _now()
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM report_item_projects WHERE item_id=?", (item_id,))
            self._conn.executemany("INSERT INTO report_item_projects(item_id, project_id, linked_by, linked_at) "
                                   "VALUES (?, ?, ?, ?)", [(item_id, p, by[:120], now) for p in pids])
            self._conn.execute("UPDATE report_items SET project_id=?, updated_at=? WHERE id=?",
                               (pids[0] if pids else "", now, item_id))
        return pids

    def projects_of(self, item_id: str) -> list[str]:
        """연결한 AX 과제. 4.42 의 단일 project_id 만 있는 과제도 그대로 읽는다."""
        rows = [r["project_id"] for r in self._rows(
            "SELECT project_id FROM report_item_projects WHERE item_id=? ORDER BY rowid", (item_id,))]
        if rows:
            return rows
        item = self.get_item(item_id)
        return [item["project_id"]] if item and item.get("project_id") else []

    # ------------------------------------------------------------------ Engine 4.13.0 개인 초안 (본인만)
    @staticmethod
    def _draft_row(row: dict[str, Any]) -> dict[str, Any]:
        for key, empty in (("lines", {}), ("question", {}), ("edited", []), ("warnings", [])):
            try:
                row[key] = json.loads(row.pop(f"{key}_json") or json.dumps(empty))
            except ValueError:
                row[key] = empty
        return row

    def personal_drafts(self, week: date, email: str) -> dict[str, dict[str, Any]]:
        rows = self._rows("SELECT * FROM weekly_personal_drafts WHERE week=? AND email=?",
                          (week.isoformat(), (email or "").strip().lower()))
        return {r["item_id"]: self._draft_row(r) for r in rows}

    def personal_draft(self, week: date, email: str, item_id: str) -> Optional[dict[str, Any]]:
        return self.personal_drafts(week, email).get(item_id)

    def _check_draft(self, week: date, email: str, item_id: str) -> str:
        if self.is_locked(week):
            raise PermissionError("이번 주 보고는 이미 확정되었습니다. 팀장에게 수정을 요청해 주세요.")
        em = (email or "").strip().lower()
        if item_id not in {i["id"] for i in self.items_for(em)}:
            raise ValueError("맡지 않은 보고 과제입니다.")
        return em

    def save_draft(self, week: date, email: str, item_id: str, *, result: Optional[str] = None,
                   plan: Optional[str] = None, base_version: Optional[int] = None, via: str = "user",
                   question: Optional[dict[str, Any]] = None, lines: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """사람이 고친 값 저장. base_version 이 지금 판본과 다르면 DraftConflict(바뀐 줄 포함)를 낸다.
        고친 칸은 edited 에 남겨 늦게 온 AI 응답이 덮지 못하게 한다."""
        em = self._check_draft(week, email, item_id)
        cur = self.personal_draft(week, em, item_id)
        if base_version is not None and cur is not None and int(base_version) != int(cur["version"]):
            raise DraftConflict(cur, {"result": result, "plan": plan})
        now = _now()
        new_result = cur["result"] if cur else ""
        new_plan = cur["plan"] if cur else ""
        edited = set(cur["edited"] if cur else [])
        if result is not None:
            result = result.strip()[:MAX_TEXT]
            if result != new_result:
                edited.add("result")
            new_result = result
        if plan is not None:
            plan = plan.strip()[:MAX_TEXT]
            if plan != new_plan:
                edited.add("plan")
            new_plan = plan
        self._upsert_draft(week, em, item_id, result=new_result, plan=new_plan,
                           lines=lines if lines is not None else (cur["lines"] if cur else {}),
                           question=question if question is not None else (cur["question"] if cur else {}),
                           edited=sorted(edited), warnings=cur["warnings"] if cur else [],
                           evidence_hash=cur["evidence_hash"] if cur else "", source=via[:40],
                           version=(int(cur["version"]) + 1) if cur else 1, created=cur["created_at"] if cur else now,
                           now=now)
        return self.personal_draft(week, em, item_id)  # type: ignore[return-value]

    def apply_generated(self, week: date, email: str, item_id: str, *, result: str, plan: str,
                        lines: dict[str, Any], question: dict[str, Any], warnings: list[str], evidence_hash: str,
                        source: str, started_at: str = "") -> Optional[dict[str, Any]]:
        """AI 가 쓴 초안 반영. 확정된 주, 생성 시작 뒤 이미 제출한 과제는 버리고(None), 사람이 고친 칸은 남긴다."""
        if self.is_locked(week):
            return None
        em = (email or "").strip().lower()
        if item_id not in {i["id"] for i in self.items_for(em)}:
            return None
        entry = next((e for e in self.entries(week, email=em) if e["item_id"] == item_id), None)
        if entry and (not started_at or entry["submitted_at"] >= started_at):
            return None
        cur = self.personal_draft(week, em, item_id)
        edited = set(cur["edited"] if cur else [])
        keep_lines = dict(cur["lines"]) if cur else {}
        new_lines = dict(lines)
        if "result" in edited:
            new_lines["results"] = keep_lines.get("results", [])
        if "plan" in edited:
            new_lines["plans"] = keep_lines.get("plans", [])
        now = _now()
        self._upsert_draft(week, em, item_id,
                           result=cur["result"] if cur and "result" in edited else result.strip()[:MAX_TEXT],
                           plan=cur["plan"] if cur and "plan" in edited else plan.strip()[:MAX_TEXT],
                           lines=new_lines, question={} if question is None else question,
                           edited=sorted(edited), warnings=list(warnings)[:20], evidence_hash=evidence_hash,
                           source=source[:40], version=(int(cur["version"]) + 1) if cur else 1,
                           created=cur["created_at"] if cur else now, now=now)
        return self.personal_draft(week, em, item_id)

    @retry_locked
    def _upsert_draft(self, week: date, email: str, item_id: str, *, result: str, plan: str, lines: dict[str, Any],
                      question: dict[str, Any], edited: list[str], warnings: list[str], evidence_hash: str, source: str,
                      version: int, created: str, now: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO weekly_personal_drafts(week, email, item_id, version, result, plan, lines_json, question_json, "
                "edited_json, warnings_json, evidence_hash, source, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(week, email, item_id) DO UPDATE SET "
                "version=excluded.version, result=excluded.result, plan=excluded.plan, lines_json=excluded.lines_json, "
                "question_json=excluded.question_json, edited_json=excluded.edited_json, "
                "warnings_json=excluded.warnings_json, evidence_hash=excluded.evidence_hash, source=excluded.source, "
                "updated_at=excluded.updated_at",
                (week.isoformat(), email, item_id, version, result, plan, json.dumps(lines, ensure_ascii=False),
                 json.dumps(question, ensure_ascii=False), json.dumps(edited), json.dumps(warnings, ensure_ascii=False),
                 evidence_hash, source, created, now))

    def drop_drafts_after(self, cutoff: str) -> int:
        """보관 정책: 팀 확정 뒤 기본 30일. cutoff(ISO 날짜) 이전에 확정된 주의 개인 초안 · 근거 연결을 지운다."""
        weeks = [r["week"] for r in self._rows("SELECT week FROM weekly_locks WHERE locked_at < ?", (cutoff,))]
        n = 0
        for wk in weeks:
            n += self._exec("DELETE FROM weekly_personal_drafts WHERE week=?", (wk,))
        return n

    # ------------------------------------------------------------------ Engine 4.13.0 내 AI 주간보고 설정 · 예약 실행
    SCOPES = ("activity", "stage", "schedule")
    AI_DEFAULT = {"enabled": False, "scheduled": True, "allow_switch": False, "scope": list(SCOPES), "weekly_cap": 3,
                  "style": "", "auto_submit": False}

    def ai_settings(self, email: str) -> dict[str, Any]:
        rows = self._rows("SELECT * FROM weekly_ai_settings WHERE email=?", ((email or "").strip().lower(),))
        if not rows:
            return dict(self.AI_DEFAULT)
        r = rows[0]
        try:
            scope = [x for x in json.loads(r["scope_json"]) if x in self.SCOPES]
        except ValueError:
            scope = list(self.SCOPES)
        return {"enabled": bool(r["enabled"]), "scheduled": bool(r["scheduled"]), "allow_switch": bool(r["allow_switch"]),
                "scope": scope, "weekly_cap": int(r["weekly_cap"]), "style": r["style"], "auto_submit": False}

    def set_ai_settings(self, email: str, **values: Any) -> dict[str, Any]:
        """자동 제출은 1차 범위에서 끈다(값을 받지 않는다). 주당 호출 상한은 1 ~ 3."""
        if values.get("auto_submit"):
            raise ValueError("자동 제출은 시범 검증 전까지 쓸 수 없습니다.")
        cur = self.ai_settings(email)
        for key in ("enabled", "scheduled", "allow_switch"):
            if values.get(key) is not None:
                cur[key] = bool(values[key])
        if values.get("scope") is not None:
            scope = [x for x in values["scope"] if x in self.SCOPES]
            if not scope:
                raise ValueError("근거 범위를 하나 이상 고르세요.")
            cur["scope"] = scope
        if values.get("weekly_cap") is not None:
            cur["weekly_cap"] = max(1, min(3, int(values["weekly_cap"])))
        if values.get("style") is not None:
            cur["style"] = str(values["style"]).strip()[:300]
        self._exec("INSERT OR REPLACE INTO weekly_ai_settings(email, enabled, scheduled, allow_switch, scope_json, "
                   "weekly_cap, style, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   ((email or "").strip().lower(), int(cur["enabled"]), int(cur["scheduled"]), int(cur["allow_switch"]),
                    json.dumps(cur["scope"]), cur["weekly_cap"], cur["style"], _now()))
        return self.ai_settings(email)

    def ai_users(self) -> list[str]:
        return [r["email"] for r in self._rows("SELECT email FROM weekly_ai_settings WHERE enabled=1 ORDER BY email")]

    def run(self, week: date, email: str) -> dict[str, Any]:
        rows = self._rows("SELECT * FROM weekly_runs WHERE week=? AND email=?", (week.isoformat(), (email or "").lower()))
        return rows[0] if rows else {}

    def set_run(self, week: date, email: str, **fields: Any) -> dict[str, Any]:
        cur = self.run(week, email)
        row = {"state": "queued", "attempts": 0, "manual": 0, "input_hash": "", "error_kind": "", "provider": "",
               "model": "", "started_at": "", "finished_at": "", **{k: cur[k] for k in cur if k not in ("week", "email")},
               **fields}
        self._exec("INSERT OR REPLACE INTO weekly_runs(week, email, state, attempts, manual, input_hash, error_kind, "
                   "provider, model, started_at, finished_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (week.isoformat(), (email or "").lower(), row["state"], int(row["attempts"]), int(row["manual"]),
                    row["input_hash"], row["error_kind"][:40], row["provider"][:20], row["model"][:60],
                    row["started_at"], row["finished_at"]))
        return self.run(week, email)

    def flag(self, key: str) -> bool:
        return bool(self._rows("SELECT 1 FROM weekly_flags WHERE key=?", (key,)))

    def set_flag(self, key: str) -> bool:
        """처음 세우면 True (한 번만 보내는 안내용)."""
        return self._exec("INSERT OR IGNORE INTO weekly_flags(key, at) VALUES (?, ?)", (key[:200], _now())) > 0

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

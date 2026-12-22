"""Platform 4.28.0 · 변경 이력: 누가 · 언제 · 무엇을 어떻게 바꿨는지 한곳에 남긴다 (ADR 048).

지금까지는 표마다 마지막 작성자만 있거나(일정 · 병목) 한 줄 활동 기록만 있어서, 값이 무엇에서 무엇으로 바뀌었는지와
지운 사람을 알 수 없었다. 이 모듈은 공용 표 change_log 하나에 다음을 남긴다.

- 자료를 고친 일: 저장소가 같은 거래(transaction) 안에서 바꾸기 전 · 뒤 값을 함께 적는다. 자료와 이력이 따로 놀지 않고
  웹 · Slack · AI · MCP 어느 길로 바꿔도 남는다. → Entity.at(번호) 를 저장소의 _exec 에 넘긴다.
- 지시 · 승인처럼 표 한 줄로 드러나지 않는 일: 화면 · Slack 쪽에서 한 줄로 적는다. → ChangeLog.record()

행위자는 요청이 들어온 자리(대시보드 로그인 · Slack 사용자 · 팀원 MCP 토큰)에서 set_who() 로 한 번만 정한다.
AI 가 고른 값은 by_ai() 안에서 적어 「AI 가 바꿈 · 요청 ○○○」 으로 구분한다. 다른 자료를 따라 자동으로 맞춘 값은
derived() 로 표시해 과제 이력 목록에서는 접고, 그 항목의 이력에서만 보여 준다.

한 번 적은 줄은 고치거나 지울 수 없다(DB 트리거). 이 기능 이전의 일은 추정해서 채우지 않는다.
비밀번호 · 토큰 · 공유 링크 주소 · 메일 받는 사람은 적지 않는다.
"""
from __future__ import annotations

import contextvars
import json
import logging
import os
import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Mapping, Optional, Union

from .db_utils import connect as db_connect, retry_locked

log = logging.getLogger("rdax.changes")

AREAS = {"info": "과제 정보", "plan": "계획", "schedule": "일정", "work": "업무 요청", "talk": "의견",
         "file": "파일 · 산출물", "command": "지시 · 승인", "team": "팀 설정"}
VERBS = {"create": "등록", "update": "수정", "delete": "삭제"}
VIAS = {"dashboard": "대시보드", "mobile": "휴대폰", "slack": "Slack", "mcp": "외부 AI 도구", "pc": "내 PC 연결",
        "cli": "서버 PC 명령창", "system": "시스템 자동"}
MAX_VALUE = 20_000      # 값 하나에 남기는 최대 글자
LIST_VALUE = 600        # 목록으로 보낼 때 값 하나의 최대 글자 (전문은 GET /api/changes/{id})
LEAD = 80               # 긴 글은 달라지기 시작한 곳 앞을 이만큼 함께 보낸다
LOCAL_NAME = "서버 PC"
META_KEY = "rdax_who"   # MCP 호출에 행위자를 실어 보내는 이름
INDEXED = "올린 파일을 지식창고에 등록"

_DDL = (
    """CREATE TABLE IF NOT EXISTS change_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        at TEXT NOT NULL,
        project_id TEXT NOT NULL DEFAULT '',
        area TEXT NOT NULL DEFAULT 'info',
        entity TEXT NOT NULL,
        entity_id TEXT NOT NULL DEFAULT '',
        label TEXT NOT NULL DEFAULT '',
        title TEXT NOT NULL DEFAULT '',
        action TEXT NOT NULL,
        verb TEXT NOT NULL DEFAULT '',
        summary TEXT NOT NULL DEFAULT '',
        changes_json TEXT NOT NULL DEFAULT '[]',
        actor_email TEXT NOT NULL DEFAULT '',
        actor_name TEXT NOT NULL DEFAULT '',
        actor_role TEXT NOT NULL DEFAULT '',
        via TEXT NOT NULL DEFAULT '',
        by_ai INTEGER NOT NULL DEFAULT 0,
        agent TEXT NOT NULL DEFAULT '',
        derived TEXT NOT NULL DEFAULT '',
        need TEXT NOT NULL DEFAULT ''
    )""",
    "CREATE INDEX IF NOT EXISTS idx_change_project ON change_log(project_id, id)",
    "CREATE INDEX IF NOT EXISTS idx_change_entity ON change_log(entity, entity_id, id)",
    "CREATE INDEX IF NOT EXISTS idx_change_actor ON change_log(actor_email, id)",
    "CREATE TRIGGER IF NOT EXISTS change_log_keep_update BEFORE UPDATE ON change_log "
    "BEGIN SELECT RAISE(ABORT, '변경 이력은 고칠 수 없습니다.'); END",
    "CREATE TRIGGER IF NOT EXISTS change_log_keep_delete BEFORE DELETE ON change_log "
    "BEGIN SELECT RAISE(ABORT, '변경 이력은 지울 수 없습니다.'); END",
)
_COLUMNS = ("at", "project_id", "area", "entity", "entity_id", "label", "title", "action", "verb", "summary",
            "changes_json", "actor_email", "actor_name", "actor_role", "via", "by_ai", "agent", "derived", "need")
_INSERT = f"INSERT INTO change_log({', '.join(_COLUMNS)}) VALUES ({', '.join(':' + c for c in _COLUMNS)})"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_schema(conn: sqlite3.Connection) -> None:
    """거래 중에도 부를 수 있게 한 문장씩 실행한다 (executescript 는 진행 중인 거래를 먼저 COMMIT 한다)."""
    for stmt in _DDL:
        conn.execute(stmt)


# ================================================================ 행위자 (요청이 들어온 자리에서 한 번 정한다)
@dataclass(frozen=True)
class Who:
    email: str = ""
    name: str = ""
    role: str = ""           # lead | member
    via: str = ""            # VIAS 의 키
    slack_user_id: str = ""


_WHO: contextvars.ContextVar[Optional[Who]] = contextvars.ContextVar("rdax_change_who", default=None)
_AI: contextvars.ContextVar[str] = contextvars.ContextVar("rdax_change_ai", default="")
_DERIVED: contextvars.ContextVar[str] = contextvars.ContextVar("rdax_change_derived", default="")
_process_via = "system"


def set_process_via(via: str) -> None:
    """행위자를 알 수 없을 때 적을 경로 (따로 도는 MCP 서버 = mcp). 본체는 system."""
    global _process_via
    _process_via = via


def _who(email: str, name: str, role: str, via: str, slack_user_id: str) -> Who:
    return Who((email or "").strip().lower(), (name or "").strip(), role or "", via or "", slack_user_id or "")


def set_who(email: str = "", *, name: str = "", role: str = "", via: str = "", slack_user_id: str = "") -> None:
    """이 요청(asyncio 작업과 여기서 만드는 하위 작업)의 행위자를 정한다."""
    _WHO.set(_who(email, name, role, via, slack_user_id))


def current_who() -> Optional[Who]:
    return _WHO.get()


@contextmanager
def _scope(var: "contextvars.ContextVar[Any]", value: Any) -> Iterator[None]:
    token = var.set(value)
    try:
        yield
    finally:
        var.reset(token)


def acting(email: str = "", *, name: str = "", role: str = "", via: str = "", slack_user_id: str = "") -> Any:
    """잠깐 다른 행위자로 적는다 (개인 PC 연결 프로그램이 올린 파일 = 그 PC 의 주인)."""
    return _scope(_WHO, _who(email, name, role, via, slack_user_id))


def by_ai(agent: str = "AI") -> Any:
    """이 안에서 바뀐 값은 사람이 아니라 AI 가 골랐다. 행위자는 그 일을 시킨 사람으로 남는다."""
    return _scope(_AI, agent or "AI")


def by_person() -> Any:
    """by_ai() 안에서도 이 값은 사람이 직접 정했다 (승인 · 반려)."""
    return _scope(_AI, "")


def derived(reason: str) -> Any:
    """다른 자료를 따라 자동으로 맞춘 값 (확정한 계획 → 달력 일정)."""
    return _scope(_DERIVED, reason)


def _current() -> Optional[Who]:
    who = _WHO.get()
    if who is None:
        from .llm_clients import current_requester  # 개인 키를 고르려고 정한 요청자 (예약 실행 · CLI)

        req = current_requester()
        if req and (req.email or req.slack_user_id):
            who = Who((req.email or "").lower(), "", "", "" if req.email else "slack", req.slack_user_id or "")
    return who


def outgoing() -> dict[str, str]:
    """따로 도는 MCP 서버에 넘길 행위자. 그쪽 저장소도 누가 시켰는지 알고 적는다."""
    who = _current()
    return {**(asdict(who) if who else {}), "agent": _AI.get(), "derived": _DERIVED.get()}


@contextmanager
def incoming(data: Any) -> Iterator[None]:
    """outgoing() 을 받은 쪽. 본체가 보낸 값이 없으면(외부 AI 도구가 직접 부름) 그대로 둔다."""
    data = data if isinstance(data, dict) else {}
    who = {k: str(data.get(k) or "") for k in ("email", "name", "role", "via", "slack_user_id")}
    if not (who["email"] or who["slack_user_id"]):
        yield
        return
    with acting(**who), derived(str(data.get("derived") or "")), \
            by_ai(str(data["agent"])) if data.get("agent") else by_person():
        yield


def _first(cur: sqlite3.Cursor) -> Optional[dict[str, Any]]:
    """첫 줄을 dict 로. 저장소마다 row_factory 가 다르다 (Row · dict · tuple)."""
    row = cur.fetchone()
    if row is None:
        return None
    return dict(row) if isinstance(row, (sqlite3.Row, dict)) else dict(zip([c[0] for c in cur.description], row))


def _lookup(conn: sqlite3.Connection, sql: str, args: tuple[Any, ...]) -> Optional[dict[str, Any]]:
    try:
        return _first(conn.execute(sql, args))
    except sqlite3.OperationalError as exc:
        if "no such" in str(exc):  # 단독으로 연 저장소(시험 · 도구)에는 사용자 표가 없을 수 있다
            return None
        raise


def _user(conn: sqlite3.Connection, email: str) -> Optional[dict[str, Any]]:
    return _lookup(conn, "SELECT display_name, role FROM users WHERE lower(email) = ?", (email,)) if email else None


def person_name(conn: sqlite3.Connection, email: str) -> str:
    """이메일 → 지금 이름. 등록되지 않은 이메일은 앞부분만."""
    e = (email or "").strip().lower()
    if not e:
        return ""
    if e == "local":
        return LOCAL_NAME
    return (_user(conn, e) or {}).get("display_name") or e.split("@")[0]


def project_name(conn: sqlite3.Connection, project_id: str) -> str:
    from .project_names import display_name

    row = _lookup(conn, "SELECT data_json, brief_json, lifecycle_stage, main_channel_id FROM projects WHERE project_id = ?",
                  (project_id,)) if project_id else None
    if not row:
        return ""
    return display_name(project_id, json.loads(row["data_json"] or "{}").get("project_name") or "",
                        {"brief_title": (json.loads(row["brief_json"] or "{}") or {}).get("title") or "",
                         "lifecycle_stage": row["lifecycle_stage"], "main_channel_id": row["main_channel_id"]})


def resolve_who(conn: sqlite3.Connection, project_id: str = "") -> tuple[Who, str]:
    """(행위자, AI 이름 또는 빈 값). 행위자를 모르면 이름을 비운다. 추정하지 않는다."""
    who, agent = _current(), _AI.get()
    if who is None and project_id:
        # 따로 도는 MCP 서버가 쓴 값: 과제마다 한 번에 한 작업만 돌므로 지금 도는 작업을 시킨 사람이 행위자다
        run = _lookup(conn, "SELECT requested_by, requested_name FROM pipeline_runs WHERE project_id = ? "
                            "AND status = 'running' ORDER BY started_at DESC LIMIT 1", (project_id,))
        if run and (run["requested_by"] or run["requested_name"]):
            who, agent = Who(run["requested_by"], run["requested_name"], "", _process_via), agent or "AI"
    if who is None:
        return Who(via=_process_via), agent or ("AI" if _process_via == "mcp" else "")
    email, name, role = who.email, who.name, who.role
    if not email and who.slack_user_id:
        u = _lookup(conn, "SELECT lower(email) AS email FROM users WHERE slack_user_id = ? ORDER BY is_active DESC LIMIT 1",
                    (who.slack_user_id,))
        if u:
            email = u["email"]
        else:
            name = name or (_lookup(conn, "SELECT name FROM slack_names WHERE slack_id = ?", (who.slack_user_id,))
                            or {}).get("name") or ""
    u = _user(conn, email)
    if u:
        name, role = u["display_name"] or name, role or u["role"]
    if not name and email:
        name = LOCAL_NAME if email == "local" else email.split("@")[0]
    return Who(email, name, role, who.via or _process_via, who.slack_user_id), agent


# ================================================================ 값 비교
@dataclass(frozen=True)
class Field:
    """이력에 남기는 항목 하나. kind: text | long | date | time | person | project | choice | list | image
    first: 새로 만들 때 늘 이 값이라 등록 줄에 적지 않는 값 (상태 「예정」 …)."""
    key: str
    label: str
    kind: str = "text"
    choices: Mapping[Any, str] = field(default_factory=dict)
    read: Optional[Callable[[Any], str]] = None
    first: Any = None

    def show(self, conn: sqlite3.Connection, value: Any) -> str:
        if self.read is not None:
            text = self.read(value)
        elif value in (None, ""):
            text = ""
        elif self.kind == "person":
            text = person_name(conn, str(value))
        elif self.kind == "project":
            text = project_name(conn, str(value))
        elif self.kind == "choice":
            text = self.choices.get(value, str(value))
        elif self.kind == "list":
            items = json.loads(value) if isinstance(value, str) else value
            text = ", ".join(person_name(conn, x) if "@" in x else self.choices.get(x, x) for x in map(str, items or []))
        else:
            text = str(value)
        return str(text or "").strip()[:MAX_VALUE]


def size_text(n: Any) -> str:
    n = int(n or 0)
    return "" if not n else f"{n / 1_048_576:.1f} MB" if n >= 1_048_576 else f"{max(1, round(n / 1024))} KB"


def change(label: str, before: Any, after: Any, kind: str = "text", key: str = "") -> dict[str, Any]:
    a, b = ((", ".join(map(str, v)) if isinstance(v, (list, tuple)) else str(v or ""))[:MAX_VALUE] for v in (before, after))
    return {"field": key, "label": label, "kind": kind, "before": a, "after": b}


def switched(label: str, before: Any, after: Any, words: tuple[str, str] = ("막음", "허용"), key: str = "") -> list[dict[str, Any]]:
    """켜고 끄는 값. 그대로면 빈 목록."""
    return [change(label, words[bool(before)], words[bool(after)], key=key)] if bool(before) != bool(after) else []


def diff(conn: sqlite3.Connection, fields: Iterable[Field], before: Optional[Mapping[str, Any]],
         after: Optional[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """달라진 항목만. 한쪽이 없으면(등록 · 삭제) 값이 있는 항목을 모두 적는다."""
    out = []
    for f in fields:
        a = f.show(conn, before.get(f.key)) if before is not None else ""
        b = f.show(conn, after.get(f.key)) if after is not None else ""
        if a != b:
            out.append(change(f.label, a, b, f.kind, f.key))
    return out


# ================================================================ 쓰기
def write(conn: sqlite3.Connection, *, entity: str = "command", action: str = "command", area: str = "command",
          label: str = "", project_id: str = "", entity_id: str = "", title: str = "", verb: str = "", summary: str = "",
          changes: Iterable[Mapping[str, Any]] = (), need: str = "") -> int:
    """한 줄을 적는다. 자료를 바꾸는 거래 안에서 같은 연결로 부른다."""
    who, agent = resolve_who(conn, project_id or "")
    row = {"at": now_iso(), "project_id": project_id or "", "area": area if area in AREAS else "info", "entity": entity,
           "entity_id": str(entity_id or ""), "label": label, "title": " ".join(str(title or "").split())[:200],
           "action": action, "verb": verb or VERBS.get(action, ""), "summary": str(summary or "").strip()[:MAX_VALUE],
           "changes_json": json.dumps(list(changes), ensure_ascii=False), "actor_email": who.email, "actor_name": who.name,
           "actor_role": who.role, "via": who.via, "by_ai": 1 if agent else 0, "agent": agent, "derived": _DERIVED.get(),
           "need": need or ""}
    try:
        cur = conn.execute(_INSERT, row)
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc):
            raise
        ensure_schema(conn)
        cur = conn.execute(_INSERT, row)
    return int(cur.lastrowid or 0)


Rule = Union[str, Callable[[Mapping[str, Any]], str]]


class Entity:
    """이력을 남길 표 하나의 설명. 표를 가진 저장소 모듈이 자기 항목을 정의한다.

    title · project: 열 이름이거나 행 → 글자 함수.  view: JSON 열을 펼쳐 항목으로 만드는 함수.
    blank: 과제마다 한 줄인 설정 표에서 아직 줄이 없을 때의 값 (첫 지정도 「수정」 으로 남는다).
    ident: 이력에 남길 번호 (행의 키가 비밀 값일 때).  need: 이 이력을 볼 수 있는 권한 (빈 값 = 팀 전체).
    made: 등록 줄의 동사 (「등록」 대신 파일은 「올림」, 의견은 「남김」).
    """

    def __init__(self, key: str, label: str, area: str, table: str, fields: Iterable[Field], *, pk: str = "id",
                 title: Rule = "title", project: Rule = "project_id", need: str = "",
                 view: Optional[Callable[[dict[str, Any]], dict[str, Any]]] = None,
                 blank: Optional[Mapping[str, Any]] = None, ident: Optional[Callable[[Mapping[str, Any]], str]] = None,
                 made: str = ""):
        self.key, self.label, self.area, self.table, self.pk, self.made = key, label, area, table, pk, made
        self.fields, self.need = tuple(fields), need
        self._title, self._project, self._view, self._blank, self._ident = title, project, view, blank, ident

    @staticmethod
    def _of(rule: Rule, row: Mapping[str, Any]) -> str:
        return str((rule(row) if callable(rule) else row.get(rule)) or "")

    def at(self, key: Any, *, verb: str = "", summary: str = "", project_id: str = "") -> "Target":
        return Target(self, key, verb, summary, project_id)

    def row(self, conn: sqlite3.Connection, key: Any) -> Optional[dict[str, Any]]:
        row = _first(conn.execute(f"SELECT * FROM {self.table} WHERE {self.pk} = ?", (key,)))
        if row is None:
            return {self.pk: key, **self._blank} if self._blank is not None else None
        return self._view(row) if self._view else row

    def write(self, conn: sqlite3.Connection, key: Any, before: Optional[Mapping[str, Any]],
              after: Optional[Mapping[str, Any]], *, verb: str = "", summary: str = "", project_id: str = "") -> int:
        """두 값을 비교해 적는다. 달라진 것이 없으면 적지 않는다. 비교하다 오류가 나도 누가 · 언제는 남긴다."""
        base = after if after is not None else before
        if base is None:
            return 0
        action = "create" if before is None else "delete" if after is None else "update"
        verb = verb or (self.made if action == "create" else "")
        title, changes = "", []
        entity_id = "" if self._ident else str(key)
        try:
            title = self._of(self._title, base)
            project_id = project_id or (self._of(self._project, base) if self._project else "")
            entity_id = self._ident(base) if self._ident else entity_id
            # 등록 · 삭제 줄에서는 이미 제목 · 과제로 보이는 두 항목을 되풀이하지 않는다
            fields = self.fields if action == "update" else [
                f for f in self.fields if f.key not in (self._title, self._project)
                and not (action == "create" and f.first is not None and base.get(f.key) == f.first)]
            changes = diff(conn, fields, before, after)
        except sqlite3.Error:
            raise
        except Exception:  # noqa: BLE001  이력 계산 오류 때문에 사용자의 저장이 실패하지 않게 한다
            log.exception("변경 이력 비교 실패 (%s)", self.key)
            summary = summary or "바뀐 내용을 읽지 못했습니다."
        if action == "update" and not changes and not summary:
            return 0
        return write(conn, entity=self.key, label=self.label, area=self.area, project_id=project_id, entity_id=entity_id,
                     title=title, action=action, verb=verb, summary=summary, changes=changes, need=self.need)

    def note(self, conn: sqlite3.Connection, key: Any, verb: str, *, action: str = "update", summary: str = "",
             changes: Iterable[Mapping[str, Any]] = ()) -> int:
        """표의 값은 그대로인데 이 항목에 한 일 (검토 확인 · 다른 저장소에 있는 본문 수정)."""
        row = self.row(conn, key) or {}
        return write(conn, entity=self.key, label=self.label, area=self.area, need=self.need, action=action, verb=verb,
                     project_id=self._of(self._project, row) if self._project else "", entity_id=str(key),
                     title=self._of(self._title, row), summary=summary, changes=changes)


@dataclass(frozen=True)
class Target:
    """「이 표의 이 행」. 저장소의 _exec(sql, args, ITEM.at(id)) 로 넘기면 앞뒤 값을 같은 거래에 적는다."""
    entity: Entity
    key: Any
    verb: str = ""
    summary: str = ""
    project_id: str = ""  # 표에 과제 번호가 없을 때 (계획 의견)


@contextmanager
def tracking(conn: sqlite3.Connection, *targets: Optional[Target]) -> Iterator[None]:
    """`with self._lock, self._conn, tracking(self._conn, ITEM.at(id)):` — 안에서 실행한 쓰기의 앞뒤 값을 적는다."""
    todo = [t for t in targets if t is not None]
    if todo and not conn.in_transaction:  # 앞 값을 읽은 뒤 다른 프로세스가 끼어들지 못하게 쓰기 잠금을 먼저 잡는다
        conn.execute("BEGIN IMMEDIATE")
    before = [t.entity.row(conn, t.key) for t in todo]
    yield
    for t, old in zip(todo, before):
        t.entity.write(conn, t.key, old, t.entity.row(conn, t.key), verb=t.verb, summary=t.summary, project_id=t.project_id)


# ================================================================ 읽기 · 한 줄 기록
class ChangeLog:
    """대시보드가 읽는 쪽과, 표 한 줄로 드러나지 않는 일(지시 · 승인 …)을 적는 쪽."""

    def __init__(self, db_path: Path):
        self._lock = threading.RLock()
        self._conn = db_connect(db_path)
        with self._lock, self._conn:
            ensure_schema(self._conn)

    def close(self) -> None:
        self._conn.close()

    @retry_locked
    def record(self, **row: Any) -> int:
        """write() 와 같은 항목. 아무 것도 주지 않으면 「지시 · 승인」 한 줄이다."""
        with self._lock, self._conn:
            return write(self._conn, **row)

    def requester(self) -> Who:
        """지금 요청을 보낸 사람 (이름 · 역할까지 찾아서). 모르면 이름이 비어 있다."""
        with self._lock:
            return resolve_who(self._conn)[0]

    def name_of(self, email: str) -> str:
        """이메일 → 지금 이름 (등록되지 않았으면 이메일 앞부분)."""
        with self._lock:
            return person_name(self._conn, email)

    def _rows(self, sql: str, args: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, tuple(args)).fetchall()]

    @staticmethod
    def _where(allowed: Iterable[str], auto: bool, actor: str = "", **equals: str) -> tuple[str, list[Any]]:
        needs = ["", *allowed]
        sql, args = f" WHERE need IN ({','.join('?' * len(needs))})", list(needs)
        for col, value in equals.items():
            if value:
                sql += f" AND {col} = ?"
                args.append(value)
        if actor == "ai":
            sql += " AND by_ai = 1"
        elif actor:
            sql += " AND actor_email = ?"
            args.append(actor.lower())
        if not auto:
            sql += " AND derived = ''"
        return sql, args

    def list(self, *, project_id: str = "", entity: str = "", entity_id: str = "", actor: str = "", area: str = "",
             before_id: int = 0, limit: int = 50, allowed: Iterable[str] = (), auto: bool = False,
             visible: Optional[Callable[[dict[str, Any]], bool]] = None) -> tuple[list[dict[str, Any]], int]:
        """최신순 (줄, 다음 쪽을 부를 before_id · 끝이면 0). allowed: 보는 사람이 가진 권한, visible: 볼 수 없는 줄 거르기."""
        where, args = self._where(allowed, auto, actor, project_id=project_id, entity=entity, entity_id=entity_id, area=area)
        limit = max(1, min(int(limit), 200))
        out: list[dict[str, Any]] = []
        cursor = int(before_id or 0)
        while True:
            chunk = self._rows(f"SELECT * FROM change_log{where}" + (" AND id < ?" if cursor else "")
                               + " ORDER BY id DESC LIMIT ?", [*args, *([cursor] if cursor else []), limit + 1])
            for r in chunk:
                cursor = r["id"]
                if visible is not None and not visible(r):
                    continue
                if len(out) == limit:
                    return out, out[-1]["id"]
                out.append(self._out(r))
            if len(chunk) <= limit:
                return out, 0

    def get(self, change_id: int) -> Optional[dict[str, Any]]:
        rows = self._rows("SELECT * FROM change_log WHERE id = ?", (change_id,))
        return self._out(rows[0], full=True) if rows else None

    def people(self, *, project_id: str = "", allowed: Iterable[str] = ()) -> list[str]:
        """이력에 나온 사람의 이메일 (거르기 목록). 최근에 움직인 사람부터."""
        where, args = self._where(allowed, False, project_id=project_id)
        return [r["actor_email"] for r in self._rows(
            f"SELECT actor_email, MAX(id) AS last_id FROM change_log{where} AND actor_email <> '' "
            "GROUP BY actor_email ORDER BY last_id DESC LIMIT 60", args)]

    def last_by(self, column: str, *, allowed: Iterable[str] = ()) -> dict[str, dict[str, Any]]:
        """과제(project_id) · 사람(actor_email)마다 가장 최근 변경 한 줄. 보는 사람이 볼 수 있는 줄에서 고른다."""
        if column not in ("project_id", "actor_email"):
            raise ValueError(column)
        where, args = self._where(allowed, False)
        return {r[column]: self._out(r) for r in self._rows(
            f"SELECT * FROM change_log WHERE id IN (SELECT MAX(id) FROM change_log{where} AND {column} <> '' "
            f"GROUP BY {column})", args)}

    def started_at(self) -> str:
        """이력을 남기기 시작한 시각 (첫 줄). 아직 없으면 빈 값."""
        rows = self._rows("SELECT at FROM change_log ORDER BY id LIMIT 1")
        return rows[0]["at"] if rows else ""

    def makers(self, entity: str, project_id: str = "") -> dict[str, dict[str, Any]]:
        """항목 번호 → 등록한 사람 (ai: AI 가 만들고 이 사람이 시켰다). 권한은 부르는 쪽이 이미 확인했다. 기록이 없으면 빠진다."""
        rows = self._rows("SELECT entity_id, actor_email, actor_name, by_ai FROM change_log WHERE entity = ? AND "
                          "action = 'create' AND actor_name <> ''" + (" AND project_id = ?" if project_id else ""),
                          [entity, *([project_id] if project_id else [])])
        return {r["entity_id"]: {"email": r["actor_email"], "name": r["actor_name"], "ai": bool(r["by_ai"])} for r in rows}

    @staticmethod
    def _shorten(before: str, after: str) -> tuple[str, str]:
        """긴 글 한 쌍을 달라지기 시작한 곳부터 보낸다. 앞부분만 보내면 뒤에서 바뀐 글이 그대로인 것처럼 보인다."""
        same = len(os.path.commonprefix([before, after])) if before and after else 0
        start = max(0, same - LEAD)
        a, b = (("…" if start and v else "") + v[start:start + LIST_VALUE] + ("…" if len(v) > start + LIST_VALUE else "")
                for v in (before, after))
        return a, b

    @classmethod
    def _out(cls, r: dict[str, Any], full: bool = False) -> dict[str, Any]:
        cut = False
        changes, summary = json.loads(r["changes_json"] or "[]"), r["summary"]
        if not full:
            for c in changes:
                if max(len(c["before"]), len(c["after"])) > LIST_VALUE:
                    (c["before"], c["after"]), cut = cls._shorten(c["before"], c["after"]), True
            if len(summary) > LIST_VALUE:
                summary, cut = summary[:LIST_VALUE] + "…", True
        return {"id": r["id"], "at": r["at"], "project_id": r["project_id"], "area": r["area"], "entity": r["entity"],
                "entity_id": r["entity_id"], "label": r["label"], "title": r["title"], "action": r["action"],
                "verb": r["verb"], "summary": summary, "changes": changes, "cut": cut,
                "actor": {"email": r["actor_email"], "name": r["actor_name"], "role": r["actor_role"]},
                "via": r["via"], "by_ai": bool(r["by_ai"]), "agent": r["agent"], "auto": r["derived"], "need": r["need"]}

"""Platform 4.46.0 · 회사 절차 문서 (ADR 057, 계획안 4.45 단계).

팀원이 「무엇을 어떻게 해야 하는지」를 Slack 에서 물으면 AX 는 등록된 절차 문서로만 답한다. 이 모듈은 저장과
문서 양식 · 해석 · 질문 맞추기를 맡는다. Slack 흐름은 core/procedure_helper.py, Slack 호출은 adapters/slack_procedures.py.

  procedures       절차: 이름 · 별칭 · 작성 담당 · 본문(양식 문서) · 해석 결과 · 판 · 사용 여부
  procedure_asks   받은 질문: 질문 · 질문자 · 맞춘 절차 · 결과(answered / none / empty) · 평가 · 팀장 검토 상태

절차 문서 양식(한 장짜리 글):

    # 절차 이름
    별칭: 다른 이름, 줄임말
    담당 부서: 접수 · 처리 부서
    필요 양식: 양식 이름, 양식 이름
    소요 기간: 대략의 기간
    근거: 규정 · 양식 문서 이름 | https://문서 링크
    ## 단계
    1. 첫 단계
    2. 다음 단계
    ## 유의 사항
    - 놓치기 쉬운 점

근거 줄은 하나 이상 있어야 등록된다(근거 없는 답을 내지 않기 위해). 절차 이름 · 본문은 회사 자료다.
저장소 · 시험에는 지어낸 절차만 쓰고, 실제 절차는 운영 화면 · Slack 에서 등록한다.
"""
from __future__ import annotations

import json
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from .db_utils import connect as db_connect, retry_locked

MAX_PROCEDURES = 50
MAX_BODY = 12000
MAX_QUESTION = 300
MATCH_THRESHOLD = 0.5

# 절차를 묻는 말. 이 말이 없으면 과제 지시로 본다(기존 엔진 경로).
HOWTO = re.compile(r"절차|양식|서식|방법|어떻게|순서|프로세스|과정|담당\s*부서|어디(?:에|로|서)|누구(?:한테|에게)|"
                   r"소요\s*기간|며칠|얼마나\s*걸|신고|신청|제출|접수|어떤\s*서류|필요한\s*서류")
# 절차를 묻는 말이 있어도 일을 시키는 말이면 엔진 경로로 둔다 (「시험계획서 양식으로 작성해줘」).
WORK = re.compile(r"작성해|만들어|생성해|초안|고쳐|수정해|바꿔|보내|발송|실행|돌려|분석해|검토해|번역|요약해")
PREFIX = re.compile(r"^\s*(?:절차|프로세스)\s*(?:문의|질문)?\s*[:：]\s*")
GENERIC = re.compile(r"절차|양식|서식|규정")

FIELDS = {"별칭": "aliases", "담당 부서": "dept", "담당부서": "dept", "필요 양식": "forms", "필요양식": "forms",
          "소요 기간": "duration", "소요기간": "duration", "근거": "sources", "근거 문서": "sources"}
SECTIONS = {"단계": "steps", "절차": "steps", "순서": "steps", "유의 사항": "notes", "유의사항": "notes", "주의": "notes"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _norm(text: str) -> str:
    return re.sub(r"[\s·・ㆍ,./()\[\]{}<>\"'`~!?？！:;\-_]+", "", (text or "").lower())


def _split_list(value: str) -> list[str]:
    return [p.strip() for p in re.split(r"[,，、]|\s·\s", value or "") if p.strip()]


def template_text(title: str = "") -> str:
    """빈 절차 문서. 작성 담당이 채워서 다시 올린다."""
    return "\n".join([
        f"# {title or '절차 이름'}",
        "별칭: ",
        "담당 부서: ",
        "필요 양식: ",
        "소요 기간: ",
        "근거: 규정 · 양식 문서 이름 | https://",
        "## 단계",
        "1. ",
        "2. ",
        "## 유의 사항",
        "- ",
    ])


def parse_procedure(text: str) -> tuple[dict[str, Any], list[str]]:
    """양식 문서 → 해석 결과, 고칠 점. 고칠 점이 있으면 등록하지 않는다."""
    out: dict[str, Any] = {"title": "", "aliases": [], "dept": "", "forms": [], "duration": "",
                           "sources": [], "steps": [], "notes": []}
    section = ""
    for raw in (text or "")[:MAX_BODY].splitlines():
        line = raw.strip()
        if not line:
            continue
        m = re.match(r"^(#{1,3})\s*(.+)$", line)
        if m:
            name = m.group(2).strip()
            if len(m.group(1)) == 1 and not out["title"]:
                out["title"], section = name[:120], ""
            else:
                section = SECTIONS.get(name) or SECTIONS.get(name.replace(" ", ""), "")
            continue
        m = re.match(r"^([가-힣 ]{2,6})\s*[:：]\s*(.*)$", line)
        if m and m.group(1).strip() in FIELDS and not section:
            key, value = FIELDS[m.group(1).strip()], m.group(2).strip()
            if key in ("aliases", "forms"):
                out[key] += _split_list(value)
            elif key == "sources":
                label, _, url = value.partition("|")
                label, url = label.strip(), url.strip()
                if url and not re.match(r"^https?://\S+$", url):
                    url = ""
                if label and label != "규정 · 양식 문서 이름":
                    out["sources"].append({"label": label[:200], "url": url[:500]})
            else:
                out[key] = value[:200]
            continue
        if section in ("steps", "notes"):
            item = re.sub(r"^(?:\d+[.)]|[-•·*])\s*", "", line).strip()
            if item:
                out[section].append(item[:400])
    errors: list[str] = []
    if not out["title"]:
        errors.append("첫 줄에 「# 절차 이름」이 필요합니다.")
    if not out["steps"]:
        errors.append("「## 단계」 아래에 단계를 한 줄 이상 적어 주세요.")
    if not out["sources"]:
        errors.append("「근거:」 줄에 규정이나 양식 문서를 하나 이상 적어 주세요. 근거 없이는 답하지 않습니다.")
    out["aliases"] = list(dict.fromkeys(a[:60] for a in out["aliases"]))[:10]
    out["forms"] = list(dict.fromkeys(f[:120] for f in out["forms"]))[:10]
    out["steps"], out["notes"], out["sources"] = out["steps"][:20], out["notes"][:10], out["sources"][:5]
    return out, errors


def _grams(text: str) -> set[str]:
    t = _norm(text)
    return {t[i:i + 2] for i in range(len(t) - 1)} if len(t) > 1 else ({t} if t else set())


def match_score(question: str, names: Iterable[str]) -> float:
    """질문과 절차 이름 · 별칭이 얼마나 맞는지 0~1. 이름이 질문 안에 통째로 있으면 1."""
    q = _norm(question)
    qg = _grams(question)
    best = 0.0
    for name in names:
        n = _norm(name)
        if not n:
            continue
        if n in q:
            return 1.0
        ng = _grams(name)
        if ng:
            best = max(best, len(ng & qg) / len(ng))
    return best


def is_procedure_question(text: str) -> bool:
    t = (text or "").strip()
    if PREFIX.match(t):
        return True
    return bool(HOWTO.search(t)) and not WORK.search(t)


def strip_prefix(text: str) -> str:
    return PREFIX.sub("", (text or "").strip()).strip()


class Procedures:
    def __init__(self, db_path: Path):
        self._lock = threading.RLock()
        self._conn = db_connect(Path(db_path))
        with self._lock, self._conn:
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS procedures (
                    id           TEXT PRIMARY KEY,
                    title        TEXT NOT NULL,
                    sort_order   INTEGER NOT NULL DEFAULT 0,
                    aliases_json TEXT NOT NULL DEFAULT '[]',
                    owner_email  TEXT NOT NULL DEFAULT '',
                    body         TEXT NOT NULL DEFAULT '',
                    parsed_json  TEXT NOT NULL DEFAULT '{}',
                    version      INTEGER NOT NULL DEFAULT 0,
                    active       INTEGER NOT NULL DEFAULT 1,
                    created_by   TEXT NOT NULL DEFAULT '',
                    created_at   TEXT NOT NULL,
                    updated_by   TEXT NOT NULL DEFAULT '',
                    updated_at   TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS procedure_asks (
                    id           TEXT PRIMARY KEY,
                    question     TEXT NOT NULL,
                    email        TEXT NOT NULL DEFAULT '',
                    slack_user   TEXT NOT NULL DEFAULT '',
                    place        TEXT NOT NULL DEFAULT '',
                    procedure_id TEXT NOT NULL DEFAULT '',
                    version      INTEGER NOT NULL DEFAULT 0,
                    outcome      TEXT NOT NULL,
                    rating       TEXT NOT NULL DEFAULT '',
                    rating_note  TEXT NOT NULL DEFAULT '',
                    rated_at     TEXT NOT NULL DEFAULT '',
                    review       TEXT NOT NULL DEFAULT '',
                    reviewed_by  TEXT NOT NULL DEFAULT '',
                    created_at   TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS ix_procedure_asks_review ON procedure_asks(review, created_at);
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
    def _out(row: dict[str, Any]) -> dict[str, Any]:
        d = dict(row)
        d["aliases"] = json.loads(d.pop("aliases_json") or "[]")
        d["parsed"] = json.loads(d.pop("parsed_json") or "{}")
        d["active"] = bool(d["active"])
        d["ready"] = bool(d["version"])
        return d

    # ------------------------------------------------------------------ 절차
    def list(self, *, include_inactive: bool = False) -> list[dict[str, Any]]:
        sql = "SELECT * FROM procedures" + ("" if include_inactive else " WHERE active=1") + " ORDER BY sort_order, created_at"
        return [self._out(r) for r in self._rows(sql)]

    def get(self, pid: str) -> Optional[dict[str, Any]]:
        rows = self._rows("SELECT * FROM procedures WHERE id=?", (pid,))
        return self._out(rows[0]) if rows else None

    def add(self, titles: Iterable[str], *, by: str = "") -> list[dict[str, Any]]:
        have = {_norm(p["title"]) for p in self.list(include_inactive=True)}
        start = len(have)
        added: list[dict[str, Any]] = []
        for title in titles:
            title = (title or "").strip()[:120]
            if not title or _norm(title) in have:
                continue
            if start + len(added) >= MAX_PROCEDURES:
                raise ValueError(f"절차는 {MAX_PROCEDURES}건까지 등록할 수 있습니다.")
            pid, now = f"pr_{uuid.uuid4().hex[:10]}", _now()
            self._exec("INSERT INTO procedures(id, title, sort_order, created_by, created_at, updated_by, updated_at) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?)", (pid, title, start + len(added), by, now, by, now))
            have.add(_norm(title))
            added.append(self.get(pid))  # type: ignore[arg-type]
        return added

    def update(self, pid: str, *, title: Optional[str] = None, aliases: Optional[list[str]] = None,
               owner: Optional[str] = None, active: Optional[bool] = None, by: str = "") -> dict[str, Any]:
        cur = self.get(pid)
        if cur is None:
            raise KeyError(pid)
        if title is not None:
            title = title.strip()[:120]
            if not title:
                raise ValueError("절차 이름이 필요합니다.")
            if any(_norm(p["title"]) == _norm(title) and p["id"] != pid for p in self.list(include_inactive=True)):
                raise ValueError("같은 이름의 절차가 이미 있습니다.")
        self._exec("UPDATE procedures SET title=?, aliases_json=?, owner_email=?, active=?, updated_by=?, updated_at=? "
                   "WHERE id=?",
                   (title if title is not None else cur["title"],
                    json.dumps(aliases if aliases is not None else cur["aliases"], ensure_ascii=False),
                    (owner or "").strip().lower() if owner is not None else cur["owner_email"],
                    int(active) if active is not None else int(cur["active"]), by, _now(), pid))
        return self.get(pid)  # type: ignore[return-value]

    def set_body(self, pid: str, body: str, *, by: str = "") -> tuple[dict[str, Any], list[str]]:
        """본문을 양식대로 해석해 새 판으로 올린다. 고칠 점이 있으면 저장하지 않고 고칠 점만 돌려준다."""
        cur = self.get(pid)
        if cur is None:
            raise KeyError(pid)
        parsed, errors = parse_procedure(body)
        if errors:
            return cur, errors
        aliases = list(dict.fromkeys(cur["aliases"] + parsed["aliases"]))[:10]
        self._exec("UPDATE procedures SET body=?, parsed_json=?, aliases_json=?, version=version+1, updated_by=?, "
                   "updated_at=? WHERE id=?",
                   (body[:MAX_BODY], json.dumps(parsed, ensure_ascii=False), json.dumps(aliases, ensure_ascii=False),
                    by, _now(), pid))
        return self.get(pid), []  # type: ignore[return-value]

    def owned_by(self, email: str) -> list[dict[str, Any]]:
        em = (email or "").lower()
        return [p for p in self.list() if em and p["owner_email"] == em]

    def best_match(self, question: str) -> tuple[Optional[dict[str, Any]], float]:
        best, score = None, 0.0
        for p in self.list():
            s = match_score(question, [p["title"], *p["aliases"]])
            if s > score:
                best, score = p, s
        return (best, score) if score >= MATCH_THRESHOLD else (None, score)

    # ------------------------------------------------------------------ 질문 기록 · 평가 · 검토
    def log_ask(self, question: str, *, email: str = "", slack_user: str = "", place: str = "",
                procedure: Optional[dict[str, Any]] = None, outcome: str) -> dict[str, Any]:
        aid = f"pq_{uuid.uuid4().hex[:10]}"
        review = "open" if outcome != "answered" else ""
        self._exec("INSERT INTO procedure_asks(id, question, email, slack_user, place, procedure_id, version, outcome, "
                   "review, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (aid, question[:MAX_QUESTION], (email or "").lower(), slack_user, place,
                    (procedure or {}).get("id", ""), int((procedure or {}).get("version") or 0), outcome, review, _now()))
        return self.ask(aid)  # type: ignore[return-value]

    def ask(self, aid: str) -> Optional[dict[str, Any]]:
        rows = self._rows("SELECT * FROM procedure_asks WHERE id=?", (aid,))
        return rows[0] if rows else None

    def rate(self, aid: str, rating: str, *, email: str, note: str = "") -> dict[str, Any]:
        """질문한 사람만 평가한다. 「부정확함」은 팀장 검토 목록에 올린다. 다시 누르면 덮어쓴다."""
        cur = self.ask(aid)
        if cur is None:
            raise KeyError(aid)
        if rating not in ("helpful", "inaccurate"):
            raise ValueError("평가는 helpful · inaccurate 중 하나입니다.")
        if cur["email"] and cur["email"] != (email or "").lower():
            raise PermissionError("질문한 사람만 평가할 수 있습니다.")
        review = "open" if rating == "inaccurate" else ("" if cur["outcome"] == "answered" else cur["review"])
        self._exec("UPDATE procedure_asks SET rating=?, rating_note=?, rated_at=?, review=? WHERE id=?",
                   (rating, note[:500], _now(), review, aid))
        return self.ask(aid)  # type: ignore[return-value]

    def open_reviews(self, limit: int = 50) -> list[dict[str, Any]]:
        return self._rows("SELECT * FROM procedure_asks WHERE review='open' ORDER BY created_at DESC LIMIT ?", (limit,))

    def close_review(self, aid: str, *, by: str = "") -> dict[str, Any]:
        if self.ask(aid) is None:
            raise KeyError(aid)
        self._exec("UPDATE procedure_asks SET review='done', reviewed_by=? WHERE id=?", (by, aid))
        return self.ask(aid)  # type: ignore[return-value]

    def stats(self) -> dict[str, int]:
        rows = self._rows("SELECT outcome, rating, review FROM procedure_asks")
        return {"asked": len(rows), "answered": sum(r["outcome"] == "answered" for r in rows),
                "helpful": sum(r["rating"] == "helpful" for r in rows),
                "inaccurate": sum(r["rating"] == "inaccurate" for r in rows),
                "open": sum(r["review"] == "open" for r in rows)}

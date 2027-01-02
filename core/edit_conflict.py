"""Platform 4.86.0: 동시 수정 · 개인 초안 보존 · 영향 재검사 공통 규칙 (RD-AX 5.0 작업 단위 09, ADR 086).

두 사람이 같은 자료를 연달아 고칠 때 모든 편집기가 같은 판정을 하도록 한 곳에 모은다.

- 판정은 필드(문단 · 항목 칸) 단위의 세 값 대조다. 편집을 시작할 때 읽은 값(base), 지금 저장된 값(current), 내 입력(mine).
  · mine 이 current 와 같으면 추가 저장 없이 「이미 같은 값」.
  · current 가 base 와 같으면(그 사이 아무도 안 고침) 내 값을 반영한다. 다른 사람이 다른 칸을 고쳤어도 합쳐진다.
  · 둘 다 아니면 충돌이다. 먼저 저장된 값은 그대로 두고, 세 값을 돌려준다.
- 한 요청은 한 묶음이다. 충돌이 하나라도 있으면 아무것도 저장하지 않는다(일부만 바뀐 채 남지 않게). 대신 내 입력은
  본인만 보는 개인 초안으로 서버에 남긴다(브라우저 영구 저장소에 평문으로 두지 않는다).
- 숫자는 평균 내지 않는다. 「3.0」과 「3」은 같은 값, 앞뒤 빈칸 · 줄바꿈 차이는 같은 문장으로 본다.
- 편집 시작 값이 없는 옛 요청은 보호된 기록을 덮지 못한다(base_required). 다시 불러오라는 안내와 함께 초안을 남긴다.
- 409 응답 본문 모양은 detail() 하나로 만든다: code · message · conflicts[{field, label, base, current, mine, by, at}] · version · draft.

영향 재검사(recheck)는 한 판단이 읽은 필드(context_ref 의 depends_on)와 바뀐 필드의 교집합만 다시 본다.
단가만 바뀌면 형상 판단은 그대로이고, 관계가 확인되지 않은 변경은 「영향 없음」이 아니라 「현재판 확인 필요」다.
"""
from __future__ import annotations

import json
import secrets
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional

from .db_utils import connect, retry_locked

DRAFT_DAYS = 30          # 개인 초안 보관 기간
DRAFTS_PER_OWNER = 200   # 한 사람이 남길 수 있는 초안 수 (오래된 것부터 지운다)
MINE_LIMIT = 20_000      # 초안 한 건의 글자 수 한도 (JSON 기준)

KINDS = {"charter": "과제 핵심 목표", "plan": "과제 계획", "plan_stage": "과제 계획 단계", "baseline_item": "기준판 작업안 항목"}


# ================================================================ 값 비교
def _norm(value: Any) -> Any:
    if isinstance(value, str):
        text = " ".join(value.split())
        try:
            d = Decimal(text.replace(",", ""))
        except (InvalidOperation, ValueError):
            return text
        return format(d.normalize(), "f") if d.is_finite() else text
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        d = Decimal(str(value))
        return format(d.normalize(), "f") if d.is_finite() else str(value)
    if isinstance(value, Mapping):
        return {str(k): _norm(v) for k, v in value.items() if v not in (None, "")}
    if isinstance(value, (list, tuple)):
        return [_norm(v) for v in value]
    return value


def same_value(a: Any, b: Any) -> bool:
    """정규화한 값이 같은가. 빈 문자열과 None 은 같다. 숫자 표기 차이(3.0 · 3 · 1,000)는 같다."""
    na, nb = _norm(a), _norm(b)
    if na in ("", None) and nb in ("", None):
        return True
    return na == nb


# ================================================================ 세 값 대조
@dataclass
class Merge:
    apply: dict[str, Any] = field(default_factory=dict)      # 반영할 칸
    same: list[str] = field(default_factory=list)            # 이미 같은 값
    conflicts: list[dict[str, Any]] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)       # 내가 고치지 않은 칸 (mine == base)

    @property
    def ok(self) -> bool:
        return not self.conflicts


def merge(base: Mapping[str, Any], current: Mapping[str, Any], mine: Mapping[str, Any], *,
          labels: Optional[Mapping[str, str]] = None, meta: Optional[Mapping[str, Mapping[str, Any]]] = None,
          constraint: Optional[Callable[[dict[str, Any]], Optional[str]]] = None) -> Merge:
    """mine 의 칸마다 세 값을 대조한다. base 에 없는 칸은 편집 시작 값을 모르는 것이므로, current 와 다르면 충돌로 본다.

    meta[field] = {"by", "at"}: 현재 값을 누가 언제 저장했는지(알 때만).
    constraint(merged) → 문장: 칸은 서로 달라도 합친 결과가 업무 규칙을 어기면(시작일 > 종료일 등) 합치지 않는다.
    """
    labels, meta = labels or {}, meta or {}
    out = Merge()
    for key, value in mine.items():
        cur = current.get(key)
        if key in base and same_value(value, base[key]) and not same_value(value, cur):
            out.unchanged.append(key)  # 나는 이 칸을 고치지 않았다. 그 사이 남이 고친 값을 지키고 내 옛 값으로 되돌리지 않는다
            continue
        if same_value(value, cur):
            out.same.append(key)
            continue
        if key in base and same_value(cur, base[key]):
            out.apply[key] = value
            continue
        out.conflicts.append({"field": key, "label": labels.get(key, key), "base": base.get(key), "current": cur, "mine": value,
                              **{k: v for k, v in (meta.get(key) or {}).items() if k in ("by", "at") and v}})
    if out.ok and out.apply and constraint is not None:
        merged = {**dict(current), **out.apply}
        why = constraint(merged)
        # 내 입력만으로도 어긋나면 내 입력의 오류(400)이지 동시 수정 충돌이 아니다. 호출부의 검사에 맡긴다
        if why and not constraint({**dict(current), **dict(base), **dict(mine)}):
            out.conflicts = [{"field": "*", "label": why, "base": None, "current": None, "mine": None, "rule": True}]
    return out


# ================================================================ 409 응답 본문
CODES = {
    "edit_conflict": "다른 사람이 같은 곳을 먼저 저장했습니다. 처음 값 · 현재 팀 값 · 내 입력을 비교해 주세요. 내 입력은 내 초안에 남겨 두었습니다.",
    "base_required": "화면이 오래되어 편집을 시작한 값을 알 수 없습니다. 다시 불러온 뒤 저장해 주세요. 내 입력은 내 초안에 남겨 두었습니다.",
    "target_gone": "고치던 곳을 다른 사람이 지웠습니다. 자동으로 되살리지 않습니다. 내 입력은 내 초안에 남겨 두었습니다.",
    "sealed": "그 사이 승인되어 더는 고칠 수 없습니다. 새 작업안에서 내 수정분과 비교해 주세요. 내 입력은 내 초안에 남겨 두었습니다.",
    "rule": "칸은 서로 달라도 합치면 규칙에 맞지 않아 저장하지 않았습니다. 내 입력은 내 초안에 남겨 두었습니다.",
}


def detail(code: str, *, conflicts: Iterable[Mapping[str, Any]] = (), version: Any = None, draft: Optional[Mapping[str, Any]] = None,
           message: str = "", **extra: Any) -> dict[str, Any]:
    """모든 편집기의 충돌 응답(409 detail) 모양."""
    return {"code": code, "message": message or CODES.get(code, CODES["edit_conflict"]), "conflicts": [dict(c) for c in conflicts],
            "version": version, "draft": dict(draft) if draft else None, **extra}


class EditConflict(Exception):
    """저장하지 않았다. body 는 detail() 의 결과."""

    def __init__(self, body: Mapping[str, Any]):
        super().__init__(str(body.get("message") or ""))
        self.body = dict(body)


# ================================================================ 개인 초안
DDL = (
    """CREATE TABLE IF NOT EXISTS edit_drafts (
        id TEXT PRIMARY KEY, owner TEXT NOT NULL, project_id TEXT NOT NULL, kind TEXT NOT NULL, target_id TEXT NOT NULL,
        label TEXT NOT NULL DEFAULT '', mine_json TEXT NOT NULL, base_json TEXT NOT NULL DEFAULT '{}', reason TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE (owner, project_id, kind, target_id))""",
    "CREATE INDEX IF NOT EXISTS idx_edit_drafts_owner ON edit_drafts(owner, project_id)",
    # 칸마다 마지막으로 저장한 사람 · 시각. 세 값 화면의 「B · 10:00:03」과, 편집 시작 값이 없는 옛 요청의 허용 범위 판정에 쓴다
    """CREATE TABLE IF NOT EXISTS edit_stamps (
        project_id TEXT NOT NULL, kind TEXT NOT NULL, target_id TEXT NOT NULL, field TEXT NOT NULL, by TEXT NOT NULL, at TEXT NOT NULL,
        PRIMARY KEY (project_id, kind, target_id, field))""",
)


def legacy_blocked(current: Mapping[str, Any], mine: Mapping[str, Any], stamps: Mapping[str, Mapping[str, Any]], me: str) -> list[str]:
    """편집 시작 값 없이 온 옛 요청이 덮으면 안 되는 칸. 다른 사람이 새 규칙으로 저장해 둔 칸을 다른 값으로 바꾸려 할 때다.
    내가 마지막으로 저장한 칸, 아무도 새 규칙으로 저장한 적 없는 칸, 같은 값으로 보내는 칸은 종전처럼 받는다."""
    out = []
    for key, value in mine.items():
        st = stamps.get(key) or {}
        if same_value(value, current.get(key)) or not st.get("by") or st["by"] == (me or "").lower():
            continue
        out.append(key)
    return out


def _now() -> datetime:
    return datetime.now(timezone.utc)


class EditDrafts:
    """본인만 보는 개인 초안. 팀 기록이 아니므로 변경 이력 · 알림 · 검색에 나오지 않는다.

    owner 는 불변 계정 번호(ADR 078)를 쓴다. 메일을 바꿔도 초안이 따라간다. 같은 대상에는 한 건만 남긴다(나중 입력이 앞 입력을 덮는다).
    """

    def __init__(self, db_path: Path):
        self._db = Path(db_path)
        with closing(connect(self._db)) as conn, conn:
            for stmt in DDL:
                conn.execute(stmt)

    @staticmethod
    def _row(r: Any) -> dict[str, Any]:
        return {"id": r[0], "project_id": r[2], "kind": r[3], "kind_label": KINDS.get(r[3], r[3]), "target_id": r[4], "label": r[5],
                "mine": json.loads(r[6]), "base": json.loads(r[7]), "reason": r[8], "created_at": r[9], "updated_at": r[10]}

    @retry_locked
    def keep(self, owner: str, project_id: str, kind: str, target_id: str, mine: Mapping[str, Any], *,
             base: Optional[Mapping[str, Any]] = None, label: str = "", reason: str = "") -> dict[str, Any]:
        if not owner:
            raise ValueError("초안 주인을 알 수 없습니다.")
        if kind not in KINDS:
            raise ValueError("초안 종류를 알 수 없습니다.")
        mine_json = json.dumps(dict(mine), ensure_ascii=False, default=str)
        base_json = json.dumps(dict(base or {}), ensure_ascii=False, default=str)
        if len(mine_json) > MINE_LIMIT or len(base_json) > MINE_LIMIT:
            raise ValueError("초안이 너무 깁니다.")
        now = _now().isoformat()
        with closing(connect(self._db)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM edit_drafts WHERE updated_at < ?", ((_now() - timedelta(days=DRAFT_DAYS)).isoformat(),))
            conn.execute(
                "INSERT INTO edit_drafts(id, owner, project_id, kind, target_id, label, mine_json, base_json, reason, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(owner, project_id, kind, target_id) DO UPDATE SET label=excluded.label, "
                "mine_json=excluded.mine_json, base_json=excluded.base_json, reason=excluded.reason, updated_at=excluded.updated_at",
                ("edr_" + secrets.token_hex(8), owner, project_id, kind, str(target_id)[:120], label[:120], mine_json, base_json,
                 reason[:40], now, now))
            conn.execute("DELETE FROM edit_drafts WHERE owner=? AND id NOT IN (SELECT id FROM edit_drafts WHERE owner=? "
                         "ORDER BY updated_at DESC LIMIT ?)", (owner, owner, DRAFTS_PER_OWNER))
            r = conn.execute("SELECT * FROM edit_drafts WHERE owner=? AND project_id=? AND kind=? AND target_id=?",
                             (owner, project_id, kind, str(target_id)[:120])).fetchone()
        return self._row(r)

    def list(self, owner: str, project_id: str = "", kind: str = "", target_id: str = "") -> list[dict[str, Any]]:
        if not owner:
            return []
        sql, args = "SELECT * FROM edit_drafts WHERE owner=? AND updated_at >= ?", [owner, (_now() - timedelta(days=DRAFT_DAYS)).isoformat()]
        for col, val in (("project_id", project_id), ("kind", kind), ("target_id", target_id)):
            if val:
                sql += f" AND {col}=?"
                args.append(val)
        with closing(connect(self._db)) as conn:
            return [self._row(r) for r in conn.execute(sql + " ORDER BY updated_at DESC LIMIT 100", tuple(args)).fetchall()]

    @retry_locked
    def drop(self, owner: str, draft_id: str) -> bool:
        with closing(connect(self._db)) as conn, conn:
            return conn.execute("DELETE FROM edit_drafts WHERE owner=? AND id=?", (owner, draft_id)).rowcount > 0

    # ------------------------------------------------------------ 칸별 저장자
    @retry_locked
    def stamp(self, project_id: str, kind: str, target_id: str, fields: Iterable[str], by: str) -> None:
        fields = [f for f in fields if f]
        if not fields:
            return
        at = _now().isoformat()
        with closing(connect(self._db)) as conn, conn:
            conn.executemany("INSERT INTO edit_stamps(project_id, kind, target_id, field, by, at) VALUES (?,?,?,?,?,?) "
                             "ON CONFLICT(project_id, kind, target_id, field) DO UPDATE SET by=excluded.by, at=excluded.at",
                             [(project_id, kind, str(target_id)[:120], f, (by or "").lower(), at) for f in fields])

    def stamps(self, project_id: str, kind: str, target_id: str) -> dict[str, dict[str, str]]:
        with closing(connect(self._db)) as conn:
            rows = conn.execute("SELECT field, by, at FROM edit_stamps WHERE project_id=? AND kind=? AND target_id=?",
                                (project_id, kind, str(target_id)[:120])).fetchall()
        return {r[0]: {"by": r[1], "at": r[2]} for r in rows}

    @retry_locked
    def drop_target(self, owner: str, project_id: str, kind: str, target_id: str) -> None:
        """내 값이 팀에 반영되었으면 그 대상의 초안은 할 일이 끝났다."""
        if not owner:
            return
        with closing(connect(self._db)) as conn, conn:
            conn.execute("DELETE FROM edit_drafts WHERE owner=? AND project_id=? AND kind=? AND target_id=?",
                         (owner, project_id, kind, str(target_id)[:120]))


# ================================================================ 영향 재검사 (context_ref)
# 바뀐 정보의 종류 (설계안 6.4 표)
CHANGE_KINDS = ("display", "attribute", "removed", "unknown")
STATES = {
    "keep": "그대로 유효",
    "recheck": "다시 확인",          # 판단이 읽은 칸이 바뀌었다
    "confirm": "현재판 확인 필요",    # 관계를 모르는 변경 (새 항목이 기존 항목을 대체했는지 등)
    "hidden": "노출 중지",            # 대상 삭제 · 공개 범위 축소
}


def context_ref(target: str, version: Any, depends_on: Iterable[str], *, read: Iterable[str] = (), grant: Any = None,
                note: str = "") -> dict[str, Any]:
    """한 판단(계산 · 검토 · AI 답)이 기대고 있는 자료. 실행을 시작할 때 고정하고 반영 전에 다시 본다."""
    return {"target": target, "version": version, "depends_on": sorted(set(depends_on)), "read": sorted(set(read) | set(depends_on)),
            "grant": grant, "note": note}


def recheck(refs: Iterable[Mapping[str, Any]], changes: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """바뀐 칸과 각 판단이 기대는 칸의 교집합만 다시 확인하게 한다.

    changes: [{"target", "field", "kind": display|attribute|removed|unknown, "by"?, "at"?, "before"?, "after"?}]
      - display: 표시만 바뀜(별칭 · 제목). 판단은 유지한다.
      - attribute: 값이 바뀜. 판단이 그 칸을 읽었으면 다시 확인.
      - removed: 대상 삭제 · 접근 회수. 그 대상에 기댄 판단은 노출을 멈춘다.
      - unknown: 관계를 모르는 변경(새 커넥터가 기존 J2 를 대체했는지 불명). 그 대상을 읽은 판단은 현재판 확인 필요.
    돌려주는 줄마다 state 와 판단 근거(evidence: 어느 칸이 누구에 의해 어떻게 바뀌었는지)를 단다.
    """
    changes = list(changes)
    out = []
    for ref in refs:
        mine = [c for c in changes if c.get("target") == ref.get("target")]
        deps, read = set(ref.get("depends_on") or ()), set(ref.get("read") or ())
        hit = [c for c in mine if c.get("kind") == "attribute" and c.get("field") in deps]
        gone = [c for c in mine if c.get("kind") == "removed"]
        blind = [c for c in mine if c.get("kind") == "unknown" and (not read or c.get("field") in read or c.get("field") in ("", "*", None))]
        state = "hidden" if gone else "recheck" if hit else "confirm" if blind else "keep"
        why = gone or hit or blind
        out.append({**dict(ref), "state": state, "state_label": STATES[state],
                    "evidence": [{k: c[k] for k in ("field", "kind", "by", "at", "before", "after") if k in c} for c in why],
                    "untouched": sorted({c.get("field") for c in mine if c not in why and c.get("field")})})
    return out

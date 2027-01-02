"""Engine 4.14.0: 과제 기준판과 변경 영향 (통합 실행계획안 01장, BASE-01 · BASE-02, ADR 064).
Engine 4.15.0: 회로 · 부품 연결표에서 읽은 부품 · 신호를 한꺼번에 넣는다(HW-02, ADR 067, core/board_link.py).

한 과제의 회로 · 기구 · 펌웨어 · 시험 · 구매가 같은 판본을 보게 하는 기준 저장소다.

- 기준판은 보드 판본(A판 · B판)마다 따로 쌓인다. 조회는 늘 기준판 번호 하나에서 시작해 그 안의 항목만 읽으므로 판본이 섞이지 않는다.
- 승인한 기준판은 고칠 수 없다(DB 트리거). 바꾸려면 새 작업안을 열고, 이전 승인은 이전 내용에만 남는다.
- 항목마다 「무엇이 바뀌면 다시 확인할지」(관계)를 사람이 확인해 둔다. 규칙은 후보만 제안한다.
- 변경 영향은 바뀐 항목이 아니라 바뀐 칸의 성격(위치 · 단가 · 동작 …)을 따라 계산한다. 그래서 커넥터를 옮긴 것과 단가를 고친 것의 결과가 다르다.
- 관계를 확인하지 않은 항목은 「영향 없음」이 아니라 「미확인」이다.
- 파일 생성 · 읽음 · 검증 · 승인은 서로 다른 값이다. 하나가 다른 하나를 대신하지 않는다.
"""
from __future__ import annotations

import json
import re
import secrets
import uuid
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from html import escape
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from . import change_log
from .db_utils import connect, retry_locked
from .design_ir import semantic_hash

# 바뀐 칸의 성격. 영향은 이 낱말을 따라 퍼진다
ASPECTS = {"behavior": "동작 · 시간", "signal": "핀 · 극성", "part": "품번 · 정격", "place": "위치", "size": "형상 · 높이",
           "price": "단가 · 금액", "code": "펌웨어 내용", "result": "시험 결과", "content": "문서 내용"}

# 항목 종류: 이름, 칸 (열쇠, 이름, 단위, 성격, 숫자인지), 붙인 파일이 바뀌었을 때의 성격
KINDS: dict[str, dict[str, Any]] = {
    "requirement": {"label": "요구 · 동작 조건", "file": ("behavior",), "fields": (
        ("value", "값", "", "behavior", False), ("tolerance", "허용 범위", "", "behavior", False), ("condition", "조건", "", "behavior", False))},
    "signal": {"label": "핀 · 신호", "file": ("signal",), "fields": (
        ("pin", "핀", "", "signal", False), ("function", "기능", "", "signal", False),
        ("active_level", "활성 극성", "", "signal", False), ("initial", "초기 상태", "", "signal", False))},
    "part": {"label": "부품", "file": ("part", "size"), "fields": (
        ("mpn", "품번", "", "part", False), ("manufacturer", "제조사", "", "part", False), ("value", "값", "", "part", False),
        ("rating", "정격", "", "part", False), ("footprint", "풋프린트", "", "part", False),
        ("x_mm", "X 좌표", "mm", "place", True), ("y_mm", "Y 좌표", "mm", "place", True), ("rotation_deg", "회전", "°", "place", True),
        ("side", "부품면", "", "place", False), ("height_mm", "높이", "mm", "size", True),
        # 4.92.0: 평면 검토(단위 13)가 읽는 외형 폭. 좌표와 같은 보드 좌표계의 값
        ("size_x_mm", "외형 X 폭", "mm", "size", True), ("size_y_mm", "외형 Y 폭", "mm", "size", True),
        ("unit_price", "단가", "원", "price", True), ("supplier", "공급처", "", "price", False),
        # 4.15.0: 미실장과 핀 연결(「1 GND · 2 LED_EN」). 핀 순서나 연결이 바뀌면 「핀 · 극성」 변경이다
        ("dnp", "미실장", "", "part", False), ("nets", "핀 연결", "", "signal", False))},
    "board": {"label": "기판 · 회로 파일", "file": ("signal", "part", "place", "size"), "fields": ()},
    "mech": {"label": "기구 파일", "file": ("place", "size"), "fields": (
        ("dimension", "주요 치수", "", "size", False), ("max_height_mm", "부품 높이 한도", "mm", "size", True),
        # 4.92.0: 개구 · 기구 특징의 중심과 폭(보드 좌표계). 평면 검토(단위 13)가 부품 좌표와 같은 축에서 견준다
        ("x_mm", "중심 X 좌표", "mm", "place", True), ("y_mm", "중심 Y 좌표", "mm", "place", True),
        ("size_x_mm", "X 폭", "mm", "size", True), ("size_y_mm", "Y 폭", "mm", "size", True))},
    "firmware": {"label": "펌웨어", "file": ("code",), "fields": ()},
    "test": {"label": "시험", "file": ("result",), "fields": (("criteria", "합격 기준", "", "result", False),)},
    "doc": {"label": "도면 · 조립 문서", "file": ("content",), "fields": ()},
    "cost": {"label": "견적 · 구매", "file": ("price",), "fields": (
        ("amount", "금액", "원", "price", True), ("qty", "수량", "", "price", True))},
    "record": {"label": "회의 · 참고 기록", "file": ("content",), "fields": ()},
}

# 관계 후보: 받는 종류 ← (바뀌는 종류, 성격). 계획안 01장 3절의 표를 종류 사이의 관계로 옮긴 것이며 사람이 확인해야 효력이 생긴다
RULES: dict[str, tuple[tuple[str, tuple[str, ...]], ...]] = {
    "requirement": (),
    "signal": (("part", ("part", "signal")),),
    "part": (),
    "board": (("signal", ("signal",)), ("part", ("part", "place", "size", "signal"))),
    "mech": (("part", ("part", "place", "size")), ("board", ("place", "size"))),
    "firmware": (("requirement", ("behavior",)), ("signal", ("signal",)), ("part", ("part",))),
    "test": (("requirement", ("behavior",)), ("signal", ("signal",)), ("part", ("part",)), ("firmware", ("code",))),
    "doc": (("part", ("part", "place", "size")), ("board", ("part", "place", "size")), ("mech", ("place", "size"))),
    "cost": (("part", ("part", "price")), ("cost", ("price",))),
    "record": (),
}

SOURCES = {"design_file": "설계함", "fw_source": "펌웨어 소스", "artifact": "산출물", "input": "입력자료"}
SEALED = "승인한 기준판은 고칠 수 없습니다. 새 작업안을 열어 주세요."
MAX_ITEMS = 300
LONG = {"nets": 2000}  # 칸 글자 수 한도. 나머지는 300자
_KEY = re.compile(r"[^0-9A-Za-z가-힣._-]+")

_DDL = (
    """CREATE TABLE IF NOT EXISTS baselines (
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL, board TEXT NOT NULL, board_rev TEXT NOT NULL, seq INTEGER NOT NULL,
        status TEXT NOT NULL, work_id TEXT NOT NULL UNIQUE, parent_id TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL DEFAULT '',
        version INTEGER NOT NULL DEFAULT 1, created_by TEXT NOT NULL, created_at TEXT NOT NULL,
        approved_by TEXT NOT NULL DEFAULT '', approved_role TEXT NOT NULL DEFAULT '', approved_at TEXT NOT NULL DEFAULT '',
        approve_note TEXT NOT NULL DEFAULT '', fingerprint TEXT NOT NULL DEFAULT '', impact_json TEXT NOT NULL DEFAULT '',
        UNIQUE (project_id, board, board_rev, seq))""",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_baseline_one_draft ON baselines(project_id, board, board_rev) WHERE status = 'draft'",
    """CREATE TABLE IF NOT EXISTS baseline_items (
        baseline_id TEXT NOT NULL, item_key TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL,
        fields_json TEXT NOT NULL DEFAULT '{}', source_json TEXT NOT NULL DEFAULT '{}', evidence TEXT NOT NULL DEFAULT '',
        deps_json TEXT NOT NULL DEFAULT '[]', covers_json TEXT NOT NULL DEFAULT '[]', deps_by TEXT NOT NULL DEFAULT '',
        deps_at TEXT NOT NULL DEFAULT '', set_by TEXT NOT NULL, set_at TEXT NOT NULL, PRIMARY KEY (baseline_id, item_key))""",
    # 읽음 · 검증 · 재확인은 사람이 본 내용 지문에 묶는다. 내용이 달라지면 이전 표시는 저절로 효력을 잃는다
    """CREATE TABLE IF NOT EXISTS baseline_marks (
        project_id TEXT NOT NULL, board TEXT NOT NULL, board_rev TEXT NOT NULL, item_key TEXT NOT NULL DEFAULT '',
        mark TEXT NOT NULL, fingerprint TEXT NOT NULL, email TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', at TEXT NOT NULL,
        PRIMARY KEY (project_id, board, board_rev, item_key, mark, fingerprint, email))""",
    "CREATE TRIGGER IF NOT EXISTS baseline_sealed_update BEFORE UPDATE ON baselines WHEN OLD.status <> 'draft' "
    f"BEGIN SELECT RAISE(ABORT, '{SEALED}'); END",
    "CREATE TRIGGER IF NOT EXISTS baseline_sealed_delete BEFORE DELETE ON baselines WHEN OLD.status <> 'draft' "
    f"BEGIN SELECT RAISE(ABORT, '{SEALED}'); END",
    *(f"CREATE TRIGGER IF NOT EXISTS baseline_item_sealed_{op.lower()} BEFORE {op} ON baseline_items "
      f"WHEN (SELECT status FROM baselines WHERE id = {row}.baseline_id) <> 'draft' BEGIN SELECT RAISE(ABORT, '{SEALED}'); END"
      for op, row in (("INSERT", "NEW"), ("UPDATE", "OLD"), ("DELETE", "OLD"))),
)


class BaselineConflict(Exception):
    """그 사이 다른 사람이 바꿨거나, 승인할 수 있는 상태가 아니다."""


class BaselineEditConflict(BaselineConflict):
    """4.86.0 (ADR 086): 작업안 항목을 칸 단위로 대조했더니 같은 칸을 다른 사람이 먼저 바꿨다(edit_conflict) · 항목이 지워졌다(target_gone).
    linked: 내 값이 들어가면 다시 확인해야 할 다른 항목(확인해 둔 관계 기준)."""

    def __init__(self, code: str, message: str, conflicts: list[dict[str, Any]], linked: list[dict[str, Any]], version: Any = None):
        super().__init__(message)
        self.code, self.conflicts, self.linked, self.version = code, conflicts, linked, version


ITEM_LABELS = {"kind": "항목 종류", "title": "항목 이름", "evidence": "근거", "source": "연결 파일"}


def _flat(item: Optional[Mapping[str, Any]], kind: str) -> dict[str, Any]:
    """항목을 칸 하나하나로 펼친다. 종류가 가진 칸은 비어 있어도 넣어 「지움」도 대조한다."""
    if not item:
        return {}
    src = item.get("source") or {}
    out = {"kind": item.get("kind") or kind, "title": item.get("title") or "", "evidence": item.get("evidence") or "",
           "source": f"{src.get('type', '')}:{src.get('id', '')}" if src.get("type") else ""}
    fields = item.get("fields") or {}
    for k in field_specs(out["kind"] if out["kind"] in KINDS else kind):
        out["f." + k] = fields.get(k, "")
    return out


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _dict_row(cur: Any, row: tuple[Any, ...]) -> dict[str, Any]:
    return {d[0]: v for d, v in zip(cur.description, row)}


def item_key(text: str) -> str:
    """항목을 판본이 바뀌어도 이어 주는 이름 (참조번호 「J2」, 요구 번호 「R03」, 파일은 제목)."""
    return _KEY.sub("-", (text or "").strip()).strip("-.")[:40]


def field_specs(kind: str) -> dict[str, tuple[str, str, str, bool]]:
    return {k: (label, unit, aspect, num) for k, label, unit, aspect, num in KINDS[kind]["fields"]}


def number_text(text: str) -> str:
    """「3.0」과 「3」을 같은 값으로 본다. 숫자가 아니면 ValueError."""
    try:
        d = Decimal(text.replace(",", ""))
    except InvalidOperation as exc:
        raise ValueError(text) from exc
    if not d.is_finite():
        raise ValueError(text)
    return format(d.normalize(), "f") if d else "0"


def clean_fields(kind: str, raw: Mapping[str, Any]) -> dict[str, str]:
    out = {}
    for key, (label, _unit, _aspect, num) in field_specs(kind).items():
        text = " ".join(str(raw.get(key) if raw.get(key) is not None else "").split())[:LONG.get(key, 300)]
        if text and num:
            try:
                text = number_text(text)
            except ValueError as exc:
                raise ValueError(f"{label} 칸에는 숫자만 적어 주세요.") from exc
        if text:
            out[key] = text
    return out


def item_print(item: Mapping[str, Any]) -> str:
    """항목 내용의 지문. 이름 · 근거 위치를 고치거나 관계를 정리한 것은 내용 변경이 아니다."""
    src = item.get("source") or {}
    return semantic_hash({"kind": item["kind"], "fields": item["fields"],
                          "source": {k: src.get(k, "") for k in ("type", "id", "sha256")}})[:24]


def emits(kind: str) -> set[str]:
    """이 종류의 항목이 바뀔 때 함께 바뀔 수 있는 성격 전부."""
    return {f[3] for f in KINDS[kind]["fields"]} | set(KINDS[kind]["file"])


def suggest(kind: str) -> list[dict[str, Any]]:
    return [{"kind": k, "keys": [], "aspects": list(a)} for k, a in RULES[kind]]


def clean_deps(raw: Any, keys: Mapping[str, str]) -> list[dict[str, Any]]:
    """keys: 이 기준판의 항목 → 종류. 고른 항목이 없으면 그 종류 전체를 뜻한다."""
    if not isinstance(raw, list) or len(raw) > 40:
        raise ValueError("관계 형식이 올바르지 않습니다.")
    out = []
    for d in raw:
        kind = d.get("kind") if isinstance(d, dict) else None
        if kind not in KINDS:
            raise ValueError("관계의 항목 종류를 알 수 없습니다.")
        aspects = [a for a in ASPECTS if a in (d.get("aspects") or []) and a in emits(kind)]
        picked = sorted({str(k) for k in d.get("keys") or []})
        if any(keys.get(k) != kind for k in picked):
            raise ValueError("관계에 넣은 항목이 이 기준판에 없습니다.")
        if aspects:
            out.append({"kind": kind, "keys": picked, "aspects": aspects})
    return out


def deps_text(deps: Iterable[Mapping[str, Any]], titles: Mapping[str, str]) -> str:
    parts = []
    for d in deps:
        who = ", ".join(titles.get(k, k) for k in d["keys"]) or KINDS[d["kind"]]["label"]
        parts.append(f"{who}: {', '.join(ASPECTS[a] for a in d['aspects'])}")
    return " / ".join(parts) or "다른 항목이 바뀌어도 다시 확인하지 않음"


# ================================================================ 비교와 영향 (순수 계산)
def diff_items(before: Mapping[str, dict[str, Any]], after: Mapping[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """두 기준판의 항목 차이. 줄마다 어떤 성격이 바뀌었는지 함께 준다."""
    out = []
    for key in [*after, *(k for k in before if k not in after)]:
        old, new = before.get(key), after.get(key)
        if old and new and old["print"] == new["print"]:
            continue
        cur = new or old
        rows: list[dict[str, Any]] = []
        aspects: set[str] = set()
        if old and new and old["kind"] == new["kind"]:
            for k, (label, unit, aspect, _num) in field_specs(new["kind"]).items():
                a, b = old["fields"].get(k, ""), new["fields"].get(k, "")
                if a != b:
                    rows.append({"label": label, "before": a, "after": b, "unit": unit})
                    aspects.add(aspect)
            if any((old["source"] or {}).get(k) != (new["source"] or {}).get(k) for k in ("type", "id", "sha256")):
                rows.append({"label": "파일", "before": (old["source"] or {}).get("label", ""),
                             "after": (new["source"] or {}).get("label", ""), "unit": ""})
                aspects |= set(KINDS[new["kind"]]["file"])
        else:
            aspects = emits(cur["kind"]) | (emits(old["kind"]) if old else set())
        out.append({"key": key, "title": cur["title"], "kind": cur["kind"], "change": "added" if not old else "removed" if not new else "changed",
                    "rows": rows, "aspects": [a for a in ASPECTS if a in aspects], "print": (new or old)["print"]})
    return out


def _hit(deps: Iterable[Mapping[str, Any]], kind: str, key: str, aspects: Iterable[str]) -> list[str]:
    """이 관계가 (종류, 항목, 바뀐 성격)에 걸리면 걸린 성격."""
    got = {a for d in deps if d["kind"] == kind and (not d["keys"] or key in d["keys"]) for a in d["aspects"]}
    return [a for a in ASPECTS if a in got and a in set(aspects)]


def _covered(item: Mapping[str, Any], kind: str, key: str) -> bool:
    """확인한 관계가 이 항목까지 말하고 있는지. 관계는 「적은 경우에만 다시 확인한다」는 뜻이므로 적지 않은 종류는 고려한 것이다.
    같은 종류에서 항목을 골라 두었다면, 그 뒤에 들어온 항목은 아직 고려하지 않았다."""
    return bool(item["deps_by"]) and (key in item["covers"] or not any(d["kind"] == kind and d["keys"] for d in item["deps"]))


def impact(changes: list[dict[str, Any]], items: Mapping[str, dict[str, Any]], rechecked: Mapping[str, Mapping[str, Any]],
           hints: Optional[Mapping[str, list[str]]] = None) -> dict[str, list[dict[str, Any]]]:
    """{recheck, unknown, keep}. rechecked: 재확인 열쇠 → 표시. 다시 확인해 그대로 쓰기로 한 항목 아래로는 퍼지지 않는다."""
    changed = {c["key"]: c for c in changes}
    causes: dict[str, list[dict[str, Any]]] = {}
    # (원인 항목, 이름, 종류, 바뀐 성격, 처음 바뀐 항목들의 지문)
    level = [(c["key"], c["title"], c["kind"], tuple(c["aspects"]), {(c["key"], c["print"])}) for c in changes]
    sent: set[str] = set(changed)
    recheck: dict[str, dict[str, Any]] = {}
    hop = 0
    while level:  # 가까운 원인부터 적고, 항목마다 한 번만 퍼뜨린다
        hop += 1
        roots: dict[str, set[tuple[str, str]]] = {}
        for key, title, kind, aspects, origin in level:
            for k, it in items.items():
                hit = _hit(it["deps"], kind, key, aspects) if k != key and it["deps_by"] else []
                if hit:
                    causes.setdefault(k, []).append({"key": key, "title": title, "aspects": hit, "hop": hop})
                    roots.setdefault(k, set()).update(origin)
        level = []
        for k, origin in roots.items():
            it = items[k]
            if k not in recheck:  # 열쇠는 가장 가까운 원인으로 정한다: 먼 원인이 풀려도 이미 한 확인이 다시 열리지 않는다
                token = semantic_hash({"key": k, "item": it["print"], "roots": sorted(origin)})[:24]
                done = rechecked.get(token)
                recheck[k] = {"key": k, "title": it["title"], "kind": it["kind"], "token": token, "done": dict(done) if done else None,
                              "changed": k in changed, "causes": causes[k]}
            if k not in sent and not recheck[k]["done"]:
                sent.add(k)
                level.append((k, it["title"], it["kind"], tuple(sorted(emits(it["kind"]))), origin))
    unknown, keep = [], []
    for k, it in items.items():
        if k in recheck:
            continue
        others = [c for c in changes if c["key"] != k]
        blind = [c["title"] for c in others if not _covered(it, c["kind"], c["key"])]
        row = {"key": k, "title": it["title"], "kind": it["kind"], "changed": k in changed}
        if blind:
            maybe = [c["title"] for c in others if _hit(suggest(it["kind"]), c["kind"], c["key"], c["aspects"])]
            unknown.append({**row, "blind": blind, "maybe": maybe, "hints": (hints or {}).get(k, []), "reviewed": bool(it["deps_by"])})
        elif others and k not in changed:
            keep.append(row)
    return {"recheck": sorted(recheck.values(), key=lambda r: (bool(r["done"]), min(c["hop"] for c in r["causes"]))),
            "unknown": unknown, "keep": keep}


def graph_hints(graph: Any, project_id: str, changes: Iterable[Mapping[str, Any]],
                items: Mapping[str, Mapping[str, Any]]) -> dict[str, list[str]]:
    """공학 그래프(AI 가 대화 · 산출물에서 모은 관계)에서 찾은 후보. 확정된 관계가 아니므로 「미확인」 줄의 참고로만 쓴다."""
    if graph is None:
        return {}
    names = {}
    for e in graph.list_entities(project_id):
        names.setdefault(e["name"].strip().lower(), e["entity_id"])
    out: dict[str, list[str]] = {}
    for c in changes:
        seeds = [names[n] for n in {c["key"].lower(), c["title"].strip().lower()} if n in names]
        reach = graph.directed_impact(project_id, seeds, max_hops=2)["impacted"] if seeds else {}
        for k, it in items.items():
            if k != c["key"] and any(names.get(n) in reach for n in (k.lower(), it["title"].strip().lower())):
                out.setdefault(k, []).append(c["title"])
    return out


def step_name(b: Mapping[str, Any]) -> str:
    return f"{'기준판' if b['status'] == 'approved' else '작업안'} {b['seq']:02d}"


def value_text(row: Mapping[str, Any], side: str) -> str:
    return f"{row[side]}{' ' + row['unit'] if row['unit'] and row[side] else ''}" or "없음"


def change_text(c: Mapping[str, Any]) -> str:
    if c["change"] != "changed" or not c["rows"]:
        return {"added": "새로 넣음", "removed": "뺌"}.get(c["change"], "종류를 바꿈")
    return ", ".join(f"{r['label']} {value_text(r, 'before')} → {value_text(r, 'after')}" for r in c["rows"])


# ================================================================ 저장소
class BaselineStore:
    def __init__(self, db_path: Path, graph: Any = None):
        self._db = db_path
        self._graph = graph
        with closing(connect(db_path)) as conn, conn:
            for stmt in _DDL:
                conn.execute(stmt)

    # ------------------------------------------------------------ 읽기
    def _all(self, sql: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            conn.row_factory = _dict_row
            return conn.execute(sql, args).fetchall()

    def list(self, project_id: str) -> list[dict[str, Any]]:
        """버린 작업안은 뺀다. 새것이 먼저."""
        return self._all("SELECT * FROM baselines WHERE project_id=? AND status<>'dropped' ORDER BY created_at DESC, rowid DESC", (project_id,))

    def get(self, project_id: str, baseline_id: str) -> Optional[dict[str, Any]]:
        rows = self._all("SELECT * FROM baselines WHERE project_id=? AND id=? AND status<>'dropped'", (project_id, baseline_id))
        return rows[0] if rows else None

    def items(self, baseline_id: str) -> dict[str, dict[str, Any]]:
        out = {}
        for r in self._all("SELECT * FROM baseline_items WHERE baseline_id=? ORDER BY rowid", (baseline_id,)):
            it = {"key": r["item_key"], "kind": r["kind"], "title": r["title"], "fields": json.loads(r["fields_json"]),
                  "source": json.loads(r["source_json"]), "evidence": r["evidence"], "deps": json.loads(r["deps_json"]),
                  "covers": json.loads(r["covers_json"]), "deps_by": r["deps_by"], "deps_at": r["deps_at"], "set_by": r["set_by"], "set_at": r["set_at"]}
            out[it["key"]] = {**it, "print": item_print(it)}
        return out

    def marks(self, project_id: str, board: str) -> list[dict[str, Any]]:
        return self._all("SELECT * FROM baseline_marks WHERE project_id=? AND board=? ORDER BY at", (project_id, board))

    @staticmethod
    def fingerprint(items: Mapping[str, Mapping[str, Any]]) -> str:
        """승인자와 읽은 사람이 본 내용 전체: 값 · 파일 · 이름 · 근거 · 관계."""
        return semantic_hash({k: [it["print"], it["title"], it["evidence"], it["deps"], bool(it["deps_by"])] for k, it in items.items()})[:24]

    def currents(self, project_id: str) -> list[dict[str, Any]]:
        """보드마다 지금 쓰는 기준판: 가장 나중에 처음 승인된 보드 판본의 마지막 승인본."""
        done = [b for b in self.list(project_id) if b["status"] == "approved"]
        out = []
        for board in dict.fromkeys(b["board"] for b in done):
            mine = [b for b in done if b["board"] == board]
            first: dict[str, str] = {}
            for b in mine:
                first[b["board_rev"]] = min(first.get(b["board_rev"], b["approved_at"]), b["approved_at"])
            rev = max(first, key=lambda r: first[r])
            out.append(max((b for b in mine if b["board_rev"] == rev), key=lambda b: b["seq"]))
        return out

    def used_sources(self, project_id: str) -> set[tuple[str, str]]:
        """어느 기준판에든 연결된 파일 (종류, 번호). 여기에 없으면 「이전 자료 · 판본 미상」이다."""
        rows = self._all("SELECT i.source_json AS s FROM baseline_items i JOIN baselines b ON b.id = i.baseline_id "
                         "WHERE b.project_id=? AND b.status<>'dropped'", (project_id,))
        return {(s["type"], s["id"]) for r in rows if (s := json.loads(r["s"]))}

    def holds(self, project_id: str, source_type: str, source_id: str) -> str:
        """승인한 기준판이 이 파일을 쓰고 있으면 그 이름. 지우기 전에 묻는다."""
        for b in self.list(project_id):
            if b["status"] == "approved" and any(
                    it["source"].get("type") == source_type and it["source"].get("id") == source_id for it in self.items(b["id"]).values()):
                return f"{b['board']} {b['board_rev']} {step_name(b)}"
        return ""

    def review(self, b: Mapping[str, Any]) -> dict[str, Any]:
        """기준판 하나의 변경 · 영향 · 항목 상태. 바탕 기준판과 이 기준판, 두 곳의 항목만 읽는다."""
        items = self.items(b["id"])
        parent = self.get(b["project_id"], b["parent_id"]) if b["parent_id"] else None
        before = self.items(parent["id"]) if parent else {}
        changes = diff_items(before, items) if parent else []
        marks = self.marks(b["project_id"], b["board"])
        here = [m for m in marks if m["board_rev"] == b["board_rev"]]
        if b["status"] == "approved":  # 승인할 때의 판정을 그대로 보인다. 나중에 규칙이 바뀌어도 이력은 바뀌지 않는다
            found = json.loads(b["impact_json"])
        else:
            found = impact(changes, items, {m["fingerprint"]: {"email": m["email"], "note": m["note"], "at": m["at"]}
                                            for m in here if m["mark"] == "rechecked"},
                           graph_hints(self._graph, b["project_id"], changes, items) if changes else None)
        open_ = {r["key"] for r in found["recheck"] if not r["done"]}
        blind = {r["key"] for r in found["unknown"]}
        for k, it in items.items():
            seen = [m for m in marks if m["mark"] == "verified" and m["item_key"] == k and m["fingerprint"] == it["print"]]
            own = [m for m in seen if m["board_rev"] == b["board_rev"]]
            last = (own or seen)[-1] if seen else None
            # 같은 파일이라도 다른 보드 판본에서 한 검증은 이 판본의 검증으로 치지 않는다
            it["verified"] = {"state": "none" if not last else "other_rev" if not own else "recheck" if k in open_ else
                              "unknown" if k in blind else "ok", **({x: last[x] for x in ("email", "note", "at", "board_rev")} if last else {})}
        fp = self.fingerprint(items)
        return {"baseline": b, "parent": parent, "before": before, "items": items, "changes": changes, "impact": found, "fingerprint": fp,
                "readers": [{"email": m["email"], "at": m["at"]} for m in here if m["mark"] == "read" and m["fingerprint"] == fp]}

    # ------------------------------------------------------------ 쓰기
    def _draft(self, conn: Any, project_id: str, baseline_id: str, version: Any = None) -> dict[str, Any]:
        """쓰기 거래 안에서 작업안인지, 화면이 본 판 그대로인지 확인한다."""
        conn.row_factory = _dict_row
        conn.execute("BEGIN IMMEDIATE")
        b = conn.execute("SELECT * FROM baselines WHERE project_id=? AND id=? AND status<>'dropped'", (project_id, baseline_id)).fetchone()
        if not b:
            raise KeyError(baseline_id)
        if b["status"] != "draft":
            raise BaselineConflict(SEALED)
        if version is not None and version != b["version"]:
            raise BaselineConflict("그 사이 다른 사람이 이 작업안을 고쳤습니다. 바뀐 내용을 확인한 뒤 다시 저장해 주세요.")
        return b

    @staticmethod
    def _log(conn: Any, b: Mapping[str, Any], verb: str, *, title: str = "", summary: str = "", action: str = "update",
             changes: Iterable[Mapping[str, Any]] = (), secret: bool = False) -> int:
        return change_log.write(conn, entity="baseline", area="info", label="과제 기준", project_id=b["project_id"], entity_id=b["id"],
                         title=title or f"{b['board']} {b['board_rev']} {step_name(b)}", action=action, verb=verb, summary=summary,
                         changes=changes, need="view_lead_only_artifacts" if secret else "view_artifacts")

    @retry_locked
    def open(self, project_id: str, board: str, board_rev: str, who: str, *, from_id: str = "", reason: str = "") -> dict[str, Any]:
        """작업안을 연다. 바탕(from_id)은 승인한 기준판이어야 하고, 그 항목과 관계를 옮겨 온다. 검증과 승인은 옮기지 않는다."""
        base = self.get(project_id, from_id) if from_id else None
        if from_id and (not base or base["status"] != "approved"):
            raise ValueError("승인한 기준판에서만 새 작업안을 열 수 있습니다.")
        board = " ".join((base["board"] if base else board or "").split())[:60]
        rev = " ".join((board_rev or (base["board_rev"] if base else "")).split())[:20]
        reason = (reason or "").strip()[:300]
        if not board or not rev:
            raise ValueError("보드 이름과 판본을 적어 주세요.")
        bid, now = "bsl_" + uuid.uuid4().hex[:16], _now()
        with closing(connect(self._db)) as conn, conn:
            conn.row_factory = _dict_row
            conn.execute("BEGIN IMMEDIATE")
            same = conn.execute("SELECT * FROM baselines WHERE project_id=? AND board=? AND board_rev=?", (project_id, board, rev)).fetchall()
            if any(s["status"] == "draft" for s in same):
                raise BaselineConflict(f"{board} {rev}에는 이미 열린 작업안이 있습니다. 그 작업안에서 이어 주세요.")
            sealed = [s for s in same if s["status"] == "approved"]
            newest = max(sealed, key=lambda s: s["seq"]) if sealed else None
            if newest and (not base or base["id"] != newest["id"]):
                raise BaselineConflict(f"{board} {rev}에는 승인한 {step_name(newest)}이 있습니다. 그 기준판에서 시작해 주세요.")
            if base and base["board_rev"] == rev and not reason:
                raise ValueError("무엇을 왜 바꾸는지 적어 주세요.")
            b = {"id": bid, "project_id": project_id, "board": board, "board_rev": rev, "seq": max((s["seq"] for s in same), default=0) + 1,
                 "status": "draft", "work_id": f"W{now[2:4]}{now[5:7]}{now[8:10]}-{secrets.token_hex(3).upper()}",
                 "parent_id": base["id"] if base else "", "reason": reason, "created_by": who, "created_at": now}
            conn.execute(f"INSERT INTO baselines({', '.join(b)}) VALUES ({', '.join(':' + k for k in b)})", b)
            if base:
                conn.execute("INSERT INTO baseline_items SELECT ?, item_key, kind, title, fields_json, source_json, evidence, deps_json, "
                             "covers_json, deps_by, deps_at, set_by, set_at FROM baseline_items WHERE baseline_id=? ORDER BY rowid", (bid, base["id"]))
            self._log(conn, b, "작업안 열기", action="create",
                      summary=" · ".join(x for x in (f"바탕: {base['board_rev']} {step_name(base)}" if base else "", reason) if x))
        return self.get(project_id, bid) or {}

    def _merge_item(self, key: str, base: Mapping[str, Any], old: Optional[Mapping[str, Any]], new: dict[str, Any], is_new: bool,
                    items: Mapping[str, dict[str, Any]], version: Any) -> dict[str, Any]:
        """4.86.0: 편집 시작 때의 항목(base)과 지금 항목(old)과 내 입력(new)을 칸마다 대조한다. 다른 항목을 남이 고친 것은 막지 않는다."""
        from .edit_conflict import merge

        kind = new["kind"]
        if not is_new and old is None:
            raise BaselineEditConflict("target_gone", "고치던 항목을 다른 사람이 작업안에서 뺐습니다.", [], [], version)
        try:
            bfields = clean_fields(str(base.get("kind") or kind), base.get("fields") or {}) if (base.get("kind") or kind) in KINDS else {}
        except ValueError:
            bfields = dict(base.get("fields") or {})
        b = _flat({**base, "fields": bfields}, kind) if not is_new else {}
        cur, mine = _flat(old, kind), _flat(new, kind)
        if is_new and old is None:
            return new
        labels = {**ITEM_LABELS, **{"f." + k: label for k, (label, *_r) in field_specs(kind).items()}}
        meta = {k: {"by": old.get("set_by", ""), "at": old.get("set_at", "")} for k in mine} if old else {}
        m = merge(b, cur, mine, labels=labels, meta=meta)
        if m.conflicts:
            fake = {**new, "key": key, "deps": [], "covers": [], "deps_by": ""}
            before = {**(dict(old) if old else new), "print": (old or {}).get("print", "")}
            ch = diff_items({key: before}, {key: fake})
            linked = [{"key": r["key"], "title": r["title"]} for r in impact(ch, items, {})["recheck"]] if ch else []
            raise BaselineEditConflict("edit_conflict", "다른 사람이 같은 칸을 먼저 고쳤습니다. 세 값을 비교해 주세요.",
                                       m.conflicts, linked, version)
        got = {**cur, **m.apply}
        k2 = got["kind"]
        fields = {k[2:]: v for k, v in got.items() if k.startswith("f.") and v not in ("", None) and k[2:] in field_specs(k2)}
        merged = {"kind": k2, "title": got["title"], "evidence": got["evidence"], "fields": clean_fields(k2, fields),
                  "source": new["source"] if "source" in m.apply else dict((old or {}).get("source") or {})}
        merged["print"] = item_print(merged)
        return merged

    @retry_locked
    def put_item(self, project_id: str, baseline_id: str, key: str, body: Mapping[str, Any], who: str, *, version: Any = None,
                 source: Optional[Mapping[str, Any]] = None, secret: bool = False, base: Optional[Mapping[str, Any]] = None) -> dict[str, Any]:
        """항목을 넣거나 고친다. source 는 서버가 원본에서 읽은 {type, id, label, sha256, created_at, created_by}.
        4.86.0: base(편집을 시작할 때 읽은 그 항목)가 오면 작업안 전체의 판 대신 그 항목의 칸만 대조한다."""
        kind, title = str(body.get("kind") or ""), " ".join(str(body.get("title") or "").split())[:80]
        if kind not in KINDS:
            raise ValueError("항목 종류를 골라 주세요.")
        key = item_key(key or title)
        if not key or not title:
            raise ValueError("항목 이름을 적어 주세요.")
        new = {"kind": kind, "title": title, "fields": clean_fields(kind, body.get("fields") or {}), "source": dict(source or {}),
               "evidence": " ".join(str(body.get("evidence") or "").split())[:300]}
        if not new["fields"] and not new["source"]:
            raise ValueError("값을 하나 이상 적거나 파일을 연결해 주세요.")
        new["print"] = item_print(new)
        with closing(connect(self._db)) as conn, conn:
            b = self._draft(conn, project_id, baseline_id, None if base is not None else version)
            now_items = self.items(baseline_id)
            old = now_items.get(key)
            if base is not None:
                new = self._merge_item(key, base, old, new, bool(body.get("new")), now_items, b["version"])
                kind, title = new["kind"], new["title"]
            if body.get("new") and old and base is None:
                raise BaselineConflict(f"「{key}」 항목이 이미 있습니다. 그 항목을 고쳐 주세요.")
            if not old and len(now_items) >= MAX_ITEMS:
                raise ValueError(f"기준 항목은 {MAX_ITEMS}개까지 넣을 수 있습니다.")
            if old and all(old[x] == new[x] for x in ("print", "title", "evidence")):
                return b
            keep_deps = bool(old) and old["kind"] == kind  # 종류가 바뀌면 확인해 둔 관계도 뜻이 달라진다
            conn.execute(
                "INSERT INTO baseline_items(baseline_id, item_key, kind, title, fields_json, source_json, evidence, set_by, set_at) "
                "VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(baseline_id, item_key) DO UPDATE SET kind=excluded.kind, title=excluded.title, "
                "fields_json=excluded.fields_json, source_json=excluded.source_json, evidence=excluded.evidence, set_by=excluded.set_by, set_at=excluded.set_at"
                + ("" if keep_deps else ", deps_json='[]', covers_json='[]', deps_by='', deps_at=''"),
                (baseline_id, key, kind, title, json.dumps(new["fields"], ensure_ascii=False), json.dumps(new["source"], ensure_ascii=False),
                 new["evidence"], who, _now()))
            self._touch(conn, baseline_id)
            rows = next(iter(diff_items({key: old} if old else {}, {key: new})), {"rows": []})["rows"]
            if not old:
                rows = [{"label": label, "before": "", "after": new["fields"][k], "unit": unit}
                        for k, (label, unit, _a, _n) in field_specs(kind).items() if k in new["fields"]]
                rows += [{"label": "파일", "before": "", "after": new["source"]["label"], "unit": ""}] if new["source"] else []
            cid = self._log(conn, b, "기준 항목 수정" if old else "기준 항목 추가", title=title, secret=secret or bool(old and old["source"].get("secret")),
                            changes=[change_log.change(r["label"], *(value_text(r, s) if r[s] else "" for s in ("before", "after"))) for r in rows])
        # Platform 4.91.0 (ADR 093): 이 저장이 남긴 변경 번호. 제안의 「반영」은 이 번호가 있어야 된다
        return {**(self.get(project_id, baseline_id) or {}), "change_id": cid}

    @retry_locked
    def put_many(self, project_id: str, baseline_id: str, add: list[Mapping[str, Any]], remove: list[str], who: str, *,
                 version: Any = None, summary: str = "") -> dict[str, Any]:
        """여러 항목을 한 번에 넣고 고치고 뺀다(회로 자료 읽기, ADR 067). 모두 되거나 하나도 되지 않는다.
        같은 종류로 고친 항목은 확인해 둔 관계를 지킨다. 파일 연결(source)은 건드리지 않는다."""
        with closing(connect(self._db)) as conn, conn:
            b = self._draft(conn, project_id, baseline_id, version)
            now_items = self.items(baseline_id)
            gone = [k for k in remove if k in now_items]
            if len(now_items) - len(gone) + sum(1 for r in add if r["key"] not in now_items) > MAX_ITEMS:
                raise ValueError(f"기준 항목은 {MAX_ITEMS}개까지 넣을 수 있습니다.")
            at, changes = _now(), []
            for r in add:
                kind, key = str(r["kind"]), item_key(str(r["key"]))
                old = now_items.get(key)
                if kind not in KINDS or not key or (old and old["kind"] != kind):
                    raise ValueError(f"「{r.get('title') or key}」 항목을 넣을 수 없습니다.")
                title = " ".join(str(r.get("title") or key).split())[:80]
                fields = clean_fields(kind, r.get("fields") or {})
                evidence = " ".join(str(r.get("evidence") or "").split())[:300]
                src = old["source"] if old else {}
                if not fields and not src:
                    continue
                if old and old["fields"] == fields and old["title"] == title and old["evidence"] == evidence:
                    continue
                conn.execute(
                    "INSERT INTO baseline_items(baseline_id, item_key, kind, title, fields_json, source_json, evidence, set_by, set_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(baseline_id, item_key) DO UPDATE SET title=excluded.title, "
                    "fields_json=excluded.fields_json, evidence=excluded.evidence, set_by=excluded.set_by, set_at=excluded.set_at",
                    (baseline_id, key, kind, title, json.dumps(fields, ensure_ascii=False), json.dumps(src, ensure_ascii=False), evidence, who, at))
                if len(changes) < 20:
                    changes.append(change_log.change(title, "", "고침" if old else "넣음"))
            for k in gone:
                conn.execute("DELETE FROM baseline_items WHERE baseline_id=? AND item_key=?", (baseline_id, k))
                if len(changes) < 20:
                    changes.append(change_log.change(now_items[k]["title"], "", "뺌"))
            self._touch(conn, baseline_id)
            self._log(conn, b, "회로 자료 읽기", summary=summary, changes=changes)
        return self.get(project_id, baseline_id) or {}

    @staticmethod
    def _touch(conn: Any, baseline_id: str) -> None:
        conn.execute("UPDATE baselines SET version = version + 1 WHERE id=?", (baseline_id,))

    @retry_locked
    def remove_item(self, project_id: str, baseline_id: str, key: str, *, version: Any = None) -> dict[str, Any]:
        with closing(connect(self._db)) as conn, conn:
            b = self._draft(conn, project_id, baseline_id, version)
            old = self.items(baseline_id).get(key)
            if not old:
                raise KeyError(key)
            conn.execute("DELETE FROM baseline_items WHERE baseline_id=? AND item_key=?", (baseline_id, key))
            self._touch(conn, baseline_id)
            self._log(conn, b, "기준 항목 제외", title=old["title"], summary=f"{b['board']} {b['board_rev']} {step_name(b)}에서 뺐습니다.",
                      secret=bool(old["source"].get("secret")))
        return self.get(project_id, baseline_id) or {}

    @retry_locked
    def set_relations(self, project_id: str, baseline_id: str, relations: Mapping[str, Any], who: str, *, version: Any = None) -> dict[str, Any]:
        """항목 → 관계 목록. 저장하면 그 사람이 지금 있는 항목 전부를 놓고 관계를 확인한 것으로 남는다. None 이면 규칙이 제안한 관계 그대로."""
        with closing(connect(self._db)) as conn, conn:
            b = self._draft(conn, project_id, baseline_id, version)
            items = self.items(baseline_id)
            if not relations or set(relations) - set(items):
                raise ValueError("관계를 정할 항목이 이 작업안에 없습니다.")
            keys, titles, now = {k: it["kind"] for k, it in items.items()}, {k: it["title"] for k, it in items.items()}, _now()
            for k, raw in relations.items():
                deps = suggest(items[k]["kind"]) if raw is None else clean_deps(raw, keys)
                conn.execute("UPDATE baseline_items SET deps_json=?, covers_json=?, deps_by=?, deps_at=? WHERE baseline_id=? AND item_key=?",
                             (json.dumps(deps, ensure_ascii=False), json.dumps(sorted(set(keys) - {k}), ensure_ascii=False), who, now, baseline_id, k))
                before = deps_text(items[k]["deps"], titles) if items[k]["deps_by"] else ""
                self._log(conn, b, "관계 확인", title=titles[k], changes=[change_log.change("다시 확인할 때", before, deps_text(deps, titles))],
                          secret=bool(items[k]["source"].get("secret")))
            self._touch(conn, baseline_id)
        return self.get(project_id, baseline_id) or {}

    def _mark(self, conn: Any, b: Mapping[str, Any], key: str, mark: str, fp: str, who: str, note: str) -> None:
        conn.execute("INSERT OR REPLACE INTO baseline_marks VALUES (?,?,?,?,?,?,?,?,?)",
                     (b["project_id"], b["board"], b["board_rev"], key, mark, fp, who.lower(), note, _now()))

    @retry_locked
    def recheck(self, project_id: str, baseline_id: str, key: str, token: str, note: str, who: str) -> None:
        """이 변경을 놓고 다시 확인했다는 기록. 항목이나 원인이 또 바뀌면 열쇠가 달라져 다시 열린다."""
        with closing(connect(self._db)) as conn, conn:
            b = self._draft(conn, project_id, baseline_id)
            row = next((r for r in self.review(b)["impact"]["recheck"] if r["key"] == key), None)
            if not row or row["token"] != token:
                raise BaselineConflict("다시 확인할 내용이 그 사이 달라졌습니다. 새로 불러온 뒤 확인해 주세요.")
            self._mark(conn, b, key, "rechecked", token, who, note.strip()[:300])
            self._log(conn, b, "다시 확인함", title=row["title"], secret=bool(self.items(baseline_id)[key]["source"].get("secret")),
                      summary=" · ".join(x for x in ("원인: " + ", ".join(c["title"] for c in row["causes"]), note.strip()[:300]) if x))

    @retry_locked
    def verify(self, project_id: str, baseline_id: str, key: str, fp: str, note: str, who: str) -> None:
        """검증했다는 기록. 승인과 별개이며, 승인한 기준판에도 뒤늦게 온 시험 결과를 남길 수 있다."""
        note = note.strip()[:300]
        if not note:
            raise ValueError("무엇으로 검증했는지 적어 주세요.")
        b = self.get(project_id, baseline_id)
        it = self.items(baseline_id).get(key) if b else None
        if not b or not it:
            raise KeyError(key)
        if it["print"] != fp:
            raise BaselineConflict("항목 내용이 그 사이 달라졌습니다. 새로 불러온 뒤 기록해 주세요.")
        with closing(connect(self._db)) as conn, conn:
            self._mark(conn, b, key, "verified", fp, who, note)
            self._log(conn, b, "검증 기록", title=it["title"], summary=note, secret=bool(it["source"].get("secret")))

    @retry_locked
    def read(self, b: Mapping[str, Any], fp: str, who: str) -> None:
        if self.fingerprint(self.items(b["id"])) != fp:
            raise BaselineConflict("내용이 그 사이 달라졌습니다. 새로 불러온 뒤 확인해 주세요.")
        with closing(connect(self._db)) as conn, conn:
            self._mark(conn, b, "", "read", fp, who, "")

    @retry_locked
    def approve(self, project_id: str, baseline_id: str, fp: str, who: str, role: str, *, note: str = "", version: Any = None) -> dict[str, Any]:
        """작업안을 기준판으로 확정한다. 승인자가 본 내용 지문과 지금 내용이 같아야 한다."""
        note = note.strip()[:300]
        with closing(connect(self._db)) as conn, conn:
            b = self._draft(conn, project_id, baseline_id, version)
            r = self.review(b)
            if not r["items"]:
                raise BaselineConflict("기준 항목이 없습니다. 항목을 넣은 뒤 승인해 주세요.")
            if r["fingerprint"] != fp:
                raise BaselineConflict("내용이 그 사이 달라졌습니다. 새로 불러온 뒤 승인해 주세요.")
            if r["parent"] and r["parent"]["board_rev"] == b["board_rev"] and r["parent"]["fingerprint"] == fp:
                raise BaselineConflict("바탕 기준판과 달라진 내용이 없습니다.")
            left = [x["title"] for x in r["impact"]["recheck"] if not x["done"]]
            if left:
                raise BaselineConflict(f"다시 확인할 항목 {len(left)}개가 남아 있습니다: {', '.join(left[:3])}")
            blind = len(r["impact"]["unknown"])
            if blind and not note:
                raise ValueError(f"관계를 확인하지 않은 항목이 {blind}개 있습니다. 그대로 승인하는 이유를 적어 주세요.")
            conn.execute("UPDATE baselines SET status='approved', approved_by=?, approved_role=?, approved_at=?, approve_note=?, fingerprint=?, "
                         "impact_json=?, version=version+1 WHERE id=?",
                         (who, role, _now(), note, fp, json.dumps(r["impact"], ensure_ascii=False), baseline_id))
            self._log(conn, {**b, "status": "approved"}, "기준 승인", action="approve", summary=" · ".join(
                x for x in (f"변경 {len(r['changes'])}건" if r["parent"] else f"항목 {len(r['items'])}개", f"미확인 {blind}개를 남기고 승인" if blind else "", note) if x))
        return self.get(project_id, baseline_id) or {}

    @retry_locked
    def drop(self, project_id: str, baseline_id: str) -> None:
        with closing(connect(self._db)) as conn, conn:
            b = self._draft(conn, project_id, baseline_id)
            conn.execute("UPDATE baselines SET status='dropped' WHERE id=?", (baseline_id,))
            self._log(conn, b, "작업안 취소", action="delete")

    # ------------------------------------------------------------ 엔진에 넣는 글
    def prompt_text(self, project_id: str, hidden: Iterable[str] = (), limit: int = 40) -> str:
        """AI 실행에 넣는 기준 잠금(context_packer 의 baseline_lock). 단가와 팀장 전용 산출물은 넣지 않고 뺀 수만 적는다."""
        hide, blocks = set(hidden), []
        for b in self.currents(project_id):
            lines, left = [], 0
            for it in self.items(b["id"]).values():
                src = it["source"]
                if it["kind"] == "cost" or (src.get("type") == "artifact" and src.get("id") in hide) or len(lines) >= limit:
                    left += 1
                    continue
                vals = [f"{label} {it['fields'][k]}{unit}" for k, (label, unit, aspect, _n) in field_specs(it["kind"]).items()
                        if k in it["fields"] and aspect != "price" and k != "nets"]
                vals += [f"파일 {src['label']}"] if src else []
                vals += [f"근거 {it['evidence']}"] if it["evidence"] else []
                name = it["key"] if it["title"] == it["key"] else f"{it['key']} {it['title']}"
                lines.append(f"- [{KINDS[it['kind']]['label']}] {name}: {', '.join(vals)}")
            draft = next((d for d in self.list(project_id) if d["status"] == "draft" and d["board"] == b["board"]), None)
            tail = [f"(넣지 않은 항목 {left}개)"] if left else []
            tail += [f"아직 승인하지 않은 {draft['board_rev']} {step_name(draft)}이 열려 있다. 그 값은 확정값이 아니다."] if draft else []
            blocks.append(f"<project_baseline board=\"{escape(b['board'])}\" revision=\"{escape(b['board_rev'])}\" name=\"{step_name(b)}\">\n"
                          "팀이 승인한 기준이다. 이 값과 다른 안이 필요하면 확정하지 말고, 이전 값과 새 값을 함께 적은 변경안으로 분리하라.\n"
                          + escape("\n".join([*lines, *tail]), quote=False) + "\n</project_baseline>")
        return "\n".join(blocks)


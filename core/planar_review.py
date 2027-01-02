"""Platform 4.92.0 · P17 비교와 평면 검토 한 건 연결 (RD-AX 5.0 작업 단위 13, ADR 094).

통합설계안 v1.2 14.1(대표 사례 P17) · 14.2(판본 비교 화면) · 14.3(정합 · 간섭 검토)의 평면 단계와
AX 코파일럿 · AI 엔진 통합개발기준 4장 13행(결정의 수명 · 재검토 사건 · 24.1 결정 기록, S05 · S09 · S10 · S18)을 따른다.

흐름: 기준판의 차이 행(승인판 ↔ 작업안) → 검토 위치(보드 부품과 하우징 개구를 같은 보드 좌표에) →
이전 · 현재 · 정렬안 세 칸의 한 축 평면 여유 → 검토 기록(RV) → 동료가 고치면 그 기록이 읽은 칸만 대조해 「재검사 필요」 →
최신 판에서 재검사(앞선 판정이 바뀌면 분명히 거둔다) → 결정 기록(채택 · 기각 · 보류, 근거판, 다시 볼 조건).

- 계산식은 ADR 075 의 개구 일축 계산과 같다: 좁은 쪽 여유 = (개구 폭 − 부품 폭) ÷ 2 − |중심 편차|, 최악 = 명목 − 공차 합.
  경계 규칙도 같다(board_fit.EPS_MM 안에서 기준과 같으면 미판정).
- 공차 · 최소 여유는 출처가 있어야 판정한다. 출처가 없거나 공차가 없으면 명목까지만 말한다(개선안 6.4, S10).
- 좌표계 · 기준면이 같다는 사람의 확인 없이는 판정하지 않는다(14.2 ①). 평면 결과를 벽 두께 · 다른 방향 · 삽입 경로 · 실물로 넓히지 않는다.
- 판정 근거는 edit_conflict.context_ref 로 고정한다. 단가 · 공급처처럼 읽지 않은 칸이 바뀌면 그대로 유효하다(S09).
- 지난 결정은 다른 조건에 물려주지 않는다. 원래 판 · 사유를 보이고 새 조건으로 다시 계산한다(S18).
- 모델을 부르지 않는다. 기준판은 읽기만 한다(반영은 단위 08 의 제안 · 변경 번호로 한다).
"""
from __future__ import annotations

import json
import math
import secrets
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from . import edit_conflict
from .board_fit import EPS_MM, FAIL, PASS, STATUS_KO, UNDET
from .db_utils import connect, retry_locked

RULE_VERSION = "planar-1"
AXES = {"x": "X", "y": "Y"}
OTHER = {"x": "y", "y": "x"}
UNCHECKED = ("벽 두께", "다른 방향", "삽입 경로", "실물 조립")
STATES = ("adopted", "rejected", "held")
STATE_KO = {"adopted": "채택", "rejected": "기각", "held": "보류"}
MAX_TEXT = 300

DDL = (
    """CREATE TABLE IF NOT EXISTS planar_reviews (
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL, no INTEGER NOT NULL, board TEXT NOT NULL, board_rev TEXT NOT NULL,
        baseline_id TEXT NOT NULL, baseline_version INTEGER NOT NULL DEFAULT 0, base_id TEXT NOT NULL DEFAULT '',
        part_key TEXT NOT NULL, mech_key TEXT NOT NULL, axis TEXT NOT NULL, rules_json TEXT NOT NULL, snapshot_json TEXT NOT NULL,
        context_json TEXT NOT NULL, status TEXT NOT NULL, supersedes TEXT NOT NULL DEFAULT '', superseded_by TEXT NOT NULL DEFAULT '',
        note TEXT NOT NULL DEFAULT '', created_by TEXT NOT NULL, created_at TEXT NOT NULL,
        UNIQUE (project_id, no))""",
    "CREATE INDEX IF NOT EXISTS planar_reviews_item ON planar_reviews (project_id, board, part_key)",
    """CREATE TABLE IF NOT EXISTS planar_decisions (
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL, no INTEGER NOT NULL, review_id TEXT NOT NULL, option TEXT NOT NULL,
        state TEXT NOT NULL, reason TEXT NOT NULL, reopen_json TEXT NOT NULL, basis_json TEXT NOT NULL,
        created_by TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE (project_id, no))""",
)


# ================================================================ 계산 (모델 없음)
def _num(fields: Mapping[str, Any], key: str) -> Optional[float]:
    v = fields.get(key)
    if v in (None, ""):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _r(x: float) -> float:
    return round(x + 0.0, 4) + 0.0


def mm(x: Optional[float]) -> str:
    return "" if x is None else f"{x:.2f} mm"


def _signed(x: float) -> str:
    return f"{'+' if x >= 0 else '−'}{abs(x):.2f} mm"


def geometry(item: Optional[Mapping[str, Any]], axis: str) -> dict[str, Any]:
    """기준 항목에서 한 축의 중심 · 폭, 다른 축의 중심 · 폭(그림용). 없는 칸은 missing 에 이름으로."""
    if not item:
        return {"present": False, "missing": ["항목"]}
    f = item.get("fields") or {}
    o = OTHER[axis]
    out = {"present": True, "center": _num(f, f"{axis}_mm"), "width": _num(f, f"size_{axis}_mm"),
           "other_center": _num(f, f"{o}_mm"), "other_width": _num(f, f"size_{o}_mm")}
    out["missing"] = [name for key, name in (("center", f"{AXES[axis]} 좌표"), ("width", f"{AXES[axis]} 폭")) if out[key] is None]
    return out


def clean_rules(raw: Optional[Mapping[str, Any]]) -> dict[str, Any]:
    """공차 합 · 최소 여유와 각 출처, 좌표계 확인. 음수 · 숫자 아닌 값은 거절한다."""
    raw = raw or {}

    def num(key: str) -> Optional[float]:
        v = raw.get(key)
        if v in (None, ""):
            return None
        try:
            f = float(v)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{key} 는 숫자여야 합니다.") from exc
        if not math.isfinite(f) or f < 0:
            raise ValueError(f"{key} 는 0 이상의 수여야 합니다.")
        return f
    return {"tolerance_mm": num("tolerance_mm"), "tolerance_source": " ".join(str(raw.get("tolerance_source") or "").split())[:200],
            "min_clear_mm": num("min_clear_mm"), "min_source": " ".join(str(raw.get("min_source") or "").split())[:200],
            "frame_ok": bool(raw.get("frame_ok"))}


def judge(part_c: float, part_w: float, open_c: float, open_w: float, rules: Mapping[str, Any]) -> dict[str, Any]:
    """한 축의 평면 여유와 판정. 순서: 좌표계 확인 → 명목 겹침 → 기준 → 명목 부족 → 공차 → 최악과 경계."""
    residual = part_c - open_c
    half = (open_w - part_w) / 2
    nominal = half - abs(residual)
    tol, limit = rules.get("tolerance_mm"), rules.get("min_clear_mm")
    out: dict[str, Any] = {"residual_mm": _r(residual), "nominal_mm": _r(nominal), "limit_mm": limit, "tolerance_mm": tol}

    def done(status: str, detail: str, **extra: Any) -> dict[str, Any]:
        return {**out, **extra, "status": status, "status_label": STATUS_KO[status], "detail": detail}
    if not rules.get("frame_ok"):
        return done(UNDET, "두 항목이 같은 보드 좌표 · 기준면에 있는지 확인하기 전이라 판정하지 않았습니다. 명목 값은 참고입니다.")
    if nominal < -EPS_MM:
        return done(FAIL, f"명목 상태에서 개구 가장자리와 {mm(-nominal)} 겹칩니다.", overlap_mm=_r(-nominal))
    if limit is None or not rules.get("min_source"):
        return done(UNDET, "최소 여유 기준과 그 출처가 있어야 판정합니다." if limit is None else "최소 여유 기준의 출처가 없어 판정하지 않았습니다.")
    if nominal < limit - EPS_MM:
        return done(FAIL, f"명목 여유부터 기준보다 {mm(limit - nominal)} 부족합니다.", shortfall_mm=_r(limit - nominal))
    if tol is None:
        return done(UNDET, f"공차 합이 없어 명목 {mm(nominal)}까지만 계산했습니다. 공차를 확인해 주세요.")
    if not rules.get("tolerance_source"):
        return done(UNDET, f"공차 합의 출처가 없어 명목 {mm(nominal)}까지만 판정에 씁니다.")
    worst = nominal - tol
    out["worst_mm"] = _r(worst)
    if abs(worst - limit) < EPS_MM:
        return done(UNDET, "최악 여유가 기준과 계산 허용오차 안에서 같아 판정을 보류합니다(경계).")
    if worst < limit:
        return done(FAIL, f"공차를 반영하면 기준보다 {mm(limit - worst)} 부족합니다.", shortfall_mm=_r(limit - worst))
    return done(PASS, f"공차 끝에서도 기준보다 {mm(worst - limit)} 남습니다.", margin_mm=_r(worst - limit))


def column(items: Mapping[str, Mapping[str, Any]], part_key: str, mech_key: str, axis: str, rules: Mapping[str, Any]) -> dict[str, Any]:
    """한 판(이전 또는 현재)의 값과 판정. 항목이나 칸이 없으면 계산하지 않고 무엇이 없는지 말한다."""
    p, m = geometry(items.get(part_key), axis), geometry(items.get(mech_key), axis)
    values = {"part_center": p.get("center"), "part_width": p.get("width"), "open_center": m.get("center"), "open_width": m.get("width")}
    miss = [f"{part_key} {x}" for x in p["missing"]] + [f"{mech_key} {x}" for x in m["missing"]]
    if miss:
        return {"values": values, "missing": miss, "status": UNDET, "status_label": STATUS_KO[UNDET],
                "detail": f"{', '.join(miss)} 값이 없어 계산하지 않았습니다."}
    return {"values": values, "missing": [], **judge(p["center"], p["width"], m["center"], m["width"], rules)}


def aligned(current: Mapping[str, Any], rules: Mapping[str, Any]) -> Optional[dict[str, Any]]:
    """정렬안: 현재 판에서 개구 중심을 부품 중심으로 옮긴다. 이동량은 현재 개구 위치에서 센다(이미 옮긴 양을 다시 더하지 않는다)."""
    v = current.get("values") or {}
    if current.get("missing") or v.get("part_center") is None:
        return None
    move = v["part_center"] - v["open_center"]
    res = judge(v["part_center"], v["part_width"], v["part_center"], v["open_width"], rules)
    out: dict[str, Any] = {"move_mm": _r(move), "from_mm": v["open_center"], "to_mm": _r(v["part_center"]), **res,
                           "values": {**v, "open_center": _r(v["part_center"])}}
    if abs(move) < EPS_MM:
        out["note"] = "이미 중심이 맞습니다. 폭이나 기준을 바꾸지 않으면 여유가 더 늘지 않습니다."
    tol, limit = rules.get("tolerance_mm"), rules.get("min_clear_mm")
    if res["status"] == FAIL and limit is not None:  # 중심을 맞춰도 모자라면 필요한 개구 폭을 같이 보인다
        out["needed_open_width_mm"] = _r(v["part_width"] + 2 * (limit + (tol or 0)))
    return out


def summary(axis: str, cur: Mapping[str, Any]) -> str:
    """최종 문구(14.3). 평면 결과를 다른 검사로 넓히지 않는다."""
    ax = AXES[axis]
    left = "·".join(UNCHECKED) + " 미확인"
    if cur.get("status") == PASS:
        return f"{ax} 방향 평면 여유 충족. {left}"
    if cur.get("status") == FAIL:
        gap = cur.get("shortfall_mm") or cur.get("overlap_mm")
        return f"{ax} 방향 평면 여유 {mm(gap)} 부족. {left}" if gap is not None else f"{ax} 방향 평면 여유 부족. {left}"
    return f"{ax} 방향 평면 여유 판정 보류: {cur.get('detail', '')} {left}"


def compare(before: Mapping[str, Mapping[str, Any]], current: Mapping[str, Mapping[str, Any]], part_key: str, mech_key: str,
            axis: str, rules: Mapping[str, Any]) -> dict[str, Any]:
    """이전(바탕 기준판) · 현재(이 판) · 정렬안 세 칸."""
    prev = column(before, part_key, mech_key, axis, rules) if before else None
    cur = column(current, part_key, mech_key, axis, rules)
    return {"before": prev, "current": cur, "aligned": aligned(cur, rules), "summary": summary(axis, cur), "unchecked": list(UNCHECKED)}


def _rect(g: Mapping[str, Any], axis: str) -> Optional[dict[str, Any]]:
    """그림용 사각형(보드 좌표 mm). 다른 축 값이 없으면 한 축 띠로 그리고 partial 로 표시한다."""
    if not g.get("present") or g.get("center") is None or g.get("width") is None:
        return None
    oc, ow = g.get("other_center"), g.get("other_width")
    partial = oc is None or ow is None
    oc, ow = (0.0 if oc is None else oc), (max(g["width"] * 0.6, 2.0) if ow is None else ow)
    a0, a1 = g["center"] - g["width"] / 2, g["center"] + g["width"] / 2
    b0, b1 = oc - ow / 2, oc + ow / 2
    x0, x1, y0, y1 = (a0, a1, b0, b1) if axis == "x" else (b0, b1, a0, a1)
    return {"x0": _r(x0), "y0": _r(y0), "x1": _r(x1), "y1": _r(y1), "partial": partial}


def location(before: Mapping[str, Mapping[str, Any]], current: Mapping[str, Mapping[str, Any]], part_key: str, mech_key: str,
             axis: str) -> dict[str, Any]:
    """검토 위치(14.1 ④): 부품과 개구를 같은 보드 좌표에 놓는다. 화면은 이 값만 그린다."""
    shapes = {
        "part_before": _rect(geometry(before.get(part_key), axis), axis) if before else None,
        "part_after": _rect(geometry(current.get(part_key), axis), axis),
        "open_before": _rect(geometry(before.get(mech_key), axis), axis) if before else None,
        "open_after": _rect(geometry(current.get(mech_key), axis), axis),
    }
    boxes = [s for s in shapes.values() if s]
    if not boxes:
        return {"axis": axis, "shapes": shapes, "view": None}
    x0, y0 = min(b["x0"] for b in boxes), min(b["y0"] for b in boxes)
    x1, y1 = max(b["x1"] for b in boxes), max(b["y1"] for b in boxes)
    pad = max(x1 - x0, y1 - y0) * 0.15 + 0.5
    return {"axis": axis, "shapes": shapes, "view": {"x": _r(x0 - pad), "y": _r(y0 - pad), "w": _r(x1 - x0 + 2 * pad), "h": _r(y1 - y0 + 2 * pad)}}


def depends_on(axis: str) -> list[str]:
    """판정이 읽는 칸. 이 칸이 아닌 것(단가 · 공급처 · 높이 …)이 바뀌어도 판정은 그대로다."""
    return [f"{axis}_mm", f"size_{axis}_mm"]


def context(baseline: Mapping[str, Any], items: Mapping[str, Mapping[str, Any]], part_key: str, mech_key: str, axis: str) -> dict[str, Any]:
    """판정 근거 고정(통합개발기준 2.3 context_ref): 대상 두 항목과 그때의 칸 값 · 원본 파일."""
    refs = [edit_conflict.context_ref(f"item:{k}", baseline.get("version", 0), depends_on(axis),
                                      read=list((items.get(k) or {}).get("fields") or {}), note=f"{baseline.get('board_rev', '')} {k}")
            for k in (part_key, mech_key)]
    seen = {k: {"kind": (items.get(k) or {}).get("kind", ""), "fields": dict((items.get(k) or {}).get("fields") or {}),
                "source": {x: ((items.get(k) or {}).get("source") or {}).get(x, "") for x in ("type", "id", "sha256")},
                "print": (items.get(k) or {}).get("print", "")} for k in (part_key, mech_key)}
    return {"refs": refs, "seen": seen, "rule": RULE_VERSION}


def changes_since(ctx: Mapping[str, Any], latest: Mapping[str, Mapping[str, Any]], *, by: str = "", at: str = "") -> list[dict[str, Any]]:
    """기록할 때 본 두 항목과 지금 항목의 차이 → edit_conflict.recheck 의 변경 줄."""
    out: list[dict[str, Any]] = []
    for key, was in (ctx.get("seen") or {}).items():
        now = latest.get(key)
        target = f"item:{key}"
        if now is None or now.get("kind") != was.get("kind"):
            out.append({"target": target, "field": "*", "kind": "removed", "by": by, "at": at})
            continue
        fields = now.get("fields") or {}
        for f in sorted(set(was["fields"]) | set(fields)):
            a, b = was["fields"].get(f, ""), fields.get(f, "")
            if str(a) != str(b):
                out.append({"target": target, "field": f, "kind": "attribute", "before": a, "after": b, "by": by, "at": at})
        src = {x: (now.get("source") or {}).get(x, "") for x in ("type", "id", "sha256")}
        if src != was.get("source"):  # 붙인 도면 파일이 바뀌었다: 칸은 같아도 새 파일이 기존 형상을 대신하는지 모른다
            out.append({"target": target, "field": "*", "kind": "unknown", "by": by, "at": at})
    return out


STATE_ORDER = ("hidden", "recheck", "confirm", "keep")


def state_of(ctx: Mapping[str, Any], latest: Mapping[str, Mapping[str, Any]], **who: str) -> dict[str, Any]:
    """기록의 지금 상태: 그대로 유효 · 다시 확인(읽은 칸이 바뀜) · 현재판 확인 필요(파일 교체) · 노출 중지(항목 삭제)."""
    rows = edit_conflict.recheck(ctx.get("refs") or [], changes_since(ctx, latest, **who))
    state = min((r["state"] for r in rows), key=STATE_ORDER.index, default="keep")
    return {"state": state, "label": edit_conflict.STATES[state],
            "evidence": [{**e, "item": r["target"].split(":", 1)[1]} for r in rows for e in r["evidence"]],
            "untouched": sorted({f"{r['target'].split(':', 1)[1]} {f}" for r in rows for f in r["untouched"]})}


# ================================================================ 결정 기록과 다시 쓰기 (24.1 · S18)
def reapply(decision: Mapping[str, Any], new: Mapping[str, Any]) -> dict[str, Any]:
    """지난 결정을 다른 조건에 쓰려 할 때. 당시 판정을 물려주지 않는다(inherited=False).
    new: {values?: {part_center, part_width, open_center, open_width}, rules?: {...}, label?}. 새 값이 모자라면 다시 확인할 것만 말한다."""
    basis = dict(decision.get("basis") or {})
    was_v, was_r = dict(basis.get("values") or {}), dict(basis.get("rules") or {})
    names = {"part_center": "부품 중심", "part_width": "부품 폭", "open_center": "개구 중심", "open_width": "개구 폭",
             "tolerance_mm": "공차 합", "min_clear_mm": "최소 여유"}
    values = {**was_v, **{k: float(v) for k, v in (new.get("values") or {}).items() if k in names and _num({k: v}, k) is not None}}
    nr = dict(new.get("rules") or {})
    rules = {**was_r, **{k: v for k, v in clean_rules({**was_r, **nr}).items() if k in nr}}
    differ = [{"field": k, "label": names[k], "before": was_v.get(k, was_r.get(k)), "after": values.get(k, rules.get(k))}
              for k in names if (values.get(k, rules.get(k)) != was_v.get(k, was_r.get(k)))]
    out: dict[str, Any] = {"decision": {k: decision.get(k) for k in ("id", "no", "option", "state", "reason") if k in decision},
                           "basis_rev": basis.get("board_rev", ""), "basis_name": basis.get("name", ""), "reason": decision.get("reason", ""),
                           "inherited": False, "differ": differ, "label": str(new.get("label") or "")}
    if not differ:
        out.update(status="same", note="당시와 같은 조건입니다. 당시 결정과 사유를 그대로 확인할 수 있습니다.")
        return out
    have = all(values.get(k) is not None for k in ("part_center", "part_width", "open_center", "open_width"))
    if not have:
        out.update(status="needs_recheck", note="새 조건의 치수가 모자라 다시 계산하지 않았습니다. 당시 판정을 새 조건에 적용하지 않습니다.")
        return out
    res = judge(values["part_center"], values["part_width"], values["open_center"], values["open_width"], rules)
    out.update(status="needs_recheck" if res["status"] == UNDET else "recomputed", result=res,
               note="조건이 달라 당시 판정을 물려주지 않고 새로 계산했습니다." + (" 경계이거나 근거가 모자라 판정을 보류합니다." if res["status"] == UNDET else ""))
    return out


def reapply_eval(decisions: Mapping[str, Mapping[str, Any]], facts: Mapping[str, Any], target: Mapping[str, Any]) -> Optional[dict[str, Any]]:
    """단위 23 평가 세트의 S18 입력(고정 자료의 decisions · j2 사실)을 결정 기록 규칙으로 판단한다. 기각 결정이 없으면 None."""
    pick = [(k, d) for k, d in (decisions or {}).items() if str(d.get("state")) in ("rejected", "기각")]
    if not pick:
        return None
    key, d = pick[0]
    dec = {"id": key, "option": d.get("option", ""), "state": "rejected", "reason": d.get("reason", ""),
           "basis": {"board_rev": d.get("basis_rev", ""), "values": {}, "rules": {}}}
    width = str(target.get("width") or "")
    known = {"part_width": facts.get("insert_w_new"), "open_width": facts.get("opening_w_new")}
    r = reapply(dec, {"values": known, "label": width})
    r["status"] = "needs_recheck" if r["status"] != "recomputed" else r["status"]
    return {**r, "facts": [f"rev:{dec['basis']['board_rev']}", f"reason:{key}"]}


# ================================================================ 저장소
def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row(cur: Any, row: tuple[Any, ...]) -> dict[str, Any]:
    return {d[0]: v for d, v in zip(cur.description, row)}


class PlanarStore:
    def __init__(self, db_path: Path):
        self._db = db_path
        with closing(connect(db_path)) as conn, conn:
            for sql in DDL:
                conn.execute(sql)

    def _all(self, sql: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            conn.row_factory = _row
            return conn.execute(sql, args).fetchall()

    @staticmethod
    def _review(r: Mapping[str, Any]) -> dict[str, Any]:
        out = {k: r[k] for k in ("id", "no", "board", "board_rev", "baseline_id", "baseline_version", "base_id", "part_key", "mech_key",
                                 "axis", "status", "supersedes", "superseded_by", "note", "created_by", "created_at")}
        return {**out, "label": f"RV-{r['no']}", "rules": json.loads(r["rules_json"]), "snapshot": json.loads(r["snapshot_json"]),
                "context": json.loads(r["context_json"])}

    def get(self, project_id: str, review_id: str) -> Optional[dict[str, Any]]:
        rows = self._all("SELECT * FROM planar_reviews WHERE project_id=? AND id=?", (project_id, review_id))
        return self._review(rows[0]) if rows else None

    def list(self, project_id: str, board: str = "", key: str = "") -> list[dict[str, Any]]:
        sql, args = "SELECT * FROM planar_reviews WHERE project_id=?", [project_id]
        if board:
            sql, args = sql + " AND board=?", [*args, board]
        if key:
            sql, args = sql + " AND (part_key=? OR mech_key=?)", [*args, key, key]
        return [self._review(r) for r in self._all(sql + " ORDER BY no DESC", tuple(args))]

    @retry_locked
    def add(self, project_id: str, rec: Mapping[str, Any], who: str, *, supersedes: str = "") -> dict[str, Any]:
        rid = "pl" + secrets.token_hex(6)
        with closing(connect(self._db)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            no = conn.execute("SELECT COALESCE(MAX(no), 0) + 1 FROM planar_reviews WHERE project_id=?", (project_id,)).fetchone()[0]
            if supersedes:
                cur = conn.execute("UPDATE planar_reviews SET superseded_by=? WHERE project_id=? AND id=? AND superseded_by=''",
                                   (rid, project_id, supersedes))
                if cur.rowcount != 1:
                    raise LookupError("이미 다른 사람이 이 기록을 재검사했습니다. 새 기록을 열어 주세요.")
            conn.execute("INSERT INTO planar_reviews (id, project_id, no, board, board_rev, baseline_id, baseline_version, base_id, part_key, "
                         "mech_key, axis, rules_json, snapshot_json, context_json, status, supersedes, note, created_by, created_at) "
                         "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (rid, project_id, no, rec["board"], rec["board_rev"], rec["baseline_id"], int(rec.get("baseline_version") or 0),
                          rec.get("base_id") or "", rec["part_key"], rec["mech_key"], rec["axis"],
                          json.dumps(rec["rules"], ensure_ascii=False), json.dumps(rec["snapshot"], ensure_ascii=False),
                          json.dumps(rec["context"], ensure_ascii=False), rec["status"], supersedes, str(rec.get("note") or "")[:MAX_TEXT],
                          who, _now()))
        return self.get(project_id, rid) or {}

    # ------------------------------------------------------------ 결정
    @staticmethod
    def _decision(r: Mapping[str, Any]) -> dict[str, Any]:
        return {**{k: r[k] for k in ("id", "no", "review_id", "option", "state", "reason", "created_by", "created_at")},
                "label": f"DEC-{r['no']}", "state_label": STATE_KO.get(r["state"], r["state"]),
                "reopen_on": json.loads(r["reopen_json"]), "basis": json.loads(r["basis_json"])}

    def decisions(self, project_id: str, review_ids: Iterable[str] = ()) -> list[dict[str, Any]]:
        ids = list(review_ids)
        if ids:
            marks = ",".join("?" * len(ids))
            rows = self._all(f"SELECT * FROM planar_decisions WHERE project_id=? AND review_id IN ({marks}) ORDER BY no DESC", (project_id, *ids))
        else:
            rows = self._all("SELECT * FROM planar_decisions WHERE project_id=? ORDER BY no DESC", (project_id,))
        return [self._decision(r) for r in rows]

    def decision(self, project_id: str, decision_id: str) -> Optional[dict[str, Any]]:
        rows = self._all("SELECT * FROM planar_decisions WHERE project_id=? AND id=?", (project_id, decision_id))
        return self._decision(rows[0]) if rows else None

    @retry_locked
    def decide(self, project_id: str, review: Mapping[str, Any], body: Mapping[str, Any], who: str) -> dict[str, Any]:
        option = " ".join(str(body.get("option") or "").split())[:MAX_TEXT]
        state = str(body.get("state") or "")
        reason = " ".join(str(body.get("reason") or "").split())[:MAX_TEXT]
        reopen = [" ".join(str(x).split())[:80] for x in (body.get("reopen_on") or []) if str(x).strip()][:5]
        if not option:
            raise ValueError("무엇을 정했는지(안) 적어 주세요.")
        if state not in STATES:
            raise ValueError("결정은 채택 · 기각 · 보류 중 하나입니다.")
        if state in ("rejected", "held") and not reason:
            raise ValueError("기각 · 보류에는 사유가 있어야 합니다.")
        snap = review["snapshot"]
        cur = snap.get("compare", {}).get("current") or {}
        basis = {"review": review["label"], "board": review["board"], "board_rev": review["board_rev"], "name": snap.get("baseline_name", ""),
                 "baseline_id": review["baseline_id"], "values": cur.get("values") or {}, "rules": review["rules"], "axis": review["axis"],
                 "status": cur.get("status", ""), "prints": {k: v.get("print", "") for k, v in (review["context"].get("seen") or {}).items()}}
        did = "dc" + secrets.token_hex(6)
        with closing(connect(self._db)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            no = conn.execute("SELECT COALESCE(MAX(no), 0) + 1 FROM planar_decisions WHERE project_id=?", (project_id,)).fetchone()[0]
            conn.execute("INSERT INTO planar_decisions VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                         (did, project_id, no, review["id"], option, state, reason, json.dumps(reopen, ensure_ascii=False),
                          json.dumps(basis, ensure_ascii=False), who, _now()))
        return self.decision(project_id, did) or {}


# ================================================================ 기준판과 잇기 (읽기만)
def _brief(b: Optional[Mapping[str, Any]]) -> Optional[dict[str, Any]]:
    if not b:
        return None
    from .baselines import step_name
    return {**{k: b[k] for k in ("id", "board", "board_rev", "seq", "status", "version")}, "name": step_name(b)}


class PlanarService:
    """기준판(읽기) + 기록 저장소. 화면 · 코파일럿 · 평가가 같은 계산을 쓴다."""

    def __init__(self, baselines: Any, store: PlanarStore, lead_only: Optional[Any] = None):
        self.baselines, self.store = baselines, store
        self.lead_only = lead_only  # 과제 → 팀장 전용 산출물 번호 집합. 코파일럿이 다시 읽을 때 가린다

    def secret(self, project_id: str, rec: Mapping[str, Any]) -> bool:
        """이 기록의 두 항목 중 팀장 전용 자료가 연결된 것이 있는가."""
        hide = set(self.lead_only(project_id)) if self.lead_only else set()
        if not hide:
            return False
        items = self.baselines.items(rec["baseline_id"])
        return any((items.get(k) or {}).get("source", {}).get("type") == "artifact" and items[k]["source"].get("id") in hide
                   for k in (rec["part_key"], rec["mech_key"]))

    # ------------------------------------------------------------ 판 고르기
    def pair(self, project_id: str, baseline_id: str) -> tuple[dict[str, Any], Optional[dict[str, Any]], dict[str, Any], dict[str, Any]]:
        """(이 판, 바탕 판, 이 판 항목, 바탕 항목). 없으면 KeyError."""
        b = self.baselines.get(project_id, baseline_id)
        if not b:
            raise KeyError(baseline_id)
        parent = self.baselines.get(project_id, b["parent_id"]) if b.get("parent_id") else None
        return b, parent, self.baselines.items(b["id"]), (self.baselines.items(parent["id"]) if parent else {})

    def latest(self, project_id: str, board: str) -> Optional[dict[str, Any]]:
        """이 보드에서 지금 고치는 작업안, 없으면 지금 쓰는 승인판. 「최신과 비교」의 기준."""
        mine = [b for b in self.baselines.list(project_id) if b["board"] == board]
        draft = next((b for b in mine if b["status"] == "draft"), None)
        if draft:
            return draft
        return next((b for b in self.baselines.currents(project_id) if b["board"] == board), None)

    # ------------------------------------------------------------ 후보 개구 · 축
    @staticmethod
    def candidates(items: Mapping[str, Mapping[str, Any]], part_key: str, axis: str) -> list[dict[str, Any]]:
        """이 부품과 견줄 수 있는 기구 항목: 이 축의 좌표와 폭이 있는 것. 관계에서 이 부품의 위치 · 형상을 받는 항목을 먼저."""
        out = []
        for k, it in items.items():
            if it.get("kind") != "mech" or k == part_key:
                continue
            g = geometry(it, axis)
            related = bool(it.get("deps_by")) and any(
                d.get("kind") == "part" and (not d.get("keys") or part_key in d["keys"]) and {"place", "size"} & set(d.get("aspects") or ())
                for d in it.get("deps") or [])
            out.append({"key": k, "title": it.get("title", k), "ready": not g["missing"], "missing": g["missing"], "related": related})
        return sorted(out, key=lambda c: (not c["related"], not c["ready"], c["key"]))

    @staticmethod
    def axis_of(before: Mapping[str, Any], items: Mapping[str, Any], part_key: str) -> str:
        """차이 행에서 실제로 움직인 축. 둘 다 아니면 X."""
        a, b = (before.get(part_key) or {}).get("fields") or {}, (items.get(part_key) or {}).get("fields") or {}
        for ax in ("x", "y"):
            if str(a.get(f"{ax}_mm", "")) != str(b.get(f"{ax}_mm", "")):
                return ax
        return "x"

    # ------------------------------------------------------------ 검토 위치와 세 칸
    def view(self, project_id: str, baseline_id: str, part_key: str, mech_key: str = "", axis: str = "", rules: Any = None) -> dict[str, Any]:
        b, parent, items, before = self.pair(project_id, baseline_id)
        if part_key not in items and part_key not in before:
            raise KeyError(part_key)
        ax = axis if axis in AXES else self.axis_of(before, items, part_key)
        cands = self.candidates(items, part_key, ax)
        mech = mech_key if mech_key in items or mech_key in before else ""
        if not mech:
            ready = [c for c in cands if c["ready"]]
            rel = [c for c in ready if c["related"]]
            mech = (rel[0]["key"] if len(rel) == 1 else ready[0]["key"] if len(ready) == 1 else "")
        r = clean_rules(rules) if isinstance(rules, Mapping) else self.last_rules(project_id, b["board"], part_key, mech, ax)
        out: dict[str, Any] = {"baseline": _brief(b), "parent": _brief(parent), "part": part_key, "mech": mech, "axis": ax,
                               "axis_label": AXES[ax], "candidates": cands, "rules": r, "depends_on": depends_on(ax),
                               "titles": {k: (items.get(k) or before.get(k) or {}).get("title", k) for k in (part_key, mech) if k}}
        if mech:
            out.update(compare=compare(before, items, part_key, mech, ax, r), location=location(before, items, part_key, mech, ax))
        return out

    def last_rules(self, project_id: str, board: str, part_key: str, mech_key: str, axis: str) -> dict[str, Any]:
        """같은 부품 · 개구 · 축의 마지막 기록에 쓴 기준을 다시 제안한다(사람이 고칠 수 있다). 없으면 빈 기준."""
        for rec in self.store.list(project_id, board, part_key):
            if rec["mech_key"] == mech_key and rec["axis"] == axis:
                return dict(rec["rules"])
        return clean_rules({})

    # ------------------------------------------------------------ 기록
    def record(self, project_id: str, baseline_id: str, part_key: str, mech_key: str, axis: str, rules: Any, who: str, *,
               note: str = "", supersedes: str = "") -> dict[str, Any]:
        if axis not in AXES:
            raise ValueError("축은 X 또는 Y 입니다.")
        b, parent, items, before = self.pair(project_id, baseline_id)
        for k in (part_key, mech_key):
            if k not in items:
                raise ValueError(f"{k} 항목이 이 판에 없습니다.")
        if items[part_key]["kind"] != "part" or items[mech_key]["kind"] != "mech":
            raise ValueError("부품 항목과 기구(개구) 항목을 골라 주세요.")
        r = clean_rules(rules)
        cmp_ = compare(before, items, part_key, mech_key, axis, r)
        snap = {"baseline_name": _brief(b)["name"], "parent_name": (_brief(parent) or {}).get("name", ""), "compare": cmp_,
                "location": location(before, items, part_key, mech_key, axis),
                "titles": {k: items[k]["title"] for k in (part_key, mech_key)}}
        rec = {"board": b["board"], "board_rev": b["board_rev"], "baseline_id": b["id"], "baseline_version": b.get("version") or 0,
               "base_id": parent["id"] if parent else "", "part_key": part_key, "mech_key": mech_key, "axis": axis, "rules": r,
               "snapshot": snap, "context": context(b, items, part_key, mech_key, axis), "status": cmp_["current"]["status"], "note": note}
        return self.store.add(project_id, rec, who, supersedes=supersedes)

    def now(self, project_id: str, rec: Mapping[str, Any]) -> dict[str, Any]:
        """기록 하나의 지금 상태: 최신 판과 견준 상태, 최신 판에서 같은 조건으로 다시 계산한 세 칸(저장하지 않음)."""
        latest = self.latest(project_id, rec["board"])
        if latest is None:
            return {"latest": None, "state": {"state": "hidden", "label": edit_conflict.STATES["hidden"], "evidence": [], "untouched": []}}
        items = self.baselines.items(latest["id"])
        st = state_of(rec["context"], items)
        same_board = latest["id"] == rec["baseline_id"] and int(latest.get("version") or 0) == int(rec["baseline_version"] or 0)
        out: dict[str, Any] = {"latest": _brief(latest), "state": st, "same_version": same_board,
                               "superseded_by": rec.get("superseded_by", "")}
        if st["state"] != "hidden" and rec["part_key"] in items and rec["mech_key"] in items:
            out["compare"] = compare({}, items, rec["part_key"], rec["mech_key"], rec["axis"], rec["rules"])
            out["location"] = location({}, items, rec["part_key"], rec["mech_key"], rec["axis"])
        return out

    def recheck(self, project_id: str, rec: Mapping[str, Any], who: str, *, rules: Any = None) -> dict[str, Any]:
        """최신 판에서 재검사해 새 기록으로 남긴다. 앞선 판정이 바뀌면 분명히 거둔다(자기 정정, S05 · S09)."""
        if rec.get("superseded_by"):
            raise LookupError("이미 재검사한 기록입니다. 가장 새 기록에서 다시 해 주세요.")
        latest = self.latest(project_id, rec["board"])
        if latest is None:
            raise KeyError(rec["board"])
        items = self.baselines.items(latest["id"])
        st = state_of(rec["context"], items)
        if st["state"] == "hidden":
            raise ValueError("검토한 항목이 최신 판에서 빠졌습니다. 차이 행에서 새로 검토해 주세요.")
        new_rules = {**rec["rules"], **clean_rules(rules)} if isinstance(rules, Mapping) else rec["rules"]
        new = self.record(project_id, latest["id"], rec["part_key"], rec["mech_key"], rec["axis"], new_rules, who, supersedes=rec["id"])
        was, now_ = rec["snapshot"]["compare"]["current"], new["snapshot"]["compare"]["current"]
        withdrawn = []
        if was.get("status") != now_.get("status"):
            withdrawn.append(f"{rec['label']}의 판정({was.get('status_label', '')})을 거둡니다: {rec['snapshot']['compare'].get('summary', '')}")
        elif was.get("status") == now_.get("status") and was.get("values") != now_.get("values"):
            withdrawn.append(f"{rec['label']}의 수치는 이전 조건입니다. 판정은 같지만 값이 바뀌었습니다.")
        return {"review": new, "previous": {"id": rec["id"], "label": rec["label"], "status": was.get("status")}, "why": st, "withdrawn": withdrawn}

    # ------------------------------------------------------------ 코파일럿이 다시 읽는 글
    def target_text(self, project_id: str, review_id: str, *, lead_ok: bool = False) -> Optional[dict[str, Any]]:
        """코파일럿 선택 대상(kind=planar)을 서버가 다시 읽은 글. 선임 검토 계산기가 읽는 낱말(개구 폭 · 삽입 폭 …)로 쓴다.
        팀장 전용 자료가 연결된 기록은 볼 수 없는 사람에게 없는 것과 같게 답한다."""
        rec = self.store.get(project_id, review_id)
        if rec is None or (not lead_ok and self.secret(project_id, rec)):
            return {"gone": True}
        now_ = self.now(project_id, rec)
        cmp_ = now_.get("compare") or rec["snapshot"]["compare"]
        v, r = (cmp_.get("current") or {}).get("values") or {}, rec["rules"]
        ax = AXES[rec["axis"]]
        parts = [f"{rec['label']} {rec['part_key']} · {rec['mech_key']} {ax} 방향 평면 검토({(now_.get('latest') or {}).get('board_rev', rec['board_rev'])} "
                 f"{(now_.get('latest') or {}).get('name', '')})"]
        # 사람이 적은 출처는 수치보다 앞에 둔다: 계산기는 같은 낱말의 마지막 수치를 읽는다
        srcs = [x for x in (r.get("tolerance_source"), r.get("min_source")) if x]
        if srcs:
            parts.append("기준 출처 " + " · ".join(srcs))
        if v.get("open_width") is not None:
            parts.append(f"개구 폭 {v['open_width']:.2f} mm, 삽입 폭 {v['part_width']:.2f} mm, 부품 중심 {v['part_center']:.2f} mm, "
                         f"개구 중심 {v['open_center']:.2f} mm")
        if r.get("tolerance_mm") is not None:
            parts.append(f"공차 합 {r['tolerance_mm']:.2f} mm")
        if r.get("min_clear_mm") is not None:
            parts.append(f"최소 여유 {r['min_clear_mm']:.2f} mm")
        parts.append(f"상태 {now_['state']['label']}")
        text = ", ".join(parts)
        return {"label": f"{rec['label']} {rec['part_key']} 평면 검토", "text": text[:600],
                "rev": f"{rec['id']}:{(now_.get('latest') or {}).get('id', '')}:{(now_.get('latest') or {}).get('version', '')}",
                "screen_text": f"{rec['label']}"}

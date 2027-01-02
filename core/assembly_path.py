"""Engine 4.35.0 · Platform 4.99.0 · 조립 경로 검사: 등록 솔리드를 정한 순서 · 방향으로 곧게 밀어 넣을 때의 경로 겹침 · 여유 (RD-AX 5.0 작업 단위 20, ADR 101).

통합설계안 v1.2 14.3 표의 「조립 경로」 줄(삽입 방향 · 순서 · 공구 공간 · 움직임, 필요한 경우 변형 조건 → 정적 확인과 별도 판정, 입력이 없으면 미검토)과
18.1 「정밀 CAD: 실제 연동 규약과 시험용 대상이 확인된 범위만」을 따른다. 솔리드는 단위 17(ADR 099)에 등록한 볼록 Z 기둥 그대로 쓴다.

계산(모델 없음, 메시 없음):
- 움직이는 솔리드 A 를 끝 위치에서 방향 d 의 반대로 이동 거리 L 만큼 물린 곳에서 출발시켜 끝 위치까지 곧게 민다. 위치 u ∈ [0, L].
- 장애물 B 마다 g(u) = 떨어져 있으면 최단거리, 겹치면 −(관통 깊이). 볼록 도형의 부호 있는 거리는 평행 이동에 대해 볼록 함수다.
  그래서 고른 표본(SAMPLES)으로 가장 작은 곳을 찾은 뒤 황금분할로 좁히면 경로 전체의 최소 여유가 나오고,
  최소가 0 이하이면 g(0) > 0 에서 그 자리까지 이분법으로 처음 닿는 위치를 찾는다(볼록이므로 그 구간에서 한 번만 0 을 지난다).
- Z 기둥을 평행 이동하면 여전히 Z 기둥이므로 어떤 방향 벡터든 같은 식으로 계산한다. Z축 회전 · X · Y축 회전하며 넣기는 계산하지 않는다.
- 장애물은 고정 솔리드와 앞 단계에서 이미 끝 위치에 놓인 솔리드다. 뒤 단계 솔리드는 아직 없다(조립 순서).
- 공구 공간은 사람이 등록한 공구 외곽 솔리드를 그 단계가 끝났을 때 놓인 솔리드들과 정적으로 견준다(움직이는 솔리드는 빼고). 공구가 들어오는 경로는 미확인이다.
- 「변형이 필요한 단계」(스냅핏 · 압입 등)는 변형 조건을 계산하지 않으므로 그 단계를 미검토로 두고 수치만 참고로 보인다.

결과 문구에는 늘 「직선 이동 경로의 겹침 · 여유만 계산. 회전하며 넣기 · 변형 · 공구 접근 경로 · 힘 · 실물 조립 미확인」이 붙는다.
"""
from __future__ import annotations

import json
import math
import secrets
from contextlib import closing
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from .db_utils import connect
from .dxf2d import EPS_MM
from .planar_review import clean_rules
from .solid_check import (CLEAR, CONTACT, INTERFERE, INVALID, OK, SHORT, STATUS_KO, UNDET, UNSUPPORTED, _now, _r, _row, _text, check_pair,
                          footprint, mm, plane_depth, plane_distance, validate, zrange)

RULE_VERSION = "path-1"
TOOL = "RD-AX 조립 경로 계산 path-1 · 볼록 Z 기둥 직선 이동, 부호 있는 거리의 볼록성(표본 + 황금분할 + 이분법)"
SAMPLES = 64          # 경로 표본 수. 가장 작은 곳 주변을 황금분할로 좁힌다
REFINE = 80           # 황금분할 반복(구간 폭 0.618^80 배)
BISECT = 60
MAX_STEPS = 12
MAX_TRAVEL_MM = 2000.0
NOT_REVIEWED, SEATED = "not_reviewed", "seated"
PATH_KO = {**STATUS_KO, NOT_REVIEWED: "미검토", SEATED: "끝에서 안착"}
ORDER = {INVALID: 0, UNSUPPORTED: 1, INTERFERE: 2, SHORT: 3, CONTACT: 4, UNDET: 5, NOT_REVIEWED: 6, CLEAR: 7, OK: 8, SEATED: 9}
UNCHECKED = ("회전하며 넣기", "변형(스냅핏 · 압입)", "공구 접근 경로", "힘 · 마찰", "실물 조립")
LIMIT_TEXT = "직선 이동 경로의 겹침 · 여유만 계산. " + " · ".join(UNCHECKED) + " 미확인"
AXES = {"+x": (1.0, 0.0, 0.0), "-x": (-1.0, 0.0, 0.0), "+y": (0.0, 1.0, 0.0), "-y": (0.0, -1.0, 0.0), "+z": (0.0, 0.0, 1.0), "-z": (0.0, 0.0, -1.0)}


# ================================================================ 입력 정리
def _num(v: Any) -> Optional[float]:
    if v in (None, ""):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return math.nan
    return f


def direction_of(raw: Any) -> tuple[Optional[tuple[float, float, float]], str]:
    """'+z' 같은 축 이름이나 [dx, dy, dz] 를 단위 벡터로. 못 읽으면 (None, 까닭)."""
    if raw in (None, "", []):
        return None, "삽입 방향이 없습니다."
    if isinstance(raw, str):
        key = raw.strip().lower().replace(" ", "")
        if key in ("x", "y", "z"):
            key = "+" + key
        if key in AXES:
            return AXES[key], ""
        return None, f"삽입 방향 {raw} 를 읽지 못했습니다(+x · -x · +y · -y · +z · -z 또는 [dx, dy, dz])."
    if isinstance(raw, Sequence) and len(raw) == 3:
        v = [_num(x) for x in raw]
        if any(x is None or not math.isfinite(x) for x in v):
            return None, "삽입 방향 벡터에 숫자가 아닌 칸이 있습니다."
        n = math.sqrt(sum(x * x for x in v))  # type: ignore[operator]
        if n <= 1e-12:
            return None, "삽입 방향 벡터의 길이가 0 입니다."
        return (v[0] / n, v[1] / n, v[2] / n), ""  # type: ignore[operator]
    return None, "삽입 방향을 읽지 못했습니다."


def clean_steps(raw: Any) -> list[dict[str, Any]]:
    """단계를 정리한다. 방향 · 거리가 틀려도 거절하지 않고 그 단계의 판정에서 까닭을 보인다."""
    if not isinstance(raw, list) or not raw:
        raise ValueError("조립 단계를 하나 이상 적어 주세요(움직일 솔리드 · 삽입 방향 · 이동 거리).")
    if len(raw) > MAX_STEPS:
        raise ValueError(f"조립 단계는 {MAX_STEPS}개까지입니다.")
    out, seen = [], set()
    for i, s in enumerate(raw):
        if not isinstance(s, Mapping) or not str(s.get("solid") or "").strip():
            raise ValueError(f"{i + 1}단계에 움직일 솔리드가 없습니다.")
        sid = str(s["solid"]).strip()
        if sid in seen:
            raise ValueError(f"{i + 1}단계: 같은 솔리드를 두 번 넣는 순서는 받지 않습니다.")
        seen.add(sid)
        d = s.get("direction")
        out.append({"solid": sid, "direction": list(d) if isinstance(d, (list, tuple)) else (str(d).strip() if d not in (None, "") else ""),
                    "travel_mm": _num(s.get("travel_mm")), "tool": str(s.get("tool") or "").strip(),
                    "deform": bool(s.get("deform")), "rotate_deg": _num(s.get("rotate_deg")) or 0.0, "note": _text(s.get("note"), 120)})
    return out


# ================================================================ 경로 계산
def moved(spec: Mapping[str, Any], off: Sequence[float]) -> dict[str, Any]:
    return {**spec, "x": spec["x"] + off[0], "y": spec["y"] + off[1], "z": spec["z"] + off[2]}


def signed_gap(a: Mapping[str, Any], b: Mapping[str, Any]) -> float:
    """떨어져 있으면 최단거리, 겹치면 −관통 깊이, 맞닿으면 0. 두 솔리드 모두 validate 를 통과했어야 한다(둥글리지 않는다)."""
    fa, fb = footprint(a), footprint(b)
    (a0, a1), (b0, b1) = zrange(a), zrange(b)
    zov = min(a1, b1) - max(a0, b0)
    d_xy = plane_distance(fa, fb)
    if zov <= 0:
        return math.hypot(d_xy, -zov)
    if d_xy > 0:
        return d_xy
    return -min(zov, plane_depth(fa, fb))


def sweep(a: Mapping[str, Any], b: Mapping[str, Any], d: Sequence[float], travel: float) -> dict[str, Any]:
    """A 를 끝 위치 기준 −L·d 에서 출발해 끝 위치까지 민다. 장애물 B 와의 경로 최소 여유 · 처음 닿는 위치."""
    def g(u: float) -> float:
        k = u - travel  # 끝 위치 기준 이동량(음수 → 물린 곳)
        return signed_gap(moved(a, (d[0] * k, d[1] * k, d[2] * k)), b)
    us = [travel * i / SAMPLES for i in range(SAMPLES + 1)]
    gs = [g(u) for u in us]
    i = min(range(len(gs)), key=lambda j: (gs[j], -j))
    lo, hi = us[max(i - 1, 0)], us[min(i + 1, SAMPLES)]
    phi = (math.sqrt(5) - 1) / 2
    x1, x2 = hi - phi * (hi - lo), lo + phi * (hi - lo)
    f1, f2 = g(x1), g(x2)
    for _ in range(REFINE):
        if f1 <= f2:
            hi, x2, f2 = x2, x1, f1
            x1 = hi - phi * (hi - lo)
            f1 = g(x1)
        else:
            lo, x1, f1 = x1, x2, f2
            x2 = lo + phi * (hi - lo)
            f2 = g(x2)
    u_min, g_min = min(((us[i], gs[i]), (x1, f1), (x2, f2)), key=lambda t: (t[1], -t[0]))
    start, end = gs[0], gs[-1]
    first = None
    if g_min <= EPS_MM and start > EPS_MM:
        a_, b_ = 0.0, u_min
        for _ in range(BISECT):
            m = (a_ + b_) / 2
            if g(m) > EPS_MM:
                a_ = m
            else:
                b_ = m
        first = b_
    elif g_min <= EPS_MM:
        first = 0.0
    return {"start_mm": start, "end_mm": end, "min_mm": g_min, "at_mm": u_min, "first_contact_mm": first}


def _judge(s: Mapping[str, Any], travel: float, rules: Mapping[str, Any]) -> dict[str, Any]:
    """장애물 하나의 경로 판정. 순서: 시작 겹침 → 경로 간섭 → 경로 접촉 / 끝 안착 → 공차 → 경로 최소 여유 기준."""
    tol = rules.get("tolerance_mm") if rules.get("tolerance_source") else None
    limit = rules.get("min_clear_mm") if rules.get("min_source") else None
    gmin, first, end = s["min_mm"], s["first_contact_mm"], s["end_mm"]

    def done(status: str, detail: str, **extra: Any) -> dict[str, Any]:
        return {"status": status, "status_label": PATH_KO[status], "detail": detail, **extra}
    if s["start_mm"] < -EPS_MM:
        return done(INTERFERE, f"출발 위치에서 이미 {mm(-s['start_mm'])} 겹칩니다. 이동 거리나 방향을 확인해 주세요.", where="start")
    if gmin < -EPS_MM:
        rest = travel - (first or 0.0)
        tail = " 끝 위치에서도 겹칩니다(정적 겹침은 정밀 검사에서 따로 봅니다)." if end < -EPS_MM else " 끝 위치에서는 겹치지 않아 지나가는 길에서만 부딪힙니다."
        if tol is not None and -gmin <= tol + EPS_MM:
            return done(UNDET, f"{mm(first)} 민 곳(끝까지 {mm(rest)})에서 명목상 {mm(-gmin)} 겹치지만 공차 합 {mm(tol)} 안이라 판정을 보류합니다.",
                        reference=INTERFERE, first_contact_mm=_r(first))
        return done(INTERFERE, f"{mm(first)} 민 곳(끝까지 {mm(rest)})에서 닿기 시작해 가장 깊게 {mm(-gmin)} 겹칩니다." + tail,
                    first_contact_mm=_r(first), depth_mm=_r(-gmin))
    if gmin <= EPS_MM:
        if first is not None and first >= travel - 2 * EPS_MM:
            return done(SEATED, "끝 위치에서만 맞닿습니다(안착 면). 지나가는 길에서는 닿지 않습니다.")
        return done(CONTACT, f"{mm(first)} 민 곳부터 맞닿은 채로 움직입니다(미끄러짐). 공차에 따라 걸리거나 떨어질 수 있습니다."
                    if tol is not None else f"{mm(first)} 민 곳부터 맞닿은 채로 움직입니다(미끄러짐).", first_contact_mm=_r(first))
    detail = f"경로 최소 여유 {mm(gmin)}({mm(s['at_mm'])} 민 곳)."
    if not rules.get("frame_ok"):
        return done(UNDET, "같은 조립 좌표계인지 확인하기 전이라 판정하지 않았습니다. 수치는 참고입니다: " + detail, reference=CLEAR)
    if tol is not None and gmin - tol <= EPS_MM:
        return done(UNDET, detail + f" 공차 합 {mm(tol)} 끝에서 닿을 수 있어 판정을 보류합니다.", reference=CLEAR)
    if limit is None:
        return done(CLEAR, detail + (" 경로 최소 여유 기준의 출처가 없어 기준과 견주지 않았습니다." if rules.get("min_clear_mm") is not None
                                     else " 경로 최소 여유 기준이 없어 닿지 않는지만 확인했습니다."))
    if gmin < limit - EPS_MM:
        return done(SHORT, detail + f" 명목부터 기준 {mm(limit)}보다 {mm(limit - gmin)} 짧습니다.", shortfall_mm=_r(limit - gmin))
    if tol is None:
        return done(UNDET, detail + " 공차 합(출처 포함)이 없어 명목 여유까지만 계산했습니다.", reference=CLEAR)
    worst = gmin - tol
    if abs(worst - limit) < EPS_MM:
        return done(UNDET, detail + " 공차 끝의 여유가 기준과 같아 판정을 보류합니다(경계).", worst_mm=_r(worst))
    if worst < limit:
        return done(SHORT, detail + f" 공차를 반영하면 기준보다 {mm(limit - worst)} 짧습니다.", worst_mm=_r(worst), shortfall_mm=_r(limit - worst))
    return done(OK, detail + f" 공차 끝에서도 기준보다 {mm(worst - limit)} 깁니다.", worst_mm=_r(worst), margin_mm=_r(worst - limit))


def _worst(rows: Sequence[Mapping[str, Any]]) -> str:
    return min((r["status"] for r in rows), key=lambda k: ORDER[k]) if rows else CLEAR


def run(solids: Mapping[str, Mapping[str, Any]], steps: Sequence[Mapping[str, Any]], fixed: Sequence[str], rules: Mapping[str, Any]) -> dict[str, Any]:
    """solids: id → {"id", "label", "spec"}. 단계마다 장애물 행 · 공구 행 · 단계 판정을 낸다."""
    placed = [x for x in dict.fromkeys(fixed) if x not in {s["solid"] for s in steps}]
    out_steps = []
    for n, st in enumerate(steps, 1):
        me = solids[st["solid"]]
        head = {"no": n, "solid": me["id"], "label": me["label"], "name": me["spec"].get("name", ""), "travel_mm": st["travel_mm"],
                "direction": st["direction"], "deform": st["deform"], "obstacles": [], "tool": None}

        def stop(status: str, why: str) -> dict[str, Any]:
            return {**head, "status": status, "status_label": PATH_KO[status], "detail": why}
        code, why = validate(me["spec"])
        d, dwhy = direction_of(st["direction"])
        L = st["travel_mm"]
        if code:
            out_steps.append(stop(code, f"{me['label']}: {why}"))
        elif abs(st["rotate_deg"]) > 1e-9:
            out_steps.append(stop(UNSUPPORTED, "회전하며 넣는 경로는 계산하지 않습니다(직선 이동만)."))
        elif d is None or L is None or not math.isfinite(L) or L <= EPS_MM or L > MAX_TRAVEL_MM:
            miss = dwhy or (f"이동 거리는 0 보다 크고 {MAX_TRAVEL_MM:.0f} mm 이하여야 합니다." if L is not None else "이동 거리가 없습니다.")
            out_steps.append(stop(NOT_REVIEWED, miss + " 입력이 없거나 틀린 단계는 미검토로 둡니다(14.3)."))
        else:
            obs = []
            for oid in placed:
                o = solids[oid]
                ocode, owhy = validate(o["spec"])
                if ocode:
                    obs.append({"obstacle": oid, "label": o["label"], "status": ocode, "status_label": PATH_KO[ocode], "detail": owhy})
                    continue
                s = sweep(me["spec"], o["spec"], d, L)
                obs.append({"obstacle": oid, "label": o["label"], **{k: _r(v) for k, v in s.items()}, **_judge(s, L, rules)})
            obs.sort(key=lambda r: (ORDER[r["status"]], r["label"]))
            status = _worst(obs) if obs else CLEAR
            detail = "장애물이 없습니다(처음 놓는 솔리드)." if not obs else next(r["detail"] for r in obs if r["status"] == status)
            if not obs and not rules.get("frame_ok"):
                status, detail = UNDET, "같은 조립 좌표계인지 확인하기 전입니다. " + detail
            tool = None
            if st["tool"]:
                t = solids[st["tool"]]
                others = [solids[x] for x in placed]
                trows = [check_pair({**t, "label": f"공구 {t['label']}"}, o, rules, narrow=False) for o in others]
                tcode, twhy = validate(t["spec"])
                if tcode:
                    tool = {"label": t["label"], "status": tcode, "status_label": PATH_KO[tcode], "detail": twhy, "rows": []}
                else:
                    tst = _worst([{"status": r["status"]} for r in trows]) if trows else CLEAR
                    tool = {"label": t["label"], "status": tst, "status_label": PATH_KO[tst],
                            "detail": ("공구 외곽이 놓인 솔리드와 겹칩니다. 공구 공간이 부족합니다." if tst == INTERFERE else
                                       "공구 외곽이 놓인 솔리드와 겹치지 않습니다(끝 위치의 정적 확인만, 공구 접근 경로는 미확인)."
                                       if tst not in (INVALID, UNSUPPORTED, UNDET) else "공구 공간을 판정하지 못했습니다. 행의 까닭을 보세요."),
                            "rows": [{k: r.get(k) for k in ("pair", "status", "status_label", "detail", "distance_mm", "depth_mm")} for r in trows]}
                    if ORDER[tst] < ORDER[status]:
                        status, detail = tst, "공구 공간: " + tool["detail"]
            if st["deform"]:
                ref = PATH_KO[status]
                status, detail = NOT_REVIEWED, f"변형이 필요한 단계라 판정하지 않습니다(변형 조건 미계산). 수치 참고: {ref}, {detail}"
            out_steps.append({**head, "obstacles": obs, "tool": tool, "status": status, "status_label": PATH_KO[status], "detail": detail})
        placed.append(st["solid"])
    counts = {k: sum(1 for s in out_steps if s["status"] == k) for k in PATH_KO}
    parts = [f"{PATH_KO[k]} {counts[k]}" for k in sorted(counts, key=lambda k: ORDER.get(k, 99)) if counts[k]]
    summary = (f"조립 {len(out_steps)}단계: " + " · ".join(parts) + ". " if out_steps else "단계가 없습니다. ") + LIMIT_TEXT
    report = {"tool": TOOL, "rule_version": RULE_VERSION, "eps_mm": EPS_MM, "samples": SAMPLES, "refine": REFINE,
              "fixed": [solids[x]["label"] for x in dict.fromkeys(fixed) if x in solids and x not in {s["solid"] for s in steps}],
              "unchecked": list(UNCHECKED),
              "rules": {k: rules.get(k) for k in ("frame_ok", "tolerance_mm", "tolerance_source", "min_clear_mm", "min_source")}}
    return {"steps": out_steps, "summary": summary, "counts": counts, "report": report}


# ================================================================ 저장(AP-n)
DDL = """CREATE TABLE IF NOT EXISTS assembly_paths (
    id TEXT PRIMARY KEY, project_id TEXT NOT NULL, no INTEGER NOT NULL, rules_json TEXT NOT NULL, snapshot_json TEXT NOT NULL,
    summary TEXT NOT NULL, superseded_by TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE (project_id, no))"""


class AssemblyService:
    """조립 경로 미리보기 · 기록(AP-n) · 지금 상태. 솔리드는 단위 17 의 SolidService 가 가진 등록 목록을 쓴다."""

    def __init__(self, db_path: Path, solids: Any):
        self._db = db_path
        self.solids = solids
        with closing(connect(db_path)) as conn, conn:
            conn.execute(DDL)

    def _pick(self, project_id: str, steps_raw: Any, fixed_raw: Any) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]], list[str]]:
        steps = clean_steps(steps_raw)
        fixed = [str(x) for x in (fixed_raw or []) if str(x).strip()]
        have = {b["id"]: b for b in self.solids.store.bodies(project_id)}
        want = list(dict.fromkeys([s["solid"] for s in steps] + [s["tool"] for s in steps if s["tool"]] + fixed))
        missing = [x for x in want if x not in have]
        if missing:
            raise KeyError(missing[0])
        tools = {s["tool"] for s in steps if s["tool"]}
        if tools & ({s["solid"] for s in steps} | set(fixed)):
            raise ValueError("공구 외곽 솔리드는 조립 단계나 고정 솔리드로 함께 쓰지 않습니다.")
        return {k: have[k] for k in want}, steps, fixed

    def preview(self, project_id: str, steps: Any, fixed: Any, rules: Any) -> dict[str, Any]:
        solids, st, fx = self._pick(project_id, steps, fixed)
        r = clean_rules(rules if isinstance(rules, Mapping) else {})
        return {"rules": r, "steps": st, "fixed": fx, "result": run(solids, st, fx, r)}

    def record(self, project_id: str, steps: Any, fixed: Any, rules: Any, who: str, note: str = "") -> dict[str, Any]:
        solids, st, fx = self._pick(project_id, steps, fixed)
        r = clean_rules(rules if isinstance(rules, Mapping) else {})
        snap = {"rule_version": RULE_VERSION, "steps": st, "fixed": fx,
                "solids": {k: {"label": v["label"], "version": v["version"], "print": v["print"], "spec": v["spec"]} for k, v in solids.items()},
                "result": run(solids, st, fx, r)}
        pid = "ap" + secrets.token_hex(6)
        with closing(connect(self._db)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            no = conn.execute("SELECT COALESCE(MAX(no), 0) + 1 FROM assembly_paths WHERE project_id=?", (project_id,)).fetchone()[0]
            conn.execute("INSERT INTO assembly_paths (id, project_id, no, rules_json, snapshot_json, summary, note, created_by, created_at) "
                         "VALUES (?,?,?,?,?,?,?,?,?)", (pid, project_id, no, json.dumps(r, ensure_ascii=False), json.dumps(snap, ensure_ascii=False),
                                                         snap["result"]["summary"], _text(note, 300), who, _now()))
        return self.get(project_id, pid) or {}

    def _all(self, sql: str, args: tuple[Any, ...]) -> list[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            conn.row_factory = _row
            return conn.execute(sql, args).fetchall()

    @staticmethod
    def _rec(r: Mapping[str, Any]) -> dict[str, Any]:
        return {"id": r["id"], "no": r["no"], "label": f"AP-{r['no']}", "rules": json.loads(r["rules_json"]), "snapshot": json.loads(r["snapshot_json"]),
                "summary": r["summary"], "superseded_by": r["superseded_by"], "note": r["note"], "created_by": r["created_by"], "created_at": r["created_at"]}

    def get(self, project_id: str, path_id: str) -> Optional[dict[str, Any]]:
        rows = self._all("SELECT * FROM assembly_paths WHERE project_id=? AND id=?", (project_id, path_id))
        return self._rec(rows[0]) if rows else None

    def list(self, project_id: str) -> list[dict[str, Any]]:
        return [self._rec(r) for r in self._all("SELECT * FROM assembly_paths WHERE project_id=? ORDER BY no DESC LIMIT 50", (project_id,))]

    def now(self, project_id: str, rec: Mapping[str, Any]) -> dict[str, Any]:
        """기록이 읽은 솔리드 지문을 지금과 견준다(단위 17 과 같은 규칙). 바뀌었으면 지금 솔리드로 다시 계산해 보인다(저장 안 함)."""
        st = self.solids.state(project_id, rec)
        out: dict[str, Any] = {"state": st}
        if st["state"] == "recheck":
            try:
                out["result"] = self.preview(project_id, rec["snapshot"]["steps"], rec["snapshot"]["fixed"], rec["rules"])["result"]
            except (KeyError, ValueError):
                pass
        return out

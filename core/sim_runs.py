"""Engine 4.35.0 · Platform 4.99.0 · 시뮬레이션 범위 실행: 등록 모델을 입력 범위로 돌리고 경계값 · 실패 사례 · 독립 수치 대조 · 재실행 기록을 남긴다 (RD-AX 5.0 작업 단위 20, ADR 101).

통합설계안 v1.2 14.4 표의 「시뮬레이션」 줄을 따른다.
- 사용자가 넣을 것: 모델, 입력 범위, 초기 조건, 보고 싶은 결과와 허용 기준.
- AX 산출물: 계산 조건, 표, 경계값 · 실패 사례, 원본과 재실행 기록.
- 전진 조건: 계산기 · 해석기 실행 증거가 필요하다. 모델이 불완전하면 가정만 제시한다.

여기서 하는 일(모델을 부르지 않는다):
- 등록 물리 모델(core/physics_models.py)만 돌린다. 빠진 입력이 있으면 기본값으로 메우지 않고 빠진 칸을 돌려준다.
- 한 입력을 정한 범위에서 고르게 바꿔 표를 만든다. 계산이 성립하지 않는 점(예: 문턱 전압 ≥ 공급 전압)은 「계산 실패」와 까닭으로 남긴다.
- 허용 기준(출처 필수)이 있으면 줄마다 판정하고, 판정이 바뀌는 두 점 사이에서 이분법으로 경계값을 찾는다.
- 닫힌 식 결과를 식과 독립인 수치 적분(RK4)으로 다시 풀어 상대 오차를 남긴다(실행 증거). 독립 해석기가 없는 모델은 「대조 없음」이라고 적는다.
- 외부 해석기(ngspice)가 필요한 모델은 그 도구가 서버에 있을 때만 돈다. 없으면 「실행 불가」로 두고 결과를 지어내지 않는다.
- 기록(SIM-n)은 조건 · 표 · 결과 지문을 고정하고, 재실행은 같은 조건으로 다시 계산해 지문이 같은지 견준다.
"""
from __future__ import annotations

import hashlib
import json
import math
import secrets
import shutil
from contextlib import closing
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

from . import physics_models as pm
from .db_utils import connect
from .solid_check import _now, _row, _text

RULE_VERSION = "sim-1"
MAX_STEPS = 101
REF_STEPS = 4000
REF_TOL = 1e-6          # 닫힌 식과 수치 적분의 상대 오차 허용(이보다 크면 「대조 불일치」)


def _foster_end(v: Mapping[str, float]) -> Optional[float]:
    if v["tau_s"] <= 0 or v["duration_s"] < 0 or v["rth_cw"] < 0:
        return None
    return pm.thermal_foster_curve(dict(v), points=2)["temp_c"][-1]


def _foster_ref(v: Mapping[str, float]) -> Optional[float]:
    """C·dT/dt = P − (T − T_amb)/R_th, C = τ/R_th 를 RK4 로 푼다(닫힌 식을 쓰지 않는다)."""
    p, r, tau, ta, dur = v["p_w"], v["rth_cw"], v["tau_s"], v["t_amb_c"], v["duration_s"]
    if tau <= 0 or r <= 0 or dur < 0:
        return None
    c = tau / r
    f = lambda T: (p - (T - ta) / r) / c  # noqa: E731
    T, h = ta, dur / REF_STEPS
    for _ in range(REF_STEPS):
        k1 = f(T)
        k2 = f(T + h * k1 / 2)
        k3 = f(T + h * k2 / 2)
        k4 = f(T + h * k3)
        T += h * (k1 + 2 * k2 + 2 * k3 + k4) / 6
    return T


def _rc_time(v: Mapping[str, float]) -> Optional[float]:
    if v["r_ohm"] <= 0 or v["c_nf"] <= 0:
        return None
    return pm.rc_debounce_time_s(dict(v))


def _rc_ref(v: Mapping[str, float]) -> Optional[float]:
    """dv/dt = (V_s − v)/RC 를 RK4 로 적분하다 v 가 V_IH 를 넘는 칸에서 3차 에르미트 보간으로 넘는 시각을 찾는다."""
    vs, vih = v["v_supply_v"], v["vih_v"]
    rc = v["r_ohm"] * v["c_nf"] * 1e-9
    if rc <= 0 or vih <= 0 or vih >= vs:
        return None
    f = lambda x: (vs - x) / rc  # noqa: E731
    h = 12 * rc / REF_STEPS
    t, x = 0.0, 0.0
    for _ in range(REF_STEPS):
        k1 = f(x)
        k2 = f(x + h * k1 / 2)
        k3 = f(x + h * k2 / 2)
        k4 = f(x + h * k3)
        nx = x + h * (k1 + 2 * k2 + 2 * k3 + k4) / 6
        if nx >= vih:
            d0, d1 = f(x) * h, f(nx) * h
            lo, hi = 0.0, 1.0
            for _ in range(60):
                s = (lo + hi) / 2
                val = ((2 * s ** 3 - 3 * s ** 2 + 1) * x + (s ** 3 - 2 * s ** 2 + s) * d0 + (-2 * s ** 3 + 3 * s ** 2) * nx + (s ** 3 - s ** 2) * d1)
                lo, hi = (s, hi) if val < vih else (lo, s)
            return t + h * (lo + hi) / 2
        t, x = t + h, nx
    return None


def _cutoff(v: Mapping[str, float]) -> Optional[float]:
    return pm.load_cutoff_time_s(dict(v))


# 범위 실행을 지원하는 모델: (결과 이름, 결과 단위, 계산, 독립 대조, 대조 방법)
MODELS: dict[str, dict[str, Any]] = {
    pm.MODEL_THERMAL_FOSTER_V1.model_id: {"output": "t_end_c", "output_label": "끝 시각 온도", "unit": "°C", "calc": _foster_end, "ref": _foster_ref,
                                          "ref_method": f"RK4 수치 적분 {REF_STEPS}걸음(닫힌 식 미사용)"},
    pm.MODEL_RC_DEBOUNCE_V1.model_id: {"output": "t_s", "output_label": "문턱 도달 시간", "unit": "s", "calc": _rc_time, "ref": _rc_ref,
                                       "ref_method": f"RK4 수치 적분 {REF_STEPS}걸음 + 칸 안 보간(닫힌 식 미사용)"},
    pm.MODEL_LOAD_CUTOFF_V1.model_id: {"output": "t_s", "output_label": "차단 지연 합", "unit": "s", "calc": _cutoff, "ref": None,
                                       "ref_method": "합산식이라 따로 대조할 해석기가 없음"},
}


def limits() -> list[dict[str, Any]]:
    """지원 모델과 한계 — 화면에 그대로 보인다."""
    out = []
    for mid, m in pm.REGISTRY.items():
        spec = MODELS.get(mid)
        if spec:
            out.append({"model_id": mid, "title": m.title, "required": list(m.required), "units": dict(m.units), "sweep": True,
                        "output": spec["output_label"], "output_unit": spec["unit"], "reference": spec["ref_method"],
                        "limit": "단일 입력 범위만(두 입력 동시 변경 없음). 모델 식 밖의 현상(열 확산 다단 · 부품 편차 · 온도 의존)은 계산하지 않음."})
        elif m.tool:
            have = shutil.which(m.tool) is not None
            out.append({"model_id": mid, "title": m.title, "required": list(m.required), "sweep": False, "tool": m.tool, "tool_present": have,
                        "limit": f"{m.tool} 이 서버에 {'있지만 범위 실행은 아직 연결하지 않았습니다' if have else '없어 실행 불가입니다'}. 결과를 지어내지 않습니다."})
        else:
            out.append({"model_id": mid, "title": m.title, "required": list(m.required), "sweep": False,
                        "limit": "과제 그림 경로에서만 씁니다. 범위 실행은 연결하지 않았습니다."})
    return out


# ================================================================ 입력 정리
def _num(v: Any, what: str) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{what} 는 숫자여야 합니다.") from exc
    if not math.isfinite(f):
        raise ValueError(f"{what} 는 유한한 수여야 합니다.")
    return f


def clean(raw: Mapping[str, Any]) -> dict[str, Any]:
    mid = str(raw.get("model_id") or "").strip()
    model = pm.REGISTRY.get(mid)
    if model is None:
        raise ValueError("등록된 모델을 골라 주세요.")
    inputs_raw = raw.get("inputs") if isinstance(raw.get("inputs"), Mapping) else {}
    inputs = {k: _num(inputs_raw[k], k) for k in model.required if inputs_raw.get(k) not in (None, "") and k != "netlist_path"}
    sw = raw.get("sweep") if isinstance(raw.get("sweep"), Mapping) else {}
    key = str(sw.get("key") or "").strip()
    sweep = None
    if key:
        if key not in model.required:
            raise ValueError(f"바꿀 입력 {key} 는 이 모델의 입력이 아닙니다.")
        steps = int(_num(sw.get("steps", 11), "점 수"))
        if not 2 <= steps <= MAX_STEPS:
            raise ValueError(f"점 수는 2 이상 {MAX_STEPS} 이하입니다.")
        sweep = {"key": key, "start": _num(sw.get("start"), "시작값"), "stop": _num(sw.get("stop"), "끝값"), "steps": steps}
    cr = raw.get("criterion") if isinstance(raw.get("criterion"), Mapping) else {}
    crit = None
    if cr.get("limit") not in (None, ""):
        op = str(cr.get("op") or "<=")
        if op not in ("<=", ">="):
            raise ValueError("허용 기준은 이하(<=) 또는 이상(>=) 입니다.")
        crit = {"op": op, "limit": _num(cr.get("limit"), "허용 기준"), "source": _text(cr.get("source"))}
    return {"model_id": mid, "inputs": inputs, "sweep": sweep, "criterion": crit, "note": _text(raw.get("note"), 200)}


def _ok(crit: Mapping[str, Any], y: float) -> bool:
    return y <= crit["limit"] if crit["op"] == "<=" else y >= crit["limit"]


def fingerprint(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:12]


def run(cond: Mapping[str, Any]) -> dict[str, Any]:
    """조건 하나를 돌린다. 지원하지 않거나 입력이 빠지면 status 와 까닭만 돌려준다."""
    mid = cond["model_id"]
    model = pm.REGISTRY[mid]
    base = {"model_id": mid, "title": model.title, "figure_kind": model.figure_kind, "rule_version": RULE_VERSION}
    if model.tool and shutil.which(model.tool) is None:
        return {**base, "status": "tool_required", "detail": f"{model.tool} 이 서버에 없어 실행하지 않았습니다. 결과를 지어내지 않습니다.", "rows": []}
    spec = MODELS.get(mid)
    if spec is None:
        return {**base, "status": "unsupported", "detail": "이 모델은 범위 실행을 연결하지 않았습니다(과제 그림 경로만).", "rows": []}
    sw = cond["sweep"]
    need = [k for k in model.required if k not in cond["inputs"] and not (sw and sw["key"] == k)]
    if need:
        return {**base, "status": "missing_inputs", "missing": need,
                "detail": "빠진 입력: " + ", ".join(need) + ". 기본값으로 메우지 않습니다. 가정만 제시하려면 값을 직접 적어 주세요.", "rows": []}
    calc: Callable[[Mapping[str, float]], Optional[float]] = spec["calc"]
    ref = spec["ref"]
    crit = cond["criterion"] if cond["criterion"] and cond["criterion"]["source"] else None
    xs = [None] if not sw else [sw["start"] + (sw["stop"] - sw["start"]) * i / (sw["steps"] - 1) for i in range(sw["steps"])]
    rows, worst_err = [], 0.0
    for x in xs:
        v = dict(cond["inputs"])
        if sw:
            v[sw["key"]] = x
        try:
            y = calc(v)
        except (ZeroDivisionError, ValueError, OverflowError):
            y = None
        row: dict[str, Any] = {"x": None if x is None else round(x, 9), "y": None if y is None else round(y, 9)}
        if y is None or not math.isfinite(y):
            row.update(status="failed", why=_why(mid, v))
        else:
            if ref is not None:
                yr = ref(v)
                err = abs(yr - y) / max(abs(y), 1e-12) if yr is not None else math.inf
                worst_err = max(worst_err, err)
                row["ref"] = None if yr is None else round(yr, 9)
            row["status"] = ("pass" if _ok(crit, y) else "fail") if crit else "computed"
        rows.append(row)
    bounds = []
    if sw and crit:
        for a, b in zip(rows, rows[1:]):
            if {a["status"], b["status"]} == {"pass", "fail"}:
                lo, hi = a["x"], b["x"]
                ga = _ok(crit, a["y"])
                for _ in range(80):
                    mid_x = (lo + hi) / 2
                    y = calc({**cond["inputs"], sw["key"]: mid_x})
                    if y is not None and _ok(crit, y) == ga:
                        lo = mid_x
                    else:
                        hi = mid_x
                bounds.append({"x": round((lo + hi) / 2, 9), "between": [a["x"], b["x"]], "to": "fail" if ga else "pass"})
    fails = [r for r in rows if r["status"] == "failed"]
    reference = ({"method": spec["ref_method"], "max_rel_err": worst_err if math.isfinite(worst_err) else None, "tol": REF_TOL,
                  "ok": math.isfinite(worst_err) and worst_err <= REF_TOL} if ref is not None else {"method": spec["ref_method"], "ok": None})
    out = {**base, "status": "computed", "output": spec["output"], "output_label": spec["output_label"], "unit": spec["unit"],
           "sweep": sw, "criterion": cond["criterion"], "criterion_used": bool(crit), "rows": rows, "bounds": bounds, "failures": len(fails),
           "reference": reference, "engine": "닫힌 식(등록 모델) · 모델 호출 없음"}
    out["summary"] = _summary(out, cond)
    out["result_print"] = fingerprint({"rows": rows, "bounds": bounds})
    return out


def _why(mid: str, v: Mapping[str, float]) -> str:
    if mid == pm.MODEL_RC_DEBOUNCE_V1.model_id:
        if v["vih_v"] >= v["v_supply_v"]:
            return "문턱 전압이 공급 전압 이상이라 입력이 문턱에 닿지 않습니다."
        if v["vih_v"] <= 0:
            return "문턱 전압이 0 이하입니다."
        return "R · C 가 0 이하입니다."
    if mid == pm.MODEL_THERMAL_FOSTER_V1.model_id:
        return "시간 상수 · 열저항 · 시간 중 성립하지 않는 값이 있습니다(τ ≤ 0 등)."
    return "식이 성립하지 않는 입력입니다."


def _summary(r: Mapping[str, Any], cond: Mapping[str, Any]) -> str:
    n = len(r["rows"])
    parts = [f"{r['title']} · {n}점"]
    if r["criterion"] and not r["criterion_used"]:
        parts.append("허용 기준의 출처가 없어 판정하지 않음")
    elif r["criterion_used"]:
        ok = sum(1 for x in r["rows"] if x["status"] == "pass")
        parts.append(f"기준 충족 {ok} · 미충족 {sum(1 for x in r['rows'] if x['status'] == 'fail')}")
        if r["bounds"]:
            parts.append("경계값 " + ", ".join(f"{b['x']:.6g}" for b in r["bounds"]))
    if r["failures"]:
        parts.append(f"계산 실패 {r['failures']}점")
    ref = r["reference"]
    if ref.get("ok") is True:
        parts.append(f"독립 수치 대조 일치(최대 상대 오차 {ref['max_rel_err']:.1e})")
    elif ref.get("ok") is False:
        parts.append("독립 수치 대조 불일치 — 결과를 쓰기 전에 확인 필요")
    else:
        parts.append("독립 대조 없음")
    return " · ".join(parts) + ". 모델 식 밖의 현상과 실측은 미확인"


# ================================================================ 기록(SIM-n)과 재실행
DDL = """CREATE TABLE IF NOT EXISTS sim_runs (
    id TEXT PRIMARY KEY, project_id TEXT NOT NULL, no INTEGER NOT NULL, cond_json TEXT NOT NULL, result_json TEXT NOT NULL,
    cond_print TEXT NOT NULL, result_print TEXT NOT NULL, summary TEXT NOT NULL, rerun_of TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE (project_id, no))"""


class SimService:
    def __init__(self, db_path: Path):
        self._db = db_path
        with closing(connect(db_path)) as conn, conn:
            conn.execute(DDL)

    def preview(self, raw: Mapping[str, Any]) -> dict[str, Any]:
        cond = clean(raw)
        return {"condition": cond, "result": run(cond)}

    def record(self, project_id: str, raw: Mapping[str, Any], who: str, *, rerun_of: str = "") -> dict[str, Any]:
        cond = clean(raw)
        res = run(cond)
        if res["status"] != "computed":
            raise ValueError(res["detail"])
        sid = "sim" + secrets.token_hex(6)
        with closing(connect(self._db)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            no = conn.execute("SELECT COALESCE(MAX(no), 0) + 1 FROM sim_runs WHERE project_id=?", (project_id,)).fetchone()[0]
            conn.execute("INSERT INTO sim_runs (id, project_id, no, cond_json, result_json, cond_print, result_print, summary, rerun_of, created_by, created_at) "
                         "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                         (sid, project_id, no, json.dumps(cond, ensure_ascii=False), json.dumps(res, ensure_ascii=False), fingerprint(cond),
                          res["result_print"], res["summary"], rerun_of, who, _now()))
        return self.get(project_id, sid) or {}

    def _all(self, sql: str, args: tuple[Any, ...]) -> list[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            conn.row_factory = _row
            return conn.execute(sql, args).fetchall()

    @staticmethod
    def _rec(r: Mapping[str, Any]) -> dict[str, Any]:
        return {"id": r["id"], "no": r["no"], "label": f"SIM-{r['no']}", "condition": json.loads(r["cond_json"]), "result": json.loads(r["result_json"]),
                "cond_print": r["cond_print"], "result_print": r["result_print"], "summary": r["summary"], "rerun_of": r["rerun_of"],
                "created_by": r["created_by"], "created_at": r["created_at"]}

    def get(self, project_id: str, sim_id: str) -> Optional[dict[str, Any]]:
        rows = self._all("SELECT * FROM sim_runs WHERE project_id=? AND id=?", (project_id, sim_id))
        return self._rec(rows[0]) if rows else None

    def list(self, project_id: str) -> list[dict[str, Any]]:
        return [{k: v for k, v in self._rec(r).items() if k != "result"}
                for r in self._all("SELECT * FROM sim_runs WHERE project_id=? ORDER BY no DESC LIMIT 50", (project_id,))]

    def rerun(self, project_id: str, rec: Mapping[str, Any], who: str) -> dict[str, Any]:
        """같은 조건으로 다시 계산해 새 기록으로 남기고, 결과 지문이 같은지 견준다."""
        new = self.record(project_id, rec["condition"], who, rerun_of=rec["id"])
        same = new["result_print"] == rec["result_print"]
        diff = []
        if not same:
            was = {r["x"]: r for r in rec["result"]["rows"]}
            for r in new["result"]["rows"]:
                p = was.get(r["x"])
                if p is None or p.get("y") != r.get("y") or p.get("status") != r.get("status"):
                    diff.append({"x": r["x"], "was": None if p is None else p.get("y"), "now": r.get("y")})
        return {"run": new, "previous": {"id": rec["id"], "label": rec["label"]}, "same": same, "diff": diff[:20],
                "detail": (f"{rec['label']}와 같은 결과입니다(결과 지문 {new['result_print']})." if same else
                           f"{rec['label']}와 결과가 다릅니다. 모델 식이나 규칙 판이 바뀌었을 수 있습니다(바뀐 점 {len(diff)}개).")}

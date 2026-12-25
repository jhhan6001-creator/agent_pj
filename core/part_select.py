"""Platform 4.24.0: 회로 모듈 부품 추천 — LED 정전류 구동 (계획안 4장, ADR 047).

순서: 조건에서 구동 방식 판정 → 최악 조건의 요구 정격 계산 → 팀 부품표 후보를 필수 조건으로 거름 → 남은 후보 정렬 → 교체 영향.
- 품번은 팀이 올린 부품표에서만 고른다. 표에 없으면 빈자리로 두고 지어내지 않는다.
- 필수 값이 표에 없으면 「자료 필요」, 조건을 벗어나면 「제외」로 수치와 함께 사유를 남긴다. 싸도 정격 · 높이가 모자라면 권장하지 않는다.
- 승인 상태와 조달 정보(재고 · 가격 · 납기)는 따로 표시한다. 조달 값은 표에 적힌 확인 시각 기준이며, 없으면 미확인이다.
- 계산은 단순 직류 · 최악 조건 근사다. 코어 손실 · 온도 곡선 · 제조사 적용식이 다르면 해당 문서를 따른다고 결과에 적는다.
"""
from __future__ import annotations

import csv
import io
import json
import math
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import File, HTTPException, Request, UploadFile

from . import change_log
from .db_utils import connect, retry_locked

CATEGORIES = {"inductor": "인덕터", "sense_resistor": "전류 감지 저항", "driver_ic": "구동 IC"}
APPROVAL_RANK = {"approved": 0, "previously_used": 1, "candidate": 2}
APPROVAL_KO = {"approved": "사내 승인", "previously_used": "과거 사용", "candidate": "미승인 후보", "banned": "사용 금지", "eol": "단종"}
NUM_FIELDS = ("height_mm", "inductance_uH", "isat_A", "irms_A", "dcr_mOhm", "resistance_mOhm", "power_W", "tolerance_pct",
              "vin_max_V", "vin_min_V", "iout_max_A", "vref_V", "price_krw", "price_qty", "stock", "lead_weeks", "datasheet_page")
TEXT_FIELDS = ("category", "mpn", "manufacturer", "approval", "footprint", "topology", "datasheet", "checked_at", "note")
MAX_ROWS = 5000
DEFAULTS = {"ripple_ratio": 0.3, "isat_margin": 0.2, "resistor_derating": 0.5, "headroom_V": 1.0, "current_tol_pct": 5.0}

DDL = """CREATE TABLE IF NOT EXISTS part_library (
    id INTEGER PRIMARY KEY CHECK (id = 1), rows_json TEXT NOT NULL, uploaded_by TEXT NOT NULL, uploaded_at TEXT NOT NULL,
    source_name TEXT NOT NULL DEFAULT '')"""


def _num(v: Any) -> Optional[float]:
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    try:
        f = float(str(v).replace(",", "").strip())
    except ValueError:
        return None
    return f if math.isfinite(f) else None


def parse_library(text: str) -> tuple[list[dict[str, Any]], list[str]]:
    """CSV → 부품 행. 품번 · 분류가 없는 행과 알 수 없는 분류는 건너뛰고 사유를 돌려준다."""
    rows: list[dict[str, Any]] = []
    skipped: list[str] = []
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if not reader.fieldnames or not {"category", "mpn"} <= {f.strip() for f in reader.fieldnames}:
        raise ValueError("CSV 머리에 category, mpn 열이 있어야 합니다.")
    for n, raw in enumerate(reader, 2):
        if len(rows) >= MAX_ROWS:
            raise ValueError(f"부품은 {MAX_ROWS}행까지 올릴 수 있습니다.")
        r = {k.strip(): (v or "").strip() for k, v in raw.items() if k}
        if not r.get("mpn") or r.get("category") not in CATEGORIES:
            skipped.append(f"{n}행: 품번이 없거나 분류가 {', '.join(CATEGORIES)} 가 아님")
            continue
        row: dict[str, Any] = {k: r.get(k, "")[:200] for k in TEXT_FIELDS}
        row["approval"] = row["approval"] if row["approval"] in APPROVAL_KO else "candidate"
        for k in NUM_FIELDS:
            row[k] = _num(r.get(k))
        rows.append(row)
    return rows, skipped


# ---------------------------------------------------------------- 요구 정격
NEED_KO = {"vin_min_V": "입력 최저 전압", "vin_max_V": "입력 최고 전압", "led_count": "LED 직렬 수", "vf_max_V": "LED Vf 최대", "i_led_A": "목표 전류"}
TOPOLOGY_KO = {"buck": "강압", "boost": "승압", "buck_boost": "승강압"}


def requirement_from(body: dict[str, Any]) -> dict[str, Any]:
    need = ("vin_min_V", "vin_max_V", "led_count", "vf_max_V", "i_led_A")
    req = {k: _num(body.get(k)) for k in (*need, "vf_min_V", "fsw_kHz", "vref_V", "max_height_mm", "i_rms_A",
                                         "ripple_ratio", "isat_margin", "resistor_derating", "headroom_V", "current_tol_pct")}
    missing = [NEED_KO[k] for k in need if req[k] is None or req[k] <= 0]
    if missing:
        raise ValueError(f"필수 조건이 비었습니다: {', '.join(missing)}")
    if req["vin_min_V"] > req["vin_max_V"]:
        raise ValueError("입력 최저 전압이 최고 전압보다 큽니다.")
    req["led_count"] = int(req["led_count"])
    req["footprints"] = [str(f).strip() for f in (body.get("footprints") or []) if str(f).strip()][:20]
    for k, v in DEFAULTS.items():
        if k in req and req[k] is None:
            req[k] = v
            req.setdefault("defaults_used", []).append(k)
    return req


def topology(req: dict[str, Any]) -> dict[str, Any]:
    """입력 범위와 LED 직렬열 전압으로 강압 · 승압 · 승강압을 가른다. 판정 근거를 표로 남긴다."""
    vs_max = req["led_count"] * req["vf_max_V"]
    vs_min = req["led_count"] * (req["vf_min_V"] or req["vf_max_V"])
    head = req["headroom_V"]
    rows = [{"item": "LED 직렬 최대 전압", "value": f"{req['led_count']} × {req['vf_max_V']:g} = {vs_max:g} V"},
            {"item": "입력 범위", "value": f"{req['vin_min_V']:g} ~ {req['vin_max_V']:g} V"},
            {"item": "제어 여유", "value": f"{head:g} V"}]
    if req["vin_min_V"] >= vs_max + head:
        kind, why = "buck", f"입력 최저 {req['vin_min_V']:g} V가 LED 직렬 최대 {vs_max:g} V에 제어 여유 {head:g} V를 더한 값 이상입니다."
    elif req["vin_max_V"] < vs_min:
        kind, why = "boost", f"입력 최고 {req['vin_max_V']:g} V가 LED 직렬 최소 {vs_min:g} V보다 낮습니다."
    else:
        kind, why = "buck_boost", "입력 범위와 LED 직렬 전압에 겹침이 있거나 제어 여유가 모자랍니다. 승강압이나 LED 배열 변경을 비교해 주세요."
    return {"kind": kind, "label": {"buck": "강압(Buck)", "boost": "승압(Boost)", "buck_boost": "승강압 또는 배열 변경"}[kind],
            "reason": why, "rows": rows, "v_string_max": vs_max, "v_string_min": vs_min}


def ratings(req: dict[str, Any], topo: dict[str, Any], vref: Optional[float]) -> dict[str, Any]:
    """최악 조건 요구 정격. 강압만 인덕터 값을 계산한다(다른 방식은 미구현으로 남긴다)."""
    i = req["i_led_A"]
    irms = req["i_rms_A"] or i  # 정전류 강압은 LED 전류가 거의 직류
    out: dict[str, Any] = {"notes": [], "why": {}}  # why: 계산하지 못한 부품과 그 까닭
    if vref:
        r = vref / i
        p = irms * irms * r
        out["sense_resistor"] = {"resistance_mOhm": r * 1000, "power_W": p, "power_rating_min_W": p / req["resistor_derating"],
                                 "formula": f"R = Vref / I = {vref:g} / {i:g} = {r * 1000:.1f} mΩ, P = I² R = {p * 1000:.1f} mW, "
                                            f"정격 ≥ P / 감액 {req['resistor_derating']:g}"}
    else:
        out["why"]["sense_resistor"] = "구동 IC의 기준 전압(Vref)이 없어 감지 저항 값을 계산하지 않았습니다."
    if topo["kind"] == "buck":
        if not req["fsw_kHz"]:
            out["why"]["inductor"] = "스위칭 주파수가 없어 인덕턴스를 계산하지 않았습니다."
        else:
            f = req["fsw_kHz"] * 1e3
            vout, vin = topo["v_string_max"], req["vin_max_V"]
            di = req["ripple_ratio"] * i
            L = (vin - vout) * vout / (vin * f * di)
            ipk = i + di / 2
            out["inductor"] = {"inductance_uH": L * 1e6, "ripple_A": di, "i_peak_A": ipk, "isat_min_A": ipk * (1 + req["isat_margin"]),
                               "irms_min_A": irms, "max_height_mm": req["max_height_mm"],
                               "formula": f"L = (Vin_max − Vout) · Vout / (Vin_max · f · ΔI) = {L * 1e6:.1f} µH, "
                                          f"Ipk = I + ΔI/2 = {ipk:.3f} A, Isat ≥ Ipk × (1 + {req['isat_margin']:g})"}
    else:
        out["why"]["inductor"] = f"{topo['label']} 방식의 인덕터 계산은 아직 넣지 않았습니다. 해당 구동 IC 데이터시트의 계산식을 따라 주세요."
    out["notes"] = list(out["why"].values())
    return out


# ---------------------------------------------------------------- 거르기 · 정렬
def _check(name: str, value: Optional[float], op: str, limit: Optional[float], unit: str) -> dict[str, Any]:
    """검사 하나. 표에는 값(text)과 요구(need)를 따로, 사유 문장에는 detail 을 쓴다."""
    if limit is None:
        return {"name": name, "status": "na"}
    need = f"{limit:.3g}{unit} {'이상' if op == '>=' else '이하'}"
    if value is None:
        return {"name": name, "status": "need_data", "need": need, "detail": f"{name} 값이 표에 없음"}
    ok = value >= limit if op == ">=" else value <= limit
    sym = "≥" if op == ">=" else "≤"
    return {"name": name, "status": "pass" if ok else "fail", "value": value, "limit": limit, "text": f"{value:g}{unit}", "need": need,
            "detail": f"{name} {value:g}{unit} (요구 {sym} {limit:.3g}{unit})"}


def screen(part: dict[str, Any], role: str, need: dict[str, Any], req: dict[str, Any], topo_kind: str) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    if part["approval"] in ("banned", "eol"):
        checks.append({"name": "사용 상태", "status": "fail", "detail": APPROVAL_KO[part["approval"]]})
    if req["footprints"]:
        ok = part["footprint"] in req["footprints"]
        checks.append({"name": "풋프린트", "status": "pass" if ok else ("need_data" if not part["footprint"] else "fail"),
                       "text": part["footprint"], "need": ", ".join(req["footprints"]),
                       "detail": f"{part['footprint'] or '미기재'} (허용 {', '.join(req['footprints'])})"})
    if role == "inductor":
        L = need.get("inductance_uH")
        if L is not None:
            lo, hi = L * 0.8, L * 1.5  # 계산값보다 작으면 리플이 커지고, 너무 크면 응답이 느려진다
            v = part["inductance_uH"]
            st = "need_data" if v is None else ("pass" if lo <= v <= hi else "fail")
            checks.append({"name": "인덕턴스", "status": st, "value": v, "text": "" if v is None else f"{v:g} µH", "need": f"{lo:.1f} ~ {hi:.1f} µH",
                           "detail": f"인덕턴스 {v if v is not None else '미기재'} µH (허용 {lo:.1f} ~ {hi:.1f} µH)"})
        checks += [_check("포화 전류", part["isat_A"], ">=", need.get("isat_min_A"), " A"),
                   _check("실효 전류", part["irms_A"], ">=", need.get("irms_min_A"), " A"),
                   _check("높이", part["height_mm"], "<=", need.get("max_height_mm"), " mm")]
    elif role == "sense_resistor":
        R = need.get("resistance_mOhm")
        if R is not None:
            v = part["resistance_mOhm"]
            tol = req["current_tol_pct"]  # 표준값 저항을 쓰면 LED 전류가 R/R_part 만큼 달라진다
            err = None if v is None else (R / v - 1) * 100
            st = "need_data" if v is None else ("pass" if abs(err) <= tol else "fail")
            checks.append({"name": "저항값", "status": st, "value": v, "text": "" if v is None else f"{v:g} mΩ",
                           "need": f"{round(R, 1):g} mΩ, 전류 ±{tol:g}%", "note": "" if err is None else f"전류 오차 {err:+.1f}%",
                           "detail": f"저항 {v if v is not None else '미기재'} mΩ (계산 {R:.1f} mΩ, LED 전류 오차 "
                                     f"{'-' if err is None else f'{err:+.1f}%'} / 허용 ±{tol:g}%)"})
        checks += [_check("정격 전력", part["power_W"], ">=", need.get("power_rating_min_W"), " W"),
                   _check("높이", part["height_mm"], "<=", req["max_height_mm"], " mm")]
    elif role == "driver_ic":
        want, have = TOPOLOGY_KO.get(topo_kind, topo_kind), TOPOLOGY_KO.get(part["topology"], part["topology"])
        if part["topology"] and part["topology"] != topo_kind:
            checks.append({"name": "구동 방식", "status": "fail", "text": have, "need": want, "detail": f"구동 방식 {have} (필요 {want})"})
        elif not part["topology"]:
            checks.append({"name": "구동 방식", "status": "need_data", "need": want, "detail": "구동 방식이 표에 없음"})
        else:
            checks.append({"name": "구동 방식", "status": "pass", "text": have, "need": want, "detail": f"구동 방식 {have}"})
        checks += [_check("입력 최고 전압", part["vin_max_V"], ">=", req["vin_max_V"], " V"),
                   _check("입력 최저 전압", part["vin_min_V"], "<=", req["vin_min_V"], " V"),
                   _check("출력 전류", part["iout_max_A"], ">=", req["i_led_A"], " A"),
                   _check("높이", part["height_mm"], "<=", req["max_height_mm"], " mm")]
    live = [c for c in checks if c["status"] != "na"]
    fail = [c for c in live if c["status"] == "fail"]
    gap = [c for c in live if c["status"] == "need_data"]
    status = "excluded" if fail else ("need_data" if gap else "fit")
    loss = None
    if role == "inductor" and part["dcr_mOhm"] is not None and need.get("irms_min_A"):
        loss = need["irms_min_A"] ** 2 * part["dcr_mOhm"] / 1000
    return {"mpn": part["mpn"], "manufacturer": part["manufacturer"], "approval": part["approval"],
            "approval_label": APPROVAL_KO.get(part["approval"], part["approval"]), "status": status,
            "reasons": [c["detail"] for c in (fail or gap)], "checks": live, "loss_W": loss,
            "supply": {"price_krw": part["price_krw"], "price_qty": part["price_qty"], "stock": part["stock"],
                       "lead_weeks": part["lead_weeks"], "checked_at": part["checked_at"] or ""},
            "evidence": {"datasheet": part["datasheet"], "page": part["datasheet_page"]},
            "footprint": part["footprint"], "height_mm": part["height_mm"]}


def rank_key(s: dict[str, Any]) -> tuple[Any, ...]:
    sup = s["supply"]
    return (APPROVAL_RANK.get(s["approval"], 3), 0 if (sup["stock"] or 0) > 0 else 1, sup["lead_weeks"] if sup["lead_weeks"] is not None else 99,
            sup["price_krw"] if sup["price_krw"] is not None else math.inf, s["loss_W"] if s["loss_W"] is not None else math.inf,
            s["height_mm"] if s["height_mm"] is not None else math.inf, s["mpn"])


def impact(cur: Optional[dict[str, Any]], pick: dict[str, Any]) -> dict[str, Any]:
    """현재 부품을 권장 부품으로 바꿀 때 필요한 일. 핀 · 패드 · 높이가 모두 확인돼야 그대로 대체 가능."""
    if not cur:
        return {"replaceable": None, "work": [], "detail": "현재 부품이 지정되지 않았습니다."}
    work = []
    if not cur["footprint"] or not pick["footprint"]:
        work.append("풋프린트 자료 확인")
    elif cur["footprint"] != pick["footprint"]:
        work.append("PCB 수정(패드 변경)")
    if pick["height_mm"] is None or cur["height_mm"] is None:
        work.append("높이 자료 확인")
    elif pick["height_mm"] > cur["height_mm"]:
        work.append(f"기구 재검토(높이 +{pick['height_mm'] - cur['height_mm']:.2f} mm)")
    return {"replaceable": not work, "work": work, "detail": "그대로 대체 가능" if not work else " · ".join(work)}


def recommend(library: list[dict[str, Any]], body: dict[str, Any]) -> dict[str, Any]:
    req = requirement_from(body)
    topo = topology(req)
    by_mpn = {p["mpn"].upper(): p for p in library}
    current = {k: by_mpn.get(str(v).strip().upper()) for k, v in (body.get("current") or {}).items() if str(v).strip()}
    drivers = [screen(p, "driver_ic", {}, req, topo["kind"]) for p in library if p["category"] == "driver_ic"]
    fit_drivers = sorted([d for d in drivers if d["status"] == "fit"], key=rank_key)
    chosen_driver = None
    if body.get("driver_mpn"):
        chosen_driver = by_mpn.get(str(body["driver_mpn"]).upper())
    elif fit_drivers:
        chosen_driver = by_mpn[fit_drivers[0]["mpn"].upper()]
    vref = req["vref_V"] or (chosen_driver or {}).get("vref_V")
    need = ratings(req, topo, vref)
    roles: dict[str, Any] = {"driver_ic": _role(drivers, None, current.get("driver_ic"))}
    for role in ("inductor", "sense_resistor"):
        if role not in need:
            roles[role] = {"recommended": None, "alternatives": [], "excluded": [], "need_data": [], "empty": True,
                           "detail": need["why"].get(role) or "요구 정격을 계산하지 못해 고르지 않았습니다."}
            continue
        scr = [screen(p, role, need[role], req, topo["kind"]) for p in library if p["category"] == role]
        roles[role] = _role(scr, need[role], current.get(role))
    approved = sum(1 for p in library if p["approval"] == "approved")
    return {"requirement": req, "topology": topo, "ratings": need, "driver": (chosen_driver or {}).get("mpn", ""),
            "vref_source": "입력값" if req["vref_V"] else ("구동 IC 부품표" if vref else ""), "roles": roles,
            "library": {"rows": len(library), "approved": approved,
                        "note": "사내 승인 부품이 아직 없습니다. 후보는 미승인 상태로만 보입니다." if not approved else ""},
            "caveats": ["단순 직류 · 최악 조건 근사입니다. 코어 손실 · 온도별 곡선은 포함하지 않았습니다.",
                        "제조사 적용식이 다르면 해당 데이터시트를 따릅니다. 검토자가 채택하기 전까지 승인 BOM은 바뀌지 않습니다."]}


def _role(scr: list[dict[str, Any]], need: Optional[dict[str, Any]], cur: Optional[dict[str, Any]]) -> dict[str, Any]:
    fit = sorted([s for s in scr if s["status"] == "fit"], key=rank_key)
    pick = fit[0] if fit else None
    cur_scr = next((s for s in scr if cur and s["mpn"] == cur["mpn"]), None)
    out = {"recommended": pick, "alternatives": fit[1:3], "excluded": [s for s in scr if s["status"] == "excluded"],
           "need_data": [s for s in scr if s["status"] == "need_data"], "empty": pick is None, "need": need,
           "current": cur_scr, "detail": "" if pick else "조건을 만족하는 품번이 부품표에 없습니다."}
    if pick:
        out["impact"] = impact(cur and {"footprint": cur["footprint"], "height_mm": cur["height_mm"]}, pick)
        if cur_scr and cur_scr["loss_W"] is not None and pick["loss_W"] is not None:
            out["loss_delta_W"] = pick["loss_W"] - cur_scr["loss_W"]
    return out


# ---------------------------------------------------------------- 저장 · API
class PartLibrary:
    def __init__(self, db_path: Path):
        self._db = db_path
        with closing(connect(db_path)) as conn, conn:
            conn.execute(DDL)

    def get(self) -> dict[str, Any]:
        with closing(connect(self._db)) as conn:
            r = conn.execute("SELECT rows_json, uploaded_by, uploaded_at, source_name FROM part_library WHERE id=1").fetchone()
        if not r:
            return {"rows": [], "uploaded_by": "", "uploaded_at": "", "source_name": ""}
        return {"rows": json.loads(r[0]), "uploaded_by": r[1], "uploaded_at": r[2], "source_name": r[3]}

    @retry_locked
    def replace(self, rows: list[dict[str, Any]], who: str, name: str) -> dict[str, Any]:
        prev = self.get()
        old, new = ({r["mpn"]: r for r in x} for x in (prev["rows"], rows))
        listed = [("원본 파일", prev["source_name"], name), ("부품 수", f"{len(prev['rows'])}개" if old else "", f"{len(rows)}개"),
                  ("빠진 품번", ", ".join(sorted(old.keys() - new.keys())), ""),
                  ("추가된 품번", "", ", ".join(sorted(new.keys() - old.keys()))),
                  ("값이 바뀐 품번", "", ", ".join(sorted(k for k in old.keys() & new.keys() if old[k] != new[k])))]
        with closing(connect(self._db)) as conn, conn:
            conn.execute("INSERT INTO part_library VALUES (1,?,?,?,?) ON CONFLICT(id) DO UPDATE SET rows_json=excluded.rows_json, "
                         "uploaded_by=excluded.uploaded_by, uploaded_at=excluded.uploaded_at, source_name=excluded.source_name",
                         (json.dumps(rows, ensure_ascii=False), who, datetime.now(timezone.utc).isoformat(), name[:200]))
            change_log.write(conn, entity="parts", action="update" if old else "create", area="team", label="팀 부품표", title=name,
                             verb="교체" if old else "", changes=[change_log.change(*x) for x in listed if x[1] != x[2]])
        return self.get()


def install(app: Any, engine: Any, *, ensure_visible: Callable[..., Any], ctx_of: Callable[..., Any], who: Callable[..., str],
            audit: Callable[..., None]) -> PartLibrary:
    lib = PartLibrary(engine.settings.db_path)

    def summary(d: dict[str, Any]) -> dict[str, Any]:
        rows = d["rows"]
        return {"count": len(rows), "by_category": {c: sum(1 for r in rows if r["category"] == c) for c in CATEGORIES},
                "approved": sum(1 for r in rows if r["approval"] == "approved"), "uploaded_by": d["uploaded_by"],
                "uploaded_at": d["uploaded_at"], "source_name": d["source_name"], "categories": CATEGORIES}

    @app.get("/api/parts/library")
    async def parts_library(request: Request) -> dict[str, Any]:
        if not ctx_of(request).can("view_artifacts"):
            raise HTTPException(403, "부품표를 볼 권한이 없습니다.")
        return summary(lib.get())

    @app.post("/api/parts/library")
    async def parts_library_upload(request: Request, file: UploadFile = File(...)) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not (ctx.can("manage_rules") or ctx.can("approve_gates")):
            raise HTTPException(403, "팀 부품표는 팀장 · 기준 관리자가 올립니다.")
        data = await file.read(5 * 1024 * 1024 + 1)
        if len(data) > 5 * 1024 * 1024:
            raise HTTPException(400, "부품표가 너무 큽니다 (5MB 이하).")
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp949", "replace")
        try:
            rows, skipped = parse_library(text)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        out = summary(lib.replace(rows, who(request), file.filename or "parts.csv"))
        audit(request, "팀 부품표 교체", "", f"{len(rows)}행 · 건너뜀 {len(skipped)}행")
        return {**out, "skipped": skipped[:50]}

    @app.post("/api/projects/{project_id}/parts/recommend")
    async def parts_recommend(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = ensure_visible(request, project_id)
        if not ctx.can("view_artifacts"):
            raise HTTPException(403, "부품 추천을 볼 권한이 없습니다.")
        if body.get("module", "led_cc") != "led_cc":
            raise HTTPException(400, "지금은 LED 정전류 구동 모듈만 지원합니다.")
        try:
            return recommend(lib.get()["rows"], body)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    return lib

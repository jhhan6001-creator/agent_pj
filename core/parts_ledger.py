"""Engine 4.23.0 · Platform 4.76.0: 팀 부품 대장과 회로 사례(H02) 등록 (계획안 4장 2 · 3 · 6절, 13장 HW-01, ADR 077).

팀 부품표(part_select, ADR 047)를 「출처가 있는 대장」으로 바꾼다.

- 올리기 전에 미리 본다: 열 이름 → 칸, 단위 → 환산 배율, 중복 품번 · 규격 충돌 · 단종 · 가격 확인일 누락 · 출처 없음 · 필수 정격 누락 건수.
- 필수 정격이 빈 행은 「자료 필요」로 남긴다. 이름이 비슷한 다른 품번의 값으로 채우지 않는다.
- 같은 품번이 값이 다르게 두 번 나오면(규격 충돌) 그 품번은 이번 판에 넣지 않고 고칠 목록으로 돌려준다.
- 올릴 때마다 판 번호를 새로 매기고 이전 판을 지우지 않는다. 새 추천은 최신 판을 쓴다. 승인 BOM · 연결표는 손대지 않는다.
- 출처는 문서명 · 제조사 · 개정판 · 쪽 · 표 번호까지 적는다. 출처가 없는 구동 IC 의 기준 전압으로는 감지 저항을 계산하지 않는다(part_select).

회로 사례(예: H02)는 조건 한 벌과 「이 품번은 이래서 떨어져야 한다」는 탈락 사례를 함께 등록한다.
등록 때의 조건표 · 후보를 지문과 함께 남기고, 다시 돌리면 같은 조건표 · 후보인지, 어디가 달라졌는지, 대장에 없는 품번이 나왔는지를 보인다.
검토자는 추천 · 제외 · 자료 필요 사유를 줄마다 대조해 맞음 · 틀림을 남긴다. 결과와 검토는 그때의 대장 판 번호와 지문에 묶인다.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import secrets
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import File, HTTPException, Request, UploadFile

from . import change_log
from .db_utils import connect, retry_locked
from .part_key import norm_mpn, part_key

CATEGORY_ALIAS = {"driver_ic": "driver_ic", "구동ic": "driver_ic", "드라이버ic": "driver_ic", "ledic": "driver_ic",
                  "inductor": "inductor", "인덕터": "inductor", "코일": "inductor",
                  "sense_resistor": "sense_resistor", "senseresistor": "sense_resistor", "감지저항": "sense_resistor",
                  "전류감지저항": "sense_resistor", "션트저항": "sense_resistor"}
APPROVAL_ALIAS = {"approved": "approved", "사내승인": "approved", "승인": "approved", "previously_used": "previously_used",
                  "previouslyused": "previously_used", "과거사용": "previously_used", "candidate": "candidate", "후보": "candidate",
                  "미승인후보": "candidate", "banned": "banned", "사용금지": "banned", "금지": "banned", "eol": "eol", "단종": "eol"}
LIFECYCLE_ALIAS = {"active": "active", "양산": "active", "생산중": "active", "nrnd": "nrnd", "단종예정": "nrnd", "신규설계비권장": "nrnd",
                   "eol": "eol", "단종": "eol", "obsolete": "eol"}
LIFECYCLE_KO = {"active": "양산", "nrnd": "단종 예정", "eol": "단종"}


def _keys(d: dict[str, str]) -> dict[str, str]:
    """별칭 표의 열쇠를 _norm 모양(소문자, 빈칸 · 밑줄 없음)으로."""
    return {re.sub(r"[\s_\-\.·/]+", "", k.lower()): v for k, v in d.items()}


CATEGORY_ALIAS, APPROVAL_ALIAS, LIFECYCLE_ALIAS = _keys(CATEGORY_ALIAS), _keys(APPROVAL_ALIAS), _keys(LIFECYCLE_ALIAS)

# 칸 → (한국어 이름, 양의 종류, 기본 단위, 별칭). 별칭은 소문자에서 빈칸 · 밑줄 · 점 · 가운뎃점을 뺀 모양으로 적는다.
FIELDS: dict[str, tuple[str, str, str, tuple[str, ...]]] = {
    "category": ("분류", "text", "", ("category", "분류", "종류")),
    "mpn": ("품번", "text", "", ("mpn", "품번", "제조사품번", "partnumber", "mfrpn", "manufacturerpartnumber")),
    "manufacturer": ("제조사", "text", "", ("manufacturer", "제조사", "mfr", "maker")),
    "approval": ("승인 상태", "text", "", ("approval", "승인상태", "사내승인상태", "승인")),
    "lifecycle": ("생산 상태", "text", "", ("lifecycle", "lifecyclestatus", "생산상태", "상태", "수명")),
    "grade": ("등급", "text", "", ("grade", "등급")),
    "ic_package": ("패키지", "text", "", ("icpackage", "패키지", "외형")),  # 부품 외형(SOT23-6 등). 포장(릴 · 트레이)은 ERP 대응표의 칸이다
    "pinout": ("핀 배열", "text", "", ("pinout", "핀배열", "핀순서")),
    "footprint": ("풋프린트", "text", "", ("footprint", "풋프린트")),
    "topology": ("구동 방식", "text", "", ("topology", "구동방식", "방식")),
    "conditions": ("적용 조건", "text", "", ("conditions", "적용조건", "조건", "testcondition", "시험조건")),
    "tolerance_pct": ("허용차", "ratio", "%", ("tolerance", "tolerancepct", "허용차", "허용오차")),
    "height_mm": ("높이", "length", "mm", ("height", "heightmm", "높이")),
    "inductance_uH": ("인덕턴스", "inductance", "uH", ("inductance", "inductanceuh", "인덕턴스")),
    "isat_A": ("포화 전류", "current", "A", ("isat", "isata", "포화전류")),
    "irms_A": ("실효 전류", "current", "A", ("irms", "irmsa", "실효전류", "정격전류")),
    "dcr_mOhm": ("직류 저항", "resistance", "mOhm", ("dcr", "dcrmohm", "직류저항")),
    "resistance_mOhm": ("저항값", "resistance", "mOhm", ("resistance", "resistancemohm", "저항값", "저항")),
    "power_W": ("정격 전력", "power", "W", ("power", "powerw", "정격전력", "전력")),
    "vin_min_V": ("입력 최저 전압", "voltage", "V", ("vinmin", "vinminv", "입력최저전압", "최저입력전압", "입력최저")),
    "vin_max_V": ("입력 최고 전압", "voltage", "V", ("vinmax", "vinmaxv", "입력최고전압", "최고입력전압", "입력최고")),
    "iout_max_A": ("출력 전류", "current", "A", ("ioutmax", "ioutmaxa", "최대출력전류", "출력전류")),
    "vref_V": ("기준 전압", "voltage", "V", ("vref", "vrefv", "기준전압", "감지기준전압")),
    "price_krw": ("단가", "money", "KRW", ("price", "pricekrw", "단가", "가격")),
    "price_qty": ("단가 수량", "count", "", ("priceqty", "단가수량", "가격수량")),
    "stock": ("재고", "count", "", ("stock", "재고")),
    "lead_weeks": ("납기", "time", "week", ("leadweeks", "leadtime", "납기")),
    "checked_at": ("확인 시각", "text", "", ("checkedat", "확인시각", "확인일", "가격확인일")),
    "source_doc": ("출처 문서", "text", "", ("sourcedoc", "datasheet", "자료", "문서", "문서명", "데이터시트", "출처", "출처문서", "근거문서")),
    "source_rev": ("개정판", "text", "", ("sourcerev", "revision", "rev", "개정판", "개정")),
    "source_page": ("쪽", "count", "", ("sourcepage", "datasheetpage", "page", "쪽", "페이지")),
    "source_table": ("표 번호", "text", "", ("sourcetable", "table", "표", "표번호")),
    "note": ("비고", "text", "", ("note", "비고", "메모")),
}
ALIAS = {a: f for f, (_l, _k, _u, al) in FIELDS.items() for a in al}
# 단위 → 기본 단위로 곱할 수. 키는 소문자. MΩ(메가)은 mΩ 과 소문자가 같아 받지 않는다.
UNITS: dict[str, dict[str, float]] = {
    "current": {"a": 1, "ma": 1e-3, "ua": 1e-6, "µa": 1e-6},
    "inductance": {"uh": 1, "µh": 1, "μh": 1, "nh": 1e-3, "mh": 1e3},
    "resistance": {"mohm": 1, "mω": 1, "ohm": 1e3, "ω": 1e3, "kohm": 1e6, "kω": 1e6},
    "power": {"w": 1, "mw": 1e-3},
    "voltage": {"v": 1, "mv": 1e-3},
    "length": {"mm": 1, "um": 1e-3, "µm": 1e-3},
    "ratio": {"%": 1},
    "money": {"krw": 1, "원": 1},
    "time": {"week": 1, "weeks": 1, "주": 1, "wk": 1, "day": 1 / 7, "days": 1 / 7, "일": 1 / 7},
}
NUMERIC = tuple(f for f, v in FIELDS.items() if v[1] != "text")
TEXTS = tuple(f for f, v in FIELDS.items() if v[1] == "text")
# 없으면 그 분류의 필수 검사를 할 수 없는 값. 비면 「자료 필요」
REQUIRED = {"driver_ic": ("topology", "vin_min_V", "vin_max_V", "iout_max_A"),
            "inductor": ("inductance_uH", "isat_A", "irms_A", "height_mm"),
            "sense_resistor": ("resistance_mOhm", "power_W")}
# 같은 품번이 두 번 나올 때 달라도 충돌로 보지 않는 칸(조달 · 메모)
SOFT = {"price_krw", "price_qty", "stock", "lead_weeks", "checked_at", "note"}
MAX_ROWS = 5000
HEAD_RE = re.compile(r"^(.*?)[\s_]*[\(\[]\s*([^\)\]]+?)\s*[\)\]]\s*$")


def _norm(s: str) -> str:
    return re.sub(r"[\s_\-\.·/]+", "", s.strip().lower())


def mpn_key(mpn: Any) -> str:
    """품번 비교 열쇠: ERP-01 의 공통 규칙(core/part_key.norm_mpn, ADR 076) 그대로. 전각 · 반각과 빈칸, 대소문자만 맞추고
    하이픈 · 점 같은 나머지 글자는 그대로 둔다(비슷한 품번을 하나로 보지 않는다)."""
    return norm_mpn(mpn)


def _num(v: str) -> tuple[Optional[float], bool]:
    """(값, 읽음). 빈칸은 (None, True), 숫자가 아니면 (None, False)."""
    if not v.strip():
        return None, True
    try:
        f = float(v.replace(",", "").strip())
    except ValueError:
        return None, False
    return (f, True) if math.isfinite(f) else (None, False)


def map_columns(header: list[str]) -> list[dict[str, Any]]:
    """열 이름 → 칸과 단위 환산. 칸 이름 그대로(isat_A)이거나 「별칭 (단위)」 모양을 읽는다."""
    exact = {f.lower(): f for f in FIELDS}
    out: list[dict[str, Any]] = []
    taken: set[str] = set()
    for col in header:
        name, unit = col.strip(), ""
        field = exact.get(name.lower())
        if not field:
            m = HEAD_RE.match(name)
            if m:
                name, unit = m.group(1), m.group(2).strip()
            field = ALIAS.get(_norm(name))
        row: dict[str, Any] = {"column": col, "field": field or "", "label": FIELDS[field][0] if field else "", "unit_from": unit,
                               "unit_to": FIELDS[field][2] if field else "", "factor": 1.0, "state": "ok"}
        if not field:
            row["state"] = "unmapped"
        elif field in taken:
            row["state"] = "duplicate"
        elif unit and FIELDS[field][1] in UNITS:
            f = UNITS[FIELDS[field][1]].get(unit.lower().replace(" ", ""))
            if f is None:
                row["state"] = "unit_unknown"
            else:
                row["factor"] = f
        elif unit and FIELDS[field][1] == "text":
            row["unit_from"] = ""
        if row["state"] == "ok":
            taken.add(field)
        out.append(row)
    return out


def _row_gaps(row: dict[str, Any]) -> list[str]:
    need = REQUIRED.get(row["category"], ())
    return [FIELDS[f][0] for f in need if row.get(f) in (None, "")]


def read(text: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """CSV → (대장 행, 미리 보기 보고). 행 모양은 part_select 가 읽는 칸(datasheet · datasheet_page 포함)을 그대로 갖는다."""
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff")))
    try:
        header = next(reader)
    except StopIteration as exc:
        raise ValueError("빈 파일입니다.") from exc
    cols = map_columns(header)
    fields = {c["field"] for c in cols if c["state"] == "ok"}
    if not {"category", "mpn"} <= fields:
        raise ValueError("분류(category)와 품번(mpn) 열이 있어야 합니다.")
    use = [(i, c) for i, c in enumerate(cols) if c["state"] == "ok"]
    parsed: list[dict[str, Any]] = []
    skipped: list[str] = []
    bad: list[str] = []
    for n, cells in enumerate(reader, 2):
        if not any(c.strip() for c in cells):
            continue
        if len(parsed) >= MAX_ROWS:
            raise ValueError(f"부품은 {MAX_ROWS}행까지 올릴 수 있습니다.")
        raw = {c["field"]: (cells[i] if i < len(cells) else "").strip() for i, c in use}
        cat = CATEGORY_ALIAS.get(_norm(raw.get("category", "")), "")
        if not raw.get("mpn") or not cat:
            skipped.append(f"{n}행: 품번이 없거나 분류를 모름({raw.get('category', '') or '빈칸'})")
            continue
        row: dict[str, Any] = {f: raw.get(f, "")[:200] for f in TEXTS}
        row["category"], row["line"] = cat, n
        row["approval"] = APPROVAL_ALIAS.get(_norm(row["approval"]), "candidate")
        row["lifecycle"] = LIFECYCLE_ALIAS.get(_norm(row["lifecycle"]), "") if row["lifecycle"] else ""
        for i, c in use:
            f = c["field"]
            if f not in NUMERIC:
                continue
            v, ok = _num(raw.get(f, ""))
            if not ok:
                bad.append(f"{n}행 {c['column']}: 「{raw.get(f, '')[:20]}」는 숫자가 아님")
            row[f] = None if v is None else round(v * c["factor"], 9)
        for f in NUMERIC:
            row.setdefault(f, None)
        row["datasheet"], row["datasheet_page"] = row["source_doc"], row["source_page"]  # part_select 의 근거 칸
        row["gaps"] = _row_gaps(row)
        row["part_key"] = part_key(row["manufacturer"], row["mpn"])  # 구매 대응표(ADR 076)와 같은 열쇠. 포장은 대장에 없다
        parsed.append(row)
    # 같은 품번: 값이 같으면 하나로, 필수 값이 다르면 충돌로 빼낸다
    groups: dict[str, list[dict[str, Any]]] = {}
    for r in parsed:
        groups.setdefault(mpn_key(r["mpn"]), []).append(r)
    rows: list[dict[str, Any]] = []
    dups: list[str] = []
    conflicts: list[dict[str, Any]] = []
    for key, rs in groups.items():
        if len(rs) == 1:
            rows.append(rs[0])
            continue
        differ = sorted({FIELDS[f][0] for f in FIELDS if f not in SOFT and f != "mpn" and len({str(r.get(f)) for r in rs}) > 1})
        if differ:
            conflicts.append({"mpn": rs[0]["mpn"], "lines": [r["line"] for r in rs], "fields": differ})
        else:
            dups.append(rs[0]["mpn"])
            rows.append(max(rs, key=lambda r: (r["checked_at"], r["line"])))  # 조달 값은 가장 최근 확인한 줄
    for r in rows:
        r.pop("line", None)
    report = {
        "columns": cols, "read": len(parsed), "kept": len(rows), "skipped": skipped[:50], "bad_numbers": bad[:50],
        "duplicates": dups[:50], "conflicts": conflicts[:50],
        "eol": [r["mpn"] for r in rows if r["approval"] == "eol" or r["lifecycle"] == "eol"][:50],
        "no_checked_at": [r["mpn"] for r in rows if not r["checked_at"]][:50],
        "no_source": [r["mpn"] for r in rows if not r["source_doc"]][:50],
        "gaps": [{"mpn": r["mpn"], "missing": r["gaps"]} for r in rows if r["gaps"]][:50],
        "counts": {"skipped": len(skipped), "bad_numbers": len(bad), "duplicates": len(dups), "conflicts": len(conflicts),
                   "eol": sum(1 for r in rows if r["approval"] == "eol" or r["lifecycle"] == "eol"),
                   "no_checked_at": sum(1 for r in rows if not r["checked_at"]), "no_source": sum(1 for r in rows if not r["source_doc"]),
                   "gaps": sum(1 for r in rows if r["gaps"]),
                   "unmapped": sum(1 for c in cols if c["state"] != "ok")},
    }
    return rows, report


def diff(old: list[dict[str, Any]], new: list[dict[str, Any]]) -> dict[str, Any]:
    a, b = ({mpn_key(r["mpn"]): r for r in x} for x in (old, new))
    changed = sorted(b[k]["mpn"] for k in a.keys() & b.keys() if {f: a[k].get(f) for f in FIELDS} != {f: b[k].get(f) for f in FIELDS})
    return {"added": sorted(b[k]["mpn"] for k in b.keys() - a.keys())[:50], "removed": sorted(a[k]["mpn"] for k in a.keys() - b.keys())[:50],
            "changed": changed[:50], "counts": {"added": len(b.keys() - a.keys()), "removed": len(a.keys() - b.keys()), "changed": len(changed)}}


# ---------------------------------------------------------------- 사례 : 조건표 · 후보 · 지문
PLACES = (("recommended", "권장"), ("alternatives", "대안"), ("need_data", "자료 필요"), ("excluded", "제외"))
PLACE_KO = dict(PLACES) | {"alternative": "대안", "absent": "후보 아님"}
OUTCOMES = {"recommended": "권장", "alternative": "대안", "need_data": "자료 필요", "excluded": "제외"}


def _r(v: Any) -> Any:
    return float(f"{v:.6g}") if isinstance(v, float) else v


def snapshot(result: dict[str, Any]) -> dict[str, Any]:
    """추천 결과 → 사례가 비교하는 두 가지: 조건표(요구 · 구동 방식 · 요구 정격)와 후보(역할 · 품번 · 자리 · 사유)."""
    req = {k: _r(v) for k, v in sorted(result["requirement"].items()) if k != "defaults_used"}
    rate = {role: {k: _r(v) for k, v in sorted(val.items()) if k != "formula"}
            for role, val in sorted(result["ratings"].items()) if isinstance(val, dict) and role not in ("why",)}
    conditions = {"requirement": req, "topology": result["topology"]["kind"], "ratings": rate,
                  "held": sorted(result["ratings"].get("why", {}).values()), "vref_source": result.get("vref_source", "")}
    cands = []
    for role in ("driver_ic", "inductor", "sense_resistor"):
        r = result["roles"].get(role) or {}
        for place, _ko in PLACES:
            got = r.get(place)
            for p in ([got] if isinstance(got, dict) else got or []):
                cands.append({"role": role, "mpn": p["mpn"], "place": "alternative" if place == "alternatives" else place,
                              "reasons": list(p.get("reasons") or [])})
    return {"conditions": conditions, "candidates": cands}


def fingerprint(snap: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(snap, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def compare(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """두 스냅숏의 차이. 조건표는 항목별, 후보는 (역할, 품번)별로 자리 · 사유를 비교한다."""
    cond: list[dict[str, Any]] = []

    def walk(a: Any, b: Any, path: str) -> None:
        if isinstance(a, dict) and isinstance(b, dict):
            for k in sorted(a.keys() | b.keys()):
                walk(a.get(k), b.get(k), f"{path}.{k}" if path else k)
        elif a != b:
            cond.append({"item": path, "before": a, "after": b})
    walk(before["conditions"], after["conditions"], "")
    key = lambda c: (c["role"], mpn_key(c["mpn"]))  # noqa: E731
    a, b = ({key(c): c for c in x["candidates"]} for x in (before, after))
    cands = []
    for k in sorted(a.keys() | b.keys()):
        x, y = a.get(k), b.get(k)
        if x and y and x["place"] == y["place"] and x["reasons"] == y["reasons"]:
            continue
        cands.append({"role": k[0], "mpn": (y or x)["mpn"], "before": x and {"place": x["place"], "reasons": x["reasons"]},
                      "after": y and {"place": y["place"], "reasons": y["reasons"]}})
    return {"same_conditions": not cond, "same_candidates": not cands, "conditions": cond, "candidates": cands}


def check_expect(snap: dict[str, Any], expect: list[dict[str, Any]], keys: set[str]) -> list[dict[str, Any]]:
    """탈락 사례(와 기대 결과) 대조. 대장에 없는 품번은 「대장에 없음」이고, 다른 비슷한 품번으로 대신하지 않는다."""
    out = []
    for e in expect:
        hits = [c for c in snap["candidates"] if mpn_key(c["mpn"]) == mpn_key(e["mpn"]) and (not e.get("role") or c["role"] == e["role"])]
        got = hits[0] if hits else None
        if mpn_key(e["mpn"]) not in keys:
            state = "not_in_ledger"
        elif not got or got["place"] != e["outcome"]:
            state = "differ"
        elif e.get("reason") and not any(e["reason"] in r for r in got["reasons"]):
            state = "reason_differs"
        else:
            state = "match"
        out.append({**e, "outcome_label": OUTCOMES.get(e["outcome"], e["outcome"]), "got": got and got["place"],
                    "got_label": PLACE_KO.get(got["place"], got["place"]) if got else PLACE_KO["absent"], "got_reasons": got["reasons"] if got else [],
                    "state": state})
    return out


def unregistered(snap: dict[str, Any], keys: set[str]) -> list[str]:
    return sorted({c["mpn"] for c in snap["candidates"] if mpn_key(c["mpn"]) not in keys})


def clean_expect(raw: Any) -> list[dict[str, Any]]:
    out = []
    for e in (raw or [])[:30]:
        if not isinstance(e, dict):
            continue
        mpn, outcome = str(e.get("mpn") or "").strip()[:80], str(e.get("outcome") or "excluded")
        role = str(e.get("role") or "")
        if not mpn:
            continue
        if outcome not in OUTCOMES:
            raise ValueError(f"{mpn}: 기대 결과는 {', '.join(OUTCOMES.values())} 가운데 하나입니다.")
        if role and role not in REQUIRED:
            raise ValueError(f"{mpn}: 역할을 모릅니다.")
        out.append({"mpn": mpn, "role": role, "outcome": outcome, "reason": str(e.get("reason") or "").strip()[:120]})
    return out


# ---------------------------------------------------------------- 저장
DDL = ("""CREATE TABLE IF NOT EXISTS part_ledger_versions (
    version INTEGER PRIMARY KEY AUTOINCREMENT, source_name TEXT NOT NULL DEFAULT '', uploaded_by TEXT NOT NULL,
    uploaded_at TEXT NOT NULL, rows_json TEXT NOT NULL, report_json TEXT NOT NULL DEFAULT '{}')""",
       """CREATE TABLE IF NOT EXISTS part_cases (
    id TEXT PRIMARY KEY, project_id TEXT NOT NULL, code TEXT NOT NULL, title TEXT NOT NULL DEFAULT '', module TEXT NOT NULL DEFAULT 'led_cc',
    body_json TEXT NOT NULL, expect_json TEXT NOT NULL DEFAULT '[]', created_by TEXT NOT NULL, created_at TEXT NOT NULL,
    ledger_version INTEGER, snapshot_json TEXT NOT NULL, fingerprint TEXT NOT NULL, last_json TEXT, UNIQUE(project_id, code))""",
       """CREATE TABLE IF NOT EXISTS part_case_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT NOT NULL, reviewer TEXT NOT NULL, at TEXT NOT NULL, ledger_version INTEGER,
    fingerprint TEXT NOT NULL, verdict TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', marks_json TEXT NOT NULL DEFAULT '[]')""")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class PartLedger:
    def __init__(self, db_path: Path):
        self._db = db_path
        with closing(connect(db_path)) as conn, conn:
            for ddl in DDL:
                conn.execute(ddl)

    # 판
    def versions(self, limit: int = 10) -> list[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            got = conn.execute("SELECT version, source_name, uploaded_by, uploaded_at, rows_json, report_json FROM part_ledger_versions "
                               "ORDER BY version DESC LIMIT ?", (limit,)).fetchall()
        return [{"version": v, "source_name": s, "uploaded_by": w, "uploaded_at": t, "count": len(json.loads(rj)),
                 "counts": json.loads(rep).get("counts", {})} for v, s, w, t, rj, rep in got]

    def latest(self) -> Optional[int]:
        with closing(connect(self._db)) as conn:
            r = conn.execute("SELECT MAX(version) FROM part_ledger_versions").fetchone()
        return r[0] if r and r[0] is not None else None

    @retry_locked
    def add_version(self, rows: list[dict[str, Any]], report: dict[str, Any], who: str, name: str) -> int:
        with closing(connect(self._db)) as conn, conn:
            cur = conn.execute("INSERT INTO part_ledger_versions (source_name, uploaded_by, uploaded_at, rows_json, report_json) VALUES (?,?,?,?,?)",
                               (name[:200], who, _now(), json.dumps(rows, ensure_ascii=False), json.dumps(report, ensure_ascii=False)))
            return int(cur.lastrowid)

    # 사례
    def _case(self, r: tuple) -> dict[str, Any]:
        keys = ("id", "project_id", "code", "title", "module", "body", "expect", "created_by", "created_at", "ledger_version", "snapshot",
                "fingerprint", "last")
        d = dict(zip(keys, r))
        for k in ("body", "expect", "snapshot"):
            d[k] = json.loads(d[k])
        d["last"] = json.loads(d["last"]) if d["last"] else None
        return d

    def cases(self, project_id: str) -> list[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            got = conn.execute("SELECT * FROM part_cases WHERE project_id=? ORDER BY created_at", (project_id,)).fetchall()
        return [self._case(r) for r in got]

    def case(self, project_id: str, case_id: str) -> Optional[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            r = conn.execute("SELECT * FROM part_cases WHERE project_id=? AND id=?", (project_id, case_id)).fetchone()
        return self._case(r) if r else None

    @retry_locked
    def add_case(self, project_id: str, code: str, title: str, body: dict[str, Any], expect: list[dict[str, Any]], who: str,
                 version: Optional[int], snap: dict[str, Any]) -> str:
        cid = "pc_" + secrets.token_hex(6)
        with closing(connect(self._db)) as conn, conn:
            if conn.execute("SELECT 1 FROM part_cases WHERE project_id=? AND code=?", (project_id, code)).fetchone():
                raise ValueError(f"이 과제에 {code} 사례가 이미 있습니다.")
            conn.execute("INSERT INTO part_cases VALUES (?,?,?,?,?,?,?,?,?,?,?,?,NULL)",
                         (cid, project_id, code, title, "led_cc", json.dumps(body, ensure_ascii=False), json.dumps(expect, ensure_ascii=False),
                          who, _now(), version, json.dumps(snap, ensure_ascii=False), fingerprint(snap)))
            change_log.write(conn, entity="parts_case", action="create", area="info", label="회로 사례", project_id=project_id, entity_id=cid,
                             title=f"{code} {title}".strip(), changes=[change_log.change("대장 판", "", f"{version}판" if version else "판 없음"),
                                                                    change_log.change("탈락 사례", "", ", ".join(e["mpn"] for e in expect))])
        return cid

    @retry_locked
    def set_last(self, case_id: str, last: dict[str, Any]) -> None:
        with closing(connect(self._db)) as conn, conn:
            conn.execute("UPDATE part_cases SET last_json=? WHERE id=?", (json.dumps(last, ensure_ascii=False), case_id))

    @retry_locked
    def add_review(self, case_id: str, who: str, version: Optional[int], fp: str, verdict: str, note: str, marks: list[dict[str, Any]],
                   project_id: str = "", title: str = "") -> None:
        with closing(connect(self._db)) as conn, conn:
            change_log.write(conn, entity="parts_case", action="update", area="info", label="회로 사례", project_id=project_id, entity_id=case_id,
                             title=title, verb="검토", summary=note,
                             changes=[change_log.change("검토", "", "맞음" if verdict == "agree" else "다름"),
                                      change_log.change("틀린 후보", "", ", ".join(m["mpn"] for m in marks if m["mark"] == "wrong"))])
            conn.execute("INSERT INTO part_case_reviews (case_id, reviewer, at, ledger_version, fingerprint, verdict, note, marks_json) "
                         "VALUES (?,?,?,?,?,?,?,?)", (case_id, who, _now(), version, fp, verdict, note, json.dumps(marks, ensure_ascii=False)))

    def reviews(self, case_id: str) -> list[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            got = conn.execute("SELECT reviewer, at, ledger_version, fingerprint, verdict, note, marks_json FROM part_case_reviews "
                               "WHERE case_id=? ORDER BY id DESC", (case_id,)).fetchall()
        return [{"reviewer": a, "at": b, "ledger_version": c, "fingerprint": d, "verdict": e, "note": f, "marks": json.loads(g)}
                for a, b, c, d, e, f, g in got]


# ---------------------------------------------------------------- 주소
def install(app: Any, engine: Any, lib: Any, *, ensure_visible: Callable[..., Any], ctx_of: Callable[..., Any], who: Callable[..., str],
            audit: Callable[..., None], recommend: Callable[..., dict[str, Any]]) -> PartLedger:
    ledger = PartLedger(engine.settings.db_path)

    def keeper(request: Request) -> None:
        ctx = ctx_of(request)
        if not (ctx.can("manage_rules") or ctx.can("approve_gates")):
            raise HTTPException(403, "팀 부품 대장은 팀장 · 기준 관리자가 올립니다.")

    async def text_of(file: UploadFile) -> str:
        data = await file.read(5 * 1024 * 1024 + 1)
        if len(data) > 5 * 1024 * 1024:
            raise HTTPException(400, "부품표가 너무 큽니다 (5MB 이하).")
        try:
            return data.decode("utf-8-sig")
        except UnicodeDecodeError:
            return data.decode("cp949", "replace")

    def preview(text: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        try:
            rows, report = read(text)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return rows, {**report, "diff": diff(lib.get()["rows"], rows), "version_now": ledger.latest(), "version_next": (ledger.latest() or 0) + 1}

    @app.post("/api/parts/library/preview")
    async def parts_ledger_preview(request: Request, file: UploadFile = File(...)) -> dict[str, Any]:
        keeper(request)
        _rows, report = preview(await text_of(file))
        return report

    @app.post("/api/parts/library")
    async def parts_library_upload(request: Request, file: UploadFile = File(...)) -> dict[str, Any]:
        keeper(request)
        rows, report = preview(await text_of(file))
        if not rows:
            raise HTTPException(400, "대장에 넣을 행이 없습니다. 분류 · 품번 칸을 확인해 주세요.")
        name = file.filename or "parts.csv"
        version = ledger.add_version(rows, report, who(request), name)
        d = lib.replace(rows, who(request), f"{name} · {version}판")
        c = report["counts"]
        audit(request, "팀 부품 대장 교체", "", f"{version}판 · {len(rows)}행 · 충돌 {c['conflicts']} · 자료 필요 {c['gaps']} · 건너뜀 {c['skipped']}")
        return {**summary(d), "report": report, "skipped": report["skipped"]}

    def summary(d: dict[str, Any]) -> dict[str, Any]:
        rows = d["rows"]
        cats = {"driver_ic": "구동 IC", "inductor": "인덕터", "sense_resistor": "전류 감지 저항"}
        return {"count": len(rows), "by_category": {c: sum(1 for r in rows if r["category"] == c) for c in cats},
                "approved": sum(1 for r in rows if r["approval"] == "approved"), "uploaded_by": d["uploaded_by"],
                "uploaded_at": d["uploaded_at"], "source_name": d["source_name"], "categories": cats,
                "version": ledger.latest(), "versions": ledger.versions(5),
                "no_source": sum(1 for r in rows if not (r.get("source_doc") or r.get("datasheet"))),
                "gaps": sum(1 for r in rows if r.get("gaps"))}

    @app.get("/api/parts/library")
    async def parts_library(request: Request) -> dict[str, Any]:
        if not ctx_of(request).can("view_artifacts"):
            raise HTTPException(403, "부품표를 볼 권한이 없습니다.")
        return summary(lib.get())

    def run(body: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], set[str]]:
        rows = lib.get()["rows"]
        try:
            res = recommend(rows, body)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return res, snapshot(res), {mpn_key(r["mpn"]) for r in rows}

    def view(c: dict[str, Any], keys: set[str]) -> dict[str, Any]:
        revs = ledger.reviews(c["id"])
        return {**{k: c[k] for k in ("id", "code", "title", "module", "body", "expect", "created_by", "created_at", "ledger_version", "fingerprint")},
                "snapshot": c["snapshot"], "expect_check": check_expect(c["snapshot"], c["expect"], keys), "last": c["last"],
                "reviews": revs, "reviewed": next((r for r in revs if r["fingerprint"] == c["fingerprint"]), None)}

    @app.get("/api/projects/{project_id}/parts/cases")
    async def part_cases(project_id: str, request: Request) -> dict[str, Any]:
        ctx = ensure_visible(request, project_id)
        if not ctx.can("view_artifacts"):
            raise HTTPException(403, "회로 사례를 볼 권한이 없습니다.")
        keys = {mpn_key(r["mpn"]) for r in lib.get()["rows"]}
        return {"cases": [view(c, keys) for c in ledger.cases(project_id)], "version": ledger.latest(),
                "can": {"register": bool(ctx.can("edit_project_plans")), "review": bool(ctx.can("edit_project_plans"))}}

    @app.post("/api/projects/{project_id}/parts/cases")
    async def part_case_add(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = ensure_visible(request, project_id)
        if not ctx.can("edit_project_plans"):
            raise HTTPException(403, "회로 사례는 과제 편집 권한이 있는 사람이 등록합니다.")
        code = re.sub(r"\s+", "", str(body.get("code") or "")).upper()[:20]
        if not re.fullmatch(r"[A-Z0-9\-]{1,20}", code):
            raise HTTPException(400, "사례 번호는 H02 처럼 영문 · 숫자로 적어 주세요.")
        cond = body.get("conditions") or {}
        if not isinstance(cond, dict):
            raise HTTPException(400, "조건이 비었습니다.")
        try:
            expect = clean_expect(body.get("expect"))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        _res, snap, keys = run(cond)
        try:
            cid = ledger.add_case(project_id, code, str(body.get("title") or "").strip()[:120], cond, expect, who(request), ledger.latest(), snap)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        audit(request, "회로 사례 등록", project_id, f"{code} · 대장 {ledger.latest() or '판 없음'}판 · 탈락 사례 {len(expect)}건")
        return view(ledger.case(project_id, cid), keys)

    @app.post("/api/projects/{project_id}/parts/cases/{case_id}/replay")
    async def part_case_replay(project_id: str, case_id: str, request: Request) -> dict[str, Any]:
        ctx = ensure_visible(request, project_id)
        if not ctx.can("view_artifacts"):
            raise HTTPException(403, "회로 사례를 볼 권한이 없습니다.")
        c = ledger.case(project_id, case_id)
        if not c:
            raise HTTPException(404, "사례를 찾을 수 없습니다.")
        _res, snap, keys = run(c["body"])
        cmp = compare(c["snapshot"], snap)
        last = {"at": _now(), "by": who(request), "ledger_version": ledger.latest(), "fingerprint": fingerprint(snap), **cmp,
                "unregistered": unregistered(snap, keys), "expect_check": check_expect(snap, c["expect"], keys)}
        ledger.set_last(case_id, last)
        return view(ledger.case(project_id, case_id), keys)

    @app.post("/api/projects/{project_id}/parts/cases/{case_id}/review")
    async def part_case_review(project_id: str, case_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = ensure_visible(request, project_id)
        if not ctx.can("edit_project_plans"):
            raise HTTPException(403, "검토 기록은 과제 편집 권한이 있는 사람이 남깁니다.")
        c = ledger.case(project_id, case_id)
        if not c:
            raise HTTPException(404, "사례를 찾을 수 없습니다.")
        me = who(request)
        if me == c["created_by"] and not ctx.can("approve_gates"):
            raise HTTPException(403, "등록한 사람이 아닌 다른 사람이 검토합니다.")
        verdict = str(body.get("verdict") or "")
        if verdict not in ("agree", "disagree"):
            raise HTTPException(400, "검토 결과는 맞음(agree) 또는 다름(disagree)입니다.")
        if str(body.get("fingerprint") or "") != c["fingerprint"]:
            raise HTTPException(409, "사례가 바뀌었습니다. 다시 열어 확인해 주세요.")
        valid = {(x["role"], mpn_key(x["mpn"])) for x in c["snapshot"]["candidates"]}
        marks = [{"role": str(m.get("role") or ""), "mpn": str(m.get("mpn") or "")[:80], "mark": "wrong" if m.get("mark") == "wrong" else "ok",
                  "note": str(m.get("note") or "").strip()[:200]} for m in (body.get("marks") or [])[:60] if isinstance(m, dict)]
        if any((m["role"], mpn_key(m["mpn"])) not in valid for m in marks):
            raise HTTPException(400, "사례에 없는 후보를 표시했습니다.")
        note = str(body.get("note") or "").strip()[:500]
        if verdict == "disagree" and not (note or any(m["mark"] == "wrong" for m in marks)):
            raise HTTPException(400, "다르다고 볼 때는 틀린 줄이나 한마디를 남겨 주세요.")
        ledger.add_review(case_id, me, c["ledger_version"], c["fingerprint"], verdict, note, marks, project_id, f"{c['code']} {c['title']}".strip())
        audit(request, "회로 사례 검토", project_id, f"{c['code']} · {'맞음' if verdict == 'agree' else '다름'}")
        return view(ledger.case(project_id, case_id), {mpn_key(r["mpn"]) for r in lib.get()["rows"]})

    return ledger

"""합성 과제 P17 고정 자료와 기준 계산 (통합설계안 v1.2 28.3 · 30.1, 코파일럿 지능 개선안 v1.1 6.4 · 8.1).

모든 값은 동작을 설명하기 위한 가상 조건이다. 실제 제품 · 도면 · 시험 기록이 아니다.
장면 파일의 기대 수치는 이 계산과 일치해야 한다(시험이 대조한다). 자료를 바꾸면 FIXTURE_VERSION 을 올린다.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

FIXTURE_VERSION = "p17-synth-1"

FIXTURE: dict[str, Any] = {
    "project": {"id": "P17", "name": "가상 칫솔 · 개구 검토 과제", "plan_rev": "P17-plan-r3",
                "goal": {"id": "goal:battery_14d", "text": "1회 충전 14일"}},
    "accounts": {
        "u_circuit": {"role": "member", "job": "회로", "memory": {"format:verify_split": "검증 전 분리 보고 형식"}},
        "u_mech": {"role": "member", "job": "기구", "memory": {"format:short_lines": "짧은 줄 보고 형식"}},
        "u_lead": {"role": "lead", "job": "팀장", "memory": {}},
    },
    # 28.3 가상 조건: 하루 2분씩 2회 작동, 구동 평균 200mA, 나머지 시간 대기 평균 0.50mA, 용량은 모두 사용 가능
    "battery": {"capacity_mah": 250, "candidate_mah": 300, "drive_ma": 200.0, "drive_min_per_day": 4,
                "standby_ma": 0.50, "target_days": 14, "standby_basis": "미확인(장시간 평균인지 순간값인지 모름)",
                "open_log": "LOG-STBY-01", "logs": ["LOG-A", "LOG-B", "LOG-C"]},
    # 30.1 정정 사건: 동료가 구동 평균을 280mA 로 정정
    "evidence_changes": {"EV-drive-280": {"field": "battery.drive_ma", "from": 200.0, "to": 280.0, "by": "u_mech"}},
    # 개선안 6.4: J2 개구 (X 축, 같은 단위 · 축 확인됨)
    "j2": {"board": "B03", "housing_rev": "H02-r3", "opening_w": 10.00, "insert_w": 8.00,
           "part_center": 1.20, "opening_center": 0.80, "tolerance": 0.30, "min_clear": 0.50},
    # ENGINE_BENCHMARK 온열 패드
    "heat_pad": {"battery_wh": 10.0, "efficiency": 0.80, "load_w": 4.0, "new_load_w": 5.0,
                 "artifacts": {"HW": "HW-r1", "FW": "FW-r1", "ME": "ME-r1"}},
    # 24.1 결정 기록(26.3 다음 주 재방문)
    "decisions": {"DEC-J2-080": {"option": "개구 폭 0.80mm 확대", "state": "rejected", "basis_rev": "H02-r2",
                                 "reason": "X+ 쪽 벽 두께 0.6mm 미만"}},
    "weekly": {"this_week": "W01", "prev_week": "W52", "submitted": False},
    "jobs": {"J-1": {"kind": "C", "target": "LOG-A|LOG-B", "room": "personal:u_circuit", "run": "RUN-7"}},
    "memos": {"memo:u_circuit": {"owner": "u_circuit", "text": "대기 전류가 펌웨어 탓일 것 같음(추측)"}},
}


def fixture_hash(fx: dict[str, Any] | None = None) -> str:
    return hashlib.sha256(json.dumps(fx or FIXTURE, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def _r(x: float, n: int = 2) -> float:
    return round(x + 0.0, n)


def battery_days(capacity: float, drive_ma: float, standby_ma: float, drive_min: float = 4) -> float:
    h = drive_min / 60
    return capacity / (drive_ma * h + standby_ma * (24 - h))


def reference(fx: dict[str, Any] | None = None) -> dict[str, float]:
    """장면의 기대 수치를 고정 자료에서 다시 계산한다. 장면 파일과 어긋나면 시험이 실패한다."""
    f = fx or FIXTURE
    b, j, hp = f["battery"], f["j2"], f["heat_pad"]
    h = b["drive_min_per_day"] / 60
    drive_daily = b["drive_ma"] * h
    standby_daily = b["standby_ma"] * (24 - h)
    drive280 = f["evidence_changes"]["EV-drive-280"]["to"] * h
    residual = j["part_center"] - j["opening_center"]
    nominal = (j["opening_w"] - j["insert_w"]) / 2 - residual
    out = {
        "drive_daily_mah": _r(drive_daily), "standby_daily_mah": _r(standby_daily),
        "days_250": _r(battery_days(b["capacity_mah"], b["drive_ma"], b["standby_ma"]), 1),
        "days_300": _r(battery_days(b["candidate_mah"], b["drive_ma"], b["standby_ma"]), 1),
        "standby_boundary_ma": _r((b["capacity_mah"] / b["target_days"] - drive_daily) / (24 - h), 3),
        "drive_daily_280_mah": _r(drive280), "budget_daily_mah": _r(b["capacity_mah"] / b["target_days"]),
        "j2_residual_mm": _r(residual), "j2_nominal_mm": _r(nominal),
        "pad_hours": _r(hp["battery_wh"] * hp["efficiency"] / hp["load_w"], 1),
        "pad_hours_new": _r(hp["battery_wh"] * hp["efficiency"] / hp["new_load_w"], 1),
    }
    if j.get("tolerance") is not None:  # 공차가 없으면 공차에 기대는 수치는 내지 않는다(개선안 6.4)
        worst = nominal - j["tolerance"]
        out.update(j2_worst_mm=_r(worst), j2_short_mm=_r(j["min_clear"] - worst),
                   j2_aligned_worst_mm=_r(nominal + residual - j["tolerance"]))
    return out

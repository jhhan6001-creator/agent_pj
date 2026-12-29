"""Engine 4.16.0: 시험 결과 대조 — 기준 · 단위 · 시간축 (통합 실행계획안 08장 · 13장 LAB-01, ADR 068).

한 시험(측정 설계)에 계측 파일과 시료를 대어 합격 · 실패 · 미판정을 낸다. 판정은 core/lab_judge.py 의 3가 대수를 그대로 쓴다.

- 기준은 측정 설계에 묶어 승인한다. 승인한 설계는 고칠 수 없고, 바꾸려면 새 판을 연다(결과를 본 뒤 기준을 옮기지 않는다).
  승인 전 설계로도 측정할 수 있지만 그 결과는 「기준 미승인」 미판정이며 계산상 결과만 따로 보인다.
- 계측 파일은 올린 바이트 그대로 지문(SHA-256)과 함께 보관한다. 시간 환산은 파생 파일에 방법을 적어 따로 남기고 원본을 바꾸지 않는다.
- 열 구성은 사람이 표본 행을 보고 확인한 뒤에만 쓴다(preview 의 layout 지문). 열 구성이 다른 파일은 다시 묻는다.
- 시간 단위는 열 제목과 설계의 지정값을 대조한다. 둘 다 없거나 서로 다르면 계산하지 않는다(추측 금지).
- 시간 순서 역전 · 중복 시각 · 표본 간격 부족 · 포화 · 끊긴 구간은 측정 신뢰 문제로 보고 미판정으로 둔다. 계산상 결과는 따로 보인다.
- 켜짐 에지나 꺼짐 에지가 없는 반복은 그 반복만 미판정이다. 다른 반복이 실패하면 전체는 실패다(필수 실패가 우선).
- 설계의 보드 · 판본 · HEX 와 다른 시료는 「비교용」이다. 값은 보이되 합격 실적으로 세지 않는다.
- 결과는 평균으로 줄이지 않는다. 제목은 「점등 시간 3건 중 통과 1·실패 1·미판정 1」처럼 건수로 쓴다.
- 비서로 넘기는 기록(시험 → 비서)에는 결과 ID · 관측값 · 단위 · 합격 상태 · 담당 · 다음 행동 · 공유 등급만 담고, 미판정은 완료 실적에서 뺀다.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import shutil
import statistics
import uuid
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from . import change_log
from .db_utils import connect, retry_locked
from .design_ir import semantic_hash
from .lab_judge import FAIL, INDETERMINATE, PASS, ItemResult, combine, judge_item
from .units import convert, parse_unit, to_decimal, unit_in_header

QUANTITIES = {"pulse": "켜짐부터 꺼짐까지의 시간", "level": "측정 구간의 값"}
VERDICT_KO = {PASS: "통과", FAIL: "실패", INDETERMINATE: "미판정"}
PURPOSE_KO = {"acceptance": "합격 판정용", "comparison": "비교용"}
SHARES = {"team": "팀 공유", "lead_only": "팀장 전용"}
MAX_UPLOAD = 20 * 1024 * 1024
MAX_ROWS = 2_000_000
GAP_FACTOR = 5          # 표본 간격이 중앙값의 이 배를 넘으면 끊긴 구간으로 본다
CLIP_LIMIT = 0.05       # 레일 값에 붙은 표본 비율이 이 이상이면 포화로 본다
WAVE_POINTS = 400       # 화면용 축약 파형의 구간 수 (원본은 따로 보관)
SEALED = "승인한 측정 설계는 고칠 수 없습니다. 새 판을 열어 주세요."

# 측정을 믿을 수 없게 하는 사유. 하나라도 있으면 계산상 결과와 관계없이 미판정이다
TRUST = ("TIME_UNIT_UNKNOWN", "TIME_UNIT_CONFLICT", "TIME_ORDER", "TIME_DUPLICATE", "TIME_RESOLUTION", "SATURATED",
         "LEVEL_UNIT_INCOMPATIBLE", "CHANNEL_MISSING", "TIME_COLUMN_MISSING", "CRITERIA_STALE", "WRITE_NOT_VERIFIED", "WRITE_OTHER_BOARD")
REASONS = {
    "TIME_UNIT_UNKNOWN": ("시간 열의 단위를 알 수 없음", "측정 설계에 시간 열 단위를 지정"),
    "TIME_UNIT_CONFLICT": ("시간 열 제목의 단위와 설계의 지정 단위가 다름", "시간 열 단위를 다시 확인"),
    "TIME_COLUMN_MISSING": ("시간 열을 찾지 못함", "시간 열 이름을 확인"),
    "TIME_ORDER": ("시각이 거꾸로 가는 행이 있음", "계측 내보내기 설정을 확인"),
    "TIME_DUPLICATE": ("같은 시각이 두 번 이상 기록됨", "계측 내보내기 설정을 확인"),
    "TIME_RESOLUTION": ("표본 간격이 허용 분해능보다 큼", "더 짧은 표본 간격으로 재측정"),
    "SATURATED": ("측정값이 레일에 붙음(포화)", "전압 축 범위를 조정해 재측정"),
    "CHANNEL_MISSING": ("측정 채널을 찾지 못함", "채널 이름을 확인"),
    "LEVEL_UNIT_INCOMPATIBLE": ("채널 단위와 문턱값 단위의 차원이 다름", "채널 단위를 확인"),
    "NO_PULSE": ("켜짐 · 꺼짐 에지를 하나도 찾지 못함", "측정 구간과 채널을 다시 확인"),
    "EDGE_MISSING": ("켜짐 또는 꺼짐 에지 누락", "측정 구간과 채널을 다시 확인"),
    "GAP_IN_PULSE": ("측정 중 끊긴 구간이 있음", "끊김 없이 재측정"),
    "INSUFFICIENT_REPEATS": ("반복 횟수가 부족함", "반복 횟수를 채워 재측정"),
    "NO_SAMPLES": ("측정값이 없음", "측정 구간과 채널을 다시 확인"),
    "LIMITS_NOT_APPROVED": ("합격 기준이 아직 승인되지 않음", "검토자가 측정 설계를 승인"),
    "CRITERIA_STALE": ("과제 기준의 요구가 설계 이후 바뀜", "바뀐 요구로 측정 설계 새 판 작성"),
    "WRITE_NOT_VERIFIED": ("보드 기록 검증이 끝나지 않음", "보드 기록 검증 결과를 확인"),
    "WRITE_OTHER_BOARD": ("보드 기록 이력의 보드 · 판본이 시료와 다름", "시료의 보드 · 판본을 다시 확인"),
    "TARGET_DIFFERS": ("설계의 보드 · 판본 · HEX 와 다른 시료", "합격 판정에는 설계 판본의 시료로 시험"),
}
_TIME_NAME = re.compile(r"^\s*(time|t|sec|second|seconds|timestamp|시간|시각|경과)(?=[\s_(\[]|$)", re.I)
_TIME_UNITS = {"s", "ms", "us", "ns"}

_DDL = (
    """CREATE TABLE IF NOT EXISTS lab_plans (
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL, test_no TEXT NOT NULL, seq INTEGER NOT NULL, status TEXT NOT NULL,
        body_json TEXT NOT NULL, print TEXT NOT NULL, parent_id TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL DEFAULT '',
        created_by TEXT NOT NULL, created_at TEXT NOT NULL, approved_by TEXT NOT NULL DEFAULT '', approved_at TEXT NOT NULL DEFAULT '',
        approve_note TEXT NOT NULL DEFAULT '', UNIQUE (project_id, test_no, seq))""",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_lab_plan_one_draft ON lab_plans(project_id, test_no) WHERE status = 'draft'",
    """CREATE TABLE IF NOT EXISTS lab_uploads (
        project_id TEXT NOT NULL, sha256 TEXT NOT NULL, name TEXT NOT NULL, bytes INTEGER NOT NULL, path TEXT NOT NULL,
        uploaded_by TEXT NOT NULL, uploaded_at TEXT NOT NULL, PRIMARY KEY (project_id, sha256))""",
    """CREATE TABLE IF NOT EXISTS lab_results (
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL, plan_id TEXT NOT NULL, upload_sha TEXT NOT NULL, sample_id TEXT NOT NULL,
        sample_json TEXT NOT NULL, purpose TEXT NOT NULL, verdict TEXT NOT NULL, share TEXT NOT NULL, owner TEXT NOT NULL,
        result_json TEXT NOT NULL, dir TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE (plan_id, upload_sha, sample_id))""",
    "CREATE INDEX IF NOT EXISTS idx_lab_results ON lab_results(project_id, created_at)",
    "CREATE TRIGGER IF NOT EXISTS lab_plan_sealed BEFORE UPDATE ON lab_plans WHEN OLD.status <> 'draft' "
    f"BEGIN SELECT RAISE(ABORT, '{SEALED}'); END",
    "CREATE TRIGGER IF NOT EXISTS lab_plan_sealed_delete BEFORE DELETE ON lab_plans WHEN OLD.status <> 'draft' "
    f"BEGIN SELECT RAISE(ABORT, '{SEALED}'); END",
    # 결과는 지우거나 고치지 않는다. 다시 측정하면 새 결과가 쌓인다
    "CREATE TRIGGER IF NOT EXISTS lab_result_fixed BEFORE UPDATE ON lab_results BEGIN SELECT RAISE(ABORT, '시험 결과는 고칠 수 없습니다.'); END",
    "CREATE TRIGGER IF NOT EXISTS lab_result_kept BEFORE DELETE ON lab_results BEGIN SELECT RAISE(ABORT, '시험 결과는 지울 수 없습니다.'); END",
)


class LabConflict(Exception):
    """그 사이 바뀌었거나, 확인한 내용과 다르다."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _dict_row(cur: Any, row: tuple[Any, ...]) -> dict[str, Any]:
    return {d[0]: v for d, v in zip(cur.description, row)}


def _num(v: Any) -> Optional[float]:
    d = to_decimal(v) if v not in (None, "") else None
    return float(d) if d is not None else None


def _fmt(x: Optional[float], digits: int = 6) -> str:
    if x is None:
        return ""
    return format(Decimal(repr(round(x, digits))).normalize(), "f")


def _same(a: str, b: str) -> bool:
    def norm(v: str) -> str:
        return re.sub(r"[\s_\-]+", "", v or "").upper()
    return bool(norm(a)) and norm(a) == norm(b)


# ================================================================ 측정 설계
def clean_plan(raw: Mapping[str, Any]) -> dict[str, Any]:
    """화면이 보낸 설계를 검사한다. 숫자 · 단위가 맞지 않으면 ValueError."""
    def text(k: str, n: int = 120) -> str:
        return " ".join(str(raw.get(k) or "").split())[:n]

    b: dict[str, Any] = {k: text(k) for k in ("test_no", "req_key", "title", "board", "board_rev", "channel", "time_column")}
    b["hex_sha256"] = text("hex_sha256", 64).lower()
    if b["hex_sha256"] and not re.fullmatch(r"[0-9a-f]{64}", b["hex_sha256"]):
        raise ValueError("HEX 지문은 SHA-256 64자리로 적어 주세요.")
    if not b["test_no"] or not b["title"]:
        raise ValueError("시험 번호와 시험 이름을 적어 주세요.")
    if not b["channel"]:
        raise ValueError("측정 채널(열 이름)을 적어 주세요.")
    b["quantity"] = str(raw.get("quantity") or "pulse")
    if b["quantity"] not in QUANTITIES:
        raise ValueError("관측량 종류를 알 수 없습니다.")
    b["unit"] = text("unit", 12)
    u = parse_unit(b["unit"])
    if u is None:
        raise ValueError("기준 단위를 알 수 없습니다. 예: ms, s, V, mA")
    if b["quantity"] == "pulse" and u.dimension != "time":
        raise ValueError("켜짐 시간의 기준 단위는 시간(s · ms · us)이어야 합니다.")
    b["time_unit"] = text("time_unit", 8)
    if b["time_unit"] and b["time_unit"] not in _TIME_UNITS:
        raise ValueError("시간 열 단위는 s · ms · us · ns 중 하나입니다.")
    b["level_unit"] = text("level_unit", 8)
    if b["level_unit"] and parse_unit(b["level_unit"]) is None:
        raise ValueError("문턱값 단위를 알 수 없습니다.")
    for k in ("target", "lower", "upper", "vih", "vil", "max_step", "rail_lo", "rail_hi"):
        v = raw.get(k)
        if v in (None, ""):
            b[k] = ""
            continue
        d = to_decimal(v)
        if d is None:
            raise ValueError(f"{k} 칸에는 숫자만 적어 주세요.")
        b[k] = format(d.normalize(), "f") if d else "0"
    if b["lower"] == "" and b["upper"] == "":
        raise ValueError("허용 하한이나 상한 중 하나는 있어야 합니다. 기준 없이 보는 값은 관찰로 남겨 주세요.")
    if b["lower"] != "" and b["upper"] != "" and Decimal(b["lower"]) > Decimal(b["upper"]):
        raise ValueError("허용 하한이 상한보다 큽니다.")
    if b["quantity"] == "pulse" and (b["vih"] == "" or b["vil"] == ""):
        raise ValueError("켜짐 · 꺼짐 문턱값(VIH · VIL)을 적어 주세요.")
    if b["vih"] != "" and b["vil"] != "" and Decimal(b["vil"]) > Decimal(b["vih"]):
        raise ValueError("꺼짐 문턱값(VIL)이 켜짐 문턱값(VIH)보다 큽니다.")
    try:
        b["min_repeats"] = max(1, min(1000, int(raw.get("min_repeats") or 1)))
    except (TypeError, ValueError) as exc:
        raise ValueError("반복 횟수는 정수로 적어 주세요.") from exc
    b["edges_inclusive"] = True  # lab_judge 의 min/max 는 양 끝을 포함한다
    return b


def _crit(b: Mapping[str, Any]) -> str:
    band = f"{b.get('lower') or '…'}~{b.get('upper') or '…'} {b.get('unit', '')}"
    return f"허용 {band}" + (f" · 목표 {b['target']} {b.get('unit', '')}" if b.get("target") else "")


def plan_print(body: Mapping[str, Any]) -> str:
    """승인자가 본 기준 전체의 지문. 이름만 고쳐도 새 판이다."""
    return semantic_hash({k: body.get(k) for k in sorted(body)})[:24]


def step_limit(plan: Mapping[str, Any]) -> Optional[float]:
    """표본 간격의 허용 한도(기준 단위). 지정이 없으면 허용 폭의 1/10, 폭이 없으면 한도 없음."""
    if plan.get("max_step") not in (None, ""):
        return float(plan["max_step"])
    if plan.get("lower") not in (None, "") and plan.get("upper") not in (None, ""):
        band = float(plan["upper"]) - float(plan["lower"])
        return band / 10 if band > 0 else None
    return None


# ================================================================ 계측 파일 읽기
def read_table(path: Path) -> tuple[list[str], dict[str, list[Optional[float]]], int]:
    from mcp_servers.lab_data_server import read_csv_columns  # 계측기 CSV 읽기(인코딩 · 구분기호 · 앞쪽 설정 줄)를 그대로 쓴다

    return read_csv_columns(path)


def _col(columns: Iterable[str], want: str) -> Optional[str]:
    def norm(name: str) -> str:
        return re.sub(r"[\s_\-]+|\(.*?\)|\[.*?\]", "", str(name)).lower()
    cols = list(columns)
    return next((c for c in cols if c == want), None) or next((c for c in cols if norm(c) == norm(want)), None)


def time_column(columns: list[str], plan: Mapping[str, Any]) -> Optional[str]:
    if plan.get("time_column"):
        return _col(columns, plan["time_column"])
    for c in columns:
        u = parse_unit(c.strip())
        if _TIME_NAME.match(c) or (u is not None and u.dimension == "time"):
            return c
    return None


def header_time_unit(col: str) -> str:
    """열 제목이 단위를 말하면 그 단위(「Time (ms)」 → ms, 「ms」 → ms). 시간이 아니면 ''."""
    for cand in (unit_in_header(col), col.strip()):
        u = parse_unit(cand) if cand else None
        if u is not None and u.dimension == "time":
            return u.symbol
    return ""


def layout_print(columns: list[str], time_col: str, unit: str) -> str:
    return semantic_hash({"columns": columns, "time": time_col, "unit": unit})[:16]


def inspect(columns: list[str], data: Mapping[str, list[Optional[float]]], plan: Mapping[str, Any]) -> dict[str, Any]:
    """열 · 단위 · 시간 순서 · 간격 · 포화를 본다. 판정은 하지 않는다."""
    reasons: list[str] = []
    tcol = time_column(columns, plan)
    ch = _col(columns, plan.get("channel", ""))
    if not ch or ch == tcol:
        reasons.append("CHANNEL_MISSING")
    head_u = header_time_unit(tcol) if tcol else ""
    unit = ""
    if not tcol:
        reasons.append("TIME_COLUMN_MISSING")
    elif head_u and plan.get("time_unit") and head_u != plan["time_unit"]:
        reasons.append("TIME_UNIT_CONFLICT")
    else:
        unit = head_u or plan.get("time_unit", "")
        if not unit:
            reasons.append("TIME_UNIT_UNKNOWN")
    out: dict[str, Any] = {"time_column": tcol or "", "channel": ch or "", "time_unit": unit, "header_time_unit": head_u,
                           "declared_time_unit": plan.get("time_unit", ""), "reasons": reasons, "rows": 0, "step": None,
                           "step_unit": plan.get("unit", ""), "gaps": [], "order_breaks": 0, "duplicates": 0, "clipped": 0.0,
                           "missing_values": 0, "layout": layout_print(columns, tcol or "", unit)}
    if not tcol:
        return out
    factor = float(convert(1, unit, "s")[0]) if unit else None
    ts = data.get(tcol) or []
    out["rows"] = sum(1 for t in ts if t is not None)
    pairs = [(t, i) for i, t in enumerate(ts) if t is not None]
    dts = [b[0] - a[0] for a, b in zip(pairs, pairs[1:])]
    out["order_breaks"] = sum(1 for d in dts if d < 0)
    out["duplicates"] = sum(1 for d in dts if d == 0)
    if out["order_breaks"]:
        reasons.append("TIME_ORDER")
    if out["duplicates"]:
        reasons.append("TIME_DUPLICATE")
    pos = [d for d in dts if d > 0]
    if pos and factor is not None:
        med = statistics.median(pos)
        step_s = med * factor
        conv = convert(step_s, "s", plan["unit"])[0] if parse_unit(plan.get("unit", "")) and \
            parse_unit(plan["unit"]).dimension == "time" else None
        out["step"] = float(conv) if conv is not None else None
        out["step_s"] = step_s
        lim = step_limit(plan) if plan.get("quantity") == "pulse" else None
        if lim is not None and out["step"] is not None and out["step"] > lim + 1e-12:
            reasons.append("TIME_RESOLUTION")
        out["step_limit"] = lim
        out["gaps"] = [{"from": a[0] * factor, "to": b[0] * factor} for a, b in zip(pairs, pairs[1:])
                       if b[0] - a[0] > med * GAP_FACTOR][:20]
    if ch and ch != tcol:
        ys = data.get(ch) or []
        out["missing_values"] = sum(1 for y in ys if y is None)
        lo, hi = _num(plan.get("rail_lo")), _num(plan.get("rail_hi"))
        vals = [y for y in ys if y is not None]
        if vals and (lo is not None or hi is not None):
            out["clipped"] = sum(1 for v in vals if (lo is not None and v <= lo) or (hi is not None and v >= hi)) / len(vals)
            if out["clipped"] >= CLIP_LIMIT:
                reasons.append("SATURATED")
    return out


def sample_rows(path: Path, limit: int = 5) -> list[list[str]]:
    """사람이 열 해석을 확인할 수 있게 원본 앞쪽 몇 줄을 글자 그대로 보인다."""
    raw = path.read_bytes()[:65536]
    for enc in ("utf-8-sig", "cp949", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    rows = [r for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]
    return [[c[:40] for c in r[:8]] for r in rows[:limit + 3]]


# ================================================================ 측정 (순수 계산)
def edges(ts: list[float], ys: list[Optional[float]], vih: float, vil: float) -> tuple[Optional[bool], list[dict[str, Any]]]:
    """히스테리시스 에지. (처음 상태, [{edge, t}]). 결측은 상태를 바꾸지 않는다."""
    from mcp_servers.lab_data_server import schmitt_edges

    first = next((True if y >= vih else False for y in ys if y is not None and (y >= vih or y <= vil)), None)
    return first, schmitt_edges(ts, ys, vih, vil)


def pulses(ts: list[float], ys: list[Optional[float]], vih: float, vil: float,
           gaps: Iterable[Mapping[str, float]] = ()) -> list[dict[str, Any]]:
    """켜짐 구간마다 {rise, fall, width, reason}. 기록 전에 이미 켜져 있었거나 끝까지 꺼지지 않으면 그 반복은 에지 누락이다."""
    first, es = edges(ts, ys, vih, vil)
    out: list[dict[str, Any]] = []
    on: Optional[float] = None
    started_on = first is True
    for e in es:
        if e["edge"] == "rise":
            on = e["t"]
        elif on is not None:
            out.append({"rise": on, "fall": e["t"], "width": e["t"] - on, "reason": ""})
            on = None
        elif started_on and not out:
            out.append({"rise": None, "fall": e["t"], "width": None, "reason": "EDGE_MISSING"})
    if on is not None:
        out.append({"rise": on, "fall": None, "width": None, "reason": "EDGE_MISSING"})
    if not es and started_on:
        out.append({"rise": None, "fall": None, "width": None, "reason": "EDGE_MISSING"})
    gl = list(gaps)
    for p in out:
        if p["width"] is not None and any(g["from"] < p["fall"] and g["to"] > p["rise"] for g in gl):
            p["reason"] = "GAP_IN_PULSE"
    return out


def envelope(ts: list[float], ys: list[Optional[float]], buckets: int = WAVE_POINTS) -> dict[str, list[Optional[float]]]:
    """화면용 축약 파형. 끊긴 곳(결측)은 None 으로 남겨 선을 잇지 않는다."""
    from mcp_servers.lab_data_server import minmax_envelope

    pts = [(t, y) for t, y in zip(ts, ys) if t is not None and y is not None]
    if not pts:
        return {"t": [], "y": []}
    xs, vs = minmax_envelope([p[0] for p in pts], [p[1] for p in pts], buckets)
    return {"t": [round(x, 9) for x in xs], "y": [round(v, 6) for v in vs]}


def _conv(value: float, frm: str, to: str) -> Optional[float]:
    d, why = convert(value, frm, to)
    return None if why or d is None else float(d)


def measure(columns: list[str], data: Mapping[str, list[Optional[float]]], plan: Mapping[str, Any], *,
            limits_approved: bool, context_reasons: Iterable[str] = ()) -> dict[str, Any]:
    """측정 설계 하나로 계측 표를 판정한다. 판정 대수는 lab_judge, 사유는 REASONS 의 열쇠."""
    info = inspect(columns, data, plan)
    reasons = list(info["reasons"]) + [r for r in context_reasons if r not in info["reasons"]]
    unit = plan["unit"]
    rule = {k: plan[k] for k in ("lower", "upper") if plan.get(k) not in (None, "")}
    rule = {"min": rule.get("lower"), "max": rule.get("upper")}
    repeats: list[dict[str, Any]] = []
    items: list[ItemResult] = []
    wave: dict[str, Any] = {"t": [], "y": []}
    computable = info["time_column"] and info["channel"] and info["time_unit"] and not {"TIME_ORDER", "TIME_DUPLICATE"} & set(reasons)
    ch_unit = unit_in_header(info["channel"]) if info["channel"] else ""
    if computable:
        factor = float(convert(1, info["time_unit"], "s")[0])
        ts = [t * factor if t is not None else None for t in data[info["time_column"]]]
        ys = list(data[info["channel"]])
        wave = {**envelope(ts, ys), "y_unit": ch_unit or plan.get("level_unit", "")}
        if plan["quantity"] == "pulse":
            vih, vil = float(plan["vih"]), float(plan["vil"])
            if plan.get("level_unit") and ch_unit and plan["level_unit"] != ch_unit:
                ch, cl = _conv(vih, plan["level_unit"], ch_unit), _conv(vil, plan["level_unit"], ch_unit)
                if ch is None or cl is None:
                    reasons.append("LEVEL_UNIT_INCOMPATIBLE")
                    computable = False
                else:
                    vih, vil = ch, cl
            if computable:
                found = pulses(ts, ys, vih, vil, info["gaps"])
                wave["edges"] = [{"t": x, "edge": e} for p in found for e, x in (("rise", p["rise"]), ("fall", p["fall"])) if x is not None]
                wave["vih"], wave["vil"] = vih, vil
                if not found:
                    reasons.append("NO_PULSE")
                for i, p in enumerate(found, start=1):
                    w = _conv(p["width"], "s", unit) if p["width"] is not None else None
                    w = round(w, 9) if w is not None else None
                    if p["reason"]:
                        reasons.append(p["reason"])
                    row = {"n": i, "rise_s": p["rise"], "fall_s": p["fall"], "value": w, "reason": p["reason"]}
                    if w is None or p["reason"]:
                        it = ItemResult(f"반복 {i}", INDETERMINATE, reasons=[p["reason"] or "EDGE_MISSING"])
                        if w is not None:  # 끊긴 구간이 있어도 계산상 값은 보인다
                            it.provisional = judge_item(f"반복 {i}", [w], rule, limits_approved=True).verdict
                    else:
                        it = judge_item(f"반복 {i}", [w], rule, limits_approved=limits_approved)
                    row.update(verdict=it.verdict, provisional=it.provisional)
                    repeats.append(row)
                    items.append(it)
                complete = sum(1 for r in repeats if r["value"] is not None and not r["reason"])
                if found and complete < int(plan.get("min_repeats") or 1) and int(plan.get("min_repeats") or 1) > 1:
                    reasons.append("INSUFFICIENT_REPEATS")
        else:
            vals = [y for y in ys if y is not None]
            src_u = ch_unit or plan.get("level_unit", "") or unit
            conv_vals = [_conv(v, src_u, unit) for v in vals] if src_u != unit else vals
            if any(v is None for v in conv_vals):
                reasons.append("LEVEL_UNIT_INCOMPATIBLE")
            else:
                it = judge_item(plan["title"], conv_vals, rule, limits_approved=limits_approved)
                if not conv_vals:
                    reasons.append("NO_SAMPLES")
                lo, hi = (min(conv_vals), max(conv_vals)) if conv_vals else (None, None)
                failed = {c["rule"] for c in it.checks if not c["pass"]}
                value = hi if "max" in failed else lo if "min" in failed else _farthest([lo, hi], plan)
                repeats.append({"n": 1, "value": value, "min": lo, "max": hi, "reason": "", "verdict": it.verdict,
                                "provisional": it.provisional})
                items.append(it)
    judged = combine(items) if items else {"verdict": INDETERMINATE, "failed": [], "indeterminate": [], "missing": []}
    computed = judged["verdict"]
    if not limits_approved and "LIMITS_NOT_APPROVED" not in reasons and items:
        reasons.append("LIMITS_NOT_APPROVED")
    trust = [r for r in reasons if r in TRUST]
    if trust or not items or (reasons and computed == PASS):
        verdict = INDETERMINATE
    else:
        verdict = computed
    # 계산상 결과: 기준 미승인 · 측정 신뢰 문제를 빼고 계산하면 어떤지 (판정을 대신하지 않는다)
    prov = [r.get("provisional") or r["verdict"] for r in repeats]
    provisional = (FAIL if FAIL in prov else PASS if prov and all(p == PASS for p in prov) else INDETERMINATE) if verdict == INDETERMINATE else ""
    decide = _deciding(repeats, plan)
    return {"verdict": verdict, "provisional": provisional, "reasons": list(dict.fromkeys(reasons)), "repeats": repeats,
            "inspect": info, "wave": wave, "value": decide.get("value"), "unit": unit, **_diff(decide.get("value"), plan)}


def _centre(plan: Mapping[str, Any]) -> float:
    target = _num(plan.get("target"))
    if target is not None:
        return target
    return statistics.fmean([float(plan[k]) for k in ("lower", "upper") if plan.get(k) not in (None, "")])


def _farthest(values: list[Optional[float]], plan: Mapping[str, Any]) -> Optional[float]:
    got = [v for v in values if v is not None]
    return max(got, key=lambda v: abs(v - _centre(plan))) if got else None


def _deciding(repeats: list[dict[str, Any]], plan: Mapping[str, Any]) -> dict[str, Any]:
    """대표값: 실패한 반복 중 목표에서 가장 먼 것, 없으면 계산된 반복 중 가장 먼 것. 평균을 내지 않는다."""
    got = [r for r in repeats if r.get("value") is not None]
    if not got:
        return {}
    centre = _centre(plan)
    bad = [r for r in got if (r.get("provisional") or r["verdict"]) == FAIL] or got
    return max(bad, key=lambda r: abs(r["value"] - centre))


def _diff(value: Optional[float], plan: Mapping[str, Any]) -> dict[str, Any]:
    """목표 대비 차이(절대 · %)와 허용 범위 밖으로 나간 양. 목표가 0이면 %를 쓰지 않는다."""
    if value is None:
        return {"diff": None, "diff_pct": None, "outside": None}
    target, lo, hi = _num(plan.get("target")), _num(plan.get("lower")), _num(plan.get("upper"))
    diff = value - target if target is not None else None
    pct = diff / target * 100 if diff is not None and target else None
    outside = value - hi if hi is not None and value > hi else value - lo if lo is not None and value < lo else 0.0
    r9 = (lambda x: None if x is None else round(x, 9))
    return {"diff": r9(diff), "diff_pct": None if pct is None else round(pct, 4), "outside": r9(outside)}


def next_action(result: Mapping[str, Any]) -> str:
    """다음 필요 행동 한 줄. 실패는 넘친 양을, 미판정은 첫 사유의 행동을 쓴다."""
    unit = result.get("unit", "")
    if result.get("purpose") == "comparison":
        return REASONS["TARGET_DIFFERS"][1]
    if result["verdict"] == PASS:
        return ""
    if result["verdict"] == FAIL:
        out = result.get("outside") or 0.0
        side = "상한보다" if out > 0 else "하한보다"
        return f"허용 {side} {_fmt(abs(out), 4)} {unit} {'큼' if out > 0 else '작음'}. 시간 기준과 빌드 확인" if out else "실패 항목 확인"
    first = next((r for r in result.get("reasons", []) if r in REASONS), "")
    if not first:
        first = next((r["reason"] for r in result.get("repeats", []) if r.get("reason")), "")
    return REASONS.get(first, ("", "측정 조건 확인"))[1]


def title_line(title: str, results: list[Mapping[str, Any]]) -> str:
    """「점등 시간 3건 중 통과 1·실패 1·미판정 1」. 비교용은 건수에 넣지 않고 따로 적는다."""
    acc = [r for r in results if r["purpose"] == "acceptance"]
    n = {v: sum(1 for r in acc if r["verdict"] == v) for v in (PASS, FAIL, INDETERMINATE)}
    line = f"{title} {len(acc)}건 중 통과 {n[PASS]}·실패 {n[FAIL]}·미판정 {n[INDETERMINATE]}"
    cmp_ = len(results) - len(acc)
    return line + (f" (비교용 {cmp_}건 별도)" if cmp_ else "")


def handoff(result: Mapping[str, Any]) -> dict[str, Any]:
    """시험 → 비서 (13장 4절). 미판정 · 비교용은 완료 실적에서 뺀다."""
    return {"result_id": result["id"], "test_no": result["test_no"], "req_key": result["req_key"], "sample_id": result["sample_id"],
            "value": result["value"], "unit": result["unit"], "verdict": result["verdict"], "verdict_label": VERDICT_KO[result["verdict"]],
            "purpose": result["purpose"], "owner": result["owner"], "next_action": result["next_action"], "share": result["share"],
            "counts_toward_done": result["verdict"] == PASS and result["purpose"] == "acceptance", "at": result["created_at"]}


# ================================================================ 저장소
def _log(conn: Any, project_id: str, entity_id: str, title: str, verb: str, *, action: str = "update", summary: str = "",
         secret: bool = False) -> None:
    change_log.write(conn, entity="lab", area="info", label="시험 대조", project_id=project_id, entity_id=entity_id, title=title,
                     action=action, verb=verb, summary=summary, need="view_lead_only_artifacts" if secret else "view_artifacts")


class LabStore:
    def __init__(self, db_path: Path, root: Path):
        self._db = db_path
        self._root = root
        with closing(connect(db_path)) as conn, conn:
            for stmt in _DDL:
                conn.execute(stmt)

    def _all(self, sql: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            conn.row_factory = _dict_row
            return conn.execute(sql, args).fetchall()

    def _dir(self, project_id: str, *parts: str) -> Path:
        from .blackboard import safe_name

        return self._root / safe_name(project_id) / "lab" / Path(*parts)

    # ------------------------------------------------------------ 측정 설계
    @staticmethod
    def _plan_out(r: Mapping[str, Any]) -> dict[str, Any]:
        return {**{k: r[k] for k in ("id", "project_id", "test_no", "seq", "status", "print", "parent_id", "reason", "created_by", "created_at",
                                     "approved_by", "approved_at", "approve_note")}, "body": json.loads(r["body_json"])}

    def plans(self, project_id: str) -> list[dict[str, Any]]:
        return [self._plan_out(r) for r in self._all("SELECT * FROM lab_plans WHERE project_id=? ORDER BY test_no, seq DESC", (project_id,))]

    def plan(self, project_id: str, plan_id: str) -> Optional[dict[str, Any]]:
        rows = self._all("SELECT * FROM lab_plans WHERE project_id=? AND id=?", (project_id, plan_id))
        return self._plan_out(rows[0]) if rows else None

    @retry_locked
    def save_plan(self, project_id: str, body: Mapping[str, Any], who: str, *, plan_id: str = "", from_id: str = "",
                  reason: str = "", basis: Optional[Mapping[str, Any]] = None) -> dict[str, Any]:
        """새 설계(또는 승인본의 새 판)를 열거나, 열린 작업안을 고친다. basis: 과제 기준에서 읽은 요구의 지문."""
        b = dict(clean_plan(body))
        b["baseline_id"] = (basis or {}).get("baseline_id", "")
        b["req_print"] = (basis or {}).get("req_print", "")
        b["req_text"] = (basis or {}).get("req_text", "")
        pr = plan_print(b)
        with closing(connect(self._db)) as conn, conn:
            conn.row_factory = _dict_row
            conn.execute("BEGIN IMMEDIATE")
            if plan_id:
                cur = conn.execute("SELECT * FROM lab_plans WHERE project_id=? AND id=?", (project_id, plan_id)).fetchone()
                if not cur:
                    raise KeyError(plan_id)
                if cur["status"] != "draft":
                    raise LabConflict(SEALED)
                if cur["test_no"] != b["test_no"]:
                    raise ValueError("시험 번호는 새 판에서 바꾸지 않습니다. 다른 시험이면 새 설계를 열어 주세요.")
                conn.execute("UPDATE lab_plans SET body_json=?, print=? WHERE id=?", (json.dumps(b, ensure_ascii=False), pr, plan_id))
                _log(conn, project_id, plan_id, f"{b['test_no']} {b['title']} 판 {cur['seq']:02d}", "측정 설계 고침", summary=_crit(b))
                return self._plan_out({**cur, "body_json": json.dumps(b, ensure_ascii=False), "print": pr})
            if conn.execute("SELECT 1 FROM lab_plans WHERE project_id=? AND test_no=? AND status='draft'", (project_id, b["test_no"])).fetchone():
                raise LabConflict(f"{b['test_no']} 의 작업안이 이미 열려 있습니다.")
            parent = None
            if from_id:
                parent = conn.execute("SELECT * FROM lab_plans WHERE project_id=? AND id=?", (project_id, from_id)).fetchone()
                if not parent or parent["status"] != "approved" or parent["test_no"] != b["test_no"]:
                    raise ValueError("같은 시험 번호의 승인본에서만 새 판을 엽니다.")
            elif conn.execute("SELECT 1 FROM lab_plans WHERE project_id=? AND test_no=?", (project_id, b["test_no"])).fetchone():
                raise LabConflict(f"{b['test_no']} 는 이미 있습니다. 승인본에서 새 판을 열어 주세요.")
            seq = (conn.execute("SELECT MAX(seq) AS m FROM lab_plans WHERE project_id=? AND test_no=?", (project_id, b["test_no"])).fetchone()["m"] or 0) + 1
            row = {"id": "lp_" + uuid.uuid4().hex[:12], "project_id": project_id, "test_no": b["test_no"], "seq": seq, "status": "draft",
                   "body_json": json.dumps(b, ensure_ascii=False), "print": pr, "parent_id": from_id, "reason": reason[:200], "created_by": who,
                   "created_at": _now(), "approved_by": "", "approved_at": "", "approve_note": ""}
            conn.execute(f"INSERT INTO lab_plans ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
            _log(conn, project_id, row["id"], f"{b['test_no']} {b['title']} 판 {seq:02d}", "측정 설계 열기", action="create",
                 summary=" · ".join(x for x in (_crit(b), reason[:200]) if x))
            return self._plan_out(row)

    @retry_locked
    def approve(self, project_id: str, plan_id: str, print_: str, who: str, note: str = "") -> dict[str, Any]:
        """화면이 본 기준 그대로일 때만 승인한다."""
        with closing(connect(self._db)) as conn, conn:
            conn.row_factory = _dict_row
            conn.execute("BEGIN IMMEDIATE")
            cur = conn.execute("SELECT * FROM lab_plans WHERE project_id=? AND id=?", (project_id, plan_id)).fetchone()
            if not cur:
                raise KeyError(plan_id)
            if cur["status"] != "draft":
                raise LabConflict(SEALED)
            if cur["print"] != print_:
                raise LabConflict("그 사이 기준이 바뀌었습니다. 바뀐 내용을 확인한 뒤 다시 승인해 주세요.")
            at = _now()
            conn.execute("UPDATE lab_plans SET status='approved', approved_by=?, approved_at=?, approve_note=? WHERE id=?",
                         (who, at, note[:300], plan_id))
            body = json.loads(cur["body_json"])
            _log(conn, project_id, plan_id, f"{cur['test_no']} {body['title']} 판 {cur['seq']:02d}", "측정 기준 승인", action="approve",
                 summary=" · ".join(x for x in (_crit(body), note[:200]) if x))
            return self._plan_out({**cur, "status": "approved", "approved_by": who, "approved_at": at, "approve_note": note[:300]})

    @retry_locked
    def drop(self, project_id: str, plan_id: str) -> None:
        with closing(connect(self._db)) as conn, conn:
            conn.row_factory = _dict_row
            cur = conn.execute("SELECT status, test_no, seq FROM lab_plans WHERE project_id=? AND id=?", (project_id, plan_id)).fetchone()
            if not cur:
                raise KeyError(plan_id)
            if cur["status"] != "draft":
                raise LabConflict(SEALED)
            if conn.execute("SELECT 1 FROM lab_results WHERE plan_id=?", (plan_id,)).fetchone():
                raise LabConflict("이 작업안으로 낸 결과가 있어 지우지 않습니다.")
            conn.execute("DELETE FROM lab_plans WHERE id=?", (plan_id,))
            _log(conn, project_id, plan_id, f"{cur['test_no']} 판 {cur['seq']:02d}", "측정 설계 작업안 취소", action="delete")

    # ------------------------------------------------------------ 계측 파일
    def upload(self, project_id: str, name: str, data: bytes, who: str) -> dict[str, Any]:
        """올린 바이트를 그대로 둔다. 같은 내용은 한 번만 저장한다."""
        if not data:
            raise ValueError("빈 파일입니다.")
        if len(data) > MAX_UPLOAD:
            raise ValueError(f"계측 파일은 {MAX_UPLOAD // (1024 * 1024)} MB 까지 받습니다.")
        from .blackboard import safe_name

        sha = hashlib.sha256(data).hexdigest()
        have = self._all("SELECT * FROM lab_uploads WHERE project_id=? AND sha256=?", (project_id, sha))
        if have:
            return {**have[0], "duplicate": True}
        path = self._dir(project_id, "raw", sha[:16], safe_name(Path(name or "data.csv").name))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        row = {"project_id": project_id, "sha256": sha, "name": Path(name or "data.csv").name[:120], "bytes": len(data), "path": str(path),
               "uploaded_by": who, "uploaded_at": _now()}
        with closing(connect(self._db)) as conn, conn:
            conn.execute("INSERT OR IGNORE INTO lab_uploads VALUES (?, ?, ?, ?, ?, ?, ?)", tuple(row.values()))
        return {**row, "duplicate": False}

    def upload_row(self, project_id: str, sha: str) -> Optional[dict[str, Any]]:
        rows = self._all("SELECT * FROM lab_uploads WHERE project_id=? AND sha256=?", (project_id, sha))
        return rows[0] if rows else None

    def raw_bytes(self, up: Mapping[str, Any]) -> bytes:
        """보관한 원본이 그대로인지 지문으로 다시 확인한다."""
        data = Path(up["path"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != up["sha256"]:
            raise LabConflict("보관한 원본 파일의 지문이 달라 쓰지 않았습니다. 파일을 다시 올려 주세요.")
        return data

    def preview(self, project_id: str, plan: Mapping[str, Any], sha: str) -> dict[str, Any]:
        """열 · 단위 · 표본 행 · 품질. 쓰지 않는다."""
        up = self.upload_row(project_id, sha)
        if not up:
            raise KeyError(sha)
        self.raw_bytes(up)
        try:
            columns, data, skipped = read_table(Path(up["path"]))
        except ValueError as exc:
            return {"ready": False, "error": str(exc), "upload": _up_out(up), "sample_rows": sample_rows(Path(up["path"]))}
        info = inspect(columns, data, plan["body"])
        return {"ready": True, "upload": _up_out(up), "columns": columns, "skipped_lines": skipped, "sample_rows": sample_rows(Path(up["path"])),
                "inspect": info, "layout": info["layout"],
                "problems": [{"code": r, "text": REASONS[r][0]} for r in info["reasons"] if r in REASONS]}

    # ------------------------------------------------------------ 결과
    def _result_out(self, r: Mapping[str, Any]) -> dict[str, Any]:
        body = json.loads(r["result_json"])
        return {**body, "id": r["id"], "plan_id": r["plan_id"], "upload_sha": r["upload_sha"], "sample_id": r["sample_id"],
                "sample": json.loads(r["sample_json"]), "purpose": r["purpose"], "verdict": r["verdict"], "share": r["share"],
                "owner": r["owner"], "created_at": r["created_at"], "verdict_label": VERDICT_KO[r["verdict"]],
                "purpose_label": PURPOSE_KO[r["purpose"]]}

    def results(self, project_id: str, plan_id: str = "") -> list[dict[str, Any]]:
        sql, args = "SELECT * FROM lab_results WHERE project_id=?", [project_id]
        if plan_id:
            sql += " AND plan_id=?"
            args.append(plan_id)
        return [self._result_out(r) for r in self._all(sql + " ORDER BY created_at DESC, rowid DESC", tuple(args))]

    def result(self, project_id: str, result_id: str) -> Optional[dict[str, Any]]:
        rows = self._all("SELECT * FROM lab_results WHERE project_id=? AND id=?", (project_id, result_id))
        return self._result_out(rows[0]) if rows else None

    def results_by(self, owner: str, since: str, until: str, project_ids: Iterable[str]) -> list[dict[str, Any]]:
        """Engine 4.18.0 주간보고 근거: 한 사람이 기록한 결과(기간 · 과제 한정, 오래된 순). 다른 사람 결과는 넣지 않는다."""
        pids = sorted(set(project_ids))
        if not owner or not pids:
            return []
        marks = ",".join("?" * len(pids))
        rows = self._all(f"SELECT * FROM lab_results WHERE lower(owner)=? AND created_at>=? AND created_at<=? AND project_id IN ({marks}) "
                         "ORDER BY created_at, rowid", (owner.strip().lower(), since, until, *pids))
        return [{**self._result_out(r), "project_id": r["project_id"]} for r in rows]

    def latest(self, project_id: str, plan_id: str) -> list[dict[str, Any]]:
        """시료마다 마지막 결과 하나. 이전 결과는 이력으로 남는다."""
        seen: dict[str, dict[str, Any]] = {}
        for r in self.results(project_id, plan_id):
            seen.setdefault(r["sample_id"], r)
        return sorted(seen.values(), key=lambda r: r["sample_id"])

    @retry_locked
    def run(self, project_id: str, plan: Mapping[str, Any], sha: str, layout: str, sample: Mapping[str, Any], who: str, *,
            share: str = "team", context_reasons: Iterable[str] = (), purpose: str = "acceptance") -> dict[str, Any]:
        """확인한 열 구성(layout)으로 판정하고 원본 · 파생 · 결과 파일을 남긴다. 같은 설계 · 같은 파일 · 같은 시료는 다시 계산하지 않는다."""
        if share not in SHARES:
            raise ValueError("공유 등급을 알 수 없습니다.")
        sample_id = " ".join(str(sample.get("sample_id") or "").split())[:40]
        if not sample_id:
            raise ValueError("시료 번호를 적어 주세요.")
        old = self._all("SELECT * FROM lab_results WHERE plan_id=? AND upload_sha=? AND sample_id=?", (plan["id"], sha, sample_id))
        if old:
            return {**self._result_out(old[0]), "reused": True}
        up = self.upload_row(project_id, sha)
        if not up:
            raise KeyError(sha)
        data_bytes = self.raw_bytes(up)
        columns, data, _skipped = read_table(Path(up["path"]))
        body = plan["body"]
        if inspect(columns, data, body)["layout"] != layout:
            raise LabConflict("확인한 열 구성과 파일이 다릅니다. 표본 행을 다시 확인해 주세요.")
        got = measure(columns, data, body, limits_approved=plan["status"] == "approved", context_reasons=context_reasons)
        rid = "lr_" + uuid.uuid4().hex[:12]
        out_dir = self._dir(project_id, rid)
        (out_dir / "raw").mkdir(parents=True, exist_ok=True)
        raw_path = out_dir / "raw" / Path(up["path"]).name
        shutil.copyfile(up["path"], raw_path)
        if hashlib.sha256(raw_path.read_bytes()).hexdigest() != sha or len(data_bytes) != up["bytes"]:
            raise LabConflict("원본 파일을 보관하지 못했습니다.")
        result = {"test_no": body["test_no"], "req_key": body["req_key"], "title": body["title"], "plan_seq": plan["seq"],
                  "plan_print": plan["print"], "plan_status": plan["status"], "criteria": {k: body[k] for k in ("target", "lower", "upper", "unit")},
                  "verdict_computed": got["provisional"], "reasons": got["reasons"],
                  "reason_texts": [REASONS[r][0] for r in got["reasons"] if r in REASONS],
                  "repeats": got["repeats"], "inspect": got["inspect"], "value": got["value"], "unit": got["unit"], "diff": got["diff"],
                  "diff_pct": got["diff_pct"], "outside": got["outside"], "wave": got["wave"],
                  "files": {"raw": {"name": raw_path.name, "sha256": sha, "bytes": up["bytes"]}, "derived": "derived.csv", "result": "result.json",
                            "table": "result.csv"}}
        result["next_action"] = next_action({**result, "verdict": got["verdict"], "purpose": purpose})
        self._write_files(out_dir, body, columns, data, got, result)
        row = {"id": rid, "project_id": project_id, "plan_id": plan["id"], "upload_sha": sha, "sample_id": sample_id,
               "sample_json": json.dumps({k: str(v) for k, v in sample.items() if k != "sample_id"}, ensure_ascii=False),
               "purpose": purpose, "verdict": got["verdict"], "share": share, "owner": who,
               "result_json": json.dumps(result, ensure_ascii=False), "dir": str(out_dir), "created_at": _now()}
        (out_dir / "result.json").write_text(json.dumps({**result, "id": rid, "sample_id": sample_id, "verdict": got["verdict"], "purpose": purpose,
                                                          "owner": who, "created_at": row["created_at"]}, ensure_ascii=False, indent=1), encoding="utf-8")
        with closing(connect(self._db)) as conn, conn:
            conn.execute(f"INSERT INTO lab_results ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
            _log(conn, project_id, rid, f"{body['test_no']} {body['title']} · {sample_id}", "시험 결과 기록", action="create",
                 summary=" · ".join(x for x in (VERDICT_KO[got["verdict"]], PURPOSE_KO[purpose] if purpose != "acceptance" else "",
                                               f"{_fmt(got['value'], 4)} {got['unit']}" if got["value"] is not None else "",
                                               f"원본 {up['name']} · {sha[:12]}") if x), secret=share == "lead_only")
        return {**self._result_out(row), "reused": False}

    @staticmethod
    def _write_files(out: Path, plan: Mapping[str, Any], columns: list[str], data: Mapping[str, list[Optional[float]]],
                     got: Mapping[str, Any], result: Mapping[str, Any]) -> None:
        info = got["inspect"]
        if info["time_column"] and info["channel"] and info["time_unit"]:
            factor = float(convert(1, info["time_unit"], "s")[0])
            with open(out / "derived.csv", "w", encoding="utf-8", newline="") as f:
                f.write(f"# 파생 파일. 시간 열 「{info['time_column']}」을 {info['time_unit']} → s 로 환산(× {_fmt(factor, 12)}). "
                        "값은 원본 그대로이며 보정 · 필터 · 보간은 하지 않았다.\n")
                w = csv.writer(f)
                w.writerow(["time_s", info["channel"]])
                for t, y in zip(data[info["time_column"]], data[info["channel"]]):
                    w.writerow(["" if t is None else _fmt(t * factor, 12), "" if y is None else _fmt(y, 9)])
        with open(out / "result.csv", "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["시험", "반복", f"측정값({plan['unit']})", "켜짐(s)", "꺼짐(s)", "판정", "계산상 결과", "사유"])
            for r in got["repeats"]:
                w.writerow([plan["test_no"], r["n"], _fmt(r.get("value")), _fmt(r.get("rise_s"), 9), _fmt(r.get("fall_s"), 9),
                            VERDICT_KO.get(r["verdict"], r["verdict"]), VERDICT_KO.get(r.get("provisional") or "", ""),
                            REASONS.get(r.get("reason") or "", ("",))[0]])
            if not got["repeats"]:
                w.writerow([plan["test_no"], "", "", "", "", "미판정", "", " · ".join(result["reason_texts"])])

    def file_path(self, project_id: str, result: Mapping[str, Any], which: str) -> Path:
        rows = self._all("SELECT dir FROM lab_results WHERE project_id=? AND id=?", (project_id, result["id"]))
        if not rows:
            raise KeyError(result["id"])
        base = Path(rows[0]["dir"])
        name = {"raw": f"raw/{result['files']['raw']['name']}", "derived": "derived.csv", "result": "result.json", "table": "result.csv"}.get(which)
        if not name or not (base / name).is_file():
            raise KeyError(which)
        return base / name


def _up_out(up: Mapping[str, Any]) -> dict[str, Any]:
    return {k: up[k] for k in ("sha256", "name", "bytes", "uploaded_by", "uploaded_at")}

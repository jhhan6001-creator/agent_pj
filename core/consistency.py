"""v0.62.1: 산출물 간 정합성 점검 (승인 전 HumanGate 에 표시).

예산: Strategist(business) 의 시제품 총액 추정 vs HW·FW·ME 직군 산출물 비용 합계.
두 값이 허용 오차(기본 10%)보다 차이 나면 승인 전에 맞추도록 경고하고, PPT 에는 어떤 수치를 쓸지 지시한다.
"""
from __future__ import annotations

from typing import Any, Iterable, Optional

from .reviewer import COST_METRIC_KEYS, _to_number
from .schemas import Artifact

DISCIPLINE_TYPES = ("hw", "fw", "me")
TOTAL_TYPES = ("business",)
TOLERANCE = 0.10
LABEL = {"hw": "HW", "fw": "FW", "me": "ME", "business": "전략가 총액"}


def artifact_cost(artifact: Artifact) -> Optional[float]:
    metrics = artifact.summary.key_metrics or {}
    for key in COST_METRIC_KEYS:
        if key in metrics:
            v = _to_number(metrics[key])
            if v is not None:
                return float(v)
    return None


def _won(v: float) -> str:
    return f"{v / 10_000:,.0f}만 원" if abs(v) >= 10_000 else f"{v:,.0f}원"


def budget_reconciliation(artifacts: Iterable[Artifact], budget_krw: Optional[int] = None,
                          tolerance: float = TOLERANCE) -> Optional[dict[str, Any]]:
    """최신 산출물 기준 예산 정합성. 비교할 값이 둘 다 없으면 None."""
    latest: dict[str, Artifact] = {}
    for a in artifacts:
        if a.artifact_type in DISCIPLINE_TYPES + TOTAL_TYPES:
            cur = latest.get(a.artifact_type)
            if cur is None or a.version >= cur.version:
                latest[a.artifact_type] = a
    parts = {t: artifact_cost(latest[t]) for t in DISCIPLINE_TYPES if t in latest}
    parts = {t: v for t, v in parts.items() if v is not None}
    total = artifact_cost(latest["business"]) if "business" in latest else None
    if total is None or not parts:
        return None
    disc_sum = sum(parts.values())
    diff = disc_sum - total
    ratio = abs(diff) / max(total, 1.0)
    consistent = ratio <= tolerance
    over_budget = bool(budget_krw) and max(total, disc_sum) > float(budget_krw or 0)
    lines = [f"전략가 총액 추정 {_won(total)} / 직군 합계 {_won(disc_sum)} ("
             + " + ".join(f"{LABEL[t]} {_won(v)}" for t, v in parts.items()) + ")"]
    if not consistent:
        lines.append(f"차액 {_won(abs(diff))} ({ratio:.0%}) — 항목 중복(공통 부품·지그·외주비 등)이나 누락을 확인해 하나로 맞춘 뒤 승인하세요.")
    if budget_krw:
        lines.append(f"예산 한도 {_won(float(budget_krw))} 대비 {'초과 ⚠️' if over_budget else '이내'}")
    return {"total_krw": total, "discipline_sum_krw": disc_sum, "parts_krw": parts, "diff_krw": diff,
            "diff_ratio": round(ratio, 4), "consistent": consistent, "over_budget": over_budget,
            "budget_krw": budget_krw, "message": "\n".join(lines)}


def ppt_budget_instruction(rec: Optional[dict[str, Any]]) -> str:
    """PPT Builder 지시문에 덧붙일 예산 표기 규칙."""
    if not rec:
        return ""
    if rec["consistent"]:
        return f"\n[예산 표기] 시제품 비용은 직군 합계 {_won(rec['discipline_sum_krw'])} 기준으로 쓴다."
    return (f"\n[예산 표기] 전략가 총액 {_won(rec['total_krw'])} 과 직군 합계 {_won(rec['discipline_sum_krw'])} 가 "
            f"{_won(abs(rec['diff_krw']))} 차이 난다. 한 숫자만 단정하지 말고 '{_won(min(rec['total_krw'], rec['discipline_sum_krw']))}"
            f"~{_won(max(rec['total_krw'], rec['discipline_sum_krw']))} (항목 중복 검토 중)' 처럼 범위와 근거를 함께 표기한다.")

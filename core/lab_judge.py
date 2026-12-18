"""Kleene 3가 측정 판정 대수 (마스터 PR 1 · T01~T03).

항목 판정: PASS / FAIL / INDETERMINATE / INFO(기준 없는 관찰).
결합: 필수 항목 FAIL ≥ 1 → FAIL (누락 항목 병기). FAIL 0 이고 미판정·누락 ≥ 1 또는 필수 항목 0 → INDETERMINATE.
모든 필수 항목 PASS → PASS. 판정할 수 없는 것을 PASS 로 표시하는 경로는 없다.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Iterable, Optional

from .units import UNIT_INCOMPATIBLE, UNIT_UNKNOWN, convert, to_decimal

PASS, FAIL, INDETERMINATE, INFO = "PASS", "FAIL", "INDETERMINATE", "INFO"
MISSING_REQUIRED_CHANNEL = "MISSING_REQUIRED_CHANNEL"
LIMITS_NOT_APPROVED = "LIMITS_NOT_APPROVED"
INSUFFICIENT_REPEATS = "INSUFFICIENT_REPEATS"
NO_SAMPLES = "NO_SAMPLES"

# 규칙: 개별 표본(all_samples_*) · 통계(mean_*, std_max) · 리플
RULE_KEYS = ("min", "max", "mean_min", "mean_max", "std_max", "ripple_pct_max")


@dataclass
class ItemResult:
    metric: str
    verdict: str
    required: bool = True
    checks: list[dict[str, Any]] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    provisional: str = ""        # 기준 미승인 등으로 INDETERMINATE 일 때 계산상 결과
    n: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {"metric": self.metric, "verdict": self.verdict, "required": self.required, "checks": self.checks,
                "reasons": self.reasons, "provisional": self.provisional, "n": self.n}


def _stats(xs: list[Decimal]) -> dict[str, Decimal]:
    fl = [float(x) for x in xs]
    mean = Decimal(str(statistics.fmean(fl)))
    std = Decimal(str(statistics.pstdev(fl))) if len(fl) > 1 else Decimal(0)
    lo, hi = min(xs), max(xs)
    ripple = (hi - lo) / abs(mean) * 100 if mean else Decimal("Infinity")
    return {"min": lo, "max": hi, "mean_min": mean, "mean_max": mean, "std_max": std, "ripple_pct_max": ripple}


def judge_item(metric: str, samples: Iterable[Any], rule: dict[str, Any], *, sample_unit: str = "",
               limits_approved: bool = True) -> ItemResult:
    """한 항목 판정. rule 키: min/max(모든 표본) · mean_min/mean_max · std_max · ripple_pct_max ·
    unit(기준 단위) · min_repeats · required(기본 True)."""
    required = bool(rule.get("required", True))
    xs = [d for d in (to_decimal(v) for v in samples if v is not None and v != "") if d is not None]
    res = ItemResult(metric, INDETERMINATE, required=required, n=len(xs))
    limits = {k: rule[k] for k in RULE_KEYS if rule.get(k) is not None and rule.get(k) != ""}
    if not limits:
        res.verdict = INFO
        res.required = False
        return res
    if not xs:
        res.reasons.append(NO_SAMPLES)
        return res
    reps = int(rule.get("min_repeats") or 0)
    if reps and len(xs) < reps:
        res.reasons.append(INSUFFICIENT_REPEATS)
    # 기준 단위와 표본 단위가 다르면 변환한다. 차원이 다르면 판정하지 않는다.
    lim_unit = str(rule.get("unit") or "")
    conv: dict[str, Decimal] = {}
    for k, v in limits.items():
        d = to_decimal(v)
        if d is None:
            res.reasons.append(f"LIMIT_INVALID:{k}")
            continue
        if lim_unit and sample_unit and k != "ripple_pct_max":
            cv, why = convert(d, lim_unit, sample_unit)
            if why:
                res.reasons.append(UNIT_INCOMPATIBLE if why == UNIT_INCOMPATIBLE else UNIT_UNKNOWN)
                continue
            d = cv
        conv[k] = d
    if any(r.startswith("UNIT_") or r.startswith("LIMIT_") for r in res.reasons):
        return res
    st = _stats(xs)
    fail = False
    for k, lim in conv.items():
        actual = st[k]
        ok = actual >= lim if k in ("min", "mean_min") else actual <= lim
        res.checks.append({"rule": k, "limit": float(lim), "actual": float(actual), "pass": ok})
        fail = fail or not ok
    computed = FAIL if fail else PASS
    if not limits_approved:
        res.reasons.append(LIMITS_NOT_APPROVED)
    if fail:
        res.verdict = INDETERMINATE if not limits_approved else FAIL
    elif res.reasons:
        res.verdict = INDETERMINATE
    else:
        res.verdict = PASS
    if res.verdict == INDETERMINATE:
        res.provisional = computed
    return res


def missing_item(metric: str, required: bool = True) -> ItemResult:
    return ItemResult(metric, INDETERMINATE, required=required, reasons=[MISSING_REQUIRED_CHANNEL])


def combine(items: Iterable[ItemResult]) -> dict[str, Any]:
    """종합 판정. 필수 항목만 결합하고, INFO 는 관찰로 분리한다."""
    items = list(items)
    req = [i for i in items if i.required and i.verdict != INFO]
    fails = [i.metric for i in req if i.verdict == FAIL]
    undet = [i.metric for i in req if i.verdict == INDETERMINATE]
    missing = [i.metric for i in req if MISSING_REQUIRED_CHANNEL in i.reasons]
    if fails:
        verdict = FAIL
    elif undet or not req:
        verdict = INDETERMINATE
    else:
        verdict = PASS
    return {"verdict": verdict, "failed": fails, "indeterminate": undet, "missing": missing,
            "info": [i.metric for i in items if i.verdict == INFO], "required_count": len(req)}


def first_reason(item: ItemResult) -> Optional[str]:
    return item.reasons[0] if item.reasons else None

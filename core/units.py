"""SI 차원 해석기 (마스터 PR 1 · T03).

원값 · 원단위 · 변환식을 모두 남기며 `Decimal` 정밀도로 정규화한다. 차원이 다르면 변환하지 않고
`UNIT_INCOMPATIBLE` 을 돌려준다(판정은 INDETERMINATE). 모르는 단위는 추측하지 않는다(`UNIT_UNKNOWN`).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Optional, Union

Number = Union[int, float, str, Decimal]

PREFIX: dict[str, Decimal] = {
    "p": Decimal("1e-12"), "n": Decimal("1e-9"), "u": Decimal("1e-6"), "µ": Decimal("1e-6"), "μ": Decimal("1e-6"),
    "m": Decimal("1e-3"), "": Decimal(1), "k": Decimal("1e3"), "M": Decimal("1e6"), "G": Decimal("1e9"),
}
# 기본 단위 → 차원. 접두사를 붙일 수 없는 단위(°C, %, dBm)는 따로 둔다.
BASE: dict[str, str] = {"V": "voltage", "A": "current", "W": "power", "Ohm": "resistance", "Hz": "frequency",
                        "s": "time", "F": "capacitance", "H": "inductance"}
FIXED: dict[str, tuple[str, Decimal]] = {
    "dB": ("gain_log", Decimal(1)), "nm": ("length", Decimal("1e-9")),
    "mW/cm²": ("irradiance", Decimal(10)), "J/cm²": ("fluence", Decimal(10000)),
    "degC": ("temperature", Decimal(1)), "%": ("ratio", Decimal(1)), "dBm": ("power_log", Decimal(1)),
}
ALIASES: dict[str, str] = {
    "Ω": "Ohm", "ohm": "Ohm", "ohms": "Ohm", "°C": "degC", "℃": "degC", "degc": "degC", "C°": "degC",
    "sec": "s", "secs": "s", "pct": "%", "percent": "%", "dbm": "dBm", "hz": "Hz",
}

UNIT_INCOMPATIBLE = "UNIT_INCOMPATIBLE"
UNIT_UNKNOWN = "UNIT_UNKNOWN"


@dataclass(frozen=True)
class Unit:
    raw: str
    symbol: str          # 정규화한 표기 (예: mV)
    dimension: str       # voltage, temperature …
    factor: Decimal      # 기본 단위로 바꾸는 배율


@dataclass(frozen=True)
class Quantity:
    value: Decimal       # 기본 단위 값
    unit: Unit
    raw_value: str
    formula: str         # 변환식 기록 (예: "3.3 mV × 1e-3 = 0.0033 V")


def _clean(text: str) -> str:
    t = (text or "").strip().strip("[]()").strip()
    return ALIASES.get(t, ALIASES.get(t.lower(), t))


def parse_unit(text: str) -> Optional[Unit]:
    """'mV', 'kΩ', '°C', 'MHz', 'ms' → Unit. 모르면 None (추측 금지)."""
    raw = (text or "").strip()
    t = _clean(raw)
    if t == "":
        return None
    if t in FIXED:
        dim, f = FIXED[t]
        return Unit(raw, t, dim, f)
    if t in BASE:
        return Unit(raw, t, BASE[t], Decimal(1))
    # 접두사 + 기본 단위 (예: mV, kOhm, µs). 'm' 은 접두사로만 쓰고 'ms' 는 밀리초다.
    for base in sorted(BASE, key=len, reverse=True):
        for alias, canon in [(base, base)] + [(a, c) for a, c in ALIASES.items() if c == base]:
            if t.endswith(alias) and len(t) > len(alias):
                pre = t[: -len(alias)]
                if pre in PREFIX:
                    return Unit(raw, ("u" if pre in ("µ", "μ") else pre) + canon, BASE[canon], PREFIX[pre])
    return None


def to_decimal(v: Number) -> Optional[Decimal]:
    if isinstance(v, Decimal):
        return v
    if v is None or isinstance(v, bool):
        return None
    try:
        d = Decimal(str(v).strip().replace(",", ""))
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


_QTY = re.compile(r"^\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s*([^\d\s].*)?$")


def parse_quantity(text: str, default_unit: str = "") -> Optional[Quantity]:
    """'3.3 mV' → Quantity(0.0033, V). 단위가 없으면 default_unit, 그것도 없으면 None."""
    m = _QTY.match(str(text or ""))
    if not m:
        return None
    u = parse_unit(m.group(2) or default_unit)
    if u is None:
        return None
    return quantity(m.group(1), u)


def quantity(value: Number, unit: Union[Unit, str]) -> Optional[Quantity]:
    u = unit if isinstance(unit, Unit) else parse_unit(unit)
    d = to_decimal(value)
    if u is None or d is None:
        return None
    base = d * u.factor
    base_sym = {"length": "m", "irradiance": "W/m²", "fluence": "J/m²"}.get(u.dimension) or next(
        (k for k, v in BASE.items() if v == u.dimension), u.symbol)
    return Quantity(base, u, str(value), f"{value} {u.symbol} × {u.factor} = {base.normalize()} {base_sym}")


def convert(value: Number, from_unit: str, to_unit: str) -> tuple[Optional[Decimal], str]:
    """값을 from_unit → to_unit 으로 바꾼다. (값, 사유). 사유는 '' · UNIT_INCOMPATIBLE · UNIT_UNKNOWN."""
    fu, tu = parse_unit(from_unit), parse_unit(to_unit)
    if fu is None or tu is None:
        return None, UNIT_UNKNOWN
    if fu.dimension != tu.dimension:
        return None, UNIT_INCOMPATIBLE
    d = to_decimal(value)
    if d is None:
        return None, UNIT_UNKNOWN
    return d * fu.factor / tu.factor, ""


def unit_in_header(header: str) -> str:
    """'voltage (mV)' · 'T[°C]' → 'mV' · '°C'. 없으면 ''."""
    m = re.search(r"[\[(]\s*([^\])]+?)\s*[\])]\s*$", str(header or ""))
    return m.group(1) if m else ""

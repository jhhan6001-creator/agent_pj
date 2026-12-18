"""등록형 물리 모델 레지스트리 (마스터 PR 1 · H03).

시뮬레이션 그림은 여기 등록된 모델로만 만든다. 과제 도메인과 모델 도메인이 맞지 않거나,
필수 입력이 하나라도 빠지면 그림을 만들지 않고 누락 입력 목록을 돌려준다.
기본 파라미터로 빈칸을 메우지 않는다(`demo_mode` 는 호출 측에서 명시적으로만 쓴다).

`figure_kind` 는 `calculated`(닫힌 식 계산) · `simulated`(회로 시뮬레이터 실행) · `measured`(실측)
가운데 하나이며, 모든 그림에 그대로 표기한다.
"""
from __future__ import annotations

import math
import shutil
from dataclasses import dataclass, field
from typing import Any, Iterable

from .units import convert, parse_unit

CALCULATED = "calculated"
SIMULATED = "simulated"
MEASURED = "measured"

GENERATED = "generated"
NOT_GENERATED = "not_generated"
TOOL_REQUIRED = "tool_required"

DOMAIN_MISMATCH = "DOMAIN_MISMATCH"
MISSING_INPUTS = "MISSING_INPUTS"
NO_REGISTERED_MODEL = "NO_REGISTERED_MODEL"
INPUT_UNIT_MISMATCH = "INPUT_UNIT_MISMATCH"
INPUT_OUT_OF_RANGE = "INPUT_OUT_OF_RANGE"

# 회로도 topology → 과제 도메인. custom_block 은 도메인을 단정하지 않는다.
TOPOLOGY_DOMAIN = {
    "gan_half_bridge": "rf",
    "class_e_rf": "rf",
    "sync_boost_power": "power",
    "closed_loop_control": "control",
    "thermal_rc_network": "thermal",
    "custom_block": "",
}


@dataclass(frozen=True)
class PhysicsModel:
    model_id: str
    title: str
    domains: frozenset[str]
    sim_kinds: tuple[str, ...]
    required: tuple[str, ...]
    units: dict[str, str] = field(default_factory=dict)
    figure_kind: str = CALCULATED
    tool: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"model_id": self.model_id, "title": self.title, "domains": sorted(self.domains),
                "sim_kinds": list(self.sim_kinds), "required": list(self.required),
                "units": dict(self.units), "figure_kind": self.figure_kind, "tool": self.tool}


MODEL_RF_GAN_HB_V1 = PhysicsModel(
    model_id="MODEL_RF_GAN_HB_V1",
    title="GaN 하프브리지 RF 증폭단 손실 · 효율 · 접합부 온도 (닫힌 식)",
    domains=frozenset({"rf"}),
    sim_kinds=("rf_power_amp",),
    required=("f_mhz", "vdd_v", "pout_w", "rload_ohm", "rds_mohm", "coss_pf", "deadtime_ns", "rth_cw", "qg_nc"),
    units={"f_mhz": "MHz", "vdd_v": "V", "pout_w": "W", "rload_ohm": "Ohm", "rds_mohm": "mOhm",
           "coss_pf": "pF", "deadtime_ns": "ns"},
)
MODEL_THERMAL_FOSTER_V1 = PhysicsModel(
    model_id="MODEL_THERMAL_FOSTER_V1",
    title="1단 Foster 열회로 계단 응답 T(t)=T_amb+P·R_th·(1−e^(−t/τ))",
    domains=frozenset({"thermal", "rf", "power", "control"}),
    sim_kinds=("thermal_transient",),
    required=("p_w", "rth_cw", "tau_s", "t_amb_c", "duration_s"),
    units={"p_w": "W", "tau_s": "s", "duration_s": "s"},
)
MODEL_RC_DEBOUNCE_V1 = PhysicsModel(
    model_id="MODEL_RC_DEBOUNCE_V1",
    title="RC 디바운스 입력 문턱 도달 시간 t=−RC·ln(1−V_IH/V_s)",
    domains=frozenset({"control", "power"}),
    sim_kinds=(),
    required=("r_ohm", "c_nf", "v_supply_v", "vih_v"),
    units={"r_ohm": "Ohm", "v_supply_v": "V", "vih_v": "V"},
)
MODEL_LOAD_CUTOFF_V1 = PhysicsModel(
    model_id="MODEL_LOAD_CUTOFF_V1",
    title="부하 차단 지연 합산 t=t_debounce+t_tick+t_driver_off",
    domains=frozenset({"control", "power"}),
    sim_kinds=(),
    required=("debounce_s", "fw_tick_s", "driver_off_s"),
    units={"debounce_s": "s", "fw_tick_s": "s", "driver_off_s": "s"},
)
MODEL_NGSPICE_TRAN_V1 = PhysicsModel(
    model_id="MODEL_NGSPICE_TRAN_V1",
    title="ngspice 과도 해석(.cir 넷리스트)",
    domains=frozenset({"rf", "power", "control", "thermal"}),
    sim_kinds=(),
    required=("netlist_path",),
    figure_kind=SIMULATED,
    tool="ngspice",
)

REGISTRY: dict[str, PhysicsModel] = {m.model_id: m for m in (
    MODEL_RF_GAN_HB_V1, MODEL_THERMAL_FOSTER_V1, MODEL_RC_DEBOUNCE_V1, MODEL_LOAD_CUTOFF_V1, MODEL_NGSPICE_TRAN_V1,
)}


def domain_of_topology(topology: str | None) -> str:
    return TOPOLOGY_DOMAIN.get(topology or "", "")


def model_for(sim_kind: str = "", model_id: str = "") -> PhysicsModel | None:
    if model_id:
        return REGISTRY.get(model_id)
    return next((m for m in REGISTRY.values() if sim_kind in m.sim_kinds), None)


def _normalize_inputs(model: PhysicsModel, params: Iterable[Any] | dict[str, Any]) -> tuple[dict[str, float], list[str]]:
    """`SimulationParamLLM` 목록 또는 dict 를 모델 기준 단위의 float dict 로 바꾼다."""
    reasons: list[str] = []
    out: dict[str, float] = {}
    if isinstance(params, dict):
        items = [(k, v, "", None, None) for k, v in params.items()]
    else:
        items = [(p.key, p.default_val, getattr(p, "unit", ""), getattr(p, "min_val", None), getattr(p, "max_val", None))
                 for p in params]
    for key, val, unit, lo, hi in items:
        if val is None or (isinstance(val, str) and not val.strip()):
            continue
        if key == "netlist_path":
            out[key] = val  # type: ignore[assignment]
            continue
        try:
            num = float(val)
        except (TypeError, ValueError):
            reasons.append(f"NON_NUMERIC_INPUT:{key}")
            continue
        if not math.isfinite(num):
            reasons.append(f"NON_NUMERIC_INPUT:{key}")
            continue
        if lo is not None and hi is not None and not (float(lo) <= num <= float(hi)):
            reasons.append(f"{INPUT_OUT_OF_RANGE}:{key}")
            continue
        want = model.units.get(key)
        if unit and want and parse_unit(unit) is not None and parse_unit(want) is not None:
            conv, why = convert(num, unit, want)
            if conv is None:
                reasons.append(f"{INPUT_UNIT_MISMATCH}:{key}:{unit}→{want}:{why}")
                continue
            num = float(conv)
        out[key] = num
    return out, reasons


def resolve(sim_kind: str, params: Iterable[Any] | dict[str, Any], domain: str = "", *, model_id: str = "") -> dict[str, Any]:
    """모델 선택 · 도메인 확인 · 필수 입력 확인. 실패하면 status=not_generated 와 이유를 돌려준다."""
    model = model_for(sim_kind, model_id)
    base: dict[str, Any] = {"sim_kind": sim_kind, "domain": domain, "model_id": model.model_id if model else "",
                            "figure_kind": model.figure_kind if model else "", "missing_inputs": [], "reasons": []}
    if model is None:
        return {**base, "status": NOT_GENERATED, "reasons": [f"{NO_REGISTERED_MODEL}:{sim_kind}"]}
    if domain and domain not in model.domains:
        return {**base, "status": NOT_GENERATED,
                "reasons": [f"{DOMAIN_MISMATCH}:{model.model_id} 는 {sorted(model.domains)} 전용, 과제 도메인={domain}"]}
    values, reasons = _normalize_inputs(model, params)
    missing = [k for k in model.required if k not in values]
    if missing or reasons:
        return {**base, "status": NOT_GENERATED, "missing_inputs": missing,
                "reasons": ([f"{MISSING_INPUTS}:{','.join(missing)}"] if missing else []) + reasons}
    if model.tool and shutil.which(model.tool) is None:
        return {**base, "status": TOOL_REQUIRED, "reasons": [f"TOOL_REQUIRED:{model.tool}"], "values": values}
    return {**base, "status": GENERATED, "values": values}


# ---------------------------------------------------------------- 닫힌 식 계산 모델

def thermal_foster_curve(v: dict[str, float], points: int = 121) -> dict[str, Any]:
    p, rth, tau, t_amb, dur = v["p_w"], v["rth_cw"], v["tau_s"], v["t_amb_c"], v["duration_s"]
    ts = [dur * i / (points - 1) for i in range(points)]
    temps = [t_amb + p * rth * (1.0 - math.exp(-t / tau)) for t in ts]
    return {"t_s": ts, "temp_c": temps, "kpi": {"t_steady_c": round(t_amb + p * rth, 2),
                                                 "t_end_c": round(temps[-1], 2), "tau_s": tau}}


def rc_debounce_time_s(v: dict[str, float]) -> float | None:
    """입력이 V_IH 에 도달하는 시간. V_IH ≥ V_s 이면 도달하지 않으므로 None."""
    if v["vih_v"] >= v["v_supply_v"] or v["vih_v"] <= 0:
        return None
    rc = v["r_ohm"] * v["c_nf"] * 1e-9
    return -rc * math.log(1.0 - v["vih_v"] / v["v_supply_v"])


def load_cutoff_time_s(v: dict[str, float]) -> float:
    return v["debounce_s"] + v["fw_tick_s"] + v["driver_off_s"]

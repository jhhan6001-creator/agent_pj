"""Bounded, closed schema for HW output. Model output never confers verified status."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, allow_inf_nan=False,
                              coerce_numbers_to_str=True, str_max_length=256)


class Source(Record):
    kind: str
    ref: str


class Module(Record):
    id: str
    name: str
    parent: str = ""
    function: str = ""


class Rating(Record):
    name: str
    value: float


class Part(Record):
    refdes: str
    module: str = ""
    block: str = ""
    symbol: str = ""
    footprint: str = ""
    value: str = ""
    unit: str = ""
    tolerance_pct: float | None = None
    mpn: str = ""
    manufacturer: str = ""
    height_mm: float | None = None
    sim_model: str = ""
    rating: list[Rating] = Field(default_factory=list, max_length=48)
    source_refs: list[Source] = Field(default_factory=list, max_length=32)
    epistemic_state: str = "unconfirmed"

    @model_validator(mode="before")
    @classmethod
    def ratings(cls, x):
        if isinstance(x, dict) and isinstance(x.get("rating"), dict):
            x = {**x, "rating": [{"name": k, "value": v} for k, v in x["rating"].items()]}
        return x


class Pin(Record):
    comp_id: str
    pin_no: str = ""
    name: str = ""
    elec_type: str = "UNKNOWN"
    voltage_domain: str = ""
    nc: bool = False


class Net(Record):
    net_id: str
    signal_id: str = ""
    kind: Literal["power", "signal", "ground"] = Field("signal", alias="class")
    pins: list[str] = Field(max_length=2500)
    asserted_level: str = "unknown"
    voltage_domain: str = ""
    nominal_v: float | None = None
    probe_tp: str = ""
    pull: str = ""
    epistemic_state: str = "unconfirmed"


class Stimulus(Record):
    name: str
    net: str
    type: Literal["pulse", "dc", "ac"]
    args: list[str] = Field(max_length=7)


class Probe(Record):
    name: str
    series_with: str


class Measure(Record):
    name: str
    func: Literal["AVG", "RMS", "MAX", "MIN", "PP", "INTEG"]
    of: str
    start: str = Field("", alias="from")
    to: str = ""
    unit: str
    min: float | None = None
    max: float | None = None
    requirement: str = ""


class Params(Record):
    tstep: str = ""
    tstop: str = ""
    source: str = ""
    start: str = ""
    stop: str = ""
    step: str = ""
    points: str = ""


class SimCase(Record):
    id: str
    kind: Literal["op", "dc", "ac", "tran"]
    params: Params = Field(default_factory=Params)
    stimulus: list[Stimulus] = Field(default_factory=list, max_length=64)
    probes: list[Probe] = Field(default_factory=list, max_length=64)
    measures: list[Measure] = Field(default_factory=list, max_length=64)


class Requirements(Record):
    independent_hw_cutoff: bool = False
    cutoff_source: str = "SIG-CHG-PRESENT"
    cutoff_target: str = "SIG-DRV-EN"
    domain: str = ""


class BoardSignal(Record):
    signal_id: str
    active_level: str


class Trigger(Record):
    signal_id: str
    trigger_edge: str


class CircuitIRLLM(Record):
    schema_id: Literal["rdax.topology/3"] = Field("rdax.topology/3", alias="schema")
    modules: list[Module] = Field(default_factory=list, max_length=250)
    components: list[Part] = Field(max_length=250)
    pins: list[Pin] = Field(max_length=2500)
    nets: list[Net] = Field(max_length=1000)
    sim_cases: list[SimCase] = Field(default_factory=list, max_length=5)
    requirements: Requirements = Field(default_factory=Requirements)
    fw_board_cfg: list[BoardSignal] = Field(default_factory=list, max_length=500)
    tests: list[Trigger] = Field(default_factory=list, max_length=500)
    needs: list[str] = Field(default_factory=list, max_length=250)

    @model_validator(mode="before")
    @classmethod
    def signals(cls, x):
        if isinstance(x, dict) and isinstance(x.get("fw_board_cfg"), dict):
            x = {**x, "fw_board_cfg": [dict(v, signal_id=k) for k, v in x["fw_board_cfg"].items()]}
        return x

    def canonical(self):
        if sum(len(n.pins) for n in self.nets) > 2500:
            raise ValueError("넷 연결 핀 수 상한 초과")
        d = self.model_dump(by_alias=True, exclude_none=True)
        for obj in d["components"] + d["nets"]:
            obj["epistemic_state"] = "unconfirmed"
        for c in d["components"]:
            c["rating"] = {r["name"]: r["value"] for r in c["rating"]}
        d["fw_board_cfg"] = {v["signal_id"]: {"active_level": v["active_level"]} for v in d["fw_board_cfg"]}
        return d

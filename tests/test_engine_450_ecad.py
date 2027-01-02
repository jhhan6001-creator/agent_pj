"""Synthetic ideal equivalents. No component performance or safety is certified here."""
import shutil
from zipfile import ZipFile

import httpx
import pytest

from core.circuit_erc import Topology
from core.ecad.compile_netlist import compile_netlist, same_nets
from core.ecad.compile_spice import compile_spice, read_measures, simulate
from core.ecad.model import CircuitIRLLM
from core.ecad.verify import build, complete, design_rules, sync_graph
from core.parts_lookup import PartsLookup


def example(mode="led"):
    # 50% PWM current, CV into equivalent charge load, PWM resistive heater.
    level, r, average = {"led":("4",100,.020), "charger":("4.2",21,.2), "heater":("5",5,.5)}[mode]
    dc = mode=="charger"
    return CircuitIRLLM.model_validate({
        "modules":[{"id":"M1","name":mode}],
        "components":[dict(refdes=ref, symbol="Device:R", module="M1", block=mode,
                           footprint="Resistor_SMD:R_0603_1608Metric",value=str(value),unit="Ohm",
                           epistemic_state="verified") for ref,value in (("R1",r),("R2",2000))],
        "pins":[dict(comp_id=ref,pin_no=pin,elec_type="PASSIVE") for ref in ("R1","R2") for pin in ("1","2")],
        "nets":[{"net_id":"VIN","class":"power","pins":["R1.1","R2.1"]},
                {"net_id":"GND","class":"ground","pins":["R1.2","R2.2"]}],
        "sim_cases":[{"id":"S1","kind":"tran","params":{"tstep":"1u","tstop":"2m"},
            "stimulus":[{"name":"V_IN","net":"VIN","type":"dc" if dc else "pulse",
                         "args":[level] if dc else ["0",level,"0","10n","10n","0.5m","1m"]}],
            "probes":[{"name":"AMM_OUT","series_with":"R1.2"}],
            "measures":[{"name":"i_avg","func":"AVG","of":"i(VAMM_OUT)","from":"1m","to":"2m","unit":"A",
                         "min":average*.98,"max":average*1.02}]}]}).canonical()


@pytest.mark.parametrize("mode",["led","charger","heater"])
def test_netlist(mode):
    ir = example(mode)
    assert ir["components"][0]["epistemic_state"]=="unconfirmed"
    t = Topology.from_dict(ir)
    assert not complete(t)
    assert same_nets(t,compile_netlist(t))
    assert not same_nets(t,compile_netlist(t).replace("VIN","VIN2"))
    assert "VAMM_OUT rdax_probe0 0 0" in compile_spice(t,t.sim_cases[0])
    if mode=="heater":
        assert any(x["severity"]=="blocker" for x in design_rules(t))


@pytest.mark.skipif(not shutil.which("ngspice"),reason="ngspice not installed")
@pytest.mark.parametrize("mode,expect",[("led",.02),("charger",.2),("heater",.5)])
def test_real_ngspice(mode, expect, tmp_path):
    t = Topology.from_dict(example(mode))
    result = simulate(t,t.sim_cases[0],shutil.which("ngspice"),tmp_path)
    assert result["status"]=="pass", result
    assert result["measures"][0]["value"]==pytest.approx(expect,rel=.02)
    assert (tmp_path/result["image"]).stat().st_size and (tmp_path/"sim_S1.csv").is_file()


@pytest.mark.parametrize("value",["i(VAMM_OUT)\n.control\nshell x","v(VIN) shell","system"])
def test_injected_measure(value):
    t = Topology.from_dict(example())
    case = t.sim_cases[0]
    case["measures"][0]["of"] = value
    with pytest.raises(ValueError):
        compile_spice(t,case)


def test_measure_bounds_and_missing():
    c = example()["sim_cases"][0]
    assert read_measures("i_avg = 2.0e-02 from=1m",c)[0]["verdict"]=="PASS"
    assert read_measures("i_avg = 0.1",c)[0]["verdict"]=="FAIL"
    assert read_measures("",c)[0]["verdict"]!="PASS"


def test_package_unmodeled_and_graph(tmp_path):
    ir = example()
    ir["components"][0].update(symbol="Device:Q_NMOS_GSD", sim_model="AO3400A")
    db = tmp_path/"local.db"
    out = tmp_path/"out"
    data = build(ir,out,PartsLookup(db))["ecad"]
    assert data["sim"][0]["status"]=="indeterminate"
    assert "필요한 모델" in data["sim"][0]["reason"]
    assert data["kicad"]["status"]=="skipped"
    assert data["images"] and (out/"schematic.png").is_file()
    with ZipFile(out/"board.zip") as z:
        assert {"board.net","board_bom.xlsx","board_bom.csv","verification.json"} <= set(z.namelist())
    sync_graph(db,"p","hw_v1",Topology.from_dict(ir),data["checks"])
    ir["components"][1]["value"] = "1200"
    sync_graph(db,"p","hw_v2",Topology.from_dict(ir),[])
    from core.design_ir import DesignIR
    from contextlib import closing
    with closing(DesignIR(db)) as graph:
        assert graph.get_node("p","ecad:SimCase:hw_v1:S1")["status"]=="stale"
        assert graph.get_node("p","ecad:SimCase:hw_v2:S1")["status"]!="stale"


def test_mouser_cache_exact(tmp_path):
    calls=[]
    def handler(request):
        calls.append(True)
        return httpx.Response(200,json={"SearchResults":{"Parts":[
            {"ManufacturerPartNumber":"XYZ2","Manufacturer":"A"},
            {"ManufacturerPartNumber":"XYZ","Manufacturer":"B","LifecycleStatus":"Active","Availability":"30"}]}})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        p = PartsLookup(tmp_path/"db","mouser",{"api_key":"test"},http=client)
        assert p.lookup("xyz")["manufacturer"]=="B"
        assert p.lookup("XYZ")["exists"] and len(calls)==2  # 4.25.0: Mouser 응답은 저장하지 않는다
        assert not p.lookup("XY")["exists"]


def test_old_prompt_and_pin_state(monkeypatch):
    from agents.prompts import agent_system_prompt
    assert "circuit_ir" in agent_system_prompt("hw_eng")
    monkeypatch.setenv("RDAX_ECAD","off")
    assert "circuit_ir" not in agent_system_prompt("hw_eng")
    assert "schematic_spec" in agent_system_prompt("hw_eng")
    ir = example()
    ir["nets"][0]["pins"].pop()
    assert {"UNWIRED","NET"} <= {f["code"] for f in complete(Topology.from_dict(ir))}


def test_heater_mcu_only_path_is_blocker(tmp_path):
    from .test_core_pr3_erc_toolchain_hex import _req07_topology
    for independent in [False,True]:
        t = _req07_topology(independent)
        ir = CircuitIRLLM.model_validate({
            "components":list(t.components.values()),
            "pins":[p for p in t.pins if p["comp_id"] in t.components],
            "nets":[{**n,"pins":[".".join(p) for p in n["pins"]]} for n in t.nets.values()],
            "requirements":{"independent_hw_cutoff":True,"domain":"thermal"},
        }).canonical()
        d = build(ir,tmp_path/str(independent),PartsLookup(tmp_path/"db"))
        assert d["V2a"] is independent
        assert d["ecad"]["cutoff"]["status"]==("independent" if independent else "mcu_only")
        if not independent:
            assert any(f["severity"]=="blocker" and "CUTOFF" in f["code"]
                       for row in d["ecad"]["checks"] for f in row["findings"])


from .test_connect import accounts  # noqa: E402, F401


def test_ecad_artifact_acl_and_pc_tracking(accounts,monkeypatch):
    from .test_v092 import KIM_H
    from core.schemas import Artifact
    from core.tool_roundtrip import resolve_output
    from core.ecad.verify import add_ecad
    monkeypatch.setenv("RDAX_TOOL_ROUNDTRIP","on")
    client,engine=accounts
    pid="ecad-test"
    engine.bb.get_project(pid)
    aid=engine.bb.new_artifact_id(pid,"hw",1)
    base=engine.bb.artifacts_dir(pid)
    art=Artifact(project_id=pid,artifact_id=aid,artifact_type="hw",author_model="mock:hw",
                 author={"id":"hw","name":"HW","role":"hw"},summary={"headline":"HW","key_findings":[]},
                 content_path=str(base/(aid+".md")))
    _,files=add_ecad(art,CircuitIRLLM.model_validate(example()),engine.settings)
    assert files and art.verification["V1"]
    sch=base/"ecad"/aid/"board.kicad_sch"
    if not sch.is_file():
        sch.write_text("(kicad_sch)")
        art.verification["ecad"]["files"].append(sch.name)
    engine.bb.save_artifact(art,content="test")
    endpoint=f"/api/projects/{pid}"
    url=endpoint+f"/ecad/{aid}/board.zip"
    assert client.get(url,headers=KIM_H).status_code==200
    assert client.get(f"/static/workspace/{pid}/artifacts/ecad/{aid}/schematic.png",headers=KIM_H).status_code==404
    listing=client.get(endpoint+"/artifacts",headers=KIM_H).json()
    file=next(f for f in listing["files"] if f["kind"]=="kicad_sch")
    assert resolve_output(engine.settings,pid,file["pc_file_id"])==sch
    engine.ops.set_artifact_meta(aid,visibility="lead_only")
    assert client.get(url,headers=KIM_H).status_code==403
    listing=client.get(endpoint+"/artifacts",headers=KIM_H).json()
    assert not any(f["kind"]=="kicad_sch" for f in listing["files"])

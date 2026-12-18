"""마스터 PR 1 · 오류 차단 & 판정기 회귀 시험 (H01~H03, T01~T04).

모든 입력은 합성 데이터다. 실제 사내 회로 · 시험 원본은 쓰지 않는다.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from openpyxl import load_workbook

from core.config import Settings
from core.engineering_studio import (
    LAB_SHEET,
    META_SHEET,
    _default_lab_spec,
    _normalize_schematic_spec,
    build_lab_setup_xlsx,
    render_schematic_svg,
    render_simulation_plots_png,
    sugiyama_layout,
)
from core.lab_judge import FAIL, INDETERMINATE, INFO, PASS, ItemResult, combine, judge_item
from core.materials import measurements
from core.physics_models import (
    GENERATED,
    NOT_GENERATED,
    TOOL_REQUIRED,
    load_cutoff_time_s,
    rc_debounce_time_s,
    resolve,
)
from core.schemas import LabMetricRowLLM, LabSetupSpecLLM, SchematicSpecLLM, SimulationParamLLM, SimulationSpecLLM
from core.units import UNIT_INCOMPATIBLE, convert, parse_unit, unit_in_header
from mcp_servers.lab_data_server import (
    LabDataService,
    _match_spec,
    analyze_cutoff_events,
    minmax_envelope,
    resolve_channel,
)


def _spec(n: int, edges: list[tuple[str, str]], topology: str = "closed_loop_control") -> SchematicSpecLLM:
    return SchematicSpecLLM(
        title="합성 충전 제어", topology=topology,
        nodes=[dict(node_id=f"N{i}", kind="block", label=f"N{i}") for i in range(n)],
        connections=[dict(from_id=a, to_id=b) for a, b in edges],
    )


# ------------------------------------------------------------------ H01 · H02 회로도

def test_h01_empty_circuit_has_no_fake_parts(tmp_path: Path) -> None:
    spec = _spec(0, [])
    nodes, edges, probes = _normalize_schematic_spec(spec)
    assert (nodes, edges, probes) == ([], [], [])
    res = render_schematic_svg(spec, tmp_path / "s.svg", tmp_path / "s.png")
    svg = Path(res["svg_path"]).read_text(encoding="utf-8")
    assert res["structure_status"] == "incomplete"
    assert res["needs"] and res["node_count"] == 0 and res["edge_count"] == 0
    for fake in ("STM32G474", "EPC2051", "LMG1210", "TPS61088", "ZVS Switching", "42.0", "Kelvin"):
        assert fake not in svg
    assert "근거 부족" in svg


def test_h01_demo_mode_isolates_old_defaults() -> None:
    nodes, edges, _ = _normalize_schematic_spec(_spec(0, [], topology="gan_half_bridge"), demo_mode=True)
    assert any(n.part_number for n in nodes) and edges


def test_h02_twelve_nodes_one_edge_preserved(tmp_path: Path) -> None:
    spec = _spec(12, [("N10", "N11")])
    nodes, edges, probes = _normalize_schematic_spec(spec)
    assert [n.node_id for n in nodes] == [f"N{i}" for i in range(12)]
    assert [(e.from_id, e.to_id) for e in edges] == [("N10", "N11")]
    assert probes == []
    res = render_schematic_svg(spec, tmp_path / "s.svg")
    assert res["node_count"] == 12 and res["edge_count"] == 1
    assert len(res["sheets"]) == 1 and res["off_sheet_connectors"] == []
    assert res["structure_status"] == "partial"
    svg = Path(res["svg_path"]).read_text(encoding="utf-8")
    assert svg.count("marker-end=") == 1  # 합성 체인 배선 0건
    for i in range(12):
        assert f">N{i}<" in svg


def test_h02_more_than_twelve_nodes_split_with_off_sheet_connectors(tmp_path: Path) -> None:
    edges = [(f"N{i}", f"N{i + 1}") for i in range(19)] + [("N19", "N0")]
    res = render_schematic_svg(_spec(20, edges), tmp_path / "s.svg", tmp_path / "s.png")
    assert res["node_count"] == 20 and res["edge_count"] == 20
    assert len(res["sheets"]) == 2
    assert sum(len(s["node_ids"]) for s in res["sheets"]) == 20
    for sh in res["sheets"]:
        assert len(sh["node_ids"]) <= 12 and Path(sh["svg_path"]).exists()
    cross = {(c["from_id"], c["to_id"]) for c in res["off_sheet_connectors"]}
    assert cross == {("N11", "N12"), ("N19", "N0")}
    s1 = Path(res["sheets"][0]["svg_path"]).read_text(encoding="utf-8")
    s2 = Path(res["sheets"][1]["svg_path"]).read_text(encoding="utf-8")
    assert "→ Sheet 2" in s1 and "← Sheet 1" in s2  # 양방향 표기


def test_h02_dangling_edges_reported_not_dropped(tmp_path: Path) -> None:
    res = render_schematic_svg(_spec(3, [("N0", "N1"), ("N1", "N9")]), tmp_path / "s.svg")
    assert res["dangling_edges"] == [{"from_id": "N1", "to_id": "N9", "signal_label": ""}]
    assert any("N1→N9" in n for n in res["needs"])


def test_sugiyama_layers_and_feedback() -> None:
    lay = sugiyama_layout(["a", "b", "c", "d"], [("a", "b"), ("b", "c"), ("c", "a"), ("a", "d")])
    assert lay["a"][0] == 0 and lay["b"][0] == 1 and lay["c"][0] == 2 and lay["d"][0] == 1


# ------------------------------------------------------------------ H03 물리 모델

_RF = {"f_mhz": 1.0, "vdd_v": 24.0, "pout_w": 15.0, "rload_ohm": 50.0, "rds_mohm": 15.0, "coss_pf": 120.0,
       "deadtime_ns": 12.0, "rth_cw": 9.0, "qg_nc": 1.7}


def test_h03_charging_control_gets_no_rf_waveform(tmp_path: Path) -> None:
    spec = SimulationSpecLLM(title="충전 제어", sim_kind="rf_power_amp")
    res = render_simulation_plots_png(spec, tmp_path / "p.png", domain="control")
    assert res["status"] == NOT_GENERATED and res["png_path"] == "" and res["kpi"] == {}
    assert any(r.startswith("DOMAIN_MISMATCH") for r in res["reasons"])
    assert not (tmp_path / "p.png").exists()


def test_h03_missing_parameters_listed_no_defaults(tmp_path: Path) -> None:
    spec = SimulationSpecLLM(title="RF", sim_kind="rf_power_amp")
    res = render_simulation_plots_png(spec, tmp_path / "p.png", domain="rf")
    assert res["status"] == NOT_GENERATED
    assert set(res["missing_inputs"]) == set(_RF)


def test_h03_unregistered_kind_not_generated() -> None:
    assert resolve("pid_closed_loop", {}, "control")["status"] == NOT_GENERATED


def test_h03_rf_generated_with_figure_kind(tmp_path: Path) -> None:
    params = [SimulationParamLLM(key=k, label=k, min_val=0, max_val=1e4, default_val=v) for k, v in _RF.items()]
    res = render_simulation_plots_png(SimulationSpecLLM(title="RF", parameters=params), tmp_path / "p.png", domain="rf")
    assert res["status"] == GENERATED and res["figure_kind"] == "calculated"
    assert res["model_id"] == "MODEL_RF_GAN_HB_V1" and Path(res["png_path"]).exists()


def test_h03_unit_conversion_and_mismatch() -> None:
    p = [SimulationParamLLM(key=k, label=k, min_val=0, max_val=1e6, default_val=v) for k, v in _RF.items() if k != "f_mhz"]
    ok = resolve("rf_power_amp", p + [SimulationParamLLM(key="f_mhz", label="f", unit="kHz", min_val=0, max_val=1e4,
                                                          default_val=500)], "rf")
    assert ok["status"] == GENERATED and ok["values"]["f_mhz"] == pytest.approx(0.5)
    bad = resolve("rf_power_amp", p + [SimulationParamLLM(key="f_mhz", label="f", unit="V", min_val=0, max_val=10,
                                                           default_val=1)], "rf")
    assert bad["status"] == NOT_GENERATED and any("INPUT_UNIT_MISMATCH" in r for r in bad["reasons"])


def test_h03_thermal_and_closed_form_models(tmp_path: Path) -> None:
    params = [SimulationParamLLM(key=k, label=k, min_val=0, max_val=1e4, default_val=v)
              for k, v in {"p_w": 2.0, "rth_cw": 10.0, "tau_s": 30.0, "t_amb_c": 25.0, "duration_s": 150.0}.items()]
    res = render_simulation_plots_png(SimulationSpecLLM(title="열", sim_kind="thermal_transient", parameters=params),
                                      tmp_path / "t.png", domain="control")
    assert res["status"] == GENERATED and res["kpi"]["t_steady_c"] == 45.0
    t = rc_debounce_time_s({"r_ohm": 10_000, "c_nf": 100, "v_supply_v": 3.3, "vih_v": 2.0})
    assert t == pytest.approx(9.3e-4, rel=0.01)
    assert rc_debounce_time_s({"r_ohm": 1, "c_nf": 1, "v_supply_v": 3.3, "vih_v": 3.3}) is None
    assert load_cutoff_time_s({"debounce_s": 1e-3, "fw_tick_s": 1e-3, "driver_off_s": 2e-6}) == pytest.approx(2.002e-3)
    spice = resolve("", {"netlist_path": "x.cir"}, "control", model_id="MODEL_NGSPICE_TRAN_V1")
    assert spice["status"] in (TOOL_REQUIRED, GENERATED)


# ------------------------------------------------------------------ T01 시험표 메타 복원

def _filled_xlsx(tmp_path: Path, values, *, approved: bool) -> Path:
    x = tmp_path / "lab.xlsx"
    build_lab_setup_xlsx(_default_lab_spec(), x, limits_approved=approved)
    wb = load_workbook(x)
    for col, v in zip("GHI", values):
        wb[LAB_SHEET][f"{col}7"] = v
    wb.save(x)
    wb.close()
    return x


def test_t01_restores_cells_and_repeats_unapproved_is_indeterminate(tmp_path: Path) -> None:
    got = measurements(_filled_xlsx(tmp_path, [2, 3, 4], approved=False))
    item = got["시스템 전력 변환 효율 (%)"]
    assert item["values"] == ["2", "3", "4"]
    assert item["cells"] == [f"{LAB_SHEET}!G7", f"{LAB_SHEET}!H7", f"{LAB_SHEET}!I7"]
    assert item["verdict"] == INDETERMINATE and item["provisional"] == FAIL


def test_t01_meta_sheet_hidden_and_protected(tmp_path: Path) -> None:
    x = _filled_xlsx(tmp_path, [], approved=True)
    wb = load_workbook(x)
    ws = wb[META_SHEET]
    assert ws.sheet_state == "hidden" and ws.protection.sheet
    meta = json.loads(ws["B1"].value)
    assert meta["rows"][0]["repeat_cols"] == ["G", "H", "I"] and meta["limits_approved"] is True
    wb.close()


def test_t01_approved_limits_judged_by_server(tmp_path: Path) -> None:
    got = measurements(_filled_xlsx(tmp_path, [90, 91, 92], approved=True))
    assert got["시스템 전력 변환 효율 (%)"]["verdict"] == PASS


def test_t01_limit_tamper_and_formula_input(tmp_path: Path) -> None:
    x = _filled_xlsx(tmp_path, [90, "=100", 92], approved=True)
    wb = load_workbook(x)
    wb[LAB_SHEET]["E7"] = 10  # 하한을 몰래 낮춤
    wb.save(x)
    wb.close()
    item = measurements(x)["시스템 전력 변환 효율 (%)"]
    assert item["verdict"] == INDETERMINATE
    assert "LIMIT_CHANGED" in item["reasons"] and "FORMULA_IN_INPUT" in item["reasons"]


def test_t01_k_formula_uses_individual_samples(tmp_path: Path) -> None:
    x = tmp_path / "f.xlsx"
    build_lab_setup_xlsx(_default_lab_spec(), x)
    ws = load_workbook(x)[LAB_SHEET]
    k = ws["K7"].value
    assert "MIN(G7:I7)" in k and "COUNT(G7:I7)<3" in k
    assert "COUNT(G7:I" in ws["H4"].value


def test_t01_no_demo_rows_without_spec(tmp_path: Path) -> None:
    x = tmp_path / "e.xlsx"
    res = build_lab_setup_xlsx(LabSetupSpecLLM(title="t", objective="o"), x)
    assert res["measurement_count"] == 0 and res["equipment_count"] == 0
    wb = load_workbook(x)
    assert "43" not in json.dumps([c.value for row in wb["1_실험환경_셋팅"].iter_rows() for c in row], default=str)


# ------------------------------------------------------------------ T02 · T03 판정기

def _service(tmp_path: Path) -> LabDataService:
    return LabDataService(Settings(workspace_dir=tmp_path, data_dir=tmp_path / "data", mock_llm=True))


def test_t02_missing_required_channel_never_pass(tmp_path: Path) -> None:
    f = tmp_path / "c.csv"
    f.write_text("time,test_A\n0,2\n1,3\n2,4\n", encoding="utf-8")
    rep = _service(tmp_path).generate_test_report_from_csv(
        "p", str(f), "synthetic", target_spec={"test_A": {"max": 5}, "critical_B": {"max": 10}}, register=False)
    assert rep["verdict"] == INDETERMINATE and "critical_B" in rep["missing_required"]


def test_t02_missing_plus_violation_is_fail() -> None:
    items = [judge_item("a", [9], {"max": 5}), ItemResult("b", INDETERMINATE, reasons=["MISSING_REQUIRED_CHANNEL"])]
    assert combine(items)["verdict"] == FAIL


def test_kleene_combination() -> None:
    assert combine([judge_item("a", [1], {"max": 5})])["verdict"] == PASS
    assert combine([])["verdict"] == INDETERMINATE
    assert combine([judge_item("a", [1], {})])["verdict"] == INDETERMINATE  # 필수 항목 0건
    assert judge_item("a", [1], {}).verdict == INFO


def test_t03_individual_sample_violation_is_fail() -> None:
    r = judge_item("v", [2, 3, 7], {"max": 5})
    assert r.verdict == FAIL  # 평균 4 이지만 개별 7 위반


def test_t03_unit_dimension_mismatch_is_indeterminate() -> None:
    r = judge_item("t", [30, 31, 32], {"max": 42, "unit": "°C"}, sample_unit="V")
    assert r.verdict == INDETERMINATE and any(UNIT_INCOMPATIBLE in x for x in r.reasons)
    ok = judge_item("v", [3200, 3300, 3400], {"max": 3.5, "unit": "V"}, sample_unit="mV")
    assert ok.verdict == PASS
    assert convert(1, "°C", "V")[0] is None and parse_unit("furlong") is None
    assert unit_in_header("V_OUT (mV)") == "mV"


def test_t03_strict_channel_mapping() -> None:
    cols = ["time", "V_IN_MAX", "V_OUT"]
    assert resolve_channel("V_IN", cols, None) is None  # 부분 문자열 매칭 금지
    assert resolve_channel("v_out", cols, None) == "V_OUT"
    assert resolve_channel("V_IN", cols, {"V_IN": ["V_IN_MAX"]}) == "V_IN_MAX"
    spec = _match_spec(cols, {"V_IN": {"max": 5}}, None)
    assert "V_IN_MAX" not in spec


# ------------------------------------------------------------------ T04 동기 파형

def _edges_case(with_c: bool):
    ts = [i * 1e-4 for i in range(100)]
    a = [0.0 if i < 20 else 3.3 for i in range(100)]
    b = [3.3 if i < 25 else 0.0 for i in range(100)]
    c = [12.0 if i < 30 else 0.0 for i in range(100)] if with_c else None
    return ts, {"tp_a": a, "tp_b": b, "tp_c": c}


def test_t04_fw_log_only_without_tp_c() -> None:
    ts, ch = _edges_case(False)
    r = analyze_cutoff_events(ts, ch, vih=2.0, vil=0.8)
    assert r["fw_logic_verified"] is True
    assert r["output_cutoff_verified"] == INDETERMINATE
    assert "MISSING_REQUIRED_CHANNEL:TP-C" in r["reasons"]


def test_t04_tp_c_present_measures_cutoff() -> None:
    ts, ch = _edges_case(True)
    r = analyze_cutoff_events(ts, ch, vih=2.0, vil=0.8)
    assert r["output_cutoff_verified"] is True
    assert r["dt_cutoff_s"] == pytest.approx(10 * 1e-4)


def test_t04_minmax_envelope_keeps_spike() -> None:
    xs = [float(i) for i in range(100_000)]
    ys = [0.0] * 100_000
    ys[54_321] = 99.0
    ox, oy = minmax_envelope(xs, ys, 500)
    assert len(ox) <= 1000 and max(oy) == 99.0 and ox == sorted(ox)

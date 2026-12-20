import importlib.util
import shutil
import pytest
from core.circuit_erc import Topology
from core.ecad.compile_kicad import compile_kicad

@pytest.mark.skipif(not shutil.which("kicad-cli") or not importlib.util.find_spec("skidl"), reason="KiCad/SKiDL needed")
def test_kicad_netlist_and_erc(tmp_path):
    from tests.test_engine_450_ecad import example
    ir = example()
    result = compile_kicad(Topology.from_dict(ir),ir,shutil.which("kicad-cli"),tmp_path)
    if result["status"]=="skipped":
        pytest.skip(result["reason"])
    assert result.get("roundtrip"), result
    assert (tmp_path/"erc.json").is_file()
    assert (tmp_path/result["image"]).is_file()
    from core.tool_roundtrip import compare
    data = (tmp_path/"board.kicad_sch").read_bytes()
    changed = data.replace(b'"Value" "100"', b'"Value" "150"')
    diff = compare(".kicad_sch",data,changed)
    assert diff["connectivity"]=="compared"
    assert diff["candidates"]==[{"node":"R1","before":"100","after":"150","state":"unconfirmed"}]


@pytest.mark.skipif(not shutil.which("kicad-cli"), reason="KiCad needed")
def test_board_drc_and_geometry(tmp_path):
    from core.tool_roundtrip import compare
    data = b"""(kicad_pcb
 (version 20240108) (generator "pcbnew") (general (thickness 1.6)) (paper "A4")
 (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (44 "Edge.Cuts" user))
 (setup (pad_to_mask_clearance 0)) (net 0 "")
 (gr_rect (start 50 40) (end 60 60) (stroke (width 0.05) (type default)) (fill none) (layer "Edge.Cuts"))
)"""
    from core.ecad.runner import run
    major = int(run([shutil.which("kicad-cli"), "version"],tmp_path).strip().splitlines()[-1].split(".")[0])
    if major < 9:
        pytest.skip("GLB export requires KiCad 9+")
    result = compare(".kicad_pcb",data,data,tmp_path)
    assert result["pcb_drc"] and result["geometry_check"]=="board_only"
    assert set(result["exports"])=={"step","glb"}
    assert result["interference"]=="not_run"


@pytest.mark.parametrize("node", [b'(sheet (property "Sheetfile" "../outside"))', b'(image (data "raw"))',
                                  b'(model "C:/test.step")', b'(property "Value" "${SECRET}")'])
def test_excludes_external_references(node,monkeypatch):
    from core.tool_roundtrip import compare
    from core.ecad import roundtrip
    monkeypatch.setattr(roundtrip, "run", lambda *a,**kw: pytest.fail("must not start native tool"))
    data = b"(kicad_sch " + node + b")"
    result = compare(".kicad_sch",data,data)
    assert result["connectivity"]=="not_run" and result["candidates"]==[]

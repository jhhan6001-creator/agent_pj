"""Synthetic dimensions only. RDAX_CAD_VENV enables real OpenCascade integration tests."""
import json
import os

import pytest
from pydantic import ValidationError

from core.mech_cad import build_mcad, missing
from core.schemas import MechSpecLLM
from core.toolchain_manager import ToolchainManager


def sample():
    return dict(form="handheld_shell", envelope_mm=[60, 25, 120], process="fdm", material_id="pla_4043d",
                wall_mm=1.6, parting="front_back", overhang_deg=40,
                pcb=dict(source="ir", outline_mm=[50, 20], pos_mm=[0, 0, 30], thickness_mm=1.6,
                         parts=[dict(refdes="SW1", pos_mm=[0, 0, 32], height_mm=2.4, footprint_mm=[3, 3])]),
                battery=dict(kind="pouch", dims_mm=[35, 10, 39], bay_mm=[37, 12, 41], pos_mm=[0, 0, -25]),
                buttons=[dict(id="power", switch_refdes="SW1", diameter_mm=3, axis="z", pos_mm=[0, 0, 60],
                              actuator_mm=[0, 0, 33.2])])


def test_missing_environment_and_inputs(tmp_path):
    tools = ToolchainManager(tmp_path, env={}, which=lambda _: None)
    result = build_mcad(MechSpecLLM(**sample()), tmp_path / "out", tools)
    assert len(result["checks"]) == 7 and {r["status"] for r in result["checks"]} == {"skipped"}
    assert "CAD 환경" in result["needs"][0]
    assert missing(MechSpecLLM(**{**sample(), "wall_mm": None})) == ["wall_mm"]
    with pytest.raises(ValidationError):
        MechSpecLLM(**sample(), code="import os")
    with pytest.raises(ValidationError):
        MechSpecLLM(**{**sample(), "wall_mm": float("inf")})


@pytest.mark.skipif(not os.getenv("RDAX_CAD_VENV"), reason="CAD virtual environment not configured")
@pytest.mark.parametrize("scenario", ["reference", "interference", "thin", "unknown", "round", "patch"])
def test_real_worker(tmp_path, scenario):
    raw = sample()
    if scenario == "interference":
        raw["battery"]["bay_mm"][0] = 33
    if scenario == "thin":
        raw["wall_mm"] = 0.8
    if scenario == "unknown":
        raw["pcb"]["parts"][0]["height_mm"] = None
    if scenario in ("round", "patch"):
        raw.update(form="cylindrical_handpiece" if scenario == "round" else "wearable_patch",
                   pcb=None, battery=None, buttons=[], envelope_mm=[42, 42, 80])
    out = tmp_path / "out"
    result = build_mcad(MechSpecLLM(**raw), out, ToolchainManager(tmp_path))
    assert "assembly.step" in result["files"], result
    assert (out / "assembly.step").read_bytes().startswith(b"ISO-10303-21")
    assert (out / "assembly.glb").read_bytes()[:4] == b"glTF"
    assert (out / "top.stl").stat().st_size > 100 and (out / "bottom.stl").stat().st_size > 100
    assert json.loads((out / "report.json").read_text(encoding="utf-8")) == result
    by_id = {r["id"]: r for r in result["checks"]}
    assert len(by_id) == 7
    if scenario == "interference":
        assert by_id["M3"]["findings"][0]["severity"] == "blocker"
        assert by_id["M3"]["metrics"]["collisions_mm"]
    elif scenario == "thin":
        assert by_id["M4"]["findings"][0]["severity"] == "major"
    elif scenario == "unknown":
        assert by_id["M3"]["status"] == "indeterminate"
    else:
        assert all(r["status"] == "pass" for r in by_id.values()), by_id


def test_server_authorization(settings):
    from fastapi.testclient import TestClient
    from core.api_server import create_app
    from core.schemas import Artifact, Actor, SummaryCard
    from .conftest import make_engine
    from .test_connect import KIM, KIM_H

    settings.require_cf_access = True
    e = make_engine(settings)
    e.ops.upsert_user(KIM, role="member")
    pid = "p_mech"
    e.bb.get_project(pid, "model")
    aid = e.bb.new_artifact_id(pid, "me", 1)
    a = Artifact(artifact_id=aid, project_id=pid, artifact_type="me", author_model="mock",
                 author=Actor(id="a", name="ME", role="me"), summary=SummaryCard(headline="test", key_findings=[]),
                 content_path=str(e.bb.artifacts_dir(pid) / (aid+".md")),
                 verification={"mcad": {"files": ["assembly.glb", "report.json"]}})
    e.bb.save_artifact(a, content="demo")
    d = settings.workspace_dir / pid / "mcad" / aid
    d.mkdir(parents=True)
    (d / "assembly.glb").write_bytes(b"glTF")
    (d / "report.json").write_bytes(b"{}")
    with TestClient(create_app(e)) as c:
        url = f"/api/projects/{pid}/artifacts"
        items = c.get(url, headers=KIM_H).json()["files"]
        glb = next(item["url"] for item in items if item["kind"] == "glb")
        assert c.get(glb, headers=KIM_H).content == b"glTF"
        assert c.get(f"/static/workspace/{pid}/mcad/{aid}/report.json", headers=KIM_H).status_code == 404
        e.ops.set_artifact_meta(aid, visibility="lead_only")
        assert not c.get(url, headers=KIM_H).json()["files"]
        assert c.get(glb, headers=KIM_H).status_code == 403


def test_ir_heights():
    from core.mech_cad import apply_ir
    s = MechSpecLLM(**sample())
    apply_ir(s, {"components": [{"refdes":"SW1", "height_mm":None}, {"refdes":"Q1","height_mm":2.0}]})
    assert [p.height_mm for p in s.pcb.parts] == [None, 2.0]

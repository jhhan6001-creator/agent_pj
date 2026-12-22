"""Platform 4.20.0: 판본 비교 (읽기 전용). 회로 · 근거 자료는 모두 합성 값이다."""
from __future__ import annotations

import copy
import json

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.circuit_erc import Topology, layout_sheets, render_svg
from core.revision_review import compare, draft_positions, kicad_positions
from core.schemas import Actor, Artifact, SummaryCard

from .conftest import make_engine
from .test_engine_450_ecad import example

TUNNEL = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7"}
LEAD, KIM = "lead@example.com", "kim@example.com"
H = {e: {**TUNNEL, "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, KIM)}
PID = "p_tooth"

SCH = """(kicad_sch (version 20230121) (paper "A4")
 (lib_symbols (symbol "Device:R" (property "Reference" "R" (at 0 0 0))))
 (symbol (lib_id "Device:R") (at 50.8 60.96 0) (unit 1) (property "Reference" "R1" (at 58.8 60.96 0)))
 (symbol (lib_name "R_1") (lib_id "Device:R") (at 152.4 101.6 90) (property "Reference" "J2" (at 160.4 101.6 0)))
 (sheet_instances (path "/" (page "1"))))"""
SVG = '<svg width="297.0022mm" height="210.0072mm" viewBox="0.0000 0.0000 297.0022 210.0072"></svg>'  # kicad-cli 7.0.11 출력과 같은 머리


def hw(version: int, ir: dict | None, svg: str = "", status: str = "verified", metrics=None) -> Artifact:
    eng = {"ir": ir, "bom": [], "images": ["topology.svg"], "files": ["topology.svg"]} if ir else None
    return Artifact(artifact_id=f"art_{PID}_hw_v{version}", project_id=PID, artifact_type="hw", version=version,
                    author=Actor(id="hw_eng", name="회로", role="ai_agent"), author_model="mock:mock", status=status,
                    summary=SummaryCard(headline=f"합성 회로 v{version}", key_findings=[], key_metrics=metrics or {}), content_path="",
                    verification={"ecad": eng} if eng else {})


def two_boards():
    old = example()
    new = copy.deepcopy(old)
    new["components"][0]["value"] = "150"
    new["components"].append({**new["components"][1], "refdes": "R10", "value": "330"})
    new["pins"] += [{"comp_id": "R10", "pin_no": n, "elec_type": "PASSIVE"} for n in ("1", "2")]
    new["nets"][0]["pins"].append("R10.1")
    new["nets"][1]["pins"].append("R10.2")
    return old, new


EMPTY = {"images": [], "positions": {}}


def test_only_real_part_changes_are_listed_in_natural_order():
    old, new = two_boards()
    r = compare(hw(1, old), hw(2, new), [], [], EMPTY, EMPTY)
    assert [(c["no"], c["title"], c["change"]) for c in r["changes"]] == [(1, "R1", "changed"), (2, "R10", "added")]
    assert r["changes"][0]["headline"] == "값 100 Ohm → 150 Ohm"
    assert compare(hw(1, old), hw(2, old), [], [], EMPTY, EMPTY)["changes"] == []


def test_missing_parts_on_one_side_is_not_reported_as_all_new():
    r = compare(hw(1, None), hw(2, example()), [], [], EMPTY, EMPTY)
    assert r["changes"] == [] and r["comparable"]["parts"] is False and r["drawing"] is None


def test_key_changes_when_content_changes_so_old_read_mark_does_not_stick():
    old, new = two_boards()
    k1 = compare(hw(1, old), hw(2, new), [], [], EMPTY, EMPTY)["changes"][0]["key"]
    new["components"][0]["value"] = "220"
    assert compare(hw(1, old), hw(2, new), [], [], EMPTY, EMPTY)["changes"][0]["key"] != k1


def test_kicad_positions_come_from_the_schematic_or_not_at_all():
    p = kicad_positions(SCH, SVG)
    assert set(p) == {"R1", "J2"} and p["R1"] == pytest.approx((50.8 / 297.0022, 60.96 / 210.0072))
    assert kicad_positions(SCH.replace('"A4"', '"A3"'), SVG) == {}  # 용지와 그림 크기가 다르면 찍지 않는다
    assert kicad_positions(SCH.replace("(sheet_instances", "(sheet (at 10 10) (size 5 5)) (sheet_instances"), SVG) == {}
    twice = SCH.replace('"J2"', '"R1"')
    assert "R1" not in kicad_positions(twice, SVG)  # 여러 조각이면 한 곳을 고르지 않는다


def test_draft_positions_match_the_drawn_boxes():
    topo = Topology.from_dict(example())
    layout = layout_sheets(topo)
    svg = render_svg(layout["sheets"][0], topo, layout["off_sheet_connectors"])
    p = draft_positions(svg)
    assert set(p) == {"R1", "R2"} and all(0 <= v <= 1 for box in p.values() for v in box)


def claim(value, **k):
    return {"text": f"정격 전류는 {value} mA다", "param": "I_F", "value": value, "unit": "mA", "condition": "25C", "column": "typ",
            "source_doc": "vault:d1", "source_page": 3, "page": 3, "sha": "s", "bbox": [1, 2, 3, 4], "quote": "", "status": "match", **k}


def test_claims_carry_verified_location_and_hidden_ones_are_counted():
    a, b = hw(1, None), hw(2, None)
    r = compare(a, b, [claim("15")], [claim("20", bbox=None)], EMPTY, EMPTY)
    c = r["changes"][0]
    assert c["title"] == "I_F" and c["before_evidence"]["located"] is True
    assert c["after_evidence"]["located"] is False and c["after_evidence"]["page"] == 3  # 위치가 없으면 문서와 쪽만
    r = compare(a, b, [claim("15")], [{"text": "가려진 근거", "page": 3}, claim("15")], EMPTY, EMPTY)
    assert r["changes"] == [] and r["hidden_claims"] == 1


@pytest.fixture
def client(settings):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="한팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(KIM, display_name="김민수", role="member", discipline="hw")
    engine.bb.get_project(PID, "[합성] 음파 칫솔 시제품")
    old, new = two_boards()
    for v, ir in ((1, old), (2, new)):
        art = hw(v, ir)
        art.content_path = str(settings.workspace_dir / PID / "artifacts" / f"hw_v{v}.md")
        engine.bb.save_artifact(art, "합성 본문")
        folder = settings.workspace_dir / PID / "artifacts" / "ecad" / art.artifact_id
        folder.mkdir(parents=True, exist_ok=True)
        topo = Topology.from_dict(ir)
        layout = layout_sheets(topo)
        (folder / "topology.svg").write_text(render_svg(layout["sheets"][0], topo, layout["off_sheet_connectors"]), encoding="utf-8")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def url(v=2):
    return f"/api/projects/{PID}/artifacts/art_{PID}_hw_v{v}/changes"


def test_compare_api_reads_are_personal_and_do_not_touch_the_artifact(client):
    before = json.dumps([a.model_dump(mode="json") for a in client.engine.bb.list_artifacts(PID)], sort_keys=True)
    r = client.get(url(), headers=H[KIM]).json()
    assert r["base"]["version"] == 1 and [c["title"] for c in r["changes"]] == ["R1", "R10"]
    assert r["changes"][0]["before_pos"]["image"] == "topology.svg" and r["changes"][1]["before_pos"] is None
    key = r["changes"][0]["key"]
    m = client.put(f"{url()}/{key}/read", json={"base": r["base"]["artifact_id"]}, headers=H[KIM])
    assert m.json() == {"read_keys": [key]}
    assert client.get(url(), headers=H[KIM]).json()["read_keys"] == [key]
    assert client.get(url(), headers=H[LEAD]).json()["read_keys"] == []
    assert client.put(f"{url()}/{key}/read", json={"read": False}, headers=H[KIM]).json() == {"read_keys": []}
    assert client.put(f"{url()}/{'0' * 24}/read", json={}, headers=H[KIM]).status_code == 409
    assert json.dumps([a.model_dump(mode="json") for a in client.engine.bb.list_artifacts(PID)], sort_keys=True) == before
    first = client.get(url(1), headers=H[KIM]).json()
    assert first["base"] is None and first["changes"] == []


def test_lead_only_version_is_neither_shown_nor_offered(client):
    v1, v2 = (f"art_{PID}_hw_v{v}" for v in (1, 2))
    client.engine.ops.set_artifact_meta(v1, visibility="lead_only")
    r = client.get(url(), headers=H[KIM]).json()
    assert r["bases"] == [] and r["changes"] == []
    assert client.get(url(), params={"base": v1}, headers=H[KIM]).status_code == 404
    assert client.get(url(), headers=H[LEAD]).json()["base"]["version"] == 1
    client.engine.ops.set_artifact_meta(v2, visibility="lead_only")
    assert client.get(url(), headers=H[KIM]).status_code == 403

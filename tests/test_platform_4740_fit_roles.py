"""Platform 4.74.0: 도면 역할 지정 · PCB 정렬 · 오류 위치 고정 (FIT-01, ADR 075, 계획안 07장).

도면은 모두 합성이다. 기판 60 × 40 mm, 체결 홀 4개, 오른쪽 가장자리에 J2 몸체 8 mm 가 3 mm 튀어나온다.
하우징 수납부는 사방 0.40 mm 여유, 벽에 폭 10 mm 개구. 계획안 07장 4절 표의 값(−0.2 → 1.0 mm)을 그대로 재현한다.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from core import board_roles
from core.api_server import create_app
from core.board_fit import FAIL, NA, PASS, UNDET, Rules, check, opening_check, to_mm
from core.dxf2d import parse

from .conftest import make_engine
from .test_platform_4220_design_box import HOLES, SYM, circle, dxf, line, lwpoly, rect

TUNNEL = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7"}
LEAD, KIM, PARK = "lead@example.com", "kim@example.com", "park@example.com"
H = {e: {**TUNNEL, "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, KIM, PARK)}
PID = "p_fit"
OFF = (100.0, 50.0)
RULES = {"min_edge_clearance_mm": 0.05, "hole_offset_max_mm": 0.1, "assembly_tol_mm": 0.15, "housing_tol_mm": 0.15,
         "opening_min_margin_mm": 0.5, "source": "합성 기준"}
PCB_ROLES = {"Edge": "outline", "Holes": "mount", "J2": "connector"}
MECH_ROLES = {"Cavity": "cavity", "Wall": "ignore", "Boss": "mount", "Opening": "opening"}


def pcb_dxf(j2_y=20.0, holes=HOLES, extra=()):
    ents = rect(0, 0, 60, 40, "Edge") + sum((circle(h, 1.6, "Holes") for h in holes), [])
    ents += rect(55, j2_y - 4, 63, j2_y + 4, "J2")
    return dxf(4, ents + list(extra))


def housing_dxf(open_y=20.0, holes=HOLES, keepout=None):
    ox, oy = OFF
    ents = lwpoly([(ox - 0.4, oy - 0.4), (ox + 60.4, oy - 0.4), (ox + 60.4, oy + 40.4), (ox - 0.4, oy + 40.4)], "Cavity")
    ents += lwpoly([(ox - 3, oy - 3), (ox + 63, oy - 3), (ox + 63, oy + 43), (ox - 3, oy + 43)], "Wall")
    ents += sum((circle((x + ox, y + oy), 1.25, "Boss") for x, y in holes), [])
    ents += rect(ox + 60.4, oy + open_y - 5, ox + 63, oy + open_y + 5, "Opening")
    if keepout:
        x0, y0, x1, y1 = keepout
        ents += rect(ox + x0, oy + y0, ox + x1, oy + y1, "KeepOut")
    return dxf(4, ents)


def run(pcb, mech, rules=RULES, roles=None, chosen=None):
    return check(to_mm(parse(pcb), 1.0), to_mm(parse(mech), 1.0), Rules.from_dict(rules), chosen, roles)


def by_kind(res, kind):
    return [i for i in res["items"] if i["kind"] == kind]


# ---------------------------------------------------------------- 역할 추정
def test_proposals_use_geometry_first_and_names_only_for_parts_openings_keepouts():
    p = {r["layer"]: r for r in board_roles.propose(parse(pcb_dxf()), "pcb")}
    assert (p["Edge"]["proposed"], p["Edge"]["basis"]) == ("outline", "geometry")
    assert (p["Holes"]["proposed"], p["Holes"]["basis"]) == ("mount", "geometry")
    assert (p["J2"]["proposed"], p["J2"]["basis"]) == ("connector", "name") and "검사에 쓰지 않습니다" in p["J2"]["note"]
    m = {r["layer"]: r for r in board_roles.propose(parse(housing_dxf(keepout=(10, 10, 20, 20))), "mech")}
    assert m["Cavity"]["proposed"] == "cavity" and m["Boss"]["proposed"] == "mount"
    assert m["Opening"]["proposed"] == "opening" and m["KeepOut"]["proposed"] == "keepout" and m["Opening"]["basis"] == "name"


def test_name_and_shape_that_disagree_are_flagged_for_a_person():
    text = dxf(4, rect(0, 0, 60, 40, "Holes") + circle((3, 3), 1.6, "Drill"))
    p = {r["layer"]: r for r in board_roles.propose(parse(text), "pcb")}
    assert p["Holes"]["conflict"] and p["Holes"]["proposed"] == "outline" and "정해 주세요" in p["Holes"]["note"]


def test_clean_refuses_unknown_layers_roles_and_two_outlines():
    layers = ["Edge", "Holes", "J2"]
    assert board_roles.clean({"Edge": "outline", "J2": ""}, "pcb", layers) == {"Edge": "outline"}
    for bad in ({"Nope": "outline"}, {"Edge": "opening"}, {"Edge": "outline", "J2": "outline"}, ["Edge"]):
        with pytest.raises(ValueError):
            board_roles.clean(bad, "pcb", layers)


# ---------------------------------------------------------------- 역할이 판정을 바꾼다
def test_unconfirmed_roles_keep_the_old_result_and_do_not_measure_the_opening():
    res = run(pcb_dxf(), housing_dxf())
    assert not by_kind(res, "opening") and res["verdict"] == PASS
    assert [i["status"] for i in by_kind(res, "hole")] == [PASS] * 4


def test_panel_frame_needs_roles_to_find_the_real_board():
    frame = rect(-10, -10, 80, 60, "Panel")
    text = pcb_dxf(extra=frame)
    wrong = run(text, housing_dxf())
    assert by_kind(wrong, "outline")[0]["status"] == UNDET and wrong["verdict"] == UNDET  # 패널 틀을 기판으로 봐 수납부를 못 찾음
    right = run(text, housing_dxf(), roles={"pcb": {"Edge": "outline", "Panel": "ignore"}})
    assert by_kind(right, "outline")[0]["status"] == PASS and right["verdict"] == PASS


def test_a_role_that_does_not_fit_the_shape_holds_the_verdict():
    res = run(pcb_dxf(), housing_dxf(), roles={"pcb": {"Holes": "outline"}})
    item = next(i for i in res["items"] if i["key"] == "roles:PCB:Holes")
    assert item["status"] == UNDET and "닫힌 윤곽이 없습니다" in item["detail"] and res["verdict"] != PASS


# ---------------------------------------------------------------- 개구 (계획안 07장 4절)
def test_j2_moved_by_1_2_mm_fails_and_the_moved_opening_passes_with_the_plan_numbers():
    roles = {"pcb": PCB_ROLES, "mech": MECH_ROLES}
    before = by_kind(run(pcb_dxf(j2_y=21.2), housing_dxf(open_y=20.0), roles=roles), "opening")[0]
    assert before["status"] == FAIL and before["value_mm"] == pytest.approx(-0.2) and before["offset_mm"] == pytest.approx(1.2)
    assert (before["opening_width_mm"], before["part_width_mm"], before["axis"]) == (pytest.approx(10), pytest.approx(8), "y")
    assert "0.2 mm 겹칩니다" in before["detail"]
    after = by_kind(run(pcb_dxf(j2_y=21.2), housing_dxf(open_y=21.2), roles=roles), "opening")[0]
    assert after["status"] == PASS and after["value_mm"] == pytest.approx(1.0) and after["worst_mm"] == pytest.approx(0.7)
    assert after["margin_mm"] == pytest.approx(0.2)


def test_opening_without_a_rule_reports_the_value_only_and_rotated_shapes_are_left_to_3d():
    roles = {"pcb": PCB_ROLES, "mech": MECH_ROLES}
    it = by_kind(run(pcb_dxf(), housing_dxf(), rules={**RULES, "opening_min_margin_mm": None}, roles=roles), "opening")[0]
    assert it["status"] == UNDET and it["value_mm"] == pytest.approx(1.0) and "기준이 등록되지 않았습니다" in it["detail"]
    diamond = parse(dxf(4, lwpoly([(0, 5), (5, 0), (10, 5), (5, 10)])))
    square = parse(dxf(4, rect(0, 0, 12, 20)))
    assert opening_check(diamond.loops[0], square.loops[0], Rules())["status"] == UNDET


def test_a_part_with_no_opening_role_is_held_not_passed():
    it = by_kind(run(pcb_dxf(), housing_dxf(), roles={"pcb": PCB_ROLES}), "opening")[0]
    assert it["status"] == UNDET and "개구 역할" in it["detail"]


def test_keepout_overlap_fails_and_a_clear_keepout_is_measured():
    roles = {"pcb": PCB_ROLES, "mech": {**MECH_ROLES, "KeepOut": "keepout"}}
    hit = by_kind(run(pcb_dxf(), housing_dxf(keepout=(20, 10, 30, 20)), roles=roles), "keepout")[0]
    assert hit["status"] == FAIL and "겹칩니다" in hit["detail"]
    clear = by_kind(run(pcb_dxf(), housing_dxf(keepout=(10, 41, 20, 42)), roles=roles), "keepout")[0]
    assert clear["status"] == PASS and clear["value_mm"] == pytest.approx(1.0)


# ---------------------------------------------------------------- 정렬
def test_symmetric_holes_are_decided_by_the_part_that_meets_the_opening():
    roles = {"pcb": PCB_ROLES, "mech": MECH_ROLES}
    plain = run(pcb_dxf(j2_y=28, holes=SYM), housing_dxf(open_y=28, holes=SYM))
    assert plain["alignment"]["status"] == "ambiguous"
    res = run(pcb_dxf(j2_y=28, holes=SYM), housing_dxf(open_y=28, holes=SYM), roles=roles)
    al = res["alignment"]
    assert al["how"] == "holes+feature" and not al["mirror"] and al["rotation_deg"] == pytest.approx(0)
    assert sorted(c["feature_fit"] for c in al["candidates"]) == [0, 0, 0, 1]


def test_alignment_keeps_each_reference_hole_and_its_error():
    res = run(pcb_dxf(), housing_dxf(), roles={"pcb": PCB_ROLES, "mech": MECH_ROLES})
    al = res["alignment"]
    assert al["reference_holes"] == 4 and al["max_error_mm"] == pytest.approx(0, abs=1e-6)
    assert al["reference"][0]["pcb_mm"] == [3.0, 3.0] and al["reference"][0]["mech_mm"] == [103.0, 53.0]


# ---------------------------------------------------------------- 오류 위치 고정
def rotated_pcb():
    """같은 기판을 90° 돌려 그린 도면(원본 좌표계가 하우징과 다르다)."""
    rot = lambda p: (-p[1], p[0])  # noqa: E731
    ents = lwpoly([rot(p) for p in [(0, 0), (60, 0), (60, 40), (0, 40)]], "Edge")
    ents += sum((circle(rot(h), 1.6, "Holes") for h in HOLES), [])
    ents += lwpoly([rot(p) for p in [(55, 17.2), (63, 17.2), (63, 25.2), (55, 25.2)]], "J2")
    return dxf(4, ents)


def test_keys_and_source_points_are_the_same_every_run_and_lead_back_to_both_files():
    roles = {"pcb": PCB_ROLES, "mech": MECH_ROLES}
    a, b = run(rotated_pcb(), housing_dxf(), roles=roles), run(rotated_pcb(), housing_dxf(), roles=roles)
    assert [i["key"] for i in a["items"]] == [i["key"] for i in b["items"]]
    assert a["alignment"]["rotation_deg"] == pytest.approx(270)
    hole = next(i for i in a["items"] if i["kind"] == "hole" and i["title"].startswith("PCB 홀 4"))
    assert hole["key"] == "hole:-37.000,50.000"  # PCB 원본 좌표(돌려 그린 도면 그대로)
    assert hole["source"]["pcb_mm"] == pytest.approx([-37.0, 50.0]) and hole["source"]["mech_mm"] == pytest.approx([150.0, 87.0])
    op = by_kind(a, "opening")[0]
    assert op["status"] == FAIL and op["value_mm"] == pytest.approx(-0.2)
    # 좁은 쪽(+Y) J2 모서리와 개구 모서리. 가로 위치는 개구 안쪽 끝(벽 안쪽 면)
    assert op["source"]["pcb_mm"] == pytest.approx([-25.2, 60.4]) and op["source"]["mech_mm"] == pytest.approx([160.4, 75.0])


# ---------------------------------------------------------------- 설계함 주소
@pytest.fixture
def client(settings):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="한팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(KIM, display_name="김기구", role="member", discipline="me")
    engine.ops.upsert_user(PARK, display_name="박회로", role="member", discipline="hw")
    engine.bb.get_project(PID, "[합성] 정합 시험 보드")
    with TestClient(create_app(engine)) as c:
        yield c


def base(path=""):
    return f"/api/projects/{PID}/design-box{path}"


def upload(c, who, text, kind, name, revision=""):
    r = c.post(base("/files"), files={"file": (name, text.encode(), "application/dxf")},
               data={"kind": kind, "board": "시험 보드", "revision": revision}, headers=H[who])
    assert r.status_code == 200, r.text
    return r.json()


def setup_pair(c):
    mech = upload(c, KIM, housing_dxf(), "mech", "H01.dxf", "H01")["file"]
    made = upload(c, PARK, pcb_dxf(j2_y=21.2), "pcb", "B02.dxf", "B02")
    assert c.put(base("/rules"), json={"board": "시험 보드", **RULES}, headers=H[LEAD]).status_code == 200
    return made["file"], mech, made["pair"]["pair"]["id"]


def test_roles_are_proposed_then_set_by_a_person_and_change_the_result(client):
    pcb, mech, pair = setup_pair(client)
    d = client.get(base(f"/pairs/{pair}"), headers=H[KIM]).json()
    waiting = next(i for i in d["result"]["items"] if i["kind"] == "roles")
    assert waiting["status"] == NA and set(waiting["layers"]) == {"J2", "Opening"} and not d["pins"]
    r = client.get(base(f"/files/{pcb['id']}/roles"), headers=H[PARK]).json()
    assert r["confirmed"] == {} and r["open"] == ["J2"] and r["choices"]["connector"] == "삽입 부품 외형"
    assert client.put(base(f"/files/{pcb['id']}/roles"), json={"roles": {"Nope": "outline"}}, headers=H[PARK]).status_code == 400
    assert client.put(base(f"/files/{pcb['id']}/roles"), json={"roles": PCB_ROLES}, headers=H[PARK]).json()["set_by"] == PARK
    assert client.put(base(f"/files/{mech['id']}/roles"), json={"roles": MECH_ROLES}, headers=H[KIM]).json()["open"] == []
    d = client.get(base(f"/pairs/{pair}"), headers=H[KIM]).json()
    assert d["result"]["reused"] is False and d["result"]["verdict"] == FAIL
    assert by_kind(d["result"], "opening")[0]["source"]["pcb_file"] == pytest.approx([60.4, 25.2])
    assert d["result"]["roles"]["pcb"].startswith("Edge=기판 외곽")
    # 빈 표는 사람이 정한 역할을 지우고 추정으로 돌아간다
    assert client.put(base(f"/files/{pcb['id']}/roles"), json={"roles": {}}, headers=H[PARK]).json()["confirmed"] == {}


def test_two_people_reproduce_the_same_place_and_error(client):
    pcb, mech, pair = setup_pair(client)
    client.put(base(f"/files/{pcb['id']}/roles"), json={"roles": PCB_ROLES}, headers=H[PARK])
    client.put(base(f"/files/{mech['id']}/roles"), json={"roles": MECH_ROLES}, headers=H[KIM])
    key = by_kind(client.get(base(f"/pairs/{pair}"), headers=H[PARK]).json()["result"], "opening")[0]["key"]
    body = {"item_key": key, "note": "J2 개구 겹침", "request_id": "pin-1"}
    pins = client.post(base(f"/pairs/{pair}/pins"), json=body, headers=H[PARK]).json()["pins"]
    again = client.post(base(f"/pairs/{pair}/pins"), json=body, headers=H[PARK]).json()["pins"]
    assert len(pins) == len(again) == 1
    pin = pins[0]
    assert pin["snapshot"]["value_mm"] == pytest.approx(-0.2) and pin["now"] == "same" and not pin["reproduced"]
    assert pin["conditions"]["roles"]["pcb"] == dict(sorted(PCB_ROLES.items()))
    got = client.post(base(f"/pairs/{pair}/pins/{pin['id']}/check"), headers=H[KIM]).json()["pins"][0]
    assert got["reproduced"] and got["reproduced_by"] == [PARK, KIM]
    assert got["checks"][0]["same"] and got["checks"][0]["value_mm"] == pytest.approx(-0.2)
    assert got["checks"][0]["at"] == pin["snapshot"]["at"]
    # 기준을 바꿔도 고정한 조건으로는 같은 값이 나온다. 지금 결과와는 조건이 다르다고 알린다
    client.put(base("/rules"), json={"board": "시험 보드", **RULES, "opening_min_margin_mm": 0.1}, headers=H[LEAD])
    later = client.post(base(f"/pairs/{pair}/pins/{pin['id']}/check"), headers=H[LEAD]).json()["pins"][0]
    assert later["same_conditions"] is False and later["reproduced_by"] == [PARK, KIM, LEAD]
    assert client.post(base(f"/pairs/{pair}/pins/nope/check"), headers=H[KIM]).status_code == 404
    assert client.post(base(f"/pairs/{pair}/pins"), json={"item_key": "hole:9,9"}, headers=H[KIM]).status_code == 400


def test_changed_rule_version_is_not_counted_as_a_reproduction(client, monkeypatch):
    pcb, mech, pair = setup_pair(client)
    key = next(i for i in client.get(base(f"/pairs/{pair}"), headers=H[PARK]).json()["result"]["items"] if i["kind"] == "hole")["key"]
    pin = client.post(base(f"/pairs/{pair}/pins"), json={"item_key": key}, headers=H[PARK]).json()["pins"][0]
    monkeypatch.setattr("core.board_fit.RULE_VERSION", "board-fit-next")
    got = client.post(base(f"/pairs/{pair}/pins/{pin['id']}/check"), headers=H[KIM]).json()["pins"][0]
    assert not got["reproduced"] and "규칙 판이 바뀌어" in got["checks"][0]["detail"]


def test_shared_view_keeps_the_pinned_place(client):
    _, _, pair = setup_pair(client)
    r = client.post(base("/views"), json={"pair_id": pair, "state": {"item_key": "outline", "pin_id": "dpn_x", "secret": 1}}, headers=H[KIM]).json()
    v = client.get(f"/api/design-box/views/{r['token']}", headers=H[PARK]).json()
    assert v["state"] == {"item_key": "outline", "pin_id": "dpn_x"}


# ---------------------------------------------------------------- 화면 연결
def test_design_box_screen_is_wired_to_roles_and_pins():
    from .screen_code import read
    box, client = read("components/DesignBox.tsx"), read("api/client.ts")
    for call in ("designRoles", "setDesignRoles", "pinDesignItem", "checkDesignPin"):
        assert f"{call}:" in client
    assert "<LayerRoles" in box and "<PinList" in box and "item_key: it?.key" in box and '"opening_min_margin_mm", "개구 최소 여유"' in box
    assert "재현 확인" in read("components/design/PinList.tsx") and "확인 필요" in read("components/design/LayerRoles.tsx")
    bench = read("lib/bench.ts")
    assert 'it.kind === "opening" || it.kind === "keepout"' in bench and "export function sourceText" in bench

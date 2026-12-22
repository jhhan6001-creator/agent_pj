"""Platform 4.22.0: 설계함 · 평면 정합 · 공유 보기 (계획안 5 · 6장, 인수 시험 A08 · A12 · A13 · A14 일부).

도면은 모두 합성이다. 기판 60 × 40 mm, 체결 홀 4개(비대칭), 하우징 수납부는 사방 0.40 mm 여유.
"""
from __future__ import annotations

import math

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.board_fit import FAIL, PASS, UNDET, Rules, align, board_features, check, clearance_verdict, to_mm, worst_case_gap
from core.design_box import sniff, step_summary
from core.dxf2d import Arc, DxfError, Seg, parse, prim_distance

from .conftest import make_engine

TUNNEL = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7"}
LEAD, KIM, PARK = "lead@example.com", "kim@example.com", "park@example.com"
H = {e: {**TUNNEL, "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, KIM, PARK)}
PID = "p_mask"
HOLES = [(3, 3), (57, 3), (3, 37), (50, 37)]  # 오른쪽 위 홀만 안쪽 → 앞뒤가 구분된다
SYM = [(3, 3), (57, 3), (3, 37), (57, 37)]
RULES = {"min_edge_clearance_mm": 0.2, "hole_offset_max_mm": 0.1, "assembly_tol_mm": 0.15, "housing_tol_mm": 0.10,
         "source": "합성 기준"}


# ---------------------------------------------------------------- 합성 DXF
def dxf(units, ents):
    head = ["0", "SECTION", "2", "HEADER", "9", "$INSUNITS", "70", str(units), "0", "ENDSEC"] if units is not None else []
    return "\n".join(head + ["0", "SECTION", "2", "ENTITIES"] + ents + ["0", "ENDSEC", "0", "EOF"]) + "\n"


def line(a, b, layer="0"):
    return ["0", "LINE", "8", layer, "10", str(a[0]), "20", str(a[1]), "11", str(b[0]), "21", str(b[1])]


def circle(c, r, layer="0", extra=()):
    return ["0", "CIRCLE", "8", layer, *extra, "10", str(c[0]), "20", str(c[1]), "40", str(r)]


def rect(x0, y0, x1, y1, layer="0"):
    return line((x0, y0), (x1, y0), layer) + line((x1, y0), (x1, y1), layer) + line((x1, y1), (x0, y1), layer) + line((x0, y1), (x0, y0), layer)


def lwpoly(pts, layer="0", closed=True, bulges=None):
    e = ["0", "LWPOLYLINE", "8", layer, "90", str(len(pts)), "70", "1" if closed else "0"]
    for n, (x, y) in enumerate(pts):
        e += ["10", str(x), "20", str(y)]
        if bulges and bulges[n]:
            e += ["42", str(bulges[n])]
    return e


def pcb_dxf(holes=HOLES, units=4, scale=1.0, open_gap=False, mirror=False):
    s = scale
    fx = (lambda x: -x) if mirror else (lambda x: x)
    pts = [(fx(0), 0), (fx(60 * s), 0), (fx(60 * s), 40 * s), (fx(0), 40 * s)]
    outline = sum((line(pts[i], pts[(i + 1) % 4], "Edge") for i in range(4)), [])
    if open_gap:
        outline = line(pts[0], pts[1], "Edge") + line(pts[1], pts[2], "Edge") + line(pts[2], pts[3], "Edge") + line(pts[3], (fx(0), 0.5 * s), "Edge")
    return dxf(units, outline + sum((circle((fx(x * s), y * s), 1.6 * s, "Holes") for x, y in holes), []))


def housing_dxf(holes=HOLES, gap=0.4, off=(100.0, 50.0), units=4):
    ox, oy = off
    cav = lwpoly([(-gap + ox, -gap + oy), (60 + gap + ox, -gap + oy), (60 + gap + ox, 40 + gap + oy), (-gap + ox, 40 + gap + oy)], "Cavity")
    wall = lwpoly([(-3 + ox, -3 + oy), (63 + ox, -3 + oy), (63 + ox, 43 + oy), (-3 + ox, 43 + oy)], "Wall")
    return dxf(units, cav + wall + sum((circle((x + ox, y + oy), 1.25, "Boss") for x, y in holes), []))


def run(pcb_text, housing_text, rules=RULES, chosen=None, pcb_mm=1.0):
    return check(to_mm(parse(pcb_text), pcb_mm), to_mm(parse(housing_text), 1.0), Rules.from_dict(rules), chosen)


def item(res, kind, n=0):
    return [i for i in res["items"] if i["kind"] == kind][n]


# ---------------------------------------------------------------- 도면 읽기
def test_lines_chain_into_one_closed_outline_and_units_come_from_the_header():
    dw = parse(pcb_dxf())
    assert dw.units_label == "mm" and dw.mm_per_unit == 1.0
    assert len(dw.loops) == 1 and len(dw.circles) == 4 and not dw.open_chains
    assert abs(dw.loops[0].area()) == pytest.approx(2400.0)


def test_open_outline_is_reported_not_closed_and_blocks_the_verdict():
    dw = parse(pcb_dxf(open_gap=True))
    assert dw.loops == [] and len(dw.open_chains) == 1 and dw.open_chains[0]["gap"] == pytest.approx(0.5)
    r = run(pcb_dxf(open_gap=True), housing_dxf())
    assert r["verdict"] == UNDET and item(r, "source")["status"] == UNDET and item(r, "outline")["status"] == UNDET


def test_bulge_polyline_area_matches_a_slot_shape():
    # 길이 20, 폭 4 의 장공: 반원 두 개(볼록률 1) + 직선 두 개
    slot = dxf(4, lwpoly([(0, 0), (20, 0), (20, 4), (0, 4)], bulges=[0, 1, 0, 1]))
    lp = parse(slot).loops[0]
    assert abs(lp.area()) == pytest.approx(20 * 4 + math.pi * 2 * 2, rel=1e-9)


def test_unknown_units_are_not_guessed_and_binary_dxf_is_refused():
    assert parse(pcb_dxf(units=None)).mm_per_unit is None
    assert parse(pcb_dxf(units=0)).mm_per_unit is None
    with pytest.raises(DxfError):
        parse("AutoCAD Binary DXF\r\n\x1a\x00")
    with pytest.raises(DxfError):
        parse("0\nSECTION\n2\nHEADER\n0\nENDSEC\n0\nEOF\n")


def test_mirrored_extrusion_flips_x():
    dw = parse(dxf(4, circle((10, 5), 1, extra=("230", "-1"))))
    assert dw.circles[0].c == (-10.0, 5.0)


def test_unread_entities_are_counted_with_their_layer():
    dw = parse(dxf(4, rect(0, 0, 10, 10) + ["0", "SPLINE", "8", "Rib", "10", "0", "20", "0"]))
    assert dw.skipped == {"SPLINE": 1} and dw.skipped_layers["SPLINE"] == ["Rib"]


def test_distances_use_the_original_curves():
    arc = Arc((0.0, 0.0), 5.0, 0.0, math.pi)  # 위쪽 반원
    d, _, _ = prim_distance(Seg((-10, 7), (10, 7)), arc)
    assert d == pytest.approx(2.0)
    d, _, _ = prim_distance(Seg((-10, -1), (10, -1)), arc)  # 반원 아래 → 끝점까지
    assert d == pytest.approx(math.hypot(0, 1))
    d, _, _ = prim_distance(Arc((12.0, 0.0), 5.0, 0.0, 2 * math.pi), Arc((0.0, 0.0), 5.0, 0.0, 2 * math.pi))
    assert d == pytest.approx(2.0)
    assert prim_distance(Seg((0, 0), (10, 10)), Seg((0, 10), (10, 0)))[0] == 0.0


# ---------------------------------------------------------------- 정렬 · 판정
def test_A12_tolerance_stack_shortfall_is_reported_separately_from_nominal():
    assert worst_case_gap(0.40, [0.15, 0.10]) == pytest.approx(0.15)
    v = clearance_verdict(0.40, Rules.from_dict(RULES))
    assert v["status"] == FAIL and v["shortfall_mm"] == pytest.approx(0.05) and v["worst_mm"] == pytest.approx(0.15)
    r = run(pcb_dxf(), housing_dxf())
    o = item(r, "outline")
    assert o["status"] == FAIL and o["value_mm"] == pytest.approx(0.4) and o["shortfall_mm"] == pytest.approx(0.05)
    assert "공차 끝" in o["detail"]
    assert r["alignment"]["tx_mm"] == pytest.approx(100) and r["alignment"]["ty_mm"] == pytest.approx(50)
    assert all(i["status"] == PASS for i in r["items"] if i["kind"] == "hole")
    ok = run(pcb_dxf(), housing_dxf(gap=0.6))
    assert ok["verdict"] == PASS and ok["summary"].startswith("평면 5/5 적합")


def test_penetration_is_a_nominal_failure_even_without_rules():
    r = run(pcb_dxf(), housing_dxf(gap=-0.2), rules={})
    o = item(r, "outline")
    assert o["status"] == FAIL and "관통" in o["detail"]


def test_missing_rules_or_tolerances_keep_values_but_do_not_judge():
    r = run(pcb_dxf(), housing_dxf(), rules={})
    assert item(r, "outline")["status"] == UNDET and item(r, "outline")["value_mm"] == pytest.approx(0.4)
    assert item(r, "hole")["status"] == UNDET and r["verdict"] == UNDET
    r = run(pcb_dxf(), housing_dxf(), rules={"min_edge_clearance_mm": 0.2})
    assert item(r, "outline")["status"] == UNDET and "공차" in item(r, "outline")["detail"]


def test_boundary_value_is_undetermined():
    r = run(pcb_dxf(), housing_dxf(gap=0.45), rules={**RULES})
    assert item(r, "outline")["status"] == UNDET  # 0.45 − 0.25 = 0.20 → 기준과 같음


def test_moved_hole_is_found_without_bending_the_alignment():
    moved = [(3, 3), (57, 3), (3, 37), (50.6, 37)]
    r = run(pcb_dxf(holes=moved), housing_dxf(gap=0.6))
    holes = [i for i in r["items"] if i["kind"] == "hole"]
    assert [h["status"] for h in holes] == [PASS, PASS, PASS, FAIL]
    assert holes[3]["dx_mm"] == pytest.approx(0.6) and holes[3]["dy_mm"] == pytest.approx(0.0)
    assert r["alignment"]["residual_mm"] == pytest.approx(0.0, abs=1e-9) and r["alignment"]["reference_holes"] == 3


def test_A08_inch_drawing_is_scaled_only_by_its_header():
    r = check(to_mm(parse(pcb_dxf(units=1, scale=1 / 25.4)), 25.4), to_mm(parse(housing_dxf(gap=0.6)), 1.0), Rules.from_dict(RULES))
    assert r["verdict"] == PASS


def test_A08_reversed_board_is_aligned_with_mirror_when_holes_are_asymmetric():
    r = run(pcb_dxf(mirror=True), housing_dxf(gap=0.6))
    assert r["alignment"]["mirror"] is True and r["verdict"] == PASS


def test_A08_symmetric_holes_ask_for_direction_instead_of_guessing():
    off = (100.0, 50.0)
    r = run(pcb_dxf(holes=SYM), housing_dxf(holes=SYM, gap=0.6, off=off))
    assert r["verdict"] == UNDET and item(r, "alignment")["status"] == UNDET
    cands = r["alignment"]["candidates"]
    assert len(cands) >= 2 and not [i for i in r["items"] if i["kind"] in ("hole", "outline")]
    chosen = run(pcb_dxf(holes=SYM), housing_dxf(holes=SYM, gap=0.6, off=off), chosen=cands[0])
    assert chosen["alignment"]["how"] == "chosen" and chosen["verdict"] == PASS


def test_same_coordinates_are_kept_without_asking():
    r = run(pcb_dxf(holes=SYM), housing_dxf(holes=SYM, gap=0.6, off=(0.0, 0.0)))
    assert r["alignment"]["how"] == "identity" and r["verdict"] == PASS


def test_board_features_pick_the_largest_loop_as_outline():
    f = board_features(to_mm(parse(dxf(4, rect(0, 0, 60, 40) + rect(10, 10, 14, 12) + circle((5, 5), 1))), 1.0))
    assert abs(f.outline.area()) == pytest.approx(2400) and len(f.loops) == 1 and len(f.holes) == 1


def test_too_few_holes_cannot_align():
    assert align([], [])["status"] == "none"


def test_sniff_and_step_header():
    assert sniff(pcb_dxf().encode()) == "dxf" and sniff(b"PK\x03\x04") == "" and sniff(b"%PDF-1.7") == ""
    step = ("ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('x'),'2;1');\nFILE_NAME('H03.step','2026-12-22',('a'),('b'),'p','SolidWorks 2024','');\n"
            "FILE_SCHEMA(('AUTOMOTIVE_DESIGN'));\nENDSEC;\nDATA;\n#1=PRODUCT('TOP_COVER','TOP_COVER','',(#2));\n"
            "#3=( LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.) );\n#4=MANIFOLD_SOLID_BREP('',#5);\nENDSEC;\nEND-ISO-10303-21;\n")
    s = step_summary(step)
    assert s["units"] == "mm" and s["solids"] == 1 and s["products"] == ["TOP_COVER"] and s["schema"] == "AUTOMOTIVE_DESIGN"
    assert sniff(step.encode()) == "step"


# ---------------------------------------------------------------- API
@pytest.fixture
def client(settings):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="한팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(KIM, display_name="김기구", role="member", discipline="me")
    engine.ops.upsert_user(PARK, display_name="박회로", role="member", discipline="hw")
    engine.bb.get_project(PID, "[합성] LED 마스크 제어 보드")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def base(path=""):
    return f"/api/projects/{PID}/design-box{path}"


def upload(c, who, text, kind, name, board="제어 보드 B", revision=""):
    return c.post(base("/files"), files={"file": (name, text.encode(), "application/dxf")},
                  data={"kind": kind, "board": board, "revision": revision}, headers=H[who])


def test_upload_pairs_automatically_and_duplicate_returns_the_same_revision(client):
    r = upload(client, KIM, housing_dxf(), "mech", "H03.dxf", revision="H03")
    assert r.status_code == 200 and r.json()["pair"] is None
    r = upload(client, PARK, pcb_dxf(), "pcb", "B03.dxf", revision="B03").json()
    assert r["file"]["revision"] == "B03" and r["file"]["summary"]["size_mm"] == [60.0, 40.0]
    res = r["pair"]["result"]
    assert res["verdict"] == UNDET and res["alignment"]["tx_mm"] == pytest.approx(100)  # 기준 미등록 → 값만
    again = upload(client, PARK, pcb_dxf(), "pcb", "copy.dxf").json()
    assert again["file"]["duplicate"] is True and again["file"]["id"] == r["file"]["id"]
    assert len(client.get(base(), headers=H[KIM]).json()["files"]) == 2


def test_only_lead_sets_rules_and_result_is_reused_until_inputs_change(client):
    upload(client, KIM, housing_dxf(), "mech", "H03.dxf")
    pair = upload(client, PARK, pcb_dxf(), "pcb", "B03.dxf").json()["pair"]["pair"]
    assert client.put(base("/rules"), json={"board": "제어 보드 B", **RULES}, headers=H[KIM]).status_code == 403
    assert client.put(base("/rules"), json={"board": "제어 보드 B", "min_edge_clearance_mm": -1}, headers=H[LEAD]).status_code == 400
    assert client.put(base("/rules"), json={"board": "제어 보드 B", **RULES}, headers=H[LEAD]).json()["set_by"] == LEAD
    d = client.get(base(f"/pairs/{pair['id']}"), headers=H[KIM]).json()
    assert d["result"]["reused"] is False and d["pair"]["verdict"] == FAIL
    assert d["result"]["inputs"]["rules_set_by"] == LEAD
    assert client.get(base(f"/pairs/{pair['id']}"), headers=H[KIM]).json()["result"]["reused"] is True


def test_unitless_drawing_waits_for_a_person_to_pick_units(client):
    f = upload(client, KIM, housing_dxf(units=None), "mech", "H.dxf").json()["file"]
    assert f["units"] == "" and f["summary"]["size_if"]["inch"][0] == pytest.approx(66 * 25.4)
    pr = upload(client, PARK, pcb_dxf(), "pcb", "B.dxf").json()["pair"]
    assert pr["result"]["verdict"] == UNDET and "단위" in pr["result"]["items"][0]["detail"]
    assert client.put(base(f"/files/{f['id']}/units"), json={"units": "feet"}, headers=H[KIM]).status_code == 400
    f2 = client.put(base(f"/files/{f['id']}/units"), json={"units": "mm"}, headers=H[KIM]).json()["file"]
    assert f2["units"] == "mm" and f2["units_source"] == "person" and f2["units_set_by"] == KIM
    assert client.get(base(f"/pairs/{pr['pair']['id']}"), headers=H[KIM]).json()["result"]["alignment"]["status"] == "ok"
    pcb = next(x for x in client.get(base(), headers=H[KIM]).json()["files"] if x["kind"] == "pcb")
    assert client.put(base(f"/files/{pcb['id']}/units"), json={"units": "inch"}, headers=H[KIM]).status_code == 400  # 머리에 단위 있음


def test_symmetric_board_waits_for_direction_choice(client):
    upload(client, KIM, housing_dxf(holes=SYM, gap=0.6), "mech", "H.dxf")
    pr = upload(client, PARK, pcb_dxf(holes=SYM), "pcb", "B.dxf").json()["pair"]
    cands = pr["result"]["alignment"]["candidates"]
    assert pr["result"]["alignment"]["status"] == "ambiguous" and len(cands) >= 2
    d = client.put(base(f"/pairs/{pr['pair']['id']}/alignment"), json={"choice": cands[1]}, headers=H[KIM]).json()
    assert d["result"]["alignment"]["how"] == "chosen" and d["result"]["inputs"]["alignment_by"] == KIM
    assert client.put(base(f"/pairs/{pr['pair']['id']}/alignment"), json={"choice": {"rotation_deg": "x"}}, headers=H[KIM]).status_code == 400


def test_A13_concurrent_comments_are_kept_and_retries_do_not_duplicate(client):
    upload(client, KIM, housing_dxf(), "mech", "H.dxf")
    pid = upload(client, PARK, pcb_dxf(), "pcb", "B.dxf").json()["pair"]["pair"]["id"]
    url = base(f"/pairs/{pid}/comments")
    client.post(url, json={"body": "J2 개구부를 0.2 mm 넓혀 주세요", "x": 160.4, "y": 70, "request_id": "r1"}, headers=H[KIM])
    client.post(url, json={"body": "커넥터를 원위치로 옮기겠습니다", "x": 160.4, "y": 70, "request_id": "r2"}, headers=H[PARK])
    out = client.post(url, json={"body": "J2 개구부를 0.2 mm 넓혀 주세요", "request_id": "r1"}, headers=H[KIM]).json()["comments"]
    assert [(c["author"], c["author_name"]) for c in out] == [(KIM, "김기구"), (PARK, "박회로")]
    assert client.post(url, json={"body": "  "}, headers=H[KIM]).status_code == 400


def test_A13_review_is_bound_to_the_revisions_seen_and_new_revision_shows_moves(client):
    upload(client, KIM, housing_dxf(gap=0.6), "mech", "H03.dxf", revision="H03")
    first = upload(client, PARK, pcb_dxf(), "pcb", "B03.dxf", revision="B03").json()["pair"]
    ins = first["result"]["inputs"]
    ok = client.post(base(f"/pairs/{first['pair']['id']}/review"),
                     json={"pcb_sha": ins["pcb"]["sha256"], "mech_sha": ins["mech"]["sha256"]}, headers=H[LEAD])
    assert ok.status_code == 200 and ok.json()["reviews"][0]["reviewer"] == LEAD
    second = upload(client, PARK, pcb_dxf(holes=[(3, 3), (57, 3), (3, 37), (50.6, 37)]), "pcb", "B04.dxf", revision="B04").json()["pair"]
    assert second["pair"]["id"] != first["pair"]["id"] and second["reviews"] == []
    stale = client.post(base(f"/pairs/{second['pair']['id']}/review"),
                        json={"pcb_sha": ins["pcb"]["sha256"], "mech_sha": ins["mech"]["sha256"]}, headers=H[LEAD])
    assert stale.status_code == 409  # 이전 판본을 보고 새 조합을 확인하지 못한다
    diff = second["pcb_diff"]
    assert diff["base"] == "B03" and diff["moves"] == [{"hole": 4, "change": "moved", "dx_mm": 0.6, "dy_mm": 0.0, "distance_mm": 0.6,
                                                        "at": [50.6, 37.0]}]
    assert client.get(base(f"/pairs/{first['pair']['id']}"), headers=H[KIM]).json()["reviews"][0]["pcb_sha"] == ins["pcb"]["sha256"]


def test_A14_share_link_rechecks_project_permission_every_time(client):
    upload(client, KIM, housing_dxf(), "mech", "H.dxf")
    pid = upload(client, PARK, pcb_dxf(), "pcb", "B.dxf").json()["pair"]["pair"]["id"]
    v = client.post(base("/views"), json={"pair_id": pid, "state": {"center": [130, 70], "zoom": 4, "item_id": "outline-6",
                                                                      "junk": "x" * 10}}, headers=H[KIM]).json()
    assert v["path"].startswith(f"#p/{PID}?design=")
    got = client.get(f"/api/design-box/views/{v['token']}", headers=H[PARK]).json()
    assert got["pair_id"] == pid and got["state"] == {"center": [130, 70], "zoom": 4, "item_id": "outline-6"}
    client.engine.ops.set_project_private(PID, True)
    assert client.get(f"/api/design-box/views/{v['token']}", headers=H[PARK]).status_code == 403
    assert client.get(f"/api/design-box/views/{v['token']}", headers=H[LEAD]).status_code == 200
    assert client.get("/api/design-box/views/nope", headers=H[LEAD]).status_code == 404


def test_raw_download_and_rejected_formats(client):
    f = upload(client, KIM, housing_dxf(), "mech", "H.dxf").json()["file"]
    r = client.get(base(f"/files/{f['id']}/raw"), headers=H[PARK])
    assert r.status_code == 200 and r.content.startswith(b"0\nSECTION")
    assert client.post(base("/files"), files={"file": ("board.zip", b"PK\x03\x04junk", "application/zip")},
                       data={"kind": "pcb"}, headers=H[KIM]).status_code == 400
    assert upload(client, KIM, housing_dxf(), "other", "H.dxf").status_code == 400
    client.engine.ops.set_project_private(PID, True)
    assert client.get(base(f"/files/{f['id']}/raw"), headers=H[PARK]).status_code == 403
    assert client.get(base(), headers=H[PARK]).status_code == 403

"""Platform 4.24.0: LED 정전류 구동 모듈 부품 추천 (계획안 4장, 인수 시험 A05 · A06).

부품표는 모두 합성이다. 품번 · 정격은 실재 부품이 아니며 계산 흐름만 확인한다.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.part_select import parse_library, ratings, recommend, requirement_from, topology

from .conftest import make_engine

TUNNEL = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7"}
LEAD, KIM = "lead@example.com", "kim@example.com"
H = {e: {**TUNNEL, "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, KIM)}
PID = "p_mask"
CSV = """category,mpn,manufacturer,approval,footprint,topology,height_mm,inductance_uH,isat_A,irms_A,dcr_mOhm,resistance_mOhm,power_W,vin_min_V,vin_max_V,iout_max_A,vref_V,price_krw,stock,lead_weeks,datasheet,datasheet_page,checked_at
driver_ic,SYN-DRV-1,합성,approved,QFN16,buck,0.9,,,,,,,4.5,40,1.5,0.2,900,500,4,syn-drv1.pdf,7,2026-12-20
driver_ic,SYN-DRV-BOOST,합성,approved,QFN16,boost,0.9,,,,,,,2.7,5.5,1.2,0.25,800,500,4,,,
inductor,SYN-L-A,합성,candidate,IND_4x4,,1.8,22,1.2,1.3,95,,,,,,,50,9000,2,,,2026-12-20
inductor,SYN-L-B,합성,approved,IND_4x4,,1.9,22,1.6,1.3,110,,,,,,,120,3000,3,syn-lb.pdf,2,2026-12-20
inductor,SYN-L-C,합성,approved,IND_4x4,,2.3,22,1.8,1.5,80,,,,,,,110,3000,3,,,
inductor,SYN-L-D,합성,candidate,IND_4x4,,1.7,27,1.5,,90,,,,,,,90,,,,,
inductor,SYN-L-X,합성,eol,IND_4x4,,1.5,22,2.0,1.8,60,,,,,,,70,10,,,,
sense_resistor,SYN-R-200,합성,approved,R1206,,0.6,,,,,200,0.5,,,,,30,10000,1,,,
sense_resistor,SYN-R-200S,합성,candidate,R0603,,0.5,,,,,200,0.25,,,,,5,10000,1,,,
sense_resistor,SYN-R-220,합성,approved,R2010,,0.6,,,,,220,1.0,,,,,40,10000,1,,,
capacitor,SYN-C-1,합성,approved,,,,,,,,,,,,,,,,,,,
"""
REQ = {"vin_min_V": 9, "vin_max_V": 12.6, "led_count": 2, "vf_max_V": 3.2, "i_led_A": 1.0, "fsw_kHz": 500, "max_height_mm": 2.0,
       "current": {"inductor": "SYN-L-C"}}


def lib():
    rows, skipped = parse_library(CSV)
    return rows, skipped


def test_library_parse_skips_unknown_categories_and_keeps_numbers():
    rows, skipped = lib()
    assert len(rows) == 10 and skipped == ["12행: 품번이 없거나 분류가 inductor, sense_resistor, driver_ic 가 아님"]
    b = next(r for r in rows if r["mpn"] == "SYN-L-B")
    assert b["isat_A"] == 1.6 and b["dcr_mOhm"] == 110 and b["approval"] == "approved"
    with pytest.raises(ValueError):
        parse_library("mpn,value\nX,1\n")


def test_topology_choice_follows_the_input_and_string_voltage():
    assert topology(requirement_from(REQ))["kind"] == "buck"
    assert topology(requirement_from({**REQ, "vin_min_V": 3.0, "vin_max_V": 4.2, "led_count": 3}))["kind"] == "boost"
    t = topology(requirement_from({**REQ, "vin_min_V": 6.0}))
    assert t["kind"] == "buck_boost" and "겹침" in t["reason"]
    with pytest.raises(ValueError):
        requirement_from({**REQ, "i_led_A": None})


def test_ratings_are_worst_case_and_show_their_formula():
    req = requirement_from(REQ)
    need = ratings(req, topology(req), 0.2)
    assert need["sense_resistor"]["resistance_mOhm"] == pytest.approx(200) and need["sense_resistor"]["power_rating_min_W"] == pytest.approx(0.4)
    ind = need["inductor"]
    assert ind["inductance_uH"] == pytest.approx((12.6 - 6.4) * 6.4 / (12.6 * 5e5 * 0.3) * 1e6)
    assert ind["i_peak_A"] == pytest.approx(1.15) and ind["isat_min_A"] == pytest.approx(1.38)
    assert "Isat" in ind["formula"]


def test_A05_cheaper_but_short_rated_or_too_tall_parts_are_excluded_with_numbers():
    rows, _ = lib()
    r = recommend(rows, REQ)
    ind = r["roles"]["inductor"]
    assert r["driver"] == "SYN-DRV-1" and r["vref_source"] == "구동 IC 부품표"
    assert ind["recommended"]["mpn"] == "SYN-L-B" and ind["recommended"]["approval_label"] == "사내 승인"
    ex = {e["mpn"]: e["reasons"] for e in ind["excluded"]}
    assert "포화 전류 1.2 A (요구 ≥ 1.38 A)" in ex["SYN-L-A"]  # 가장 싸지만 포화 전류 부족
    assert "높이 2.3 mm (요구 ≤ 2 mm)" in ex["SYN-L-C"] and ex["SYN-L-X"] == ["단종"]
    assert [n["mpn"] for n in ind["need_data"]] == ["SYN-L-D"]
    assert ind["impact"]["replaceable"] is True  # 같은 패드 · 더 낮음
    assert ind["loss_delta_W"] == pytest.approx(0.03)  # 1 A² × (110 − 80) mΩ
    res = r["roles"]["sense_resistor"]
    assert res["recommended"]["mpn"] == "SYN-R-200"
    ex = {e["mpn"]: e["reasons"] for e in res["excluded"]}
    assert any("정격 전력 0.25 W" in x for x in ex["SYN-R-200S"]) and any("-9.1%" in x for x in ex["SYN-R-220"])


def test_footprint_limit_and_replacement_work_list():
    rows, _ = lib()
    r = recommend(rows, {**REQ, "footprints": ["R1206", "IND_4x4", "QFN16"], "current": {"sense_resistor": "SYN-R-220"}})
    res = r["roles"]["sense_resistor"]
    assert res["recommended"]["mpn"] == "SYN-R-200" and res["impact"]["work"] == ["PCB 수정(패드 변경)"]


def test_A06_no_approved_parts_and_no_match_never_invent_a_part_number():
    rows, _ = lib()
    unapproved = [{**p, "approval": "candidate"} for p in rows]
    r = recommend(unapproved, REQ)
    assert r["library"]["approved"] == 0 and "승인 부품이 아직 없습니다" in r["library"]["note"]
    assert r["roles"]["inductor"]["recommended"]["approval_label"] == "미승인 후보"
    empty = recommend([], {**REQ, "vref_V": 0.2})
    assert empty["roles"]["inductor"]["empty"] is True and empty["roles"]["inductor"]["recommended"] is None
    assert "부품표에 없습니다" in empty["roles"]["sense_resistor"]["detail"]
    boost = recommend(rows, {**REQ, "vin_min_V": 3.0, "vin_max_V": 4.2, "led_count": 3})
    assert boost["driver"] == "SYN-DRV-BOOST" and boost["roles"]["inductor"]["empty"] is True
    assert any("승압" in n for n in boost["ratings"]["notes"])
    sup = r["roles"]["inductor"]["recommended"]["supply"]
    assert sup["checked_at"] == "2026-12-20" and r["roles"]["driver_ic"]["recommended"]["evidence"] == {"datasheet": "syn-drv1.pdf", "page": 7.0}


@pytest.fixture
def client(settings):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="한팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(KIM, display_name="박회로", role="member", discipline="hw")
    engine.bb.get_project(PID, "[합성] LED 마스크 제어 보드")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def test_library_upload_is_lead_only_and_recommend_api(client):
    up = lambda who: client.post("/api/parts/library", files={"file": ("parts.csv", CSV.encode("utf-8"), "text/csv")}, headers=H[who])  # noqa: E731
    assert up(KIM).status_code == 403
    r = up(LEAD).json()
    assert r["count"] == 10 and r["approved"] == 6 and r["by_category"]["inductor"] == 5 and len(r["skipped"]) == 1
    assert client.get("/api/parts/library", headers=H[KIM]).json()["uploaded_by"] == LEAD
    rec = client.post(f"/api/projects/{PID}/parts/recommend", json=REQ, headers=H[KIM]).json()
    assert rec["roles"]["inductor"]["recommended"]["mpn"] == "SYN-L-B"
    assert client.post(f"/api/projects/{PID}/parts/recommend", json={**REQ, "led_count": 0}, headers=H[KIM]).status_code == 400
    assert client.post(f"/api/projects/{PID}/parts/recommend", json={**REQ, "module": "charger"}, headers=H[KIM]).status_code == 400
    client.engine.ops.set_project_private(PID, True)
    assert client.post(f"/api/projects/{PID}/parts/recommend", json=REQ, headers=H[KIM]).status_code == 403

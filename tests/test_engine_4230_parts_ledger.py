"""Engine 4.23.0 · Platform 4.76.0: 팀 부품 대장과 회로 사례 H02 (계획안 4장 2 · 3 · 6절, 13장 HW-01, ADR 077).

대장은 모두 합성이다. 품번 · 정격 · 출처 문서는 실재하지 않으며 읽기 · 판 · 사례 비교 흐름만 확인한다.
H02 조건은 계획안 4장 3절의 가상 예제(입력 9~12 V, LED 2개 직렬, Vf 2.8~3.2 V, 0.10 A, 제어 여유 0.8 V, 가상 기준 전압 0.10 V)다.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.part_select import recommend
from core.parts_ledger import check_expect, compare, fingerprint, map_columns, mpn_key, read, snapshot, unregistered

from .conftest import make_engine

TUNNEL = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7"}
LEAD, KIM, PARK = "lead@example.com", "kim@example.com", "park@example.com"
H = {e: {**TUNNEL, "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, KIM, PARK)}
PID = "p_h02"

HEAD = ("분류,품번,제조사,승인 상태,생산 상태,등급,패키지,핀 배열,풋프린트,구동 방식,적용 조건,높이 (mm),저항값 (Ω),정격 전력 (mW),"
        "입력 최저 전압 (V),입력 최고 전압 (V),출력 전류 (mA),기준 전압 (mV),단가 (원),재고,납기 (주),확인일,출처 문서,개정판,쪽,표 번호,사내 코드\n")
ROWS = [
    "구동 IC,SYN-DRV-H,합성,사내 승인,양산,산업,SOT23-6,1 SW · 2 GND · 3 FB,SOT23-6,buck,Ta 25°C,1.1,,,4.5,36,350,100,700,200,4,2026-12-28,SYN-DRV-H 자료,B,5,표 3,X1",
    "구동 IC,SYN-DRV-N,합성,사내 승인,양산,,SOT23-6,,SOT23-6,buck,,1.1,,,4.5,36,500,200,900,200,4,2026-12-28,,,,,X2",
    "감지 저항,SYN-R-1R0,합성,사내 승인,양산,,0603,,R0603,,70°C,0.5,1,100,,,,,20,5000,1,2026-12-20,SYN-R 자료,A,2,표 1,X3",
    "감지 저항,SYN-R-1R0,합성,사내 승인,양산,,0603,,R0603,,70°C,0.5,1,100,,,,,20,4000,1,2026-12-28,SYN-R 자료,A,2,표 1,X3",
    "감지 저항,SYN-R-1R0-L,합성,후보,양산,,0402,,R0402,,70°C,0.4,1,10,,,,,5,9000,1,2026-12-28,SYN-R 자료,A,2,표 1,X4",
    "감지 저항,SYN-R-1R1,합성,사내 승인,양산,,0805,,R0805,,70°C,0.5,1.1,250,,,,,15,5000,1,2026-12-28,SYN-R 자료,A,3,표 1,X5",
    "감지 저항,SYN-R-1R0-X,합성,후보,양산,,0603,,R0603,,,0.5,1,,,,,,10,,,,,,,,X6",
    "감지 저항,SYN-R-OLD,합성,사내 승인,단종,,0805,,R0805,,,0.5,1,250,,,,,10,100,1,2026-12-28,SYN-R 자료,A,4,표 2,X7",
    "감지 저항,SYN-R-2R0,합성,후보,양산,,0603,,R0603,,,0.5,2,100,,,,,10,,,2026-12-28,SYN-R 자료,A,2,표 1,X8",
    "감지 저항,SYN-R-2R0,합성,후보,양산,,0603,,R0603,,,0.5,2.2,100,,,,,10,,,2026-12-28,SYN-R 자료,A,2,표 1,X8",
    "인덕터,SYN-L-47,합성,사내 승인,양산,,4x4,,IND_4x4,,,1.8,,,,,,,60,1000,2,2026-12-28,SYN-L 자료,C,7,표 2,X9",
    "인덕터,SYN-L-BAD,합성,후보,양산,,4x4,,IND_4x4,,,1.2A,,,,,,,60,,,,,,,,X10",
    "커패시터,SYN-C-1,합성,사내 승인,,,,,,,,,,,,,,,,,,,,,,,X11",
]
CSV = HEAD + "\n".join(ROWS) + "\n"
H02 = {"vin_min_V": 9, "vin_max_V": 12, "led_count": 2, "vf_min_V": 2.8, "vf_max_V": 3.2, "i_led_A": 0.10, "headroom_V": 0.8,
       "resistor_derating": 0.5}
EXPECT = [{"mpn": "SYN-R-1R0-L", "role": "sense_resistor", "outcome": "excluded", "reason": "정격 전력 0.01 W"},
          {"mpn": "SYN-R-1R1", "role": "sense_resistor", "outcome": "excluded", "reason": "-9.1%"},
          {"mpn": "SYN-R-1R0-X", "role": "sense_resistor", "outcome": "need_data"},
          {"mpn": "SYN-R-OLD", "role": "sense_resistor", "outcome": "excluded", "reason": "단종"}]


def test_columns_and_units_are_mapped_before_upload():
    cols = {c["column"]: c for c in map_columns(["품번", "Isat (mA)", "인덕턴스 (nH)", "저항값 (Ω)", "높이 (inch)", "isat_A", "사내 코드"])}
    assert cols["품번"]["field"] == "mpn"
    assert cols["Isat (mA)"]["field"] == "isat_A" and cols["Isat (mA)"]["factor"] == pytest.approx(1e-3)
    assert cols["인덕턴스 (nH)"]["factor"] == pytest.approx(1e-3) and cols["저항값 (Ω)"]["factor"] == 1000
    assert cols["높이 (inch)"]["state"] == "unit_unknown"  # 모르는 단위는 환산하지 않고 쓰지 않는다
    assert cols["isat_A"]["state"] == "duplicate" and cols["사내 코드"]["state"] == "unmapped"
    assert mpn_key(" syn-r 1r0 ") == "SYN-R1R0" and mpn_key("ｓｙｎ-ｒ1") == "SYN-R1" and mpn_key("SYN-R1") != mpn_key("SYNR1")


def test_ledger_read_counts_duplicates_conflicts_eol_and_gaps_without_borrowing():
    rows, rep = read(CSV)
    c = rep["counts"]
    assert c == {"skipped": 1, "bad_numbers": 1, "duplicates": 1, "conflicts": 1, "eol": 1, "no_checked_at": 2, "no_source": 3,
                 "gaps": 3, "unmapped": 1}
    by = {r["mpn"]: r for r in rows}
    assert "SYN-R-2R0" not in by and rep["conflicts"][0]["fields"] == ["저항값"]  # 규격 충돌은 이번 판에서 뺀다
    assert by["SYN-R-1R0"]["stock"] == 4000 and by["SYN-R-1R0"]["checked_at"] == "2026-12-28"  # 같은 값 중복은 최근 확인한 줄
    assert by["SYN-R-1R0"]["resistance_mOhm"] == 1000 and by["SYN-R-1R0"]["power_W"] == pytest.approx(0.1)
    assert by["SYN-DRV-H"]["iout_max_A"] == pytest.approx(0.35) and by["SYN-DRV-H"]["vref_V"] == pytest.approx(0.1)
    assert by["SYN-DRV-H"]["source_rev"] == "B" and by["SYN-DRV-H"]["source_table"] == "표 3" and by["SYN-DRV-H"]["datasheet_page"] == 5
    # 이름이 비슷한 SYN-R-1R0 의 정격으로 채우지 않는다
    assert by["SYN-R-1R0-X"]["power_W"] is None and by["SYN-R-1R0-X"]["gaps"] == ["정격 전력"]
    assert by["SYN-L-BAD"]["isat_A"] is None and "「1.2A」는 숫자가 아님" in rep["bad_numbers"][0]
    assert by["SYN-R-OLD"]["lifecycle"] == "eol" and by["SYN-DRV-H"]["approval"] == "approved"
    assert by["SYN-DRV-H"]["part_key"] == "합성|SYN-DRV-H"  # 구매 대응표(ADR 076)와 같은 열쇠
    assert rep["skipped"] == ["14행: 품번이 없거나 분류를 모름(커패시터)"]


def test_H02_condition_table_and_candidates():
    rows, _ = read(CSV)
    r = recommend(rows, H02)
    assert r["topology"]["kind"] == "buck" and r["driver"] == "SYN-DRV-H" and r["vref_source"] == "구동 IC 부품표"
    rs = r["ratings"]["sense_resistor"]
    assert rs["resistance_mOhm"] == pytest.approx(1000) and rs["power_W"] == pytest.approx(0.01) and rs["power_rating_min_W"] == pytest.approx(0.02)
    assert "주파수" in r["ratings"]["why"]["inductor"]  # 주파수가 비면 인덕터 행은 미결
    res = r["roles"]["sense_resistor"]
    assert res["recommended"]["mpn"] == "SYN-R-1R0"
    assert res["recommended"]["evidence"] == {"datasheet": "SYN-R 자료", "page": 2, "source_rev": "A", "source_table": "표 1",
                                              "conditions": "70°C", "lifecycle": "active"}
    snap = snapshot(r)
    check = {x["mpn"]: x["state"] for x in check_expect(snap, EXPECT + [{"mpn": "SYN-R-ZZZ", "role": "", "outcome": "excluded", "reason": ""}],
                                                        {mpn_key(x["mpn"]) for x in rows})}
    assert check == {"SYN-R-1R0-L": "match", "SYN-R-1R1": "match", "SYN-R-1R0-X": "match", "SYN-R-OLD": "match", "SYN-R-ZZZ": "not_in_ledger"}
    assert unregistered(snap, {mpn_key(x["mpn"]) for x in rows}) == []


def test_vref_without_source_holds_the_resistor_and_input_vref_is_labelled():
    rows, _ = read(CSV)
    r = recommend(rows, {**H02, "driver_mpn": "SYN-DRV-N"})
    assert "sense_resistor" not in r["ratings"] and "출처 문서가 없어" in r["ratings"]["why"]["sense_resistor"]
    assert r["roles"]["sense_resistor"]["empty"] is True
    r = recommend(rows, {**H02, "driver_mpn": "SYN-DRV-N", "vref_V": 0.1})
    assert r["vref_source"] == "입력값" and r["roles"]["sense_resistor"]["recommended"]["mpn"] == "SYN-R-1R0"


def test_same_input_gives_same_snapshot_and_changes_are_listed():
    rows, _ = read(CSV)
    a = snapshot(recommend(rows, H02))
    assert fingerprint(a) == fingerprint(snapshot(recommend(rows, H02)))
    cheaper = [{**x, "price_krw": 1} if x["mpn"] == "SYN-R-1R0" else x for x in rows]  # 가격만 바뀌면 조건표 · 후보는 그대로
    assert compare(a, snapshot(recommend(cheaper, H02)))["same_candidates"] is True
    stronger = [{**x, "power_W": 0.05} if x["mpn"] == "SYN-R-1R0-L" else x for x in rows]
    d = compare(a, snapshot(recommend(stronger, H02)))
    assert d["same_conditions"] is True and d["same_candidates"] is False
    ch = next(c for c in d["candidates"] if c["mpn"] == "SYN-R-1R0-L")
    assert ch["before"]["place"] == "excluded" and ch["after"]["place"] == "alternative"
    d = compare(a, snapshot(recommend(rows, {**H02, "headroom_V": 1.0})))
    assert d["same_conditions"] is False and {"item": "requirement.headroom_V", "before": 0.8, "after": 1.0} in d["conditions"]


@pytest.fixture
def client(settings):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="한팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(KIM, display_name="김회로", role="member", discipline="hw")
    engine.ops.upsert_user(PARK, display_name="박검토", role="member", discipline="hw")
    engine.bb.get_project(PID, "[합성] 정전류 LED 시제품")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def _file(text: str, name: str = "ledger.csv"):
    return {"file": (name, text.encode("utf-8"), "text/csv")}


def test_preview_saves_nothing_and_upload_keeps_versions(client):
    assert client.post("/api/parts/library/preview", files=_file(CSV), headers=H[KIM]).status_code == 403
    p = client.post("/api/parts/library/preview", files=_file(CSV), headers=H[LEAD]).json()
    assert p["counts"]["conflicts"] == 1 and p["version_now"] is None and p["version_next"] == 1 and p["diff"]["counts"]["added"] == 9
    assert client.get("/api/parts/library", headers=H[KIM]).json()["count"] == 0
    up = client.post("/api/parts/library", files=_file(CSV), headers=H[LEAD]).json()
    assert up["version"] == 1 and up["count"] == 9 and up["report"]["counts"]["gaps"] == 3 and up["no_source"] == 3
    v2 = CSV.replace(",20,5000,1,2026-12-20", ",18,5000,1,2026-12-20")
    up2 = client.post("/api/parts/library", files=_file(v2, "ledger-v2.csv"), headers=H[LEAD]).json()
    lib = client.get("/api/parts/library", headers=H[KIM]).json()
    assert up2["version"] == 2 and [v["version"] for v in lib["versions"]] == [2, 1] and lib["source_name"] == "ledger-v2.csv · 2판"
    assert client.post("/api/parts/library", files=_file("mpn,value\nX,1\n"), headers=H[LEAD]).status_code == 400


def test_H1_register_replay_and_review(client):
    client.post("/api/parts/library", files=_file(CSV), headers=H[LEAD])
    base = f"/api/projects/{PID}/parts/cases"
    bad = client.post(base, json={"code": "H 02!", "conditions": H02}, headers=H[KIM])
    assert bad.status_code == 400
    c = client.post(base, json={"code": "h02", "title": "정전류 LED 2개 직렬 100 mA", "conditions": H02, "expect": EXPECT}, headers=H[KIM]).json()
    assert c["code"] == "H02" and c["ledger_version"] == 1 and all(x["state"] == "match" for x in c["expect_check"])
    assert client.post(base, json={"code": "H02", "conditions": H02}, headers=H[KIM]).status_code == 409
    r = client.post(f"{base}/{c['id']}/replay", headers=H[PARK]).json()
    last = r["last"]
    assert last["same_conditions"] and last["same_candidates"] and last["fingerprint"] == c["fingerprint"] and last["unregistered"] == []
    # 대장 2판: 탈락 사례였던 저항의 정격이 올라가면 다시 돌렸을 때 달라진 줄로 보인다
    v2 = CSV.replace("R0402,,70°C,0.4,1,10,", "R0402,,70°C,0.4,1,50,")
    client.post("/api/parts/library", files=_file(v2), headers=H[LEAD])
    last = client.post(f"{base}/{c['id']}/replay", headers=H[PARK]).json()["last"]
    assert last["ledger_version"] == 2 and last["same_conditions"] and not last["same_candidates"]
    assert next(x for x in last["expect_check"] if x["mpn"] == "SYN-R-1R0-L")["state"] == "differ"
    # 검토: 등록한 사람은 못 하고, 지문이 다르면 막고, 다르다고 할 때는 까닭이 있어야 한다
    rv = f"{base}/{c['id']}/review"
    ok = {"verdict": "agree", "fingerprint": c["fingerprint"], "marks": [{"role": "sense_resistor", "mpn": "SYN-R-1R1", "mark": "ok"}]}
    assert client.post(rv, json=ok, headers=H[KIM]).status_code == 403
    assert client.post(rv, json={**ok, "fingerprint": "0000"}, headers=H[PARK]).status_code == 409
    assert client.post(rv, json={**ok, "verdict": "disagree", "marks": []}, headers=H[PARK]).status_code == 400
    assert client.post(rv, json={**ok, "marks": [{"role": "sense_resistor", "mpn": "SYN-R-ZZZ"}]}, headers=H[PARK]).status_code == 400
    done = client.post(rv, json=ok, headers=H[PARK]).json()
    assert done["reviewed"]["reviewer"] == PARK and done["reviewed"]["ledger_version"] == 1 and done["reviewed"]["verdict"] == "agree"
    assert client.post(rv, json={**ok, "verdict": "disagree", "note": "SYN-R-1R1 은 허용 오차를 5%로 본 것이 맞는지 확인"}, headers=H[LEAD]).status_code == 200
    listed = client.get(base, headers=H[PARK]).json()
    assert listed["version"] == 2 and len(listed["cases"][0]["reviews"]) == 2 and listed["can"]["review"] is True
    client.engine.ops.set_project_private(PID, True)
    assert client.get(base, headers=H[PARK]).status_code == 403

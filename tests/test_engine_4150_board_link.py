"""Engine 4.15.0: 회로 · 부품 연결표 (통합 실행계획안 04장 H2 · H3, 13장 4절, HW-02, ADR 067).

자료는 모두 합성이다. 「P17 제어 보드」는 계획안의 가상 과제이고 품번 · 네트 · 좌표 · 단가는 시험용으로 지어낸 값이다.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from core import board_link as bl
from core.api_server import create_app
from core.baselines import MAX_ITEMS, BaselineStore, item_key, suggest

from .conftest import make_engine

P, BOARD = "p17", "P17 제어 보드"
LEAD, KIM = "lead@example.com", "kim@example.com"
H = {e: {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, KIM)}

# 참조번호 → (값, 풋프린트, 품번, 높이 mm, 단가 원)
PARTS = {
    "U1": ("SYN-MCU32", "Package_QFP:LQFP-32_7x7mm_P0.8mm", "SYN-MCU-32", "1.6", "2100"),
    "R3": ("1k", "Resistor_SMD:R_0603_1608Metric", "SYN-R-1K", "0.5", "10"),
    "D1": ("LED", "LED_SMD:LED_0603_1608Metric", "SYN-LED-R", "0.8", "40"),
    "J2": ("CONN4", "Connector:SYN_HDR_1x04", "SYN-J-04", "2.4", "350"),
    "C1": ("100n", "Capacitor_SMD:C_0603_1608Metric", "SYN-C-100N", "0.8", "8"),
    "SW1": ("BTN", "Button:SYN_SW_6x6", "SYN-SW-66", "2.5", "120"),
}
# 네트 → (참조번호, 핀, MCU 핀 이름)
NETS = {
    "+3V3": [("U1", "1", "VDD"), ("C1", "1", ""), ("J2", "1", "")],
    "GND": [("U1", "2", "VSS"), ("C1", "2", ""), ("J2", "4", ""), ("SW1", "2", ""), ("D1", "2", "")],
    "/LED_EN": [("U1", "10", "PA5"), ("R3", "1", "")],
    "Net-(D1-A)": [("R3", "2", ""), ("D1", "1", "")],
    "/BTN": [("U1", "11", "PA6"), ("SW1", "1", "")],
    "/UART_TX": [("U1", "19", "PA9"), ("J2", "2", "")],
    "/UART_RX": [("U1", "20", "PA10"), ("J2", "3", "")],
}
PLACE = {"U1": (20.0, 15.0, 0, "top"), "R3": (12.5, 8.0, 90, "top"), "D1": (8.0, 8.0, 0, "top"), "J2": (2.0, 15.0, 270, "top"),
         "C1": (24.0, 12.0, 0, "top"), "SW1": (30.0, 4.0, 0, "bottom")}


def netlist(parts=PARTS, nets=NETS, mpn_field="property") -> bytes:
    comps = []
    for ref, (val, fp, mpn, *_x) in parts.items():
        prop = f'(property (name "MPN") (value "{mpn}"))' if mpn_field == "property" else f'(fields (field (name "Mfr. Part #") "{mpn}"))'
        comps.append(f'(comp (ref "{ref}") (value "{val}") (footprint "{fp}") {prop} (libsource (lib "x") (part "y")))')
    out = []
    for code, (name, nodes) in enumerate(nets.items(), start=1):
        nn = " ".join(f'(node (ref "{r}") (pin "{p}")' + (f' (pinfunction "{f}")' if f else "") + ' (pintype "passive"))' for r, p, f in nodes)
        out.append(f'(net (code "{code}") (name "{name}") {nn})')
    return (f'(export (version "E") (design (source "p17.kicad_sch") (tool "Eeschema 8.0"))\n  (components {" ".join(comps)})\n'
            f'  (nets {" ".join(out)}))').encode()


def bom(parts=PARTS, *, height_header="Height (mm)", price=True, group=False) -> bytes:
    head = ["Reference", "Value", "Footprint", "MPN", "Manufacturer", "Qty", height_header] + (["Unit Price"] if price else [])
    lines = [",".join(head)]
    rows = list(parts.items())
    if group:  # KiCad 묶음 부품표처럼 같은 값을 한 줄에 「R3,R4」
        rows = [(ref, v) for ref, v in rows]
    for ref, (val, fp, mpn, h, won) in rows:
        cells = [ref, val, fp, mpn, "합성제조", "1", h] + ([f'"{int(won):,}"'] if price else [])
        lines.append(",".join(cells))
    return "\n".join(lines).encode("utf-8-sig")


def pos(place=PLACE, unit="mm", parts=PARTS) -> bytes:
    head = ["### Footprint positions - created on 2026-12-29", "### Printed by KiCad version 8.0",
            f"## Unit = {unit}, Angle = deg.", "## Side : All", "# Ref     Val       Package                PosX       PosY       Rot  Side"]
    rows = [f"{r:<8} {parts[r][0]:<8} {parts[r][1].split(':')[1]:<24} {x:>9.4f} {y:>9.4f} {rot:>8.4f}  {side}" for r, (x, y, rot, side) in place.items()]
    return ("\n".join([*head, *rows, "## End"]) + "\n").encode()


def read(name, data, unit=""):
    out = bl.read_file(name, data, unit)
    out["name"] = name
    return out


def table(*files):
    return bl.merge(list(files))


# ================================================================ 읽기
def test_each_format_is_read_by_content():
    net, b, p = read("p17.net", netlist()), read("p17_bom.csv", bom()), read("p17.pos", pos())
    assert (net["format"], b["format"], p["format"]) == ("netlist", "bom", "placement")
    assert net["pins"]["U1"]["10"] == ("/LED_EN", "PA5") and net["parts"]["U1"]["mpn"] == "SYN-MCU-32"
    assert b["parts"]["J2"]["height_mm"] == "2.4" and b["parts"]["J2"]["unit_price"] == "350" and b["columns"]["height_mm"] == "Height (mm)"
    assert p["parts"]["SW1"] == {"x_mm": "30", "y_mm": "4", "rotation_deg": "0", "side": "아랫면", "_package": "SYN_SW_6x6"}
    old = read("old.net", netlist(mpn_field="fields"))  # KiCad 6 의 fields 꼴, 「Mfr. Part #」 열 이름
    assert old["parts"]["R3"]["mpn"] == "SYN-R-1K"


def test_inch_coordinates_are_converted_and_unknown_units_are_not_used():
    p = read("p17.pos", pos({"R3": (0.5, 1.0, 90, "top")}, unit="inches"))
    assert p["parts"]["R3"]["x_mm"] == "12.7" and p["parts"]["R3"]["y_mm"] == "25.4"
    plain = b"Ref,Val,Package,PosX,PosY,Rot,Side\nR3,1k,R_0603,12.5,8,90,top\n"  # KiCad 좌표 CSV 는 단위를 적지 않는다
    got = read("p17-pos.csv", plain)
    assert "x_mm" not in got["parts"]["R3"] and got["unit_missing"] and "단위" in got["problems"][-1]
    got = read("p17-pos.csv", plain, unit="mm")
    assert got["parts"]["R3"]["x_mm"] == "12.5" and got["unit_chosen"] == "mm" and not got["unit_missing"]
    altium = b'Designator,Comment,Layer,Footprint,Center-X(mil),Center-Y(mil),Rotation\n"R3","1k","TopLayer","R0603","500","1000","90"\n'
    got = read("Pick Place.csv", altium)
    assert got["parts"]["R3"]["x_mm"] == "12.7" and got["parts"]["R3"]["side"] == "윗면"
    height = bom(height_header="Height")  # 단위 없는 높이는 넣지 않는다
    got = read("bom.csv", height)
    assert "height_mm" not in got["parts"]["J2"] and got["unit_missing"]


def test_grouped_references_quantities_dnp_and_other_money():
    data = ("Designator,Comment,Footprint,Manufacturer Part Number,Quantity,DNP,Price\n"
            'R1-R3,1k,R0603,SYN-R-1K,3,,"₩10"\n'
            '"C1, C2",100n,C0603,SYN-C-100N,3,,$0.01\n'
            "R9,0R,R0603,SYN-R-0,1,DNP,5\n"
            "R2,2k,R0603,SYN-R-2K,1,,7\n").encode()
    got = read("bom.csv", data)
    assert sorted(got["parts"]) == ["C1", "C2", "R1", "R2", "R3", "R9"] and got["parts"]["R2"]["value"] == "1k"
    assert got["parts"]["R9"]["dnp"] == "미실장" and got["parts"]["R1"]["unit_price"] == "10" and "unit_price" not in got["parts"]["C1"]
    text = " ".join(got["problems"])
    assert "수량 3과 참조번호 2개" in text and "R2가 여러 행" in text and "원화가 아닌 단가 1개" in text


def test_files_that_are_not_read_say_so():
    for data, word in ((b"(kicad_pcb (version 2024))", "KiCad 원본"), (b"%PDF-1.7", "PDF"), (b"a,b\n1,2\n", "참조번호 열"), (b"", "빈 파일")):
        with pytest.raises(bl.ReadError, match=word):
            bl.read_file("x", data)


def test_a_field_that_differs_between_files_is_left_empty_not_picked():
    other = {**PARTS, "J2": ("CONN4", "Connector:SYN_HDR_1x04_Angled", "SYN-J-04", "2.4", "350")}
    t = table(read("bom.csv", bom()), read("p17.net", netlist(other)))
    assert t["parts"]["J2"]["footprint"] == "" and "J2 풋프린트" in t["clash"][0]
    assert t["parts"]["R3"]["footprint"] == "Resistor_SMD:R_0603_1608Metric"  # 라이브러리 이름만 다른 것은 같은 것이다
    t = table(read("bom.csv", bom({k: v for k, v in PARTS.items() if k != "C1"})), read("p17.net", netlist()))
    assert any("부품표에 없는 부품 1개: C1" in p for p in t["problems"])


def test_mcu_signals_skip_power_and_name_unnamed_nets():
    t = table(read("bom.csv", bom()), read("p17.net", netlist()))
    assert [c["ref"] for c in bl.mcu_candidates(t)] == []  # 핀 6개짜리 합성 MCU 는 핀 수로는 후보가 아니다
    sig, power = bl.signals(t, "U1")
    assert [s["title"] for s in sig] == ["LED_EN", "BTN", "UART_TX", "UART_RX"] and power == 2
    assert sig[0]["pin"] == "U1 10번 · PA5" and t["parts"]["R3"]["nets"] == "1 LED_EN · 2 Net-(D1-A)"


def test_mcu_from_the_catalog_is_named_by_its_part_number():
    known = {**PARTS, "U1": ("MCU", "Package_QFP:LQFP-32_7x7mm_P0.8mm", "GD32F310K8T6", "1.6", "2100")}
    t = table(read("bom.csv", bom(known)), read("p17.net", netlist(known)))
    assert bl.mcu_candidates(t)[0] == {"ref": "U1", "mpn": "GD32F310K8T6", "pins": 6, "known": True}


# ================================================================ 작업안에 넣기
@pytest.fixture
def store(tmp_path):
    return BaselineStore(tmp_path / "b.db")


def apply(store, b, *files, mcu="U1"):
    pl = bl.plan(table(*files), store.items(b["id"]), mcu=mcu, files=list(files), key_of=item_key, max_items=MAX_ITEMS)
    store.put_many(b["project_id"], b["id"], pl["add"] + pl["change"], [x["key"] for x in pl["remove"]], KIM)
    return pl


def full():
    return read("p17_bom.csv", bom()), read("p17.net", netlist()), read("p17.pos", pos())


def test_reading_fills_parts_and_mcu_signals_without_touching_manual_values(store):
    b = store.open(P, BOARD, "A판", KIM)
    store.put_item(P, b["id"], "J2", {"kind": "part", "title": "J2 전원 커넥터", "fields": {"mpn": "옛 품번", "rating": "2A"}}, KIM)
    store.put_item(P, b["id"], "케이스", {"kind": "mech", "title": "상판 케이스", "fields": {"max_height_mm": "2.8"}}, KIM)
    pl = apply(store, b, *full())
    items = store.items(b["id"])
    assert len(pl["add"]) == 9 and [c["key"] for c in pl["change"]] == ["J2"] and pl["remove"] == []
    j2 = items["J2"]["fields"]
    assert j2["mpn"] == "SYN-J-04" and j2["rating"] == "2A" and j2["x_mm"] == "2" and j2["nets"] == "1 +3V3 · 2 UART_TX · 3 UART_RX · 4 GND"
    assert items["J2"]["title"] == "J2 전원 커넥터" and items["LED_EN"]["fields"] == {"pin": "U1 10번 · PA5"}
    assert items["케이스"]["fields"] == {"max_height_mm": "2.8"} and items["R3"]["evidence"].startswith(bl.MARK)
    assert "rating" not in items["R3"]["fields"]  # 정격은 파일에 없으면 비운다. 이름이 비슷한 부품에서 옮기지 않는다
    again = bl.plan(table(*full()), items, mcu="U1", files=list(full()), key_of=item_key, max_items=MAX_ITEMS)
    assert (again["add"], again["change"], again["remove"], again["same"]) == ([], [], [], 10)


def test_a_part_dropped_from_the_bom_leaves_but_manual_items_stay(store):
    b = store.open(P, BOARD, "A판", KIM)
    store.put_item(P, b["id"], "기구핀", {"kind": "part", "title": "기구 고정 핀", "fields": {"height_mm": "4"}}, KIM)
    apply(store, b, *full())
    smaller = {k: v for k, v in PARTS.items() if k != "C1"}
    nets = {n: [x for x in nodes if x[0] != "C1"] for n, nodes in NETS.items()}
    pl = apply(store, b, read("p17_bom.csv", bom(smaller)), read("p17.net", netlist(smaller, nets)))
    assert [r["key"] for r in pl["remove"]] == ["C1"] and "기구핀" in store.items(b["id"]) and "C1" not in store.items(b["id"])


def test_too_many_items_are_refused_before_writing(store):
    many = {f"R{n}": ("1k", "R0603", "SYN-R-1K", "0.5", "10") for n in range(1, MAX_ITEMS + 2)}
    b = store.open(P, BOARD, "A판", KIM)
    pl = bl.plan(table(read("bom.csv", bom(many))), {}, mcu="", files=[], key_of=item_key, max_items=MAX_ITEMS)
    assert pl["too_many"] and pl["total"] == MAX_ITEMS + 1
    with pytest.raises(ValueError, match="300개"):
        store.put_many(P, b["id"], pl["add"], [], KIM)
    assert store.items(b["id"]) == {}


def test_relations_from_connections_are_only_proposals(store):
    b = store.open(P, BOARD, "A판", KIM)
    store.put_item(P, b["id"], "FW", {"kind": "firmware", "title": "제어 펌웨어", "fields": {}}, KIM,
                   source={"type": "fw_source", "id": "fws_1", "label": "합성 소스", "sha256": "s1"})
    apply(store, b, *full())
    items = store.items(b["id"])
    rel = bl.relations(items, suggest)
    assert rel["LED_EN"] == [{"kind": "part", "keys": ["R3", "U1"], "aspects": ["part", "signal"]}]
    assert {"kind": "part", "keys": ["U1"], "aspects": ["part", "signal"]} in rel["FW"] and rel["J2"] == []
    assert all(not it["deps_by"] for it in items.values())  # 저장하지 않았다. 확인은 사람이 한다


# ================================================================ H2 · H3: 부품을 바꾸면 보이는 것, 단가만 바꾸면 보이지 않는 것
@pytest.fixture
def client(settings):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="시험 팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(KIM, display_name="김회로", role="member", discipline="hw")
    engine.bb.get_project(P, "합성 과제")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def ok(res, code=200):
    assert res.status_code == code, f"{res.status_code} {res.text[:300]}"
    return res.json()


U = f"/api/projects/{P}/baselines"


def upload(client, name, data) -> str:
    got = ok(client.post(f"/api/projects/{P}/inputs", headers=H[KIM], files={"file": (name, data)}, data={"category": "circuit"}))
    return (got.get("item") or got.get("input") or got)["id"]


def link(client, card, ids, step="preview", code=200, **body):
    return ok(client.post(f"{U}/{card['baseline']['id']}/link/{step}", headers=H[KIM],
                          json={"inputs": ids, "version": card["baseline"]["version"], **body}), code)


def read_in(client, card, ids, **body):
    got = link(client, card, ids, **body)
    return link(client, card, ids, "apply", print=got["plan"]["print"], **body)


def seed(client) -> dict:
    """A판 기준판 01: 연결표 + 손으로 넣은 기구 · 펌웨어 · 견적 · 기판 파일, 관계는 후보 그대로 확인."""
    card = ok(client.post(U, headers=H[KIM], json={"board": BOARD, "board_rev": "A판"}))
    bid = card["baseline"]["id"]
    put = lambda **b: ok(client.put(f"{U}/{bid}/items", headers=H[KIM], json={"new": True, "version": None, **b}))  # noqa: E731
    put(key="케이스", kind="mech", title="상판 케이스", fields={"dimension": "J2 개구 9.0 x 4.5", "max_height_mm": "2.8"})
    put(key="견적", kind="cost", title="시제품 견적", fields={"amount": "310000", "qty": "5"})
    put(key="FW", kind="firmware", title="제어 펌웨어", source={"type": "input", "id": upload(client, "fw_v1.zip", b"PK\x03\x04 synthetic")})
    card = read_in(client, ok(client.get(f"{U}/{bid}", headers=H[KIM])), [upload(client, n, d) for n, d in
                   (("p17_bom.csv", bom()), ("p17.net", netlist()), ("p17.pos", pos()))], mcu="U1")
    rel = {i["key"]: i["proposal"] for i in card["items"] if not i["deps_ok"]}
    card = ok(client.put(f"{U}/{bid}/relations", headers=H[KIM], json={"relations": rel, "version": card["baseline"]["version"]}))
    return ok(client.post(f"{U}/{bid}/approve", headers=H[LEAD], json={"fingerprint": card["fingerprint"]}))


def b_draft(client, base, reason) -> dict:
    return ok(client.post(U, headers=H[KIM], json={"board": "", "board_rev": "B판", "from_id": base["baseline"]["id"], "reason": reason}))


def groups(card) -> dict[str, set[str]]:
    return {g: {r["key"] for r in rows} for g, rows in card["impact"].items()}


def test_swapping_a_part_shows_footprint_height_and_pin_impacts(client):
    base = seed(client)
    assert base["baseline"]["status"] == "approved" and len(base["items"]) == 13 and not base["impact"]["unknown"]
    card = b_draft(client, base, "J2 를 키 큰 커넥터로 교체")
    swapped = {**PARTS, "J2": ("CONN4", "Connector:SYN_HDR_1x04_Tall", "SYN-J-04T", "3.1", "420")}
    nets = {**NETS, "/UART_TX": [("U1", "19", "PA9"), ("J2", "3", "")], "/UART_RX": [("U1", "20", "PA10"), ("J2", "2", "")]}
    card = read_in(client, card, [upload(client, n, d) for n, d in (("p17_bom_b.csv", bom(swapped)), ("p17_b.net", netlist(swapped, nets)),
                                                                     ("p17_b.pos", pos(parts=swapped)))])
    change = next(c for c in card["changes"] if c["key"] == "J2")
    check = {r["label"]: (r["state"], r["after"]) for r in change["check"]["rows"]}
    assert check["풋프린트"] == ("changed", "Connector:SYN_HDR_1x04_Tall") and check["높이"] == ("changed", "3.1")
    assert check["핀 연결"][0] == "changed" and "2번 UART_TX → UART_RX" in check["핀 연결"][1] and check["정격"][0] == "missing"
    assert change["check"]["height"] == {"state": "over", "text": "상판 케이스의 높이 한도 2.8 mm 를 0.3 mm 넘습니다.", "over_mm": "0.3"}
    got = groups(card)
    assert {"케이스", "UART_TX", "UART_RX", "견적"} <= got["recheck"] and "FW" in got["recheck"]  # 펌웨어는 신호를 거쳐 온다
    assert {"LED_EN", "BTN"} <= got["keep"] and not got["unknown"]
    fw = next(r for r in card["impact"]["recheck"] if r["key"] == "FW")
    assert min(c["hop"] for c in fw["causes"]) == 2
    assert ok(client.get(f"{U}/{base['baseline']['id']}", headers=H[KIM]))["fingerprint"] == base["fingerprint"]  # 승인본은 그대로


def test_a_price_only_change_asks_for_no_electrical_redesign(client):
    base = seed(client)
    card = b_draft(client, base, "R3 단가 변경")
    cheaper = {**PARTS, "R3": (*PARTS["R3"][:4], "7")}
    card = read_in(client, card, [upload(client, "p17_bom_price.csv", bom(cheaper))])
    assert [(c["key"], c["text"]) for c in card["changes"]] == [("R3", "단가 10 원 → 7 원")] and card["changes"][0]["check"] is None
    assert groups(card)["recheck"] == {"견적"}
    assert {"LED_EN", "FW", "케이스"} <= groups(card)["keep"]


def test_changing_a_resistor_reaches_only_the_signal_it_sits_on(client):
    base = seed(client)
    card = b_draft(client, base, "R3 품번 변경")
    other = {**PARTS, "R3": ("1k", "Resistor_SMD:R_0603_1608Metric", "SYN-R-1K-B", "0.5", "10")}
    card = read_in(client, card, [upload(client, "p17_bom_r3.csv", bom(other))])
    got = groups(card)
    assert "LED_EN" in got["recheck"] and "BTN" in got["keep"] and "UART_TX" in got["keep"]


def test_preview_writes_nothing_and_a_stale_preview_is_refused(client):
    card = ok(client.post(U, headers=H[KIM], json={"board": BOARD, "board_rev": "A판"}))
    ids = [upload(client, "p17_bom.csv", bom()), upload(client, "p17.net", netlist())]
    got = link(client, card, ids)
    assert got["ready"] and got["mcu"]["ref"] == "" and got["counts"]["parts"] == 6 and got["plan"]["add"] and got["formats"] == ["bom", "netlist"]
    assert ok(client.get(f"{U}/{card['baseline']['id']}", headers=H[KIM]))["items"] == []
    chosen = link(client, card, ids, mcu="U1")
    assert chosen["mcu"]["ref"] == "U1" and chosen["counts"]["signals"] == 4 and chosen["plan"]["print"] != got["plan"]["print"]
    link(client, card, ids, "apply", code=409, print=got["plan"]["print"], mcu="U1")  # 본 것과 다른 내용은 넣지 않는다
    done = link(client, card, ids, "apply", print=chosen["plan"]["print"], mcu="U1")
    assert len(done["items"]) == 10
    log = [r for r in ok(client.get("/api/changes", headers=H[LEAD], params={"project_id": P}))["items"] if r["entity"] == "baseline"]
    assert log[0]["verb"] == "회로 자료 읽기" and "추가 10" in log[0]["summary"]


def test_unreadable_files_and_units_are_reported_in_the_preview(client):
    card = ok(client.post(U, headers=H[KIM], json={"board": BOARD, "board_rev": "A판"}))
    ids = [upload(client, "p17.kicad_pcb", b"(kicad_pcb (version 2024))"), upload(client, "pos.csv", b"Ref,Val,Package,PosX,PosY,Rot,Side\nR3,1k,R,1,2,0,top\n")]
    got = link(client, card, ids)
    assert "KiCad 원본" in got["files"][0]["error"] and got["files"][1]["unit_missing"] and got["unit_needed"]
    assert link(client, card, ids, unit="mm")["unit_needed"] is False


def test_rights_and_sealed_baselines(client):
    base = seed(client)
    ids = [upload(client, "p17_bom.csv", bom())]
    link(client, base, ids, code=409)  # 승인본에는 읽어 넣지 않는다
    ok(client.put("/api/admin/permissions", headers=H[LEAD], json={"member": {"edit_project_plans": False}}))
    card = ok(client.post(U, headers=H[LEAD], json={"board": "", "board_rev": "B판", "from_id": base["baseline"]["id"], "reason": "권한 시험"}))
    assert client.post(f"{U}/{card['baseline']['id']}/link/preview", headers=H[KIM], json={"inputs": ids}).status_code == 403


def test_pin_nets_stay_out_of_the_ai_prompt(client):
    seed(client)
    text = client.engine.baseline_text(P)
    assert "U1 10번 · PA5" in text and "핀 연결" not in text and "SYN-J-04" in text

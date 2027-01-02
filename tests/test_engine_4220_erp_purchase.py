"""Engine 4.22.0: ERP 대응표 · 부족량 · 구매 품의 초안 · 부분 검수 · 이카운트 연결 (통합 실행계획안 12장 · 13장 ERP-01, ADR 076).

자료는 모두 합성이다. 「P17 B판 시험기 5대」, 표시 부품 A · 커넥터 B 와 금액은 계획안 12장 4절의 가상 예시이고,
품목코드 · 창고 · 거래처 · 전표 번호 · 이카운트 응답은 이 파일이 만든 가짜 값이다. 실제 이카운트에는 연결하지 않는다.
"""
from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from core import erp_purchase as ep
from core.api_server import create_app
from core.ecount_client import EcountClient, EcountConfig, EcountError, purchase_lines
from core.erp_purchase import ErpConflict, ErpStore
from core.part_key import norm_maker, norm_mpn, part_key, same_part

from .conftest import make_engine

P, BOARD = "p17", "P17"
LEAD, KIM = "lead@example.com", "kim@example.com"
H = {e: {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, KIM)}
KA, KB = part_key("Maker A Inc.", "DISP-100"), part_key("Maker B", "CONN-4P")
BOM = [{"key": KA, "per_board": 2, "name": "표시 부품", "mpn": "DISP-100"}, {"key": KB, "per_board": 1, "name": "커넥터", "mpn": "CONN-4P"}]
MAPS = {"item": [{"manufacturer": "Maker A", "mpn": "DISP-100", "erp_code": "P-0001", "erp_name": "표시 부품", "unit": "EA"},
                 {"manufacturer": "Maker B", "mpn": "CONN-4P", "erp_code": "P-0002", "erp_name": "커넥터", "unit": "EA"}],
        "warehouse": [{"warehouse": "W10", "usable": "Y"}, {"warehouse": "W90", "usable": "N"}],
        "cost": [{"project": P, "dept_code": "D100", "cost_code": "C-17"}],
        "form": [{"form_id": "F1", "field": "제목", "required": "Y"}, {"form_id": "F1", "field": "금액", "required": "Y"}]}
QUOTE = {"id": "q1", "vendor": "가상상사", "quote_no": "Q-1", "date": "2027-01-02", "currency": "KRW", "supply_total": "26,000", "tax": "2,600",
         "shipping": "0", "total": "28,600",
         "lines": [{"mpn": "DISP-100", "manufacturer": "Maker A", "qty": "10", "unit_price": "1,200", "moq": "10", "multiple": "10", "lead_days": "7"},
                   {"mpn": "CONN-4P", "manufacturer": "Maker B", "qty": "4", "unit_price": "3500", "moq": "1", "multiple": "1", "lead_days": "5"}]}


def case_data(**over):
    d = {"builds": 5, "needed_by": "2027-02-01", "purpose": "버튼 동작과 조립성 확인", "approval_line": "팀장-본부장", "form_id": "F1",
         "stock": {"as_of": "2027-01-02T09:00", "rows": [{"erp_code": "P-0001", "warehouse": "W10", "on_hand": "4", "reserved": "1"},
                                                         {"erp_code": "P-0001", "warehouse": "W90", "on_hand": "50"},
                                                         {"erp_code": "P-0002", "warehouse": "W10", "on_hand": "1", "reserved": "0"}]},
         "incoming": [{"erp_code": "P-0001", "qty": "2", "due": "2027-01-20", "state": "확정", "assigned": "Y"}],
         "quotes": [json.loads(json.dumps(QUOTE))],
         "prev": [{"mpn": "DISP-100", "manufacturer": "Maker A", "unit_price": "1100", "moq": "10"},
                  {"mpn": "CONN-4P", "manufacturer": "Maker B", "unit_price": "3500", "moq": "1"}]}
    d.update(over)
    return d


def calc(data=None, bom=BOM, maps=MAPS, **kw):
    return ep.compute(data or case_data(), bom, maps, project_id=P, board=BOARD, board_rev="B", **kw)


def line(r, key):
    return next(ln for ln in r["lines"] if ln["key"] == key)


# ================================================================ 공통 품번 열쇠 (HW-01 과 같이 씀)
def test_part_key_keeps_punctuation_and_only_trims_maker_suffixes():
    assert norm_mpn(" lm358 dr ") == "LM358DR" and norm_mpn("LM358-DR") == "LM358-DR"  # 하이픈은 품번의 일부
    assert norm_maker("Texas Instruments, Inc.") == "TEXASINSTRUMENTS" and norm_maker("") == "?"
    assert part_key("Maker A Inc.", "disp-100") == "MAKERA|DISP-100"
    assert part_key("Maker A", "DISP-100", "Tape & Reel") == "MAKERA|DISP-100|REEL" and part_key("x", "") == ""
    assert same_part("MAKERA|DISP-100", "MAKERA|DISP-100|REEL") == "package"
    assert same_part("?|DISP-100", "MAKERA|DISP-100") == "maker?" and same_part("MAKERB|DISP-100", "MAKERA|DISP-100") == ""


# ================================================================ 12장 4절: A · B 예시를 끝까지
def test_plan_example_shortage_suggestion_money_and_body():
    r = calc()
    a, b = line(r, KA), line(r, KB)
    assert (a["gross"], a["available"], a["incoming"]["certain"], a["net"], a["suggest"], a["leftover"]) == (10, 3, 2, 5, 10, 5)
    assert (b["gross"], b["available"], b["incoming"]["certain"], b["net"], b["suggest"], b["leftover"]) == (5, 1, 0, 4, 4, 0)
    assert (a["supply"], b["supply"], a["leftover_amount"], a["prev_diff"], b["prev_diff"]) == ("12000", "14000", "6000", "1000", "0")
    m = r["money"]
    assert (m["supply"], m["tax"], m["total"], m["leftover"], m["prev_diff"]) == ("26000", "2600", "28600", "6000", "1000")
    assert [s["warehouse"] for s in a["stock"]["rows"] if not s["used"]] == ["W90"]  # 쓰지 않는 창고는 빼고 까닭을 남긴다
    f = {x["key"]: x for x in r["form"]["fields"]}
    assert f["title"]["value"] == "P17 B판 시험기 5대분 표시 부품·커넥터 구매 요청"
    assert f["amount"]["value"] == "공급가 26,000원, 기재 세액 2,600원, 합계 28,600원" and f["dept"]["value"] == "D100 · C-17"
    assert r["form"]["ready"] and all(not x["holds"] for x in f.values())
    assert r["form"]["body"] == ("P17 B판 시험기 5대의 버튼 동작과 조립성 확인을 위해 표시 부품 10개와 커넥터 4개 구매를 요청드립니다. "
                                 "기존 재고와 배정된 입고 예정분을 반영했습니다. 표시 부품은 최소 주문 단위로 인해 5개가 남습니다. "
                                 "총 견적액은 28,600원이며 이전 단가 기준 대비 공급가가 1,000원 증가했습니다.")


def test_available_source_is_not_reduced_by_reservations_twice():
    stock = {"as_of": "t", "rows": [{"erp_code": "P-0001", "warehouse": "W10", "on_hand": "4", "reserved": "1", "available": "3"}]}
    assert line(calc(case_data(stock=stock)), KA)["available"] == 3
    flag = {"as_of": "t", "source_available": True, "rows": [{"erp_code": "P-0001", "warehouse": "W10", "on_hand": "3", "reserved": "1"}]}
    assert line(calc(case_data(stock=flag)), KA)["available"] == 3  # 원본이 가용량이면 예약을 다시 빼지 않는다


def test_uncertain_incoming_shows_two_cases_and_late_or_other_orders_are_named():
    inc = [{"erp_code": "P-0001", "qty": "2", "due": "2027-01-20", "state": "미확정", "assigned": "Y"},
           {"erp_code": "P-0001", "qty": "3", "due": "2027-03-01", "state": "확정", "assigned": "Y"},
           {"erp_code": "P-0002", "qty": "4", "due": "2027-01-10", "state": "확정", "assigned": "N"}]
    r = calc(case_data(incoming=inc))
    a, b = line(r, KA), line(r, KB)
    assert r["two_cases"] and (a["net"], a["suggest"]) == (7, 10) and a["alt"] == {"net": 5, "suggest": 10}
    assert any("늦게" in h for h in a["holds"]) and any("중복 발주" in h for h in b["holds"])
    assert "지연되는 경우를 기준으로" in r["form"]["body"]


def test_one_to_many_item_waits_for_a_choice_and_package_only_is_a_candidate():
    maps = {**MAPS, "item": [*MAPS["item"], {"manufacturer": "Maker A", "mpn": "DISP-100", "package": "reel", "erp_code": "P-0001R", "unit": "REEL", "per_unit": "1000"}]}
    a = line(calc(maps=maps), KA)
    assert a["erp"]["code"] == "" and "후보가 2개" in a["holds"][0] and [c["match"] for c in a["erp"]["candidates"]] == ["same", "package"]
    assert not calc(maps=maps)["form"]["ready"]
    chosen = line(calc(case_data(choose={KA: "P-0001"}), maps=maps), KA)
    assert chosen["erp"]["code"] == "P-0001" and not chosen["holds"]
    unmapped = line(calc(maps={**MAPS, "item": MAPS["item"][1:]}), KA)
    assert unmapped["holds"][0] == "ERP 품목코드가 연결되지 않았습니다." and unmapped["available"] == 0


def test_erp_unit_conversion_and_a_quantity_that_does_not_divide():
    maps = {**MAPS, "item": [{**MAPS["item"][0], "unit": "BOX", "per_unit": "10"}, MAPS["item"][1]]}
    stock = {"as_of": "t", "rows": [{"erp_code": "P-0001", "warehouse": "W10", "on_hand": "1"}]}  # 1 BOX = 10개
    a = line(calc(case_data(stock=stock, incoming=[]), maps=maps), KA)
    assert a["available"] == 10 and a["net"] == 0 and a["suggest"] == 0
    a2 = line(calc(case_data(stock={"as_of": "t", "rows": []}, incoming=[]), maps=maps), KA)
    assert a2["suggest"] == 10 and a2["erp"]["qty"] == "1" and not any("나누어" in h for h in a2["holds"])
    maps3 = {**maps, "item": [{**maps["item"][0], "per_unit": "3"}, MAPS["item"][1]]}
    assert any("나누어떨어지지" in h for h in line(calc(case_data(stock={"as_of": "t", "rows": []}, incoming=[]), maps=maps3), KA)["holds"])


def test_quote_totals_that_disagree_hold_the_amount():
    bad = {**QUOTE, "supply_total": "25,000"}
    r = calc(case_data(quotes=[bad]))
    amount = next(x for x in r["form"]["fields"] if x["key"] == "amount")
    assert any("행 합계 26,000원, 견적서 공급가 25,000원" in h for h in amount["holds"]) and not r["form"]["ready"]
    no_tax = calc(case_data(quotes=[{**QUOTE, "tax": "", "total": ""}]))
    assert any("세액" in h for h in next(x for x in no_tax["form"]["fields"] if x["key"] == "amount")["holds"]) and no_tax["money"]["total"] is None
    more = calc(case_data(builds=6))  # 제안 수량이 견적 수량과 달라진다
    assert not more["money"]["same_as_quote"] and more["money"]["total"] is None
    assert any("다시 견적" in h for h in next(x for x in more["form"]["fields"] if x["key"] == "amount")["holds"])


def test_quotes_are_sorted_by_price_only_when_every_condition_matches():
    q2 = {**QUOTE, "id": "q2", "total": "27,500"}
    assert ep.compare_quotes([QUOTE, q2]) == {"sorted": True, "order": ["q2", "q1"], "differs": []}
    q3 = {**q2, "lines": [{**QUOTE["lines"][0], "moq": "1"}, QUOTE["lines"][1]]}
    got = ep.compare_quotes([QUOTE, q3])
    assert not got["sorted"] and got["order"] == ["q1", "q2"] and got["differs"] == ["최소 주문"]
    q4 = {**q2, "tax_included": True, "currency": "USD"}
    assert set(ep.compare_quotes([QUOTE, q4])["differs"]) >= {"결제 통화", "세금 포함 여부"}


def test_partial_receipt_difference_against_the_invoice():
    r = calc()
    rc = ep.receipt_check(r, {"lines": {KA: 10, KB: 3}, "invoice": {"doc_no": "INV-1", "supply": "26000"}})
    assert (rc["received_supply"], rc["invoice_supply"], rc["diff"]) == ("22500", "26000", "3500")
    assert [(x["received"], x["outstanding"]) for x in rc["rows"]] == [(10, 0), (3, 1)] and not rc["complete"]
    assert any("3,500원 차이" in n for n in rc["notes"])
    no_doc = ep.receipt_check(r, {"lines": {KA: 10, KB: 4}, "invoice": {"supply": "26000"}})
    assert no_doc["diff"] == "0" and any("견적서로 증빙을 대신하지 않습니다" in n for n in no_doc["notes"])


def test_drift_after_a_saved_draft_shows_before_and_after():
    r = calc()
    saved = ep.snapshot(r)
    assert ep.drift(saved, r) == []
    cheaper = json.loads(json.dumps(QUOTE))
    cheaper["lines"][0]["unit_price"] = "1,100"
    after = calc(case_data(quotes=[cheaper]))
    d = ep.drift(saved, after)
    assert d[0]["key"] == KA and d[0]["before"]["supply"] == "12000" and d[0]["after"]["supply"] == "11000"


def test_reading_tables_with_korean_headers_and_cp949():
    data = "품목코드,창고,실재고,예약수량\nP-0001,W10,4,1\n".encode("cp949")
    t = ep.read_table("stock", data)
    assert t["rows"] == [{"erp_code": "P-0001", "warehouse": "W10", "on_hand": "4", "reserved": "1"}]
    with pytest.raises(ep.ReadError, match="품목코드"):
        ep.read_table("stock", "창고,실재고\nW10,4\n".encode())
    with pytest.raises(ValueError, match="조회 시각"):
        ep.case_table("stock", t["rows"])
    with pytest.raises(ValueError, match="두 번"):
        ep.validate_map("item", [MAPS["item"][0], MAPS["item"][0]])


def test_export_rows_use_erp_units():
    maps = {**MAPS, "item": [{**MAPS["item"][0], "unit": "BOX", "per_unit": "10"}, MAPS["item"][1]]}
    d = case_data(warehouse="W10", vendor_code="V-9", stock={"as_of": "t", "rows": []}, incoming=[])
    rows = ep.export_rows(calc(d, maps=maps), d, maps, "abcdef123456")
    assert rows[0][:6] == ["품목코드", "품목명", "수량", "단위", "단가", "공급가액"]
    assert rows[1][:8] == ["P-0001", "표시 부품", "1", "BOX", "12000", "12000", "W10", "V-9"]


# ================================================================ 저장: 판 번호 · ERP 번호 · 등록 작업
@pytest.fixture
def store(settings):
    settings.ensure_dirs()
    return ErpStore(settings.db_path)


def test_map_versions_external_numbers_and_locks(store):
    store.put_map("item", MAPS["item"], expected_version=0, by=LEAD)
    with pytest.raises(ErpConflict):
        store.put_map("item", MAPS["item"], expected_version=0, by=LEAD)
    c = store.create(P, by=KIM, data=case_data())
    with pytest.raises(ErpConflict, match="초안"):
        store.set_external(P, c["id"], expected_version=c["version"], by=KIM, number="구매-1")
    c = store.save_draft(P, c["id"], expected_version=c["version"], by=KIM, snap=ep.snapshot(calc()))
    c = store.set_external(P, c["id"], expected_version=c["version"], by=KIM, number="구매-1")
    assert c["external_source"] == "user"
    with pytest.raises(ErpConflict, match="수량"):
        store.update(P, c["id"], expected_version=c["version"], by=KIM, changes={"builds": 6})
    assert store.update(P, c["id"], expected_version=c["version"], by=KIM, changes={"purpose": "바뀐 목적"})["data"]["purpose"] == "바뀐 목적"
    d = store.create(P, by=KIM, data=case_data())
    d = store.save_draft(P, d["id"], expected_version=d["version"], by=KIM, snap=ep.snapshot(calc()))
    with pytest.raises(ErpConflict, match="중복"):
        store.set_external(P, d["id"], expected_version=d["version"], by=KIM, number="구매-1")


def test_a_write_with_unknown_result_blocks_resend_until_a_person_resolves(store):
    c = store.create(P, by=KIM, data=case_data())
    j = store.job_begin(P, c["id"], "purchase", request_print="x", by=LEAD, mode="test")
    with pytest.raises(ErpConflict, match="보내는 중"):
        store.job_begin(P, c["id"], "purchase", request_print="x", by=LEAD, mode="test")
    store.job_end(j, "unknown", error="끊김")
    with pytest.raises(ErpConflict, match="결과를 아직 모릅니다"):
        store.job_begin(P, c["id"], "purchase", request_print="x", by=LEAD, mode="test")
    assert store.job_resolve(c["id"], j, registered=False, slip_no="", by=LEAD)["state"] == "failed"
    j2 = store.job_begin(P, c["id"], "purchase", request_print="x", by=LEAD, mode="test")
    assert j2 != j


def test_quotes_are_merged_by_file_or_number_not_by_amount():
    q = {**QUOTE, "sha256": "aa"}
    same_file, note = ep.merge_quote([q], {**QUOTE, "id": "new", "sha256": "aa"})
    assert len(same_file) == 1 and "같은 견적 파일" in note
    same_no, note = ep.merge_quote([q], {**QUOTE, "id": "new", "sha256": "bb"})
    assert len(same_no) == 1 and "견적번호" in note
    other, note = ep.merge_quote([q], {**QUOTE, "id": "new", "sha256": "cc", "quote_no": "Q-2"})  # 금액만 같으면 따로 둔다
    assert len(other) == 2 and note == ""


# ================================================================ 가짜 이카운트
class FakeEcount:
    """이카운트 V2 형식을 흉내 내는 가짜 서버. 주소와 칸 이름은 실제 매뉴얼로 확인하기 전의 가정이다."""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.expire_once = False
        self.drop_purchase = False
        self.saved: list[dict] = []
        self.sessions = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path, body = request.url.path, json.loads(request.content or b"{}")
        self.calls.append((f"{request.url.host}{path}", body))
        if path.endswith("/Zone"):
            return httpx.Response(200, json={"Status": "200", "Data": {"ZONE": "CC"}})
        if path.endswith("/OAPILogin"):
            if body.get("API_CERT_KEY") != "test-key-123":
                return httpx.Response(200, json={"Status": "500", "Error": {"Code": "204", "Message": "인증키 test-key-123 가 맞지 않습니다"}})
            self.sessions += 1
            return httpx.Response(200, json={"Status": "200", "Data": {"Datas": {"SESSION_ID": f"sess{self.sessions}"}}})
        if self.expire_once:
            self.expire_once = False
            return httpx.Response(200, json={"Status": "500", "Error": {"Message": "Session expired"}})
        if path.endswith("ByLocation"):
            code = body["PROD_CD"]
            rows = {"P-0001": [{"PROD_CD": "P-0001", "WH_CD": "W10", "BAL_QTY": "3"}, {"PROD_CD": "P-0001", "WH_CD": "W90", "BAL_QTY": "40"}],
                    "P-0002": [{"PROD_CD": "P-0002", "WH_CD": "W10", "BAL_QTY": "0"}]}.get(code, [])
            return httpx.Response(200, json={"Status": "200", "Data": {"Result": rows}})
        if path.endswith("GetPurchasesOrderList"):
            return httpx.Response(200, json={"Status": "200", "Data": {"Result": [
                {"ORD_NO": "PO-7", "PROD_CD": "P-0001", "QTY": "5", "REMAIN_QTY": "2", "TIME_DATE": "20270120", "CUST": "V-9"}]}})
        if path.endswith("GetBasicProductsList"):
            return httpx.Response(200, json={"Status": "200", "Data": {"Result": [
                {"PROD_CD": "P-0001", "PROD_DES": "표시 부품", "SIZE_DES": "DISP100", "UNIT": "EA"},
                {"PROD_CD": "P-0009", "PROD_DES": "기타", "SIZE_DES": "", "UNIT": "EA"}]}})
        if path.endswith("SavePurchases"):
            if self.drop_purchase:
                raise httpx.ReadError("connection reset")
            self.saved.append(body)
            return httpx.Response(200, json={"Status": "200", "Data": {"SuccessCnt": len(body["PurchasesList"]), "FailCnt": 0, "SlipNos": ["20270105-1"]}})
        return httpx.Response(404, json={"Status": "404"})


def ecount(fake, **over):
    cfg = EcountConfig.from_env({"ECOUNT_COM_CODE": "000000", "ECOUNT_USER_ID": "API_USER", "ECOUNT_API_CERT_KEY": "test-key-123", **over})
    return EcountClient(cfg, transport=httpx.MockTransport(fake))


def test_client_uses_the_test_server_by_default_and_relogs_once_on_expiry():
    fake = FakeEcount()
    c = ecount(fake)
    assert c.cfg.mode == "test" and not c.cfg.write and "test-key-123" not in json.dumps(c.cfg.public())
    rows = c.stock_by_warehouse(["P-0001"], "20270102")
    assert rows[0] == {"erp_code": "P-0001", "warehouse": "W10", "warehouse_name": "", "on_hand": "3", "reserved": ""}
    assert fake.calls[0][0] == "oapi.ecount.com/OAPI/V2/Zone" and fake.calls[1][0].startswith("sboapicc.ecount.com")
    fake.expire_once = True
    assert c.stock_by_warehouse(["P-0002"], "20270102")[0]["on_hand"] == "0" and fake.sessions == 2
    live = ecount(FakeEcount(), ECOUNT_MODE="live", ECOUNT_ZONE="cc")
    live.products()
    assert live._host() == "https://oapicc.ecount.com"


def test_client_never_echoes_the_key_and_refuses_writes_unless_enabled():
    bad = ecount(FakeEcount(), ECOUNT_API_CERT_KEY="wrong-key")
    with pytest.raises(EcountError) as exc:
        bad.products()
    assert "wrong-key" not in str(exc.value)
    fake = FakeEcount()
    with pytest.raises(EcountError, match="ECOUNT_WRITE"):
        ecount(fake).save_purchase([{"PROD_CD": "P-0001"}])
    assert not fake.saved
    fake.drop_purchase = True
    with pytest.raises(EcountError) as lost:
        ecount(fake, ECOUNT_WRITE="1").save_purchase([{"PROD_CD": "P-0001"}])
    assert lost.value.unknown and "다시 보내지 않습니다" in str(lost.value)
    assert ecount(FakeEcount(), ECOUNT_PATHS='{"purchase": "/X/Save", "bad": "/y", "stock": "nope"}').cfg.paths["purchase"] == "/X/Save"


def test_purchase_lines_use_received_quantities_in_erp_units():
    r = calc(case_data(vendor_code="V-9", warehouse="W10"))
    rc = ep.receipt_check(r, {"lines": {KA: 10, KB: 3}, "invoice": {"doc_no": "INV-1", "supply": "22500"}})
    got = purchase_lines(r, rc, {"vendor_code": "V-9", "warehouse": "W10"}, io_date="2027-01-05", case_id="abcdef123456")
    assert [(x["PROD_CD"], x["QTY"], x["PRICE"], x["SUPPLY_AMT"]) for x in got] == [("P-0001", "10", "1200", "12000"), ("P-0002", "3", "3500", "10500")]
    assert got[0]["IO_DATE"] == "20270105" and got[0]["CUST"] == "V-9" and got[0]["WH_CD"] == "W10"


# ================================================================ 서버 주소
@pytest.fixture
def client(settings):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="구매 팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(KIM, display_name="김구매", role="member", discipline="hw")
    engine.bb.get_project(P, "합성 과제")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def ok(res, code=200):
    assert res.status_code == code, f"{res.status_code} {res.text[:300]}"
    return res.json()


def board(client, parts):
    bs = client.engine.baselines
    b = bs.open(P, BOARD, "B", KIM)
    for ref, (mpn, maker) in parts.items():
        bs.put_item(P, b["id"], ref, {"kind": "part", "title": ref, "fields": {"mpn": mpn, "manufacturer": maker, "value": {"DISP-100": "표시 부품"}.get(mpn, "커넥터")},
                                      "new": True}, KIM)
    return bs.approve(P, b["id"], bs.review(bs.get(P, b["id"]))["fingerprint"], LEAD, "lead", note="합성 시험")


def csv_file(text: str):
    return {"file": ("t.csv", text.encode("utf-8"))}


def test_the_whole_case_through_the_server(client):
    board(client, {"U1": ("DISP-100", "Maker A"), "U2": ("DISP-100", "Maker A"), "J2": ("CONN-4P", "Maker B")})
    ok(client.post("/api/erp/map/item?apply=true&expected_version=0", headers=H[KIM],
                   files=csv_file("제조사,품번,품목코드\nMaker A,DISP-100,P-0001\n")), 403)  # 팀원은 대응표를 바꾸지 못한다
    prev = ok(client.post("/api/erp/map/item", headers=H[LEAD], files=csv_file("제조사,품번,품목코드,품목명,단위\nMaker A,DISP-100,P-0001,표시 부품,EA\nMaker B,CONN-4P,P-0002,커넥터,EA\n")))
    assert prev["count"] == 2 and ok(client.get("/api/erp/map", headers=H[KIM]))["tables"][1]["version"] == 0  # 미리보기는 저장하지 않는다
    for kind, text in (("item", "제조사,품번,품목코드,품목명,단위\nMaker A,DISP-100,P-0001,표시 부품,EA\nMaker B,CONN-4P,P-0002,커넥터,EA\n"),
                       ("warehouse", "창고,사용\nW10,Y\nW90,N\n"), ("vendor", "거래처코드,거래처\nV-9,가상상사\n"), ("cost", "과제,부서코드,비용코드\np17,D100,C-17\n"), ("form", "서식,칸,필수\nF1,제목,Y\nF1,금액,Y\n")):
        ok(client.post(f"/api/erp/map/{kind}?apply=true&expected_version=0", headers=H[LEAD], files=csv_file(text)))
    home = ok(client.get(f"/api/projects/{P}/purchase", headers=H[KIM]))
    assert home["boards"][0]["board"] == BOARD and home["grade"]["code"] == "A" and home["access"] == {"edit": True, "manage": False}
    c = ok(client.post(f"/api/projects/{P}/purchase", headers=H[KIM], json={"board": BOARD, "builds": 5, "purpose": "버튼 동작과 조립성 확인",
                                                                          "needed_by": "2027-02-01"}))
    cid, v = c["case"]["id"], c["case"]["version"]
    assert [ln["per_board"] for ln in c["result"]["lines"]] == [2, 1]
    c = ok(client.post(f"/api/projects/{P}/purchase/{cid}/tables/stock?expected_version={v}&as_of=2027-01-02T09:00", headers=H[KIM],
                       files=csv_file("품목코드,창고,실재고,예약수량\nP-0001,W10,4,1\nP-0001,W90,50,0\nP-0002,W10,1,0\n")))
    c = ok(client.post(f"/api/projects/{P}/purchase/{cid}/rows/incoming", headers=H[KIM], json={
        "expected_version": c["case"]["version"], "rows": [{"erp_code": "P-0001", "qty": "2", "due": "2027-01-20", "state": "확정", "assigned": "Y"}]}))
    head = json.dumps({k: QUOTE[k] for k in ("vendor", "quote_no", "date", "currency", "supply_total", "tax", "shipping", "total")})
    c = ok(client.post(f"/api/projects/{P}/purchase/{cid}/tables/quote?expected_version={c['case']['version']}&header={head}", headers=H[KIM],
                       files=csv_file("제조사,품번,수량,단가,최소주문,주문배수,납기\nMaker A,DISP-100,10,1200,10,10,7\nMaker B,CONN-4P,4,3500,1,1,5\n")))
    c = ok(client.patch(f"/api/projects/{P}/purchase/{cid}", headers=H[KIM], json={"expected_version": c["case"]["version"],
                                                                                  "set": {"form_id": "F1", "approval_line": "팀장-본부장", "evil": 1}}))
    assert "evil" not in c["case"]["data"] and c["result"]["money"]["total"] == "28600" and c["result"]["form"]["ready"]
    ok(client.post(f"/api/projects/{P}/purchase/{cid}/draft", headers=H[KIM], json={"expected_version": c["case"]["version"], "print": "old"}), 409)
    c = ok(client.post(f"/api/projects/{P}/purchase/{cid}/draft", headers=H[KIM], json={"expected_version": c["case"]["version"], "print": c["result"]["print"]}))
    assert c["case"]["draft"]["money"]["total"] == "28600" and c["drift"] == []
    csv_out = client.get(f"/api/projects/{P}/purchase/{cid}/export?fmt=csv", headers=H[KIM])
    assert csv_out.status_code == 200 and "P-0001,표시 부품,10,EA,1200,12000" in csv_out.text
    md = client.get(f"/api/projects/{P}/purchase/{cid}/export?fmt=md", headers=H[KIM]).text
    assert "연결 등급 A" in md and "28,600원" in md
    # 부분 검수
    c = ok(client.post(f"/api/projects/{P}/purchase/{cid}/rows/receipt", headers=H[KIM], json={"expected_version": c["case"]["version"],
                                                                                               "rows": [{"erp_code": "P-0001", "received": "10"}, {"erp_code": "P-0002", "received": "3"}]}))
    c = ok(client.patch(f"/api/projects/{P}/purchase/{cid}", headers=H[KIM], json={"expected_version": c["case"]["version"],
                                                                                  "set": {"receipt_invoice": {"doc_no": "INV-1", "supply": "26000"}}}))
    assert c["receipt"]["diff"] == "3500"
    # 이카운트: 동기화 · 미리보기 · 등록
    fake = FakeEcount()
    client.app.state.ecount = ecount(fake, ECOUNT_WRITE="1")
    c = ok(client.post(f"/api/projects/{P}/purchase/{cid}/ecount/sync", headers=H[KIM], json={"expected_version": c["case"]["version"]}))
    a = next(ln for ln in c["result"]["lines"] if ln["erp"]["code"] == "P-0001")
    assert a["available"] == 3 and a["incoming"]["uncertain"] == 2 and c["result"]["two_cases"]  # 발주서는 사람이 배정하기 전까지 불확실
    assert [d["key"] for d in c["drift"]][0].endswith("CONN-4P")  # 저장한 초안 뒤 커넥터 재고가 줄어든 것을 보인다
    ok(client.patch(f"/api/projects/{P}/purchase/{cid}", headers=H[KIM], json={"expected_version": c["case"]["version"],
                                                                              "set": {"vendor_code": "V-9", "warehouse": "W10"}}))
    pv = ok(client.get(f"/api/projects/{P}/purchase/{cid}/ecount/purchase?io_date=2027-01-05", headers=H[KIM]))
    assert pv["mode"] == "테스트 서버" and [x["QTY"] for x in pv["lines"]] == ["10", "3"] and not pv["can_register"]
    ok(client.post(f"/api/projects/{P}/purchase/{cid}/ecount/purchase", headers=H[KIM], json={"print": pv["print"], "io_date": "2027-01-05"}), 403)
    ok(client.post(f"/api/projects/{P}/purchase/{cid}/ecount/purchase", headers=H[LEAD], json={"print": "other", "io_date": "2027-01-05"}), 409)
    assert not fake.saved
    # 5.0 단위 19: 구매 코드 확인 전에는 보내지 않는다
    blocked = client.post(f"/api/projects/{P}/purchase/{cid}/ecount/purchase", headers=H[LEAD], json={"print": pv["print"], "io_date": "2027-01-05"})
    assert blocked.status_code == 409 and "codes_unconfirmed" in blocked.text and not fake.saved
    assert pv["codes"]["ok"] and not pv["codes"]["confirmed"]
    cur = ok(client.get(f"/api/projects/{P}/purchase/{cid}", headers=H[KIM]))
    ok(client.post(f"/api/projects/{P}/purchase/{cid}/codes", headers=H[KIM], json={"expected_version": cur["case"]["version"],
                                                                                  "print": cur["result"]["codes"]["print"]}))
    fake.drop_purchase = True
    ok(client.post(f"/api/projects/{P}/purchase/{cid}/ecount/purchase", headers=H[LEAD], json={"print": pv["print"], "io_date": "2027-01-05"}), 409)
    fake.drop_purchase = False
    again = client.post(f"/api/projects/{P}/purchase/{cid}/ecount/purchase", headers=H[LEAD], json={"print": pv["print"], "io_date": "2027-01-05"})
    assert again.status_code == 409 and "결과를 아직 모릅니다" in again.text and not fake.saved  # 결과 미확인이면 다시 보내지 않는다
    job = ok(client.get(f"/api/projects/{P}/purchase/{cid}", headers=H[KIM]))["jobs"][0]
    ok(client.post(f"/api/projects/{P}/purchase/{cid}/ecount/jobs/{job['id']}/resolve", headers=H[LEAD], json={"registered": False}))
    done = ok(client.post(f"/api/projects/{P}/purchase/{cid}/ecount/purchase", headers=H[LEAD], json={"print": pv["print"], "io_date": "2027-01-05"}))
    assert done["case"]["external_no"] == "20270105-1" and done["case"]["external_source"] == "ecount" and len(fake.saved) == 1
    ok(client.post(f"/api/projects/{P}/purchase/{cid}/ecount/purchase", headers=H[LEAD], json={"print": pv["print"], "io_date": "2027-01-05"}), 409)
    st = ok(client.get("/api/erp/ecount", headers=H[KIM]))
    assert st["mode"] == "test" and st["key_set"] and "test-key-123" not in json.dumps(st)


def test_item_candidates_come_from_ecount_but_are_never_linked_automatically(client):
    board(client, {"U1": ("DISP-100", "Maker A")})
    client.app.state.ecount = ecount(FakeEcount())
    c = ok(client.post(f"/api/projects/{P}/purchase", headers=H[KIM], json={"board": BOARD, "builds": 1}))
    got = ok(client.get(f"/api/projects/{P}/purchase/{c['case']['id']}/ecount/items", headers=H[KIM]))
    assert [x["erp_code"] for x in got["lines"][0]["candidates"]] == ["P-0001"]
    assert ok(client.get("/api/erp/map", headers=H[KIM]))["tables"][1]["rows"] == []
    ok(client.post("/api/erp/map/item/link", headers=H[KIM], json={"expected_version": 0, "links": [{"mpn": "DISP-100", "manufacturer": "Maker A", "erp_code": "P-0001"}]}), 403)
    meta = ok(client.post("/api/erp/map/item/link", headers=H[LEAD], json={"expected_version": 0, "links": [{"mpn": "DISP-100", "manufacturer": "Maker A", "erp_code": "P-0001"}]}))
    assert meta["rows"] == 1
    c2 = ok(client.get(f"/api/projects/{P}/purchase/{c['case']['id']}", headers=H[KIM]))
    assert c2["result"]["lines"][0]["erp"]["code"] == "P-0001" and c2["result"]["lines"][0]["erp"]["unit"] == "EA"

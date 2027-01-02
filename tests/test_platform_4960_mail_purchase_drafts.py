"""Platform 4.96.0 · Engine 4.32.0: 주소록 추천 · 공유 사본 메일 초안 · 공개 범위 확인 · 구매 코드 확인 (5.0 설계안 작업 단위 19, ADR 098).

완료 조건(16.1): 수신자와 첨부 공개 범위 또는 구매 코드 확인.
자료 · 계정 · 과제 · 거래처 · 코드는 모두 합성이다. 실제 메일은 보내지 않는다(가짜 SMTP). 이카운트에는 연결하지 않는다.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from core import erp_purchase as ep
from core import mail_scope as ms
from core.mail_scope import MailScopeError, Reader

from .test_engine_4220_erp_purchase import BOM, MAPS, calc, case_data, client  # noqa: F401
from .test_platform_4900_share_snapshot import body, world  # noqa: F401 — 07 의 합성 개인방 · 사본 준비를 그대로 쓴다
from .test_v092 import KIM, KIM_H, LEE, LEE_H

LEAD = "lead@example.com"
LEAD_H = {**KIM_H, "Cf-Access-Authenticated-User-Email": LEAD}
OUT = "partner@outside.example"


# ---------------------------------------------------------------- 초성
def test_chosung_matches_only_initial_queries():
    assert ms.chosung("홍길동") == "ㅎㄱㄷ" and ms.chosung("Kim 가상") == "kim ㄱㅅ"
    assert ms.is_chosung_query("ㅇㄱ") and ms.is_chosung_query("ㅇ ㄱ ㅅ")
    assert not ms.is_chosung_query("ㅇ") and not ms.is_chosung_query("이가") and not ms.is_chosung_query("ㅇ가")
    assert ms.chosung_match("ㅇㄱㅅ", "이가상") == 0 and ms.chosung_match("ㅇㄱ", "이가상") == 1 and ms.chosung_match("ㄱㅅ", "이가상") == 2
    assert ms.chosung_match("ㅂㅂ", "이가상") == 9


# ---------------------------------------------------------------- 공개 범위 판정(순수)
def reader(members=None, views=None, state="ok", domains=("company.example",)):
    members = members or {LEE: {"name": "이가상", "active": True}, "off@company.example": {"name": "퇴사가상", "active": False},
                          "nop@company.example": {"name": "권한없음", "active": True}}
    views = views if views is not None else {(LEE, "p1")}
    return Reader(member=lambda a: members.get(a), can_view=lambda a, p: (a, p) in views, org_domains=domains, source_state=lambda _s: state)


SCOPE = {"kind": "share_snapshot", "project_id": "p1", "snapshot_id": 7, "source": "S-7", "private": False, "label": "이 과제를 볼 수 있는 팀원 한정"}


def draft(to, cc="", scope=SCOPE, atts=({"name": "표시한 영역 1.png", "path": "/x/1.png", "scope": True},)):
    return {"to_addrs": to, "cc_addrs": cc, "scope": scope, "attachments": list(atts)}


def test_plain_mail_only_reports_external_and_never_asks():
    c = ms.evaluate(draft(f"{LEE}, {OUT}", scope=None, atts=()), reader())
    assert not c["need_ack"] and not c["blocked"] and c["external"] == [OUT]


def test_team_limited_copy_asks_once_per_recipient_and_attachment_set():
    rd = reader()
    ok = ms.evaluate(draft(LEE), rd)
    assert not ok["need_ack"] and ok["recipients"][0]["kind"] == "in_scope"
    ms.guard(ok, "")  # 범위 안이면 확인 없이 보낸다
    c = ms.evaluate(draft(LEE, cc=f"{OUT}, nop@company.example, boss@company.example, off@company.example"), rd)
    kinds = {r["address"]: r["kind"] for r in c["recipients"]}
    assert kinds == {LEE: "in_scope", OUT: "external", "nop@company.example": "no_access", "boss@company.example": "internal",
                     "off@company.example": "inactive"}
    assert c["need_ack"] and "범위 밖 4명" in c["summary"] and "첨부 1건" in c["summary"]
    with pytest.raises(MailScopeError) as e:
        ms.guard(c, "")
    assert e.value.code == "scope_ack"
    ms.guard(c, c["fingerprint"])  # 같은 확인이면 보낸다
    # 받는 사람 · 첨부가 하나라도 바뀌면 이전 확인은 쓸 수 없다
    assert ms.evaluate(draft(LEE, cc=OUT), rd)["fingerprint"] != c["fingerprint"]
    assert ms.evaluate(draft(LEE, cc=f"{OUT}, nop@company.example, boss@company.example, off@company.example", atts=()), rd)["fingerprint"] != c["fingerprint"]


def test_private_project_and_withdrawn_copy_cannot_be_acknowledged_away():
    priv = {**SCOPE, "private": True, "label": "이 비공개 과제에 참여한 팀원 한정"}
    c = ms.evaluate(draft(f"{LEE}, {OUT}", scope=priv), reader())
    assert c["blocked"][0]["code"] == "private_scope" and OUT in c["blocked"][0]["text"] and not c["need_ack"]
    with pytest.raises(MailScopeError) as e:
        ms.guard(c, c["fingerprint"])
    assert e.value.code == "scope_blocked"
    assert not ms.evaluate(draft(LEE, scope=priv), reader())["blocked"]  # 참여한 팀원에게는 보낸다
    w = ms.evaluate(draft(LEE), reader(state="withdrawn"))
    assert w["blocked"][0]["code"] == "source_withdrawn" and "철회" in w["blocked"][0]["text"]
    assert ms.evaluate(draft(LEE), reader(state="no_access"))["blocked"][0]["code"] == "source_no_access"


# ---------------------------------------------------------------- 구매 코드 확인(순수)
def test_purchase_codes_are_checked_line_by_line_against_the_company_map():
    maps = {**MAPS, "vendor": [{"vendor_code": "V-9", "vendor": "가상상사(주)"}, {"vendor_code": "V-8", "vendor": "다른가상"}]}
    r = calc(case_data(), maps=maps)
    codes = r["codes"]
    by = {(x["kind"], x["key"]): x for x in codes["rows"]}
    assert all(by[("item", k)]["status"] == "ok" for k in [ln["key"] for ln in r["lines"] if ln["suggest"]])
    assert by[("vendor", "")]["status"] == "pick" and "V-9" in by[("vendor", "")]["note"]  # 견적 거래처 이름으로 후보만 보인다
    assert by[("warehouse", "")]["status"] == "missing" and not codes["ok"] and codes["left"] == 2
    assert by[("cost", "dept_code")]["value"] == "D100" and by[("cost", "cost_code")]["value"] == "C-17"
    good = calc(case_data(vendor_code="V-9", warehouse="W10"), maps=maps)["codes"]
    assert good["ok"] and not good["confirmed"]
    # 다른 거래처 코드 · 쓰지 않는 창고 · 대응표에 없는 창고
    bad = {x["kind"]: x for x in calc(case_data(vendor_code="V-8", warehouse="W90"), maps=maps)["codes"]["rows"]}
    assert bad["vendor"]["status"] == "mismatch" and "가상상사" in bad["vendor"]["note"]
    assert bad["warehouse"]["status"] == "mismatch" and "쓰지 않는" in bad["warehouse"]["note"]
    assert {x["kind"]: x for x in calc(case_data(vendor_code="V-7", warehouse="W11"), maps=maps)["codes"]["rows"]}["vendor"]["status"] == "mismatch"
    # 확인은 지금 줄에 묶인다. 창고를 바꾸면 이전 확인은 낡은 것이 된다
    d = case_data(vendor_code="V-9", warehouse="W10", codes_ok={"print": good["print"], "by": KIM, "at": "t"})
    assert calc(d, maps=maps)["codes"]["confirmed"]
    moved = calc({**d, "warehouse": "W90"}, maps=maps)["codes"]
    assert not moved["confirmed"] and moved["stale"]


def test_one_to_many_item_is_a_pick_not_ok():
    maps = {**MAPS, "item": MAPS["item"] + [{"manufacturer": "Maker A", "mpn": "DISP-100", "erp_code": "P-0009", "erp_name": "표시 부품(다른 포장)",
                                              "package": "TRAY"}]}
    rows = calc(case_data(vendor_code="V-9", warehouse="W10"), maps=maps)["codes"]["rows"]
    assert any(r["kind"] == "item" and r["status"] == "pick" for r in rows)


# ---------------------------------------------------------------- API: 공유 사본 → 메일
class Smtp:
    sent: list = []

    def __init__(self, *a, **k): pass
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def ehlo(self): pass
    def starttls(self, **k): pass
    def login(self, *a): pass

    def send_message(self, mime, from_addr="", to_addrs=()):
        Smtp.sent.append((list(to_addrs), [p.get_filename() for p in mime.iter_attachments()]))


@pytest.fixture()
def mailer(world, monkeypatch):  # noqa: F811
    import core.mail_client as mc

    Smtp.sent = []
    monkeypatch.setattr(mc.smtplib, "SMTP_SSL", Smtp)
    monkeypatch.setattr(mc.smtplib, "SMTP", Smtp)

    class NoImap:
        def __init__(self, *a, **k): raise OSError("가상 오프라인")
    monkeypatch.setattr(mc.imaplib, "IMAP4_SSL", NoImap)
    eng = world["engine"]
    monkeypatch.setattr(eng.mail, "_load_secret_account", lambda _e: {"mail_email": "sender@company.example", "password": "x",
                                                                      "smtp_host": "smtp.test", "smtp_port": 465, "imap_host": "imap.test", "imap_port": 993})
    eng.ops.upsert_user(LEAD, slack_user_id="ULEAD", display_name="팀장가상", role="lead")
    c = world["c"]
    pv = c.post("/api/me/handoffs/preview", json=body(world), headers=KIM_H).json()
    s = c.post(f"/api/me/handoffs/{pv['preview_id']}/submit", json={"confirm": pv["confirm"]}, headers=KIM_H).json()
    return {**world, "snap": s}


def gen(c, w, h=KIM_H, **kw):
    return c.post("/api/me/mail/drafts/generate", json={"context_type": "share_snapshot",
                                                        "context_id": f"{w['p1']}:{w['snap']['snapshot_id']}", **kw}, headers=h)


def test_mail_from_share_copy_carries_only_the_copy_and_its_scope(mailer):
    c, w = mailer["c"], mailer
    r = gen(c, w)
    assert r.status_code == 200, r.text
    d = r.json()
    label = w["snap"]["snapshot_label"]
    assert label in d["subject"] and "매주 수요일 시제품을 15분 시연하고 결정사항만 기록하세요." in d["body_text"]
    assert "버튼 수명" not in d["body_text"] and "회의가 너무 길었던" not in d["body_text"] and "답은 짧게" not in d["body_text"]
    assert w["rid"] not in json.dumps(d, ensure_ascii=False)                # 개인방 번호가 메일 초안에 없다
    assert d["scope"]["source"] == label and not d["scope"]["private"] and d["context_type"] == "share_snapshot"
    assert len(d["attachments"]) == 1 and d["attachments"][0]["scope"] and Path(d["attachments"][0]["path"]).is_file()
    assert "세부 자료(1건)" in d["body_text"]
    # 같은 사본을 다시 누르면 보내지 않은 초안을 이어 쓴다
    again = gen(c, w).json()
    assert again["id"] == d["id"] and again["reused"]
    # 남의 초안 확인표는 열 수 없다
    assert c.get(f"/api/me/mail/drafts/{d['id']}/check", headers=LEE_H).status_code == 404


def test_recipient_outside_scope_needs_a_fresh_confirmation(mailer):
    c, w = mailer["c"], mailer
    d = gen(c, w).json()
    c.patch(f"/api/me/mail/drafts/{d['id']}", json={"to_addrs": LEE, "cc_addrs": OUT}, headers=KIM_H)
    chk = c.get(f"/api/me/mail/drafts/{d['id']}/check", headers=KIM_H).json()
    assert chk["need_ack"] and [r["address"] for r in chk["outside"]] == [OUT] and "첨부 1건" in chk["summary"]
    blocked = c.post(f"/api/me/mail/drafts/{d['id']}/send", json={"confirm_send": True}, headers=KIM_H)
    assert blocked.status_code == 409 and blocked.json()["detail"]["code"] == "scope_ack" and not Smtp.sent
    # 확인한 뒤 받는 사람을 바꾸면 그 확인은 쓸 수 없다
    c.patch(f"/api/me/mail/drafts/{d['id']}", json={"to_addrs": LEE, "cc_addrs": f"{OUT}, other@outside.example"}, headers=KIM_H)
    stale = c.post(f"/api/me/mail/drafts/{d['id']}/send", json={"confirm_send": True, "scope_ack": chk["fingerprint"]}, headers=KIM_H)
    assert stale.status_code == 409 and stale.json()["detail"]["code"] == "scope_ack" and not Smtp.sent
    chk2 = c.get(f"/api/me/mail/drafts/{d['id']}/check", headers=KIM_H).json()
    sent = c.post(f"/api/me/mail/drafts/{d['id']}/send", json={"confirm_send": True, "scope_ack": chk2["fingerprint"]}, headers=KIM_H)
    assert sent.status_code == 200, sent.text
    assert len(Smtp.sent) == 1 and sorted(Smtp.sent[0][0]) == sorted([LEE, OUT, "other@outside.example"])
    assert len(Smtp.sent[0][1]) == 1 and Smtp.sent[0][1][0].endswith("share_1.png")  # 사본의 가린 그림 한 장만 간다


def test_in_scope_recipient_sends_without_extra_step_and_attachment_can_be_dropped(mailer):
    c, w = mailer["c"], mailer
    d = gen(c, w).json()
    # 첨부를 빼면 본문의 건수 줄도 빠진다. 사본 그림은 다시 넣을 수 있다
    dropped = c.patch(f"/api/me/mail/drafts/{d['id']}", json={"attachment_ids": []}, headers=KIM_H).json()
    assert dropped["attachments"] == [] and "세부 자료" not in dropped["body_text"] and len(dropped["collected_files"]) == 1
    back = c.patch(f"/api/me/mail/drafts/{d['id']}", json={"attachment_ids": [dropped["collected_files"][0]["file_id"]]}, headers=KIM_H).json()
    assert len(back["attachments"]) == 1 and back["attachments"][0]["scope"]
    c.patch(f"/api/me/mail/drafts/{d['id']}", json={"to_addrs": LEE}, headers=KIM_H)
    ok = c.post(f"/api/me/mail/drafts/{d['id']}/send", json={"confirm_send": True}, headers=KIM_H)
    assert ok.status_code == 200, ok.text
    assert Smtp.sent[0][0] == [LEE]


def test_withdrawn_copy_and_private_project_stop_the_mail(mailer):
    c, w, eng = mailer["c"], mailer, mailer["engine"]
    d = gen(c, w).json()
    c.patch(f"/api/me/mail/drafts/{d['id']}", json={"to_addrs": LEE}, headers=KIM_H)
    # 비공개로 바뀐 과제: 참여 권한 없는 팀원에게는 확인으로도 보낼 수 없다(팀장이 만든 초안)
    eng.ops.set_project_private(w["p1"], True)
    ld = gen(c, w, h=LEAD_H).json()
    assert ld["scope"]["private"]
    c.patch(f"/api/me/mail/drafts/{ld['id']}", json={"to_addrs": LEE}, headers=LEAD_H)
    chk = c.get(f"/api/me/mail/drafts/{ld['id']}/check", headers=LEAD_H).json()
    assert chk["blocked"][0]["code"] == "private_scope"
    r = c.post(f"/api/me/mail/drafts/{ld['id']}/send", json={"confirm_send": True, "scope_ack": chk["fingerprint"]}, headers=LEAD_H)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "scope_blocked" and not Smtp.sent
    # 비공개 과제를 볼 수 없게 된 작성자의 초안도 멈춘다
    mine = c.get(f"/api/me/mail/drafts/{d['id']}/check", headers=KIM_H).json()
    assert mine["blocked"][0]["code"] == "source_no_access"
    eng.ops.set_project_private(w["p1"], False)
    # 철회한 사본은 새 초안도, 만들어 둔 초안의 발송도 막는다
    h = c.get(f"/api/me/handoffs?room_id={w['rid']}", headers=KIM_H).json()["handoffs"][0]
    c.post(f"/api/me/handoffs/{h['handoff_id']}/withdraw", headers=KIM_H)
    assert gen(c, w, h=LEAD_H).status_code == 409
    r = c.post(f"/api/me/mail/drafts/{d['id']}/send", json={"confirm_send": True}, headers=KIM_H)
    assert r.status_code == 409 and r.json()["detail"]["check"]["blocked"][0]["code"] == "source_withdrawn" and not Smtp.sent


def test_other_people_cannot_make_a_mail_from_a_copy_they_cannot_see(mailer):
    c, w, eng = mailer["c"], mailer, mailer["engine"]
    eng.ops.set_project_private(w["p1"], True)
    assert gen(c, w, h=LEE_H).status_code == 404
    assert c.post("/api/me/mail/drafts/generate", json={"context_type": "share_snapshot", "context_id": f"{w['p1']}:999"},
                  headers=LEAD_H).status_code == 404


def test_address_book_initials_same_names_and_no_automatic_pick(mailer):
    c, eng = mailer["c"], mailer["engine"]
    eng.ops.upsert_user("lee2@example.com", slack_user_id="ULEE2", display_name="이가상", role="member", discipline="me")
    r = c.get("/api/me/mail/recipients?q=ㅇㄱㅅ", headers=KIM_H).json()
    hits = [p for p in r["items"] if p["name"] == "이가상"]
    assert len(hits) == 2 and all(p["same_name"] == 2 for p in hits) and {p["email"] for p in hits} == {LEE, "lee2@example.com"}
    lead = c.get("/api/me/mail/recipients?q=ㅌㅈ", headers=KIM_H).json()["items"]
    assert lead and lead[0]["email"] == LEAD and lead[0]["role"] == "팀장"
    assert c.get("/api/me/mail/recipients?q=ㅇ", headers=KIM_H).json()["items"] == []  # 한 글자 초성은 찾지 않는다
    one = c.get("/api/me/mail/recipients?q=ㄱㄱㅅ", headers=LEE_H).json()["items"]
    assert [p["email"] for p in one] == [KIM] and one[0]["same_name"] == 0


# ---------------------------------------------------------------- API: 구매 코드 확인
def test_codes_confirmation_is_tied_to_the_lines_the_person_saw(client_erp):
    c, cid, P, H = client_erp
    cur = c.get(f"/api/projects/{P}/purchase/{cid}", headers=H).json()
    codes = cur["result"]["codes"]
    assert not codes["ok"] and {r["kind"] for r in codes["rows"] if r["status"] != "ok"} == {"vendor", "warehouse"}
    r = c.post(f"/api/projects/{P}/purchase/{cid}/codes", json={"expected_version": cur["case"]["version"], "print": codes["print"]}, headers=H)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "codes_left"
    cur = c.patch(f"/api/projects/{P}/purchase/{cid}", json={"expected_version": cur["case"]["version"], "set": {"vendor_code": "V-9", "warehouse": "W10"}},
                  headers=H).json()
    assert cur["result"]["codes"]["ok"]
    r = c.post(f"/api/projects/{P}/purchase/{cid}/codes", json={"expected_version": cur["case"]["version"], "print": "old"}, headers=H)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "codes_changed"
    done = c.post(f"/api/projects/{P}/purchase/{cid}/codes", json={"expected_version": cur["case"]["version"],
                                                                   "print": cur["result"]["codes"]["print"]}, headers=H).json()
    assert done["result"]["codes"]["confirmed"] and done["result"]["codes"]["confirmed_by"]
    moved = c.patch(f"/api/projects/{P}/purchase/{cid}", json={"expected_version": done["case"]["version"], "set": {"warehouse": "W90"}}, headers=H).json()
    assert not moved["result"]["codes"]["confirmed"] and moved["result"]["codes"]["stale"]


@pytest.fixture()
def client_erp(client):  # noqa: F811 — 4220 의 합성 구매 서버(팀장 · 팀원 · 과제 p17)
    from .test_engine_4220_erp_purchase import BOARD, H, LEAD as EL, KIM as EK, QUOTE, board, csv_file

    c = client
    board(c, {"U1": ("DISP-100", "Maker A"), "U2": ("DISP-100", "Maker A"), "J2": ("CONN-4P", "Maker B")})
    for kind, text in (("item", "제조사,품번,품목코드,품목명,단위\nMaker A,DISP-100,P-0001,표시 부품,EA\nMaker B,CONN-4P,P-0002,커넥터,EA\n"),
                       ("warehouse", "창고,사용\nW10,Y\nW90,N\n"), ("vendor", "거래처코드,거래처\nV-9,가상상사\n"),
                       ("cost", "과제,부서코드,비용코드\np17,D100,C-17\n")):
        assert c.post(f"/api/erp/map/{kind}?apply=true&expected_version=0", headers=H[EL], files=csv_file(text)).status_code == 200
    cs = c.post("/api/projects/p17/purchase", headers=H[EK], json={"board": BOARD, "builds": 5, "needed_by": "2027-02-01"}).json()
    head = json.dumps({k: QUOTE[k] for k in ("vendor", "quote_no", "date", "currency", "supply_total", "tax", "shipping", "total")})
    r = c.post(f"/api/projects/p17/purchase/{cs['case']['id']}/tables/quote?expected_version={cs['case']['version']}&header={head}", headers=H[EK],
               files=csv_file("제조사,품번,수량,단가,최소주문,주문배수,납기\nMaker A,DISP-100,10,1200,10,10,7\nMaker B,CONN-4P,5,3500,1,1,5\n"))
    assert r.status_code == 200, r.text
    return c, cs["case"]["id"], "p17", H[EK]


def test_pure_code_check_needs_nothing_when_nothing_is_bought():
    d = case_data(stock={"as_of": "t", "rows": [{"erp_code": "P-0001", "warehouse": "W10", "on_hand": "99"},
                                                {"erp_code": "P-0002", "warehouse": "W10", "on_hand": "99"}]})
    codes = ep.compute(d, BOM, MAPS, project_id="p17")["codes"]
    assert codes["rows"] == [] and not codes["needed"] and not codes["confirmed"]

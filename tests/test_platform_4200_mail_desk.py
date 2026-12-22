"""Platform 4.20.0: 메일 받는 사람 추천 · 발송 전 확인, 데스크 묶음, 달력의 합의 기한과 제안 기한. 자료는 모두 합성 값이고 메일은 보내지 않는다."""
from __future__ import annotations

import json
import shutil
import smtplib
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app

from .conftest import make_engine

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "dashboard" / "src"
TUNNEL = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7"}
LEAD, KIM, PARK = "lead@example.com", "kim@example.com", "park@example.com"
H = {e: {**TUNNEL, "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, KIM, PARK)}
PID = "p_tooth"


@pytest.fixture
def client(settings):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="한팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(KIM, display_name="김민수", role="member", discipline="hw")
    engine.ops.upsert_user(PARK, display_name="박지은", role="member", discipline="me")
    engine.bb.get_project(PID, "[합성] 음파 칫솔 시제품")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def names(r):
    return [(p["name"], p["email"]) for p in r.json()["items"]]


def test_recipient_search_order_homonyms_and_owner_scope(client):
    m = client.engine.mail
    for addr, name, n in (("ms.kim@vendor.example", "김민수", 9), ("a@vendor.example", "김민수정", 50),
                          ("b@vendor.example", "협력 김민수", 60), ("kimminsoo@vendor.example", "Lee", 70)):
        m._upsert_contact(LEAD, addr, name, inc=n)
    m._upsert_contact(PARK, "secret@vendor.example", "김민수", inc=99)  # 다른 사람의 주소록은 섞이지 않는다
    r = client.get("/api/me/mail/recipients", params={"q": "김민수"}, headers=H[LEAD])
    assert [e for _n, e in names(r)] == ["ms.kim@vendor.example", KIM, "a@vendor.example", "b@vendor.example"]
    assert r.json()["synced"] is True
    assert names(client.get("/api/me/mail/recipients", params={"q": "kimmin"}, headers=H[LEAD])) == [("Lee", "kimminsoo@vendor.example")]
    # 주소록이 비어 있어도 등록 팀원은 찾고, 아직 동기화하지 않았다고 알린다
    empty = client.get("/api/me/mail/recipients", params={"q": "박지"}, headers=H[KIM])
    assert names(empty) == [("박지은", PARK)] and empty.json()["synced"] is False
    assert len(client.get("/api/me/mail/recipients", headers=H[LEAD]).json()["items"]) == 5


def test_external_badge_only_when_company_domain_is_configured(client):
    m = client.engine.mail
    m._upsert_contact(LEAD, "ms.kim@vendor.example", "김민수")
    q = {"q": "김민수"}
    assert {p["external"] for p in client.get("/api/me/mail/recipients", params=q, headers=H[LEAD]).json()["items"]} == {None}
    client.engine.settings.org_email_domains = ("example.com",)
    got = {p["email"]: (p["external"], p["team"]) for p in client.get("/api/me/mail/recipients", params=q, headers=H[LEAD]).json()["items"]}
    assert got[KIM] == (False, client.engine.mail.search_recipients(LEAD, "김민수")["items"][-1]["team"]) and got[KIM][1]
    assert got["ms.kim@vendor.example"] == (True, "")


def _draft(client, to, cc=""):
    assert client.put("/api/me/mail/account", json={"mail_email": LEAD, "password": "synthetic-pass", "verify": False}, headers=H[LEAD]).status_code == 200
    d = client.post("/api/me/mail/drafts/generate", json={"context_type": "general", "instruction": "합성 확인 메일"}, headers=H[LEAD]).json()
    client.patch(f"/api/me/mail/drafts/{d['id']}", json={"to_addrs": to, "cc_addrs": cc, "subject": "합성", "body_text": "합성 본문"}, headers=H[LEAD])
    return d["id"]


class FakeSmtp:
    sent: list = []

    def __init__(self, *a, **k): pass
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def login(self, *a): pass
    def send_message(self, mime, from_addr="", to_addrs=()): FakeSmtp.sent.append(list(to_addrs))


def test_send_stops_on_unconfirmed_name_and_never_drops_it(client, monkeypatch):
    FakeSmtp.sent = []
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSmtp)
    did = _draft(client, f"{KIM}, 김민수")
    r = client.post(f"/api/me/mail/drafts/{did}/send", json={"confirm_send": True}, headers=H[LEAD])
    assert r.status_code == 400 and "김민수" in r.json()["detail"] and FakeSmtp.sent == []


def test_send_dedupes_across_to_and_cc_and_feeds_recent(client, monkeypatch):
    import imaplib
    FakeSmtp.sent = []
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSmtp)
    monkeypatch.setattr(imaplib, "IMAP4_SSL", lambda *a, **k: (_ for _ in ()).throw(OSError("offline")))
    did = _draft(client, f"{KIM}, new@vendor.example", f"{KIM.upper()}, {PARK}")
    r = client.post(f"/api/me/mail/drafts/{did}/send", json={"confirm_send": True}, headers=H[LEAD])
    assert r.status_code == 200, r.text
    assert [a.lower() for a in FakeSmtp.sent[0]] == [KIM, "new@vendor.example", PARK]
    assert "new@vendor.example" in [e for _n, e in names(client.get("/api/me/mail/recipients", headers=H[LEAD]))]
    # 메일 주소를 안다고 과제 접근 권한이 생기지 않는다
    assert client.engine.ops.get_user("new@vendor.example") is None
    assert not any((u.get("email") or "") == "new@vendor.example" for u in client.engine.ops.list_users())


def test_contact_record_failure_does_not_turn_a_sent_mail_into_failure(client, monkeypatch):
    import imaplib
    FakeSmtp.sent = []
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSmtp)
    monkeypatch.setattr(imaplib, "IMAP4_SSL", lambda *a, **k: (_ for _ in ()).throw(OSError("offline")))
    did = _draft(client, KIM)
    monkeypatch.setattr(client.engine.mail, "_upsert_contact", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("db")))
    r = client.post(f"/api/me/mail/drafts/{did}/send", json={"confirm_send": True}, headers=H[LEAD])
    assert r.status_code == 200 and r.json()["status"] == "sent" and len(FakeSmtp.sent) == 1


# ------------------------------------------------------------------ 협업: 데스크 · 달력
def test_calendar_and_desk_keep_confirmed_date_while_negotiating(client):
    c = client.post(f"/api/projects/{PID}/collab-requests", headers=H[LEAD],
                    json={"assignee_email": KIM, "title": "방수 도면 검토", "due_date": "2027-01-26"}).json()
    client.post(f"/api/collab-requests/{c['id']}/respond", json={"action": "accept"}, headers=H[KIM])

    def event():
        evs = client.get("/api/calendar/events", params={"start": "2027-01-01", "end": "2027-02-01"}, headers=H[LEAD]).json()["events"]
        return next(e for e in evs if "방수 도면 검토" in e["title"])
    assert event()["extendedProps"]["collab"]["proposed_due_date"] == "" and "제안" not in event()["title"]
    client.post(f"/api/collab-requests/{c['id']}/respond", json={"action": "propose", "proposed_due_date": "2027-01-29"}, headers=H[KIM])
    ev = event()
    assert ev["start"] == "2027-01-26" and ev["title"].endswith("29일 제안 중")
    assert ev["extendedProps"]["collab"]["confirmed_due"] == "2027-01-26"
    # 양쪽이 같은 상태를 본다: 요청자는 답할 차례, 받는 사람은 상대 답변 대기
    lead, kim = (client.get("/api/me/morning-desk", headers=H[e]).json() for e in (LEAD, KIM))
    assert [x["id"] for x in lead["collab_requests"]] == [c["id"]] and lead["collab_waiting"] == []
    assert [x["id"] for x in kim["collab_waiting"]] == [c["id"]] and kim["collab_requests"] == []
    assert lead["collab_requests"][0]["turn_text"] == kim["collab_waiting"][0]["turn_text"]


# ------------------------------------------------------------------ 화면의 순수 함수
def _node_ok() -> bool:
    node = shutil.which("node")
    if not node:
        return False
    v = subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip().lstrip("v").split(".")
    return tuple(int(x) for x in v[:2]) >= (22, 6)


def node(script: str):
    out = subprocess.run(["node", "--experimental-strip-types", "--no-warnings", "--input-type=module", "-e", script],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@pytest.mark.skipif(not _node_ok(), reason="node 22.6 이상 필요 (--experimental-strip-types)")
def test_recipient_rules_in_browser_code():
    r = node(f"""
import {{ addRecipient, addressOf, unresolved, externalOf }} from {json.dumps((SRC / 'lib' / 'recipients.ts').as_uri())};
console.log(JSON.stringify({{
  addr: [addressOf('김민수 <Kim@Example.com>'), addressOf('김민수'), addressOf('a@b')],
  left: unresolved('kim@example.com, 김민수; 박 <p@example.com>'),
  add: addRecipient('kim@example.com', 'park@example.com', ''),
  same: addRecipient('Kim <kim@example.com>', 'KIM@example.com', ''),
  other: addRecipient('', 'kim@example.com', 'Kim <kim@example.com>'),
  ext: externalOf(['kim@example.com', 'x@vendor.example', 'm@home.example'], ['example.com'], new Set(['m@home.example'])),
  unknown: externalOf(['x@vendor.example'], [], new Set()),
}}));""")
    assert r["addr"] == ["kim@example.com", "", ""] and r["left"] == ["김민수"]
    assert r["add"] == {"value": "kim@example.com, park@example.com", "added": True}
    assert r["same"]["reason"] == "same" and r["other"] == {"value": "", "added": False, "reason": "other"}
    assert r["ext"] == ["x@vendor.example"] and r["unknown"] == []


@pytest.mark.skipif(not _node_ok(), reason="node 22.6 이상 필요 (--experimental-strip-types)")
def test_desk_groups_answer_first_only_for_people_who_can_answer():
    r = node(f"""
import {{ deskRows, deskGroup }} from {json.dumps((SRC / 'lib' / 'deskRows.ts').as_uri())};
const f = (id, kind) => ({{ id, kind, title: id, project_id: 'P1', ref: {{}} }});
const d = {{ focus: [f('stage', 'stage'), f('gate', 'gate'), f('ask', 'collab_ask')], focus_total: 3, collab_requests: [{{ id: 'c1', project_id: 'P1', title: 'c1' }}] }};
const show = (ok) => deskRows(d, ok).rows.map((x) => [x.id, deskGroup(x, ok)]);
console.log(JSON.stringify({{ lead: show(true), member: show(false) }}));""")
    assert r["lead"] == [["gate", "answer"], ["collab:c1", "answer"], ["ask", "answer"], ["stage", "work"]]
    assert r["member"] == [["collab:c1", "answer"], ["ask", "answer"], ["stage", "work"], ["gate", "work"]]

"""Engine 4.21.0 · Platform 4.73.0 (COL-01, ADR 074): 동명이인 수신자 · 설계 시점을 붙인 협조 요청 · 수락과 일정 반영 구분 ·
동시 응답 보존 · 실패 뒤 같은 요청의 중복 없음. 사람 · 주소 · 도면은 모두 합성이고 메일은 실제로 보내지 않는다."""
from __future__ import annotations

import imaplib
import smtplib
import sqlite3
import threading
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app

from .conftest import make_engine
from .test_platform_4220_design_box import housing_dxf, pcb_dxf

TUNNEL = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7"}
LEAD, ME_KIM, BUY_KIM, PARK, OUT = ("lead@example.com", "me.kim@example.com", "buy.kim@example.com", "park@example.com",
                                    "out@example.com")
H = {e: {**TUNNEL, "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, ME_KIM, BUY_KIM, PARK, OUT)}
PID, OTHER = "p_synth", "p_other"


@pytest.fixture
def client(settings):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="가상팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(ME_KIM, display_name="김민수", role="member", discipline="me")   # 동명이인 1
    engine.ops.upsert_user(BUY_KIM, display_name="김민수", role="member", discipline="hw")  # 동명이인 2
    engine.ops.upsert_user(PARK, display_name="박가상", role="member", discipline="hw")
    engine.bb.get_project(PID, "[합성] 가상 보드 과제")
    engine.bb.get_project(OTHER, "[합성] 다른 과제")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def create(client, who=LEAD, pid=PID, **body):
    return client.post(f"/api/projects/{pid}/collab-requests", json={"title": "가상 검토", "due_date": "2027-02-10", **body}, headers=H[who])


def respond(client, who, cid, **body):
    return client.post(f"/api/collab-requests/{cid}/respond", json=body, headers=H[who])


def count_collabs(client) -> int:
    return len(client.engine.collab.list_collabs(project_id=PID))


# ------------------------------------------------------------------ 1. 동명이인 수신자
def test_homonym_mention_returns_candidates_and_creates_nothing(client):
    r = create(client, title="@김민수 J2 개구 검토")
    assert r.status_code == 409
    d = r.json()["detail"]
    assert d["code"] == "ambiguous_assignee" and "2명" in d["message"]
    assert sorted((c["email"], c["discipline"]) for c in d["candidates"]) == [(BUY_KIM, "hw"), (ME_KIM, "me")]
    assert count_collabs(client) == 0
    # 주소로 고르면 그 사람에게만 간다
    got = create(client, title="@김민수 J2 개구 검토", assignee_email=ME_KIM).json()
    assert got["assignee_email"] == ME_KIM and got["title"] == "J2 개구 검토"


# ------------------------------------------------------------------ 2. 같은 요청의 중복 없음
def test_same_request_id_after_lost_response_makes_one_request_and_one_notice(client, monkeypatch):
    notices = []
    monkeypatch.setattr(client.engine.events, "broadcast", lambda e: notices.append(e.get("message", "")))
    first = create(client, assignee_email=PARK, request_id="ui-1").json()
    again = create(client, assignee_email=PARK, request_id="ui-1").json()
    assert first["repeated"] is False and again["repeated"] is True and again["id"] == first["id"]
    assert count_collabs(client) == 1 and sum("협조 요청: 가상 검토" in n for n in notices) == 1
    # 다른 번호는 새 요청, 같은 번호라도 다른 요청자는 서로 섞이지 않는다
    assert create(client, assignee_email=PARK, request_id="ui-2").json()["id"] != first["id"]
    assert count_collabs(client) == 2


def test_same_request_id_sent_concurrently_is_stored_once(client):
    store = client.engine.collab
    out, errs = [], []

    def go():
        try:
            out.append(store.create_collab(project_id=PID, requester_email=LEAD, assignee_email=PARK, title="동시", request_id="race"))
        except Exception as exc:  # noqa: BLE001
            errs.append(exc)

    ts = [threading.Thread(target=go) for _ in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errs and len({o["id"] for o in out}) == 1 and count_collabs(client) == 1
    assert sorted(o["repeated"] for o in out) == [False] + [True] * 5


# ------------------------------------------------------------------ 3. 동시 응답 보존 · 늦은 조작의 전후
def test_concurrent_comments_are_all_kept_and_late_choice_gets_before_and_after(client):
    c = create(client, assignee_email=PARK).json()
    # 같은 순간의 의견 두 건은 둘 다 남는다(상태 번호를 바꾸지 않는다)
    assert respond(client, PARK, c["id"], action="comment", note="가상 의견 A", request_id="p1").status_code == 200
    assert respond(client, LEAD, c["id"], action="comment", note="가상 의견 B", request_id="l1").status_code == 200
    # 웹에서 수락, 같은 화면을 본 Slack 쪽에서 조율 제안 → 먼저 확정된 수락이 남고 늦은 제안은 전후와 함께 돌아온다
    assert respond(client, PARK, c["id"], action="accept", expected_version=c["version"], request_id="web").status_code == 200
    late = respond(client, PARK, c["id"], action="propose", proposed_due_date="2027-02-20", expected_version=c["version"], request_id="slack")
    assert late.status_code == 409
    d = late.json()["detail"]
    assert d["code"] == "collab_conflict" and d["current"]["status"] == "accepted" and d["current"]["confirmed_due"] == "2027-02-10"
    assert d["attempted"] == {"action": "propose", "action_label": "조율 제안", "proposed_due_date": "2027-02-20", "note": "",
                              "seen_version": c["version"]}
    now = client.engine.collab.get_collab(c["id"])
    assert [r["note"] for r in now["responses"] if r["action"] == "comment"] == ["가상 의견 A", "가상 의견 B"]
    assert [r["action"] for r in now["responses"]].count("propose") == 0


# ------------------------------------------------------------------ 4. 수락과 일정 반영 구분 · 실패 뒤 중복 없음
def test_accept_survives_calendar_failure_and_retries_never_duplicate(client, monkeypatch):
    eng = client.engine
    c = create(client, assignee_email=PARK).json()
    real = eng.ops.upsert_item
    calls = []

    def broken(**kw):
        calls.append(kw["item_id"])
        raise sqlite3.OperationalError("가상 달력 장애")

    monkeypatch.setattr(eng.ops, "upsert_item", broken)
    notices = []
    monkeypatch.setattr(eng.events, "broadcast", lambda e: notices.append(e.get("message", "")))
    got = respond(client, PARK, c["id"], action="accept", request_id="acc").json()
    assert got["status"] == "accepted" and got["confirmed_due"] == "2027-02-10" and got["schedule_label"] == "일정 반영 대기"
    assert not any("일정에 올" in n or "등록했" in n for n in notices)  # 거짓 완료 알림이 없다
    again = respond(client, PARK, c["id"], action="accept", request_id="acc").json()  # 응답을 못 받아 다시 눌렀다
    assert again["repeated"] is True and [r["action"] for r in eng.collab.get_collab(c["id"])["responses"]].count("accept") == 1
    monkeypatch.setattr(eng.ops, "upsert_item", real)
    fixed = client.post(f"/api/collab-requests/{c['id']}/schedule", headers=H[PARK]).json()
    assert fixed["schedule_state"] == "synced" and fixed["linked_milestone_id"] == f"mi_{c['id']}"
    client.post(f"/api/collab-requests/{c['id']}/schedule", headers=H[PARK])
    items = [i for i in eng.ops.list_items(project_id=PID) if "가상 검토" in i["title"]]
    assert [i["id"] for i in items] == [f"mi_{c['id']}"] and items[0]["due_date"] == "2027-02-10" and len(set(calls)) == 1


# ------------------------------------------------------------------ 5. 시점 공유 → 판본에 묶인 보완 요청
def _upload(client, who, text, kind, name, revision):
    return client.post(f"/api/projects/{PID}/design-box/files", files={"file": (name, text.encode(), "application/dxf")},
                       data={"kind": kind, "board": "가상 보드", "revision": revision}, headers=H[who]).json()


def test_view_bound_request_keeps_both_revisions_and_done_is_limited_to_them(client):
    _upload(client, ME_KIM, housing_dxf(), "mech", "H02.dxf", "H-02")
    pair = _upload(client, PARK, pcb_dxf(), "pcb", "B03.dxf", "B-03")["pair"]["pair"]
    v = client.post(f"/api/projects/{PID}/design-box/views", json={"pair_id": pair["id"], "state": {"center": [130, 70], "zoom": 3}},
                    headers=H[LEAD]).json()
    c = create(client, assignee_email=ME_KIM, title="J2 개구 위치 수정안 검토", view_token=v["token"], request_id="fix-1").json()
    t = c["target"]
    assert t["pcb"]["revision"] == "B-03" and t["mech"]["revision"] == "H-02" and t["pcb"]["sha256"] and t["mech"]["sha256"]
    assert t["text"] == "PCB B-03 · 하우징 H-02" and t["path"] == v["path"] and t["newer"] == []
    # 다른 과제의 보기 · 없는 보기는 붙일 수 없다
    assert create(client, pid=OTHER, assignee_email=ME_KIM, view_token=v["token"]).status_code == 400
    assert create(client, assignee_email=ME_KIM, view_token="nope").status_code == 400
    # 받는 사람이 수락한 뒤 새 하우징 H-03 이 올라온다
    respond(client, ME_KIM, c["id"], action="accept")
    _upload(client, ME_KIM, housing_dxf(gap=0.6), "mech", "H03.dxf", "H-03")
    seen = client.engine.collab.get_collab(c["id"])["target"]
    assert [(n["kind"], n["revision"]) for n in seen["newer"]] == [("mech", "H-03")]
    done = respond(client, ME_KIM, c["id"], action="done", note="수정안 확인").json()
    assert done["status"] == "done" and done["target"]["mech"]["revision"] == "H-02"
    assert "PCB B-03 · 하우징 H-02" in done["target"]["scope_text"] and "하우징 H-03" in done["target"]["scope_text"]
    assert done["responses"][-1]["note"] == "수정안 확인 [완료 범위 PCB B-03 · 하우징 H-02]"
    # 새 판본 조합의 설계함 검토 확인은 따로 비어 있다(이 요청의 완료로 채워지지 않는다)
    pairs = client.get(f"/api/projects/{PID}/design-box", headers=H[LEAD]).json()["pairs"]
    newest = next(p for p in pairs if p["id"] != pair["id"])
    assert client.get(f"/api/projects/{PID}/design-box/pairs/{newest['id']}", headers=H[LEAD]).json()["reviews"] == []


def test_opening_the_shared_view_rechecks_permission(client):
    _upload(client, ME_KIM, housing_dxf(), "mech", "H02.dxf", "H-02")
    pair = _upload(client, PARK, pcb_dxf(), "pcb", "B03.dxf", "B-03")["pair"]["pair"]
    v = client.post(f"/api/projects/{PID}/design-box/views", json={"pair_id": pair["id"], "state": {}}, headers=H[LEAD]).json()
    create(client, assignee_email=ME_KIM, view_token=v["token"])
    client.engine.ops.set_project_private(PID, True)
    assert client.get(f"/api/design-box/views/{v['token']}", headers=H[ME_KIM]).status_code == 403


def test_old_rows_without_target_still_open(client):
    store = client.engine.collab
    c = store.create_collab(project_id=PID, requester_email=LEAD, assignee_email=PARK, title="이전 요청")
    assert c["target"] is None and "target_json" not in c and "client_id" not in c


# ------------------------------------------------------------------ 6. 메일: 결과 미확인 · 보낸편지함 대조 · 비활성 팀원
class Smtp:
    sent: list = []
    mode = "ok"  # ok | drop_in_data | quit_error | login_fail | refused

    def __init__(self, *a, **k): pass
    def __enter__(self): return self

    def __exit__(self, *a):
        if Smtp.mode == "quit_error":
            raise smtplib.SMTPServerDisconnected("가상 연결 종료 오류")
        return False

    def login(self, *a):
        if Smtp.mode == "login_fail":
            raise smtplib.SMTPAuthenticationError(535, b"synthetic")

    def send_message(self, mime, from_addr="", to_addrs=()):
        if Smtp.mode == "refused":
            raise smtplib.SMTPRecipientsRefused({a: (550, b"no") for a in to_addrs})
        Smtp.sent.append((mime["Message-ID"], list(to_addrs)))
        if Smtp.mode == "drop_in_data":
            raise smtplib.SMTPServerDisconnected("가상 끊김")


class Imap:
    """보낸편지함 하나. Message-ID 로 찾는다. has 가 None 이면 서버에 접속하지 못한다."""
    has: set | None = set()
    appended: list = []

    def __init__(self, *a, **k):
        if Imap.has is None:
            raise OSError("가상 오프라인")
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def login(self, *a): pass
    def list(self): return "OK", [b'(\\HasNoChildren \\Sent) "/" "Sent"']
    def select(self, *a, **k): return "OK", [b"1"]

    def search(self, _charset, *crit):
        mid = crit[-1]
        return "OK", [b"7" if any(m.strip("<>") == mid for m in Imap.has) else b""]

    def append(self, folder, flags, when, raw):
        Imap.appended.append(raw)


@pytest.fixture
def mail(client, monkeypatch):
    Smtp.sent, Smtp.mode, Imap.has, Imap.appended = [], "ok", set(), []
    monkeypatch.setattr(smtplib, "SMTP_SSL", Smtp)
    monkeypatch.setattr(imaplib, "IMAP4_SSL", Imap)
    assert client.put("/api/me/mail/account", json={"mail_email": LEAD, "password": "synthetic-pass", "verify": False}, headers=H[LEAD]).status_code == 200

    def draft(to=PARK, cc=""):
        d = client.post("/api/me/mail/drafts/generate", json={"context_type": "general", "instruction": "합성"}, headers=H[LEAD]).json()
        client.patch(f"/api/me/mail/drafts/{d['id']}", json={"to_addrs": to, "cc_addrs": cc, "subject": "합성", "body_text": "합성 본문"}, headers=H[LEAD])
        return d["id"]

    def send(did, **extra):
        return client.post(f"/api/me/mail/drafts/{did}/send", json={"confirm_send": True, **extra}, headers=H[LEAD])
    return draft, send


def test_lost_result_is_matched_in_sent_folder_and_never_sent_twice(client, mail):
    draft, send = mail
    did = draft()
    Smtp.mode = "drop_in_data"
    r = send(did)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "send_unknown"
    row = client.engine.mail.get_draft(did, LEAD)
    assert row["status"] == "unknown" and row["status_label"] == "발송 결과 미확인" and row["message_id"]
    Smtp.mode = "ok"
    Imap.has = {row["message_id"]}  # 서버는 실제로 받아 보낸편지함에 남겼다
    ok = send(did)
    assert ok.status_code == 200 and ok.json()["status"] == "sent" and ok.json()["confirmed_from_sent"] is True
    assert len(Smtp.sent) == 1  # 다시 보내지 않았다


def test_unknown_result_not_in_sent_needs_a_person_and_reuses_the_message_id(client, mail):
    draft, send = mail
    did = draft()
    Smtp.mode = "drop_in_data"
    send(did)
    Smtp.mode = "ok"
    blocked = send(did)
    assert blocked.status_code == 409 and blocked.json()["detail"]["checked_sent"] is True and len(Smtp.sent) == 1
    Imap.has = None  # 보낸편지함을 열지 못하면 찾지 못했다고도 하지 않는다
    off = send(did).json()["detail"]
    assert off["checked_sent"] is False and "열지 못했습니다" in off["message"]
    Imap.has = set()
    again = send(did, resend_unknown=True)
    assert again.status_code == 200 and len(Smtp.sent) == 2 and Smtp.sent[0][0] == Smtp.sent[1][0]
    assert send(did, resend_unknown=True).status_code == 400 and len(Smtp.sent) == 2  # 보낸 뒤에는 어떤 표시로도 다시 보내지 않는다


def test_error_after_server_accepted_is_a_success_and_clear_rejections_are_failures(client, mail):
    draft, send = mail
    did = draft()
    Smtp.mode = "quit_error"
    assert send(did).json()["status"] == "sent" and len(Smtp.sent) == 1
    for mode in ("login_fail", "refused"):
        Smtp.mode = mode
        d2 = draft()
        assert send(d2).status_code == 400 and client.engine.mail.get_draft(d2, LEAD)["status"] == "failed"
        Smtp.mode = "ok"
        assert send(d2).status_code == 200  # 접수되지 않은 실패는 확인 없이 다시 보낼 수 있다


def test_stuck_sending_is_treated_as_unknown_not_silently_blocked_forever(client, mail):
    draft, send = mail
    did = draft()
    old = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()
    client.engine.mail._exec("UPDATE mail_drafts SET status='sending', message_id='<stuck@example.com>', send_started_at=? WHERE id=?", (old, did))
    Imap.has = {"<stuck@example.com>"}
    assert send(did).json()["confirmed_from_sent"] is True and Smtp.sent == []
    fresh = draft()
    client.engine.mail._exec("UPDATE mail_drafts SET status='sending', send_started_at=? WHERE id=?",
                             (datetime.now(timezone.utc).isoformat(), fresh))
    assert send(fresh, resend_unknown=True).status_code == 400 and Smtp.sent == []  # 지금 보내는 중이면 손대지 않는다


def test_inactive_team_member_is_confirmed_right_before_sending(client, mail):
    draft, send = mail
    client.engine.ops.upsert_user(OUT, display_name="가상퇴사", role="member", discipline="hw", is_active=False)
    did = draft(to=PARK, cc=OUT)
    r = send(did)
    assert r.status_code == 409 and r.json()["detail"] == {"message": r.json()["detail"]["message"], "code": "inactive_recipients",
                                                            "addresses": [OUT]}
    assert Smtp.sent == []
    assert send(did, confirm_inactive=True).status_code == 200 and Smtp.sent[0][1] == [PARK, OUT]

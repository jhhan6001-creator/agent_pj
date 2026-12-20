"""Platform 4.4.0 · 2단계: 선행 조건(타 팀 협조 · 샘플 조달 · 회로/펌웨어 인계).

부록 A 의 AX07~19 를 합성 문장으로 재현하고, 버전 정정 · 업무 소유자 변경 · 재요청 금지를 따로 시험한다.
실제 연구 본문 · 키 · 개인 파일 · 실제 발송 · 실제 배정은 쓰지 않는다.
"""
from __future__ import annotations

import json
import tomllib
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core import action_policy as ap
from core import handoffs as hd
from core.api_server import create_app
from core.commitments import fold
from core.proactive_engine import KST, UserCtx
from core.schemas import ProjectBlackboard

from .conftest import make_engine
from .test_v092 import KIM, KIM_H, LEE

ROOT = Path(__file__).resolve().parent.parent
SCEN = {x["id"]: x for x in json.loads((ROOT / "tests" / "fixtures" / "v43_scenarios.json").read_text(encoding="utf-8"))}
BASE = datetime(2026, 12, 16, 14, 0, tzinfo=KST)  # 수요일 14시
WED_AM = datetime(2026, 12, 16, 10, 30, tzinfo=KST)  # AX08: "지금은 수요일 오전"
ROLE_CASES = {"AX15": "hw", "AX16": "hw", "AX17": "fw", "AX18": "fw", "AX19": "lead"}
CASES = tuple(f"AX{i:02d}" for i in range(7, 20))


def seed(engine) -> None:
    for email, name in ((KIM, "김연구"), (LEE, "이연구")):
        engine.ops.upsert_user(email, display_name=name, role="member")
    engine.bb.save_project(ProjectBlackboard(project_id="pA", project_name="P 충전 보드"))
    engine.bb.save_project(ProjectBlackboard(project_id="pSecret", project_name="비공개 과제"))
    engine.ops.set_project_private("pSecret", True)


@pytest.fixture
def engine(settings):
    e = make_engine(settings)
    seed(e)
    e.commitments.pc_online_fn = lambda _em: True
    return e


@pytest.fixture
def api(settings, monkeypatch):
    settings.require_cf_access = True
    settings.public_worker_url = "wss://pc.example.test/ws/worker"
    monkeypatch.setenv("RDAX_COPILOT_COMMITMENTS", "on")
    e = make_engine(settings)
    seed(e)
    e.commitments.pc_online_fn = lambda _em: True
    with TestClient(create_app(e)) as c:
        yield c, e


def at_of(sid: str) -> datetime:
    return WED_AM if sid == "AX08" else BASE


def load_case(e, sid: str, pid: str = "pA", *, at: datetime | None = None, author: str = KIM) -> None:
    at = at or at_of(sid)
    sc = SCEN[sid]
    e.commitments.ingest_text(pid, sc["base"], source_id=f"{sid}-base", author_email=author,
                              occurred=at - timedelta(hours=2))
    e.commitments.ingest_text(pid, sc["change"], source_id=f"{sid}-change", author_email=author,
                              occurred=at - timedelta(minutes=30))


def note(e, text: str, sid: str, *, at: datetime, pid: str = "pA", author: str = KIM) -> None:
    e.commitments.ingest_text(pid, text, source_id=sid, author_email=author, occurred=at)


def dep_one(e, pid: str = "pA", *, now: datetime = BASE, user: str = KIM, name: str = "김연구", visible: bool = True):
    facts = e.commitments.handoffs.facts_for_project(pid, user, display_name=name, visible=visible, now=now)
    assert len(facts) == 1, [(f.kind, f.item) for f in facts]
    return facts[0], ap.decide_handoff(facts[0], user, now)


# ------------------------------------------------------------------ 1. 버전 · 사건 형식
def test_versions_440():
    v = tomllib.loads((ROOT / "core" / "versions.toml").read_text(encoding="utf-8"))
    plat = v["platform"]
    assert tuple(int(x) for x in plat.split(".")) >= (4, 4, 0) and tuple(map(int, v["engine"].split("."))) >= (4, 2, 0) and tuple(map(int, v["connect"].split("."))) >= (0, 10, 5)
    assert tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"] == plat
    assert json.loads((ROOT / "dashboard" / "package.json").read_text(encoding="utf-8"))["version"] == plat
    assert tuple(int(x) for x in ap.POLICY_VERSION.split("-")[0].split(".")) >= (4, 4, 0)


def test_business_days_skip_weekend():
    fri = datetime(2026, 12, 18, 10, 0, tzinfo=KST)
    assert hd.add_business_days(fri, 1).weekday() == 0  # 금 → 월
    assert ap.business_days_between(BASE, hd.add_business_days(BASE, 10)) == 10
    assert ap.business_days_between(BASE, BASE) == 0
    assert ap.business_days_between(hd.add_business_days(BASE, 3), BASE) == -3


# ------------------------------------------------------------------ 2. 부록 A AX07~19 (규칙 경로)
@pytest.mark.parametrize("sid", CASES)
def test_appendix_a_handoffs(engine, sid):
    load_case(engine, sid)
    f, d = dep_one(engine, now=at_of(sid))
    want = SCEN[sid]["expect"]
    assert d.mode == want["mode"], (sid, d.mode, d.action, d.reason_code, f)
    if want["action"] != "none":
        assert d.action == want["action"], (sid, d.action, d.reason_code)
    assert set(ap.ALWAYS_FORBID) <= set(d.forbid)
    assert d.policy_version == ap.POLICY_VERSION and d.action_key.startswith("ak_")
    if sid in ROLE_CASES:
        assert f.role == ROLE_CASES[sid]
    # 4.3 약속 접기는 선행 조건 사건을 약속으로 만들지 않는다
    assert engine.commitments.facts_for_project("pA", KIM, display_name="김연구", now=at_of(sid)) == []


def test_ax07_internal_collab_first(engine):
    load_case(engine, "AX07")
    f, d = dep_one(engine)
    assert f.kind == "collab" and f.item == "커넥터 외형도" and f.counterparty == "기구팀"
    assert d.preview["channel"] == "AX 협조 요청" and "external_mail_first" in d.forbid
    assert d.due_at and d.due_at.startswith("2026-12-17T09:00")  # 목요일 검토 시작 전


def test_ax08_overdue_acceptance_becomes_follow_up(engine):
    load_case(engine, "AX08")
    _f, d = dep_one(engine, now=WED_AM)
    assert d.reason_code == "dependency_pending" and "duplicate_request" in d.forbid
    _f, late = dep_one(engine, now=datetime(2026, 12, 16, 16, 0, tzinfo=KST))  # 수락한 15시가 지남
    assert late.mode == "suggest" and late.action == "follow_up_dependency"
    assert "new_collab_request" in late.forbid


def test_ax11_shortage_and_slack(engine):
    load_case(engine, "AX11")
    f, d = dep_one(engine)
    assert (f.need_qty, f.stock_qty, f.lead_days, f.prep_days, f.rev) == (6, 2, 8, 2, "Rev.B")
    assert d.preview["qty"] == 4 and d.preview["slack_bd"] == 0 and d.preview["note"] == "구매 확약 아님"
    assert {"request_full_qty", "confirm_order", "auto_send"} <= set(d.forbid)
    # 여유가 충분하면 기다린다 (같은 사실, 이른 시각)
    _f, early = dep_one(engine, now=BASE - timedelta(days=7))
    assert early.mode == "wait" and early.reason_code == "not_yet"


def test_ax12_photo_is_not_stock(engine):
    load_case(engine, "AX12")
    f, d = dep_one(engine)
    assert f.stock_seen == 6 and f.stock_qty is None and not f.stock_verified
    assert d.options == ["0개", "일부 수량 입력", "6개 이상", "확인 중"]
    assert "count_from_photo" in d.forbid


def test_ax14_never_reorders(engine):
    load_case(engine, "AX14")
    f, d = dep_one(engine)
    assert f.requested_qty == 4 and d.preview["eta_bd"] == 9 and d.preview["test_bd"] == 10
    assert "reorder_same_qty" in d.forbid
    # 도착일이 당겨지면 대기 (재주문 제안 없음)
    note(engine, "공급사가 이미 요청한 4개가 5영업일 뒤 도착한다고 다시 회신했다.", "AX14-eta2", at=BASE - timedelta(minutes=10))
    _f, d2 = dep_one(engine)
    assert d2.mode == "wait" and d2.reason_code == "await_delivery"


def test_hwfw_role_split_same_project(engine):
    """같은 과제 · 같은 사실이어도 요청자 직군에 따라 행동이 다르다 (AX17 · AX19 지점)."""
    load_case(engine, "AX16")
    _f, hw = dep_one(engine)
    assert hw.action == "prepare_hw_contract" and "invent_pin_or_voltage" in hw.forbid
    note(engine, "나는 FW 담당이다.", "role-lee", at=BASE - timedelta(minutes=5), author=LEE)
    f_lee, fw = dep_one(engine, user=LEE, name="이연구")
    assert f_lee.role == "fw" and fw.action == "prepare_collab"  # 아무도 보완 중이 아니면 HW 담당에게 요청
    note(engine, "Rev.B 충전 상태 신호 극성과 전압 도메인이 빠졌고 HW 담당이 보완 중이다.", "wip", at=BASE - timedelta(minutes=4))
    _f, fw2 = dep_one(engine, user=LEE, name="이연구")
    assert fw2.action == "prepare_mock_tests" and "duplicate_request" in fw2.forbid


# ------------------------------------------------------------------ 3. 버전 정정 · 소유자 변경 · 재요청 금지
def test_version_correction_collab(engine):
    load_case(engine, "AX10")
    _f, d = dep_one(engine)
    assert d.action == "review_fit"
    note(engine, "도착한 외형도가 구버전으로 확인됐다.", "fix", at=BASE - timedelta(minutes=10))
    f, d2 = dep_one(engine)
    assert f.version_ok is False and d2.action == "confirm_version"
    assert {"new_collab_request", "use_unverified_version"} <= set(d2.forbid)
    assert d2.state_version != d.state_version


def test_version_correction_pinmap(engine):
    load_case(engine, "AX18")
    _f, d = dep_one(engine)
    assert d.action == "review_fw_delta" and d.preview["from"] == "Rev.A" and d.preview["to"] == "Rev.B"
    note(engine, "승인된 Rev.B 핀맵이 Rev.C로 정정됐다.", "fix", at=BASE - timedelta(minutes=10))
    f, d2 = dep_one(engine)
    assert f.contract_approved_rev == "" and f.contract_rev == "Rev.C"
    assert d2.action == "prepare_mock_tests" and "real_pin_driver" in d2.forbid


def test_owner_change(engine):
    load_case(engine, "AX11")
    note(engine, "이 조달 건 담당이 이연구로 바뀌었다.", "owner", at=BASE - timedelta(minutes=10))
    _f, kim = dep_one(engine)
    assert kim.mode == "wait" and kim.reason_code == "not_owner"
    _f, lee = dep_one(engine, user=LEE, name="이연구")
    assert lee.mode == "suggest" and lee.action == "draft_sample_inquiry"
    assert lee.action_key != kim.action_key  # 사용자별 키


def test_no_re_request_structured_collab(engine):
    """구조화된 협조 요청이 이미 있으면 새 요청을 제안하지 않는다 (같은 건의 상태로 합친다)."""
    load_case(engine, "AX07")
    req = engine.collab.create_collab(project_id="pA", requester_email=KIM, assignee_email=LEE,
                                      title="커넥터 외형도 최신 승인본 요청", due_date="2026-12-17")
    f, d = dep_one(engine)
    assert f.structured_id == req["id"] and f.state == "requested"
    assert d.action != "prepare_collab" and "new_collab_request" in d.forbid
    # 받는 쪽이 금요일로 역제안 → 같은 스레드에서 조율
    engine.collab._exec("UPDATE collab_requests SET status='discussing', responses_json=? WHERE id=?",
                        (json.dumps([{"action": "counter", "proposed_due_date": "2026-12-18"}]), req["id"]))
    _f, d2 = dep_one(engine)
    assert d2.action == "negotiate_dependency" and "new_collab_request" in d2.forbid
    engine.collab._exec("UPDATE collab_requests SET status='done' WHERE id=?", (req["id"],))
    _f, d3 = dep_one(engine)
    assert d3.action == "review_fit" and "re_request" in d3.forbid


def test_no_re_request_after_inquiry_sent(engine):
    load_case(engine, "AX11")
    f, d = dep_one(engine)
    engine.mail._exec("INSERT INTO mail_drafts(id, user_email, context_type, context_id, status, created_at, updated_at, sent_at)"
                      " VALUES ('syn44', ?, 'commitment', ?, 'sent', datetime('now'), datetime('now'), datetime('now'))",
                      (KIM, f"{f.id}#{f.cycle}"))
    f2, d2 = dep_one(engine)
    assert f2.sent and d2.action != "draft_sample_inquiry" and d2.reason_code == "await_delivery"


def test_permission_revoked_hides_dependency(engine):
    load_case(engine, "AX11")
    _f, d = dep_one(engine, visible=False)
    assert d.mode == "wait" and d.reason_code == "permission_revoked"
    assert d.evidence == [] and d.project_id == "" and d.due_at is None
    code, *_r, msg = engine.commitments.check_action("pA", _f.id, KIM, visible=False)
    assert code == 403


def test_commitment_and_dependency_coexist(engine):
    """한 과제에 고객 약속(AX01)과 선행 조건(AX11)이 함께 있어도 서로의 상태를 바꾸지 않는다."""
    from .test_v43_commitment_copilot import load_case as load43
    load43(engine, "AX01")
    cm_before = engine.commitments.facts_for_project("pA", KIM, display_name="김연구", now=BASE)
    sv_before = ap.state_version(cm_before[0])
    load_case(engine, "AX11")
    cm_after = engine.commitments.facts_for_project("pA", KIM, display_name="김연구", now=BASE)
    assert len(cm_after) == 1 and ap.decide(cm_after[0], KIM, BASE).action == "draft_progress"
    assert [e for e in fold(engine.commitments.store.events("pA"))] == [cm_after[0].id]
    pairs = engine.commitments.decisions_for(KIM, ["pA"], display_name="김연구", now=BASE)
    acts = sorted(d.action for _f, d in pairs if d.mode != "wait")
    assert acts == ["draft_progress", "draft_sample_inquiry"]
    assert sv_before  # 약속 쪽 상태 버전 계산이 dep_ 사건에 깨지지 않음


# ------------------------------------------------------------------ 4. 화면 카드 · API
def test_card_badge_and_routes(engine, monkeypatch):
    monkeypatch.setenv("RDAX_COPILOT_COMMITMENTS", "on")
    load_case(engine, "AX11")
    u = UserCtx(KIM, display_name="김연구", visible=lambda p: p == "pA")
    ev = engine.proactive_engine.evaluate(u, route="project", project_id="pA", tab="plan", limit=3, now=BASE)
    cards = [c for c in ev["ranked"] if c.get("commitment")]
    assert cards and cards[0]["badge"] == "선행 조건" and cards[0]["action_kind"] == "open_mail_draft"
    assert cards[0]["commitment"]["commitment_id"].startswith("hd_")


def test_api_stock_answer_and_inquiry_draft(api):
    c, e = api
    now = datetime.now(KST)
    load_case(e, "AX12", at=now)
    f, d = dep_one(e, now=now)
    body = {"project_id": "pA", "commitment_id": f.id, "action_key": d.action_key, "state_version": d.state_version}
    assert c.post("/api/copilot/commitment-actions/answer", headers=KIM_H,
                  json={**body, "option": "일부 수량 입력"}).status_code == 400  # 수량 없음
    r = c.post("/api/copilot/commitment-actions/answer", headers=KIM_H,
               json={**body, "option": "일부 수량 입력", "value": 2})
    assert r.status_code == 200, r.text
    f2, d2 = dep_one(e, now=datetime.now(KST))
    assert f2.stock_qty == 2 and f2.stock_verified and d2.action == "draft_sample_inquiry" and d2.preview["qty"] == 4
    # 예전 상태 버전으로는 다시 답할 수 없다
    assert c.post("/api/copilot/commitment-actions/answer", headers=KIM_H,
                  json={**body, "option": "0개"}).status_code == 409
    g = c.post("/api/me/mail/drafts/generate", headers=KIM_H,
               json={"context_type": "commitment", "context_id": f"{f2.id}#{f2.cycle}", "project_id": "pA",
                     "commitment_id": f2.id, "action_key": d2.action_key, "state_version": d2.state_version})
    assert g.status_code == 200, g.text
    dr = g.json()
    assert dr["attachments"] == [] and "4개" in dr["body_text"] and "구매 확약이 아니며" in dr["body_text"]
    assert "6개" not in dr["body_text"] and "confirm_order" in dr["forbid"]
    assert c.post("/api/copilot/commitment-actions/check", headers=KIM_H,
                  json={"project_id": "pSecret", "commitment_id": f2.id}).status_code == 403


def test_api_power_policy_answer(api):
    c, e = api
    now = datetime.now(KST)
    load_case(e, "AX15", at=now)
    f, d = dep_one(e, now=now)
    assert d.options == ["구동 허용", "충전 중 차단", "결정 보류"]
    body = {"project_id": "pA", "commitment_id": f.id, "action_key": d.action_key, "state_version": d.state_version}
    assert c.post("/api/copilot/commitment-actions/answer", headers=KIM_H,
                  json={**body, "option": "임의"}).status_code == 400
    assert c.post("/api/copilot/commitment-actions/answer", headers=KIM_H,
                  json={**body, "option": "충전 중 차단"}).status_code == 200
    f2, d2 = dep_one(e, now=datetime.now(KST))
    assert f2.policy_decided is True and d2.mode == "wait"


def test_api_dependency_event_and_already_done(api):
    c, e = api
    now = datetime.now(KST)
    load_case(e, "AX10", at=now)
    f, d = dep_one(e, now=now)
    r = c.post(f"/api/projects/pA/commitments/{f.id}/events", headers=KIM_H,
               json={"event_type": "dep_delivered", "payload": {"version_ok": False}})
    assert r.status_code == 200, r.text
    f2, d2 = dep_one(e, now=datetime.now(KST))
    assert d2.action == "confirm_version"
    assert c.post(f"/api/projects/pA/commitments/{f.id}/events", headers=KIM_H,
                  json={"event_type": "dep_need"}).status_code == 400  # 원문 전용 사건
    key = f"cm:{d2.action_key}:{d2.action}"
    r = c.post("/api/me/next-actions/feedback", headers=KIM_H,
               json={"suggestion_key": key, "suggestion_type": "commit_confirm_version", "outcome": "already_done",
                     "project_id": "pA", "commitment_id": f.id})
    assert r.status_code == 200 and r.json()["weights_changed"] is False
    _f3, d3 = dep_one(e, now=datetime.now(KST))
    assert d3.mode == "wait" and d3.reason_code == "done"

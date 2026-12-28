"""Platform 4.42.0: 주간업무보고 과제 · 담당 지정 · 목요일 입력 요청 · 금요일 재알림 (ADR 054).

과제 이름 · 사람 이름 · 업체명은 모두 지어낸 것이다. 실제 보고 과제는 저장소에 넣지 않고 팀장이 화면에서 붙여 넣는다.
"""
from __future__ import annotations

import asyncio
import json
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.weekly_flow import ITEM_MENU, OPEN, OWNERS, SUBMIT_VIEW
from core.weekly_report import WeeklyReports, parse_item_lines, report_week
from core.work_calendar import KST

from .conftest import make_engine

LEAD, KIM, PARK, CHOI = "lead@example.com", "kim@example.com", "park@example.com", "choi@example.com"
THU, FRI = date(2027, 1, 7), date(2027, 1, 8)
THU_15 = datetime(2027, 1, 7, 15, 0, tzinfo=KST)
FRI_9 = datetime(2027, 1, 8, 9, 0, tzinfo=KST)
FRI_10 = datetime(2027, 1, 8, 10, 0, tzinfo=KST)
PASTE = """1. 가상 센서 모듈 (가나상사)
   - 시제품 3차 평가
   - 결과 보고
2. 예시 구동 회로 개선
- 사내 공정 지그
  · 세부 줄은 빠진다
"""


# ================================================================ 1. 주 · 붙여 넣기
def test_report_week_is_that_weeks_friday():
    assert report_week(date(2027, 1, 4)) == FRI            # 월
    assert report_week(THU) == report_week(FRI) == FRI
    assert report_week(date(2027, 1, 9)) == date(2027, 1, 15)  # 토요일은 다음 주 보고


def test_paste_keeps_only_top_level_lines():
    assert parse_item_lines(PASTE) == ["가상 센서 모듈 (가나상사)", "예시 구동 회로 개선", "사내 공정 지그"]
    assert parse_item_lines("") == []


# ================================================================ 2. 저장소
def test_store_rules(tmp_path):
    st = WeeklyReports(tmp_path / "w.db")
    a, b = st.add_items(["과제 A", "과제 B", "과제 A"])
    assert [i["title"] for i in st.items()] == ["과제 A", "과제 B"] and st.add_items(["과제 B"]) == []
    st.update_item(a["id"], owners=[KIM, PARK])
    st.update_item(b["id"], owners=[KIM])
    assert st.owners() == [KIM, PARK] and [i["title"] for i in st.items_for(KIM)] == ["과제 A", "과제 B"]
    last_week = date(2027, 1, 1)
    st.submit(last_week, KIM, {a["id"]: {"result": "- 한 일", "plan": "- 측정 계획"}})
    assert st.last_plan(a["id"], KIM, FRI) == "- 측정 계획" and st.last_plan(a["id"], PARK, FRI) == ""
    with pytest.raises(ValueError):
        st.submit(FRI, PARK, {b["id"]: {"result": "x", "plan": "y"}})        # 맡지 않은 과제
    st.submit(FRI, KIM, {a["id"]: {"result": "r", "plan": "p"}})
    s = st.status(FRI)
    assert s["submitted"] == 0 and s["total"] == 2                          # B 를 아직 안 냄
    st.submit(FRI, KIM, {b["id"]: {"result": "r", "plan": "p"}})
    assert st.status(FRI)["submitted"] == 1
    st.lock(FRI, LEAD)
    with pytest.raises(PermissionError):
        st.submit(FRI, KIM, {a["id"]: {"result": "고침", "plan": "p"}})
    st.unlock(FRI)
    st.submit(FRI, KIM, {a["id"]: {"result": "고침", "plan": "p"}})
    st.close()


# ================================================================ 3. 흐름
@pytest.fixture
def engine(settings):
    settings.lead_emails = (LEAD,)
    eng = make_engine(settings)
    eng.ops.upsert_user(LEAD, display_name="한팀장", role="lead", slack_user_id="ULEAD")
    eng.ops.upsert_user(KIM, display_name="김연구", role="member", slack_user_id="UKIM")
    eng.ops.upsert_user(PARK, display_name="박설계", role="member", slack_user_id="UPARK")
    eng.ops.upsert_user(CHOI, display_name="최미연", role="member")              # Slack 미연결
    a, b, c = eng.weekly_flow.add_items(PASTE, LEAD)
    eng.weekly_flow.set_item(a["id"], owners=[KIM, PARK])
    eng.weekly_flow.set_item(b["id"], owners=[KIM])
    eng.weekly.submit(date(2027, 1, 1), KIM, {a["id"]: {"result": "-", "plan": "- 3차 평가\n- 결과 정리"}})
    eng.items = (a, b, c)
    return eng


class Slack:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, list]] = []

    async def __call__(self, uid, text, blocks):
        self.sent.append((uid, text, blocks or []))
        return {"ok": True, "channel": "D" + uid, "ts": f"{len(self.sent)}.0"}


def test_owner_must_be_registered_and_changes_are_logged(engine):
    a = engine.items[0]
    with pytest.raises(ValueError):
        engine.weekly_flow.set_item(a["id"], owners=["nobody@example.com"])
    engine.weekly_flow.set_item(a["id"], title="가상 센서 모듈", active=False)
    rows = engine.changes._rows("SELECT * FROM change_log WHERE entity='report_item' ORDER BY id")
    labels = [json.loads(r["changes_json"])[0]["label"] for r in rows]
    assert labels.count("과제") == 3 and "담당자" in labels and "이름" in labels


def test_modal_prefills_this_weeks_plan_and_reads_as_planned(engine):
    a, b, _ = engine.items
    view = engine.weekly_flow.modal(KIM, FRI, channel="DUKIM", ts="1.0")
    body = json.dumps(view, ensure_ascii=False)
    assert view["callback_id"] == SUBMIT_VIEW and "이번 주 계획: - 3차 평가" in body
    assert json.loads(view["private_metadata"]) == {"week": "2027-01-08", "channel": "DUKIM", "ts": "1.0"}
    values = {f"asplan_{a['id']}": {"v": {"selected_options": [{"value": "yes"}]}},
              f"plan_{a['id']}": {"v": {"value": "- 4차 평가"}},
              f"result_{b['id']}": {"v": {"value": ""}}, f"plan_{b['id']}": {"v": {"value": "- 회로 수정"}}}
    answers, errors = engine.weekly_flow.read_modal(KIM, FRI, values)
    assert answers[a["id"]]["result"].startswith("- 3차 평가")          # 계획대로 완료 → 이번 주 계획을 실적으로
    assert errors == {f"result_{b['id']}": "실적을 적거나 「계획대로 완료」를 골라 주세요."}


def test_thursday_ask_friday_remind_and_lead_status(engine, monkeypatch):
    a, b, _ = engine.items
    slack = Slack()
    engine.dm_sender = slack
    engine.notices.clock = lambda: THU_15
    out = asyncio.run(engine.weekly_flow.run_ask(THU_15))
    assert out == "입력 요청 2명 · 2027-01-08" and sorted(u for u, *_ in slack.sent) == ["UKIM", "UPARK"]
    kim = next(bl for u, _, bl in slack.sent if u == "UKIM")
    assert any(e.get("action_id") == OPEN for blk in kim for e in blk.get("elements", []))
    assert engine.weekly.ask_of(FRI, KIM)["slack_channel"] == "DUKIM"

    engine.weekly.submit(FRI, KIM, {a["id"]: {"result": "r", "plan": "p"}, b["id"]: {"result": "r", "plan": "p"}})
    slack.sent.clear()
    engine.notices.clock = lambda: FRI_9
    monkeypatch.setattr(engine.briefing, "absent", lambda d: {"박설계": "박설계 연차"})
    assert asyncio.run(engine.weekly_flow.run_remind(FRI_9)) == "재알림 0명 · 부재 1명 건너뜀"
    monkeypatch.setattr(engine.briefing, "absent", lambda d: {})
    assert asyncio.run(engine.weekly_flow.run_remind(FRI_9)) == "재알림 1명"
    assert [u for u, *_ in slack.sent] == ["UPARK"] and "아직 제출 전" in slack.sent[0][1]
    assert asyncio.run(engine.weekly_flow.run_remind(FRI_9)) == "재알림 0명"        # 한 번만

    slack.sent.clear()
    engine.notices.clock = lambda: FRI_10
    assert asyncio.run(engine.weekly_flow.run_status(FRI_10)).startswith("팀장 현황 1건")
    uid, text, _ = slack.sent[0]
    assert uid == "ULEAD" and "제출 1/2명" in text and "미제출: 박설계" in text and "담당 미지정 과제: 사내 공정 지그" in text


def test_locked_week_sends_nothing(engine):
    engine.dm_sender = Slack()
    engine.weekly.lock(FRI)
    assert asyncio.run(engine.weekly_flow.run_ask(THU_15)) == "확정됨"
    assert asyncio.run(engine.weekly_flow.run_remind(FRI_9)) == "확정됨"


def test_submitted_blocks_turn_button_into_edit(engine):
    blocks = engine.weekly_flow.submitted_blocks(KIM, FRI, "01/07 16:00")
    assert "제출함" in blocks[0]["text"]["text"] and blocks[1]["elements"][0]["text"]["text"] == "수정하기"


def test_app_home_sections(engine):
    member = engine.weekly_flow.home_section(engine.ops.get_user(KIM), THU)
    assert member[1]["accessory"]["action_id"] == OPEN and "0/2 제출" in member[1]["text"]["text"]
    assert engine.weekly_flow.home_section(engine.ops.get_user(CHOI), THU) == []
    engine.weekly_flow.set_item(engine.items[2]["id"], owners=[CHOI])
    lead = engine.weekly_flow.home_section(engine.ops.get_user(LEAD), THU)
    body = json.dumps(lead, ensure_ascii=False)
    pickers = [e for b in lead if b["type"] == "actions" for e in b["elements"] if e.get("action_id") == OWNERS]
    assert len(pickers) == 3 and sorted(pickers[0]["initial_users"]) == ["UKIM", "UPARK"]
    assert "initial_users" not in pickers[2] and "Slack 미연결 담당: 최미연" in body
    assert sum(1 for b in lead if b.get("accessory", {}).get("action_id") == ITEM_MENU) == 3


def test_jobs_registered(engine):
    jobs = {j["job_id"]: j["schedule"] for j in engine.scheduler.status()}
    assert jobs["weekly_ask"] == "목 15:00" and jobs["weekly_remind"] == "금 09:00" and jobs["weekly_status"] == "금 10:00"


# ================================================================ 4. 웹 API
def test_api(settings):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    eng = make_engine(settings)
    eng.ops.upsert_user(LEAD, display_name="한팀장", role="lead", slack_user_id="ULEAD")
    eng.ops.upsert_user(KIM, display_name="김연구", role="member", slack_user_id="UKIM")
    hl, hk = ({"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": e}
              for e in (LEAD, KIM))
    with TestClient(create_app(eng)) as c:
        assert c.post("/api/admin/weekly/items", headers=hk, json={"text": "x"}).status_code == 403
        added = c.post("/api/admin/weekly/items", headers=hl, json={"text": PASTE}).json()["added"]
        assert len(added) == 3
        iid = added[0]["id"]
        assert c.put(f"/api/admin/weekly/items/{iid}", headers=hl, json={"owners": ["x@example.com"]}).status_code == 400
        assert c.put("/api/admin/weekly/items/ri_none", headers=hl, json={"title": "t"}).status_code == 404
        item = c.put(f"/api/admin/weekly/items/{iid}", headers=hl, json={"owners": [KIM]}).json()["item"]
        assert item["owners"] == [KIM]
        me = c.get("/api/weekly/me", headers=hk, params={"week": "2027-01-07"}).json()
        assert me["week"] == "2027-01-08" and [i["id"] for i in me["items"]] == [iid]
        assert c.put("/api/weekly/me", headers=hk, json={"week": "2027-01-08", "answers": {added[1]["id"]: {}}}).status_code == 400
        ok = c.put("/api/weekly/me", headers=hk, json={"week": "2027-01-08", "answers": {iid: {"result": "r", "plan": "p"}}})
        assert ok.status_code == 200 and ok.json()["entries"][0]["via"] == "web"
        st = c.get("/api/admin/weekly/status", headers=hl, params={"week": "2027-01-08"}).json()
        assert st["submitted"] == 1 and len(st["unassigned"]) == 2 and st["entries"][0]["result"] == "r"
        assert c.put("/api/admin/weekly/lock", headers=hl, json={"week": "2027-01-08"}).json()["locked"]
        assert c.put("/api/weekly/me", headers=hk, json={"week": "2027-01-08", "answers": {iid: {"result": "x"}}}).status_code == 409
        assert not c.put("/api/admin/weekly/lock", headers=hl, json={"week": "2027-01-08", "locked": False}).json()["locked"]
        changes = c.get("/api/changes", headers=hl, params={"limit": 100}).json()["items"]
        assert {"report_item", "weekly_lock"} <= {r["entity"] for r in changes}

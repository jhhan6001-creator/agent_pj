"""Engine 4.13.0 PR 3: 목요일 미리보기 · 질문 · 수정 · 제출.

완료 조건(계획안 8절): 목요일 한 번의 제안으로 제출까지 가능하고, 두 채널(웹 · Slack)의 제출 상태가 일치한다.
과제 · 사람 · 근거는 모두 지어낸 것이다.
"""
from __future__ import annotations

import asyncio
import json
from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.schemas import ProjectBlackboard
from core.weekly_evidence import collect
from core.weekly_flow import OPEN
from core.work_calendar import KST

from .conftest import make_engine

LEAD, KIM, PARK = "lead@example.com", "kim@example.com", "park@example.com"
FRI = date(2027, 1, 8)
THU_13 = datetime(2027, 1, 7, 13, 0, tzinfo=KST)
THU_15 = datetime(2027, 1, 7, 15, 0, tzinfo=KST)
THU_17 = datetime(2027, 1, 7, 17, 0, tzinfo=KST)


def _utc(y, m, d, h):
    return datetime(y, m, d, h, tzinfo=KST).astimezone(timezone.utc).isoformat()


class Slack:
    def __init__(self):
        self.sent, self.updated = [], []

    async def __call__(self, uid, text, blocks):
        self.sent.append((uid, text, blocks or []))
        return {"ok": True, "channel": "D" + uid, "ts": f"{len(self.sent)}.0"}

    async def update(self, channel, ts, text, blocks):
        self.updated.append((channel, ts, text))
        return True


class Runner:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    async def __call__(self, email, prompt, **kw):
        self.calls.append(prompt)
        a = self.answers.pop(0) if self.answers else ""
        return {"ok": bool(a), "answer": a, "provider": "claude", "model": "", "reason": "" if a else "offline"}


def seed(eng):
    eng.ops.upsert_user(LEAD, display_name="한팀장", role="lead", slack_user_id="ULEAD")
    eng.ops.upsert_user(KIM, display_name="김연구", role="member", slack_user_id="UKIM")
    eng.ops.upsert_user(PARK, display_name="박설계", role="member", slack_user_id="UPARK")
    eng.bb.save_project(ProjectBlackboard(project_id="pA", project_name="가상 측정 과제"))
    eng.bb.save_project(ProjectBlackboard(project_id="pB", project_name="가상 발주 과제"))
    a, b = eng.weekly_flow.add_items("A 과제\nB 과제", LEAD)
    eng.weekly_flow.set_item(a["id"], owners=[KIM], project_ids=["pA"])
    eng.weekly_flow.set_item(b["id"], owners=[KIM, PARK], project_ids=["pB"])
    eng.ops.log_activity(actor_email=KIM, action_type="file_upload", summary="시제품 3대 전류 측정표 올림",
                         project_id="pA", source="dashboard", created_at=_utc(2027, 1, 5, 10))
    eng.ops.log_activity(actor_email=KIM, action_type="file_upload", summary="부품 발주 요청서 초안 올림",
                         project_id="pB", source="dashboard", created_at=_utc(2027, 1, 6, 10))
    eng.ops.upsert_item(item_type="milestone", title="재측정", project_id="pA", due_date="2027-01-12")
    return a, b


def draft_answer(eng, a, b):
    ev = {i["item_id"]: {e["kind"]: e["id"] for e in i["evidence"]} for i in collect(eng, KIM, FRI, THU_13)["items"]}
    return json.dumps({"items": [
        {"item_id": a["id"], "results": [{"text": "시제품 3대 전류 측정표 작성", "state": "done",
                                          "evidence_ids": [ev[a["id"]]["artifact"]]}],
         "plans": [{"text": "재측정으로 초과 원인 확인", "kind": "scheduled", "evidence_ids": [ev[a["id"]]["milestone_due"]]}],
         "question": None},
        {"item_id": b["id"], "results": [{"text": "부품 발주 완료", "state": "done", "evidence_ids": [ev[b["id"]]["artifact"]]}],
         "plans": [{"text": "업체 회신 확인", "kind": "proposed", "evidence_ids": []}],
         "question": {"field": "result", "text": "업체가 발주를 접수했나요?",
                      "choices": [{"label": "요청만 완료", "result": "발주 요청 완료", "plan": "업체 접수 확인"},
                                  {"label": "발주 확정"}, {"label": "모름"}]}}]}, ensure_ascii=False)


@pytest.fixture
def engine(settings):
    settings.lead_emails = (LEAD,)
    eng = make_engine(settings)
    eng.items = seed(eng)
    eng.weekly.set_ai_settings(KIM, enabled=True)
    eng.connect_scheduled = Runner(draft_answer(eng, *eng.items))
    asyncio.run(eng.weekly_copilot.run_prepare(THU_13))
    return eng


def test_ai_draft_marks_unbacked_done_as_check(engine):
    a, b = engine.items
    d = engine.weekly.personal_draft(FRI, KIM, b["id"])
    assert d["lines"]["results"][0]["state"] == "check"                    # 요청서 초안으로 「발주 완료」 금지
    assert engine.weekly_flow.draft_view(KIM, FRI)["state"] == "needs_check"


def test_thursday_dm_shows_ready_draft_and_opens_check_modal(engine):
    slack = Slack()
    engine.dm_sender, engine.notices.clock = slack, (lambda: THU_15)
    assert asyncio.run(engine.weekly_flow.run_ask(THU_15)).startswith("입력 요청 2명")
    kim = next((t, bl) for u, t, bl in slack.sent if u == "UKIM")
    assert kim[0].startswith("주간보고 초안이 준비됐습니다 · 2개 과제 중 1건 확인 필요")
    btn = [e for blk in kim[1] for e in blk.get("elements", []) if e.get("action_id") == OPEN][0]
    assert btn["text"]["text"] == "초안 확인"
    park = next(t for u, t, _ in slack.sent if u == "UPARK")
    assert park.startswith("주간업무보고 입력")                                 # 자동 작성을 켜지 않은 사람은 그대로
    view = json.dumps(engine.weekly_flow.modal(KIM, FRI), ensure_ascii=False)
    assert "- 시제품 3대 전류 측정표 작성" in view and "확인: 업체가 발주를 접수했나요?" in view
    assert engine.connect_scheduled.calls and len(engine.connect_scheduled.calls) == 1   # 같은 근거면 15시에 다시 쓰지 않음


def test_choice_changes_only_that_item_and_keeps_user_edits(engine):
    a, b = engine.items
    engine.weekly.save_draft(FRI, KIM, a["id"], result="- 시제품 3대 측정 완료 · 1대 목표 초과")
    engine.weekly_flow.answer_question(KIM, FRI, b["id"], "요청만 완료")
    db = engine.weekly.personal_draft(FRI, KIM, b["id"])
    assert db["result"] == "- 발주 요청 완료" and db["plan"].endswith("- 업체 접수 확인")
    assert db["question"]["answer"] == "요청만 완료" and db["question"]["answered_via"] == "web"
    assert engine.weekly.personal_draft(FRI, KIM, a["id"])["result"] == "- 시제품 3대 측정 완료 · 1대 목표 초과"
    assert engine.weekly_flow.draft_view(KIM, FRI)["state"] == "ready"
    with pytest.raises(ValueError):
        engine.weekly_flow.answer_question(KIM, FRI, b["id"], "없는 선택지")


def test_unknown_keeps_only_confirmed_lines(engine):
    _, b = engine.items
    engine.weekly_flow.answer_question(KIM, FRI, b["id"], "모름")
    assert engine.weekly.personal_draft(FRI, KIM, b["id"])["result"] == ""


def test_slack_modal_answer_and_submit_updates_both_channels(engine):
    a, b = engine.items
    slack = Slack()
    engine.dm_sender, engine.message_updater, engine.notices.clock = slack, slack.update, (lambda: THU_15)
    asyncio.run(engine.weekly_flow.run_ask(THU_15))
    da, dbb = engine.weekly.personal_draft(FRI, KIM, a["id"]), engine.weekly.personal_draft(FRI, KIM, b["id"])
    values = {f"result_{a['id']}": {"v": {"value": da["result"]}}, f"plan_{a['id']}": {"v": {"value": da["plan"]}},
              f"result_{b['id']}": {"v": {"value": dbb["result"]}}, f"plan_{b['id']}": {"v": {"value": dbb["plan"]}},
              f"q_{b['id']}": {"v": {"selected_option": {"value": "0"}}}}
    assert engine.weekly_flow.save_modal(KIM, FRI, values) == {}
    engine.weekly_flow.submit_drafts(KIM, FRI, via="slack")
    entries = {e["item_id"]: e for e in engine.weekly.entries(FRI, email=KIM)}
    assert entries[b["id"]]["result"] == "- 발주 요청 완료" and entries[b["id"]]["via"] == "slack"
    assert engine.weekly_flow.draft_view(KIM, FRI)["state"] == "submitted"
    home = engine.weekly_flow.home_section(engine.ops.get_user(KIM), date(2027, 1, 7))
    assert "2/2 제출" in home[1]["text"]["text"]


def test_web_submit_rewrites_the_slack_request_dm(settings):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    eng = make_engine(settings)
    a, b = seed(eng)
    slack = Slack()
    eng.dm_sender, eng.message_updater, eng.notices.clock = slack, slack.update, (lambda: THU_15)
    asyncio.run(eng.weekly_flow.run_ask(THU_15))
    hk = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": KIM}
    with TestClient(create_app(eng)) as c:
        wk = "2027-01-08"
        for iid in (a["id"], b["id"]):
            c.patch("/api/weekly/me/draft", headers=hk, json={"week": wk, "item_id": iid, "result": "- r", "plan": "- p"})
        assert c.post("/api/weekly/me/draft/answer", headers=hk,
                      json={"week": wk, "item_id": a["id"], "choice": "x"}).status_code == 400
        assert c.put("/api/weekly/me", headers=hk, json={"week": wk, "from_draft": True}).status_code == 200
    assert slack.updated == [("DUKIM", "1.0", "주간업무보고 제출함")]


def test_target_time_nudge_once_and_only_unsubmitted(engine):
    a, b = engine.items
    slack = Slack()
    engine.dm_sender, engine.notices.clock = slack, (lambda: THU_17)
    engine.weekly.submit(FRI, PARK, {b["id"]: {"result": "r", "plan": "p"}})
    assert asyncio.run(engine.weekly_flow.run_nudge(THU_17)) == "목표 시각 안내 1명"
    nudges = [(u, t) for u, t, _ in slack.sent if "목표 제출 시각" in t]
    assert [u for u, _ in nudges] == ["UKIM"]                              # 낸 사람 · 팀장에게는 보내지 않는다
    assert asyncio.run(engine.weekly_flow.run_nudge(THU_17)) == "목표 시각 안내 0명"
    jobs = {j["job_id"]: j["schedule"] for j in engine.scheduler.status()}
    assert jobs["weekly_nudge"] == "목 17:00"


def test_revision_shows_before_after_and_schedule_impact(engine):
    a, _ = engine.items
    engine.connect_scheduled = Runner(json.dumps({"lines": ["부품 변경부터 진행"]}, ensure_ascii=False))
    engine.weekly_copilot.start_revision(KIM, FRI, a["id"], "plan", "다음 주에는 재측정 대신 부품 변경부터")

    async def drain():
        await asyncio.sleep(0)
        await engine.drain_background(5)

    asyncio.run(engine.weekly_copilot._revise(KIM, FRI, a["id"], "plan", "다음 주에는 재측정 대신 부품 변경부터"))
    prop = engine.weekly_flow.draft_view(KIM, FRI)["items"][0]["proposal"]
    assert prop["before"] == "- 재측정으로 초과 원인 확인" and prop["after"] == "- 부품 변경부터 진행"
    assert "확정된 일정에 영향" in prop["schedule_note"] and "달력은 바꾸지 않았습니다" in prop["schedule_note"]
    assert engine.ops.list_items(project_id="pA")[0]["due_date"] == "2027-01-12"   # 달력 그대로
    engine.weekly_copilot.decide_revision(KIM, FRI, a["id"], True)
    d = engine.weekly.personal_draft(FRI, KIM, a["id"])
    assert d["plan"] == "- 부품 변경부터 진행" and "proposal" not in d["lines"] and "plan" in d["edited"]


def test_new_evidence_after_submit_is_shown_as_difference(engine):
    a, b = engine.items
    engine.weekly_flow.answer_question(KIM, FRI, b["id"], "요청만 완료")
    engine.weekly_flow.submit_drafts(KIM, FRI)
    engine.weekly._exec("UPDATE weekly_entries SET submitted_at=?", (_utc(2027, 1, 7, 15),))   # 목 15시 제출로 고정
    engine.ops.log_activity(actor_email=KIM, action_type="approve", summary="업체 접수 확인 승인", project_id="pB",
                            source="dashboard", created_at=_utc(2027, 1, 7, 16))
    view = engine.weekly_flow.draft_view(KIM, FRI, now=THU_17)
    row = next(r for r in view["items"] if r["id"] == b["id"])
    assert [e["text"] for e in row["new_since_submit"]] == ["업체 접수 확인 승인"] and view["state"] == "submitted"

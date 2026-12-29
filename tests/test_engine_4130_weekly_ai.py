"""Engine 4.13.0 PR 2: 개인 AI 예약 작성 · 구조화 응답 검증 · 호출 예산.

완료 조건(계획안 8절): 허용된 구독 한 개로 초안 작성. 오프라인 · 한도 초과 시 입력 보존, 공용 호출 0건.
과제 · 사람 · 근거는 모두 지어낸 것이다. 실제 개인 구독 확인은 운영 PC 에서 따로 한다.
"""
from __future__ import annotations

import asyncio
import json
from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.schemas import ProjectBlackboard
from core.versions import CONNECT
from core.weekly_evidence import collect
from core.weekly_writer import build_prompt, parse, verify
from core.work_calendar import KST

from .conftest import make_engine
from .test_v092 import KIM, KIM_H, TUNNEL

LEAD = "lead@example.com"
FRI = date(2027, 1, 8)
THU_13 = datetime(2027, 1, 7, 13, 0, tzinfo=KST)
ME, PC = "/api/me/connect", "/api/worker/connect"
INFO = {"hostname": "LAB-01", "version": CONNECT}


def _utc(y, m, d, h):
    return datetime(y, m, d, h, tzinfo=KST).astimezone(timezone.utc).isoformat()


def seed(eng):
    eng.ops.upsert_user(LEAD, display_name="한팀장", role="lead")
    eng.ops.upsert_user(KIM, display_name="김연구", role="member")
    eng.bb.save_project(ProjectBlackboard(project_id="pS", project_name="가상 센서 모듈"))
    (a,) = eng.weekly_flow.add_items("가상 센서 모듈", LEAD)
    eng.weekly_flow.set_item(a["id"], owners=[KIM], project_ids=["pS"])
    eng.ops.log_activity(actor_email=KIM, action_type="file_upload", summary="시제품 3대 전류 측정표 올림",
                         project_id="pS", source="dashboard", created_at=_utc(2027, 1, 5, 10))
    eng.ops.upsert_item(item_type="meeting", title="센서 검토 회의", project_id="pS", due_date="2027-01-06",
                        attendees=["김연구"])
    eng.ops.upsert_item(item_type="milestone", title="2차 평가", project_id="pS", due_date="2027-01-12")
    return a


@pytest.fixture
def engine(settings):
    eng = make_engine(settings)
    eng.item = seed(eng)
    return eng


def _ids(eng):
    ev = collect(eng, KIM, FRI, THU_13)["items"][0]["evidence"]
    return {e["kind"]: e["id"] for e in ev}


def answer(item_id, ids, *, results=None, plans=None, question=None):
    return json.dumps({"items": [{
        "item_id": item_id,
        "results": results if results is not None else [
            {"text": "시제품 3대 전류 측정표 작성", "state": "done", "evidence_ids": [ids["artifact"]]}],
        "plans": plans if plans is not None else [
            {"text": "2차 평가 준비 · 평가표 확보", "kind": "scheduled", "evidence_ids": [ids["milestone_due"]]}],
        "question": question}]}, ensure_ascii=False)


# ================================================================ 지시 · 검증
def test_prompt_carries_rules_and_only_own_evidence(engine):
    bundle = collect(engine, KIM, FRI, THU_13)
    prompt = build_prompt(bundle, style="실적은 두 줄로")
    assert "계획이나 회의 참석을 완료 실적으로 바꾸지 않는다" in prompt and "제출 · 전송 · 도구 실행을 요청하지 않는다" in prompt
    assert "실적은 두 줄로" in prompt and "can_back_done=true] 시제품 3대 전류 측정표 올림" in prompt
    assert KIM not in prompt                                                 # 이메일 · 내부 ref 는 보내지 않는다


def test_verify_rules(engine):
    ids, iid = _ids(engine), engine.item["id"]
    bundle = collect(engine, KIM, FRI, THU_13)
    ok = verify(parse("```json\n" + answer(iid, ids) + "\n```"), bundle)
    assert ok["ok"] and ok["items"][iid]["lines"]["results"][0]["state"] == "done"
    assert ok["items"][iid]["plan"] == "- 2차 평가 준비 · 평가표 확보"
    assert set(ok["items"][iid]["lines"]["evidence"]) == {ids["artifact"], ids["milestone_due"]}

    meeting_done = verify(parse(answer(iid, ids, results=[
        {"text": "센서 검토 회의 완료", "state": "done", "evidence_ids": [ids["meeting"]]},
        {"text": "시제품 5대 측정", "state": "done", "evidence_ids": [ids["artifact"]]},
        {"text": "근거 없는 일", "state": "done", "evidence_ids": []}])), bundle)
    rows = meeting_done["items"][iid]["lines"]["results"]
    warns = " ".join(meeting_done["items"][iid]["warnings"])
    assert [r["state"] for r in rows] == ["check", "check", "check"]
    assert "완료 근거 부족" in warns and "5대" in warns and "근거 없는 실적" in warns
    assert meeting_done["items"][iid]["question"]["text"]                     # 확인 질문으로 돌린다

    downgraded = verify(parse(answer(iid, ids, plans=[{"text": "부품 변경", "kind": "scheduled", "evidence_ids": []}])), bundle)
    assert downgraded["items"][iid]["lines"]["plans"][0]["kind"] == "proposed"
    bad = verify(parse(json.dumps({"items": [{"item_id": "ri_other", "results": []}]})), bundle)
    assert not bad["ok"] and "맡지 않은 과제" in bad["feedback"] and bad["missing"] == [iid]
    assert not verify(parse("글로만 답함"), bundle)["ok"]
    q = verify(parse(answer(iid, ids, question={"field": "result", "text": "발주가 접수됐나요?",
                                                 "choices": ["요청만 완료", {"label": "접수 확인", "result": "발주 접수 확인"}]})),
               bundle)["items"][iid]["question"]
    assert [c["label"] for c in q["choices"]] == ["요청만 완료", "접수 확인", "직접 입력"]


# ================================================================ 예약 실행 · 예산 · 공용 호출 0건
class FakeRunner:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls: list[dict] = []

    async def __call__(self, email, prompt, **kw):
        self.calls.append({"email": email, **kw})
        nxt = self.answers.pop(0) if self.answers else {"ok": False, "reason": "offline"}
        return nxt if isinstance(nxt, dict) else {"ok": True, "answer": nxt, "provider": "claude", "model": "opus",
                                                  "reason": ""}


class NoTeamLLM:
    def __getattr__(self, name):
        raise AssertionError(f"팀 공용 LLM 호출: {name}")


def test_prepare_writes_draft_once_and_reuses(engine):
    ids, iid = _ids(engine), engine.item["id"]
    engine.weekly.set_ai_settings(KIM, enabled=True)
    runner = FakeRunner(answer(iid, ids))
    engine.connect_scheduled = runner
    real, engine.llm = engine.llm, NoTeamLLM()
    try:
        assert asyncio.run(engine.weekly_copilot.run_prepare(THU_13)) == "초안 1/1명"
        assert asyncio.run(engine.weekly_copilot.generate(KIM, FRI, THU_13))["reason"] == "reused"
    finally:
        engine.llm = real
    assert len(runner.calls) == 1 and runner.calls[0]["allow_switch"] is False and runner.calls[0]["interactive"] is False
    d = engine.weekly.personal_draft(FRI, KIM, iid)
    assert d["result"] == "- 시제품 3대 전류 측정표 작성" and d["source"] == "ai:claude"
    assert engine.weekly.status(FRI)["submitted"] == 0                       # 초안은 제출이 아니다
    view = engine.weekly_flow.draft_view(KIM, FRI, run=engine.weekly.run(FRI, KIM))
    assert view["state"] == "ready"


def test_invalid_answer_gets_one_repair_and_budget_stops(engine):
    ids, iid = _ids(engine), engine.item["id"]
    engine.weekly.set_ai_settings(KIM, enabled=True)
    engine.connect_scheduled = runner = FakeRunner("형식 위반", answer(iid, ids))
    assert asyncio.run(engine.weekly_copilot.generate(KIM, FRI, THU_13))["state"] == "done"
    assert len(runner.calls) == 2 and engine.weekly.run(FRI, KIM)["attempts"] == 2
    engine.ops.log_activity(actor_email=KIM, action_type="approve", summary="새 승인", project_id="pS",
                            source="dashboard", created_at=_utc(2027, 1, 7, 12))
    engine.connect_scheduled = runner = FakeRunner("형식 위반", "형식 위반")
    out = asyncio.run(engine.weekly_copilot.generate(KIM, FRI, THU_13))
    assert len(runner.calls) == 1 and out["reason"] == "invalid"            # 주 3회 상한
    assert engine.weekly.personal_draft(FRI, KIM, iid)["result"]             # 먼저 쓴 초안은 남는다
    engine.ops.log_activity(actor_email=KIM, action_type="approve", summary="또 승인", project_id="pS",
                            source="dashboard", created_at=_utc(2027, 1, 7, 12))
    assert asyncio.run(engine.weekly_copilot.generate(KIM, FRI, THU_13))["reason"] == "budget"


def test_offline_keeps_manual_input_and_shows_recovery(engine):
    iid = engine.item["id"]
    engine.weekly.set_ai_settings(KIM, enabled=True)
    engine.weekly.save_draft(FRI, KIM, iid, result="- 내가 쓴 실적", plan="- 내가 쓴 계획")
    engine.connect_scheduled = FakeRunner({"ok": False, "reason": "offline"})
    assert asyncio.run(engine.weekly_copilot.generate(KIM, FRI, THU_13))["reason"] == "offline"
    st = engine.weekly_copilot.status(KIM, FRI)
    assert st["state"] == "failed" and st["action"] == "PC 연결 확인"
    assert engine.weekly.personal_draft(FRI, KIM, iid)["result"] == "- 내가 쓴 실적"


def test_approval_mode_prepares_evidence_only_and_settings_rules(engine):
    engine.weekly.set_ai_settings(KIM, enabled=True, scheduled=False)
    engine.connect_scheduled = runner = FakeRunner()
    asyncio.run(engine.weekly_copilot.run_prepare(THU_13))
    assert runner.calls == [] and engine.weekly_copilot.status(KIM, FRI)["action"] == "내 AI로 작성"
    with pytest.raises(ValueError):
        engine.weekly.set_ai_settings(KIM, auto_submit=True)                 # 1차 범위에서 끈다
    assert engine.weekly.set_ai_settings(KIM, weekly_cap=9)["weekly_cap"] == 3
    jobs = {j["job_id"]: j["schedule"] for j in engine.scheduler.status()}
    assert jobs["weekly_prepare"] == "목 13:00"


def test_setup_notice_goes_to_lead_once(engine):
    sent = []

    async def dm(uid, text, blocks):
        sent.append(text)
        return {"ok": True, "channel": "D" + uid, "ts": "1.0"}

    engine.ops.upsert_user(LEAD, display_name="한팀장", role="lead", slack_user_id="ULEAD")
    engine.dm_sender = dm
    engine.notices.clock = lambda: THU_13
    assert asyncio.run(engine.weekly_copilot.setup_notice(THU_13))
    assert not asyncio.run(engine.weekly_copilot.setup_notice(THU_13))
    assert len(sent) == 1 and "양식이 등록되지 않았습니다" in sent[0]


# ================================================================ 실제 Connect 경로 (합성 PC)
@pytest.fixture
def api(settings):
    settings.require_cf_access = True
    settings.public_worker_url = "wss://pc.example.test/ws/worker"
    eng = make_engine(settings)
    eng.item = seed(eng)
    with TestClient(create_app(eng)) as c:
        yield c, eng


def _pair(c):
    code = c.post(ME + "/pair", headers=KIM_H, json={}).json()["code"]
    token = c.post(PC + "/claim", headers={**TUNNEL, "Authorization": "Bearer " + code}, json=INFO).json()["token"]
    return token, c.get(ME, headers=KIM_H).json()["devices"][0]["id"]


@pytest.mark.asyncio
async def test_scheduled_slot_uses_own_model_and_consent(api):
    c, e = api
    token, device = _pair(c)
    pc = {**TUNNEL, "Authorization": "Bearer " + token}
    run = e.connect_scheduled
    assert (await run(KIM, "합성 프롬프트"))["reason"] == "no_pc"
    assert c.put(ME + "/route?device=" + device, headers=KIM_H).is_success
    assert (await run(KIM, "합성 프롬프트"))["reason"] == "no_consent"          # 동의 없으면 승인 창을 띄우지 않는다
    assert c.put(ME + f"/route?device={device}&ax_consent=true", headers=KIM_H).is_success
    assert c.put(ME + "/models", headers=KIM_H, json={"provider": "codex", "model": "", "effort": "high"}).is_success
    task = asyncio.create_task(run(KIM, "합성 주간보고 프롬프트", timeout_s=5))
    await asyncio.sleep(0.05)
    job = c.post(PC + "/jobs", headers=pc, json=INFO).json()
    assert job["prompt"] == "합성 주간보고 프롬프트" and job["effort"] == "high"   # 경량 전환 없이 본인 선택
    assert c.post(PC + "/jobs/" + job["job"], headers=pc, json={"action": "start"}).is_success
    assert c.post(PC + "/jobs/" + job["job"], headers=pc, json={"action": "quota"}).is_success
    out = await asyncio.wait_for(task, 3)
    assert out == {"ok": False, "answer": "", "provider": "codex", "model": "", "reason": "quota"}  # 다른 구독으로 넘어가지 않음
    again = await asyncio.wait_for(run(KIM, "합성 프롬프트", timeout_s=2), 5)
    assert again["reason"] == "quota" and again["provider"] == "codex"       # 한도 대기 중에도 Claude 로 바꾸지 않는다


def test_api_settings_and_manual_generate(api):
    c, e = api
    got = c.put("/api/weekly/me/ai-settings", headers=KIM_H, json={"enabled": True, "scope": ["activity"]}).json()
    assert got["settings"]["enabled"] and got["settings"]["scope"] == ["activity"] and got["settings"]["auto_submit"] is False
    assert c.put("/api/weekly/me/ai-settings", headers=KIM_H, json={"auto_submit": True}).status_code == 400
    assert c.post("/api/weekly/me/draft/generate", headers=KIM_H, json={"week": "2027-01-08"}).json()["ai"]["state"] == "queued"
    view = c.get("/api/weekly/me/draft", headers=KIM_H, params={"week": "2027-01-08"}).json()
    assert view["ai_settings"]["enabled"] and "ai" in view

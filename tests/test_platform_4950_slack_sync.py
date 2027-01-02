"""RD-AX 5.0 단위 16: Slack 후속 질문 · 검토안 · 기존 승인 동기화 (ADR 097). 과제 · 사람 · 제안 · 병목은 모두 합성이다.

완료 기준(v1.2 16장 16행): Slack 과 웹에서 같은 결정을 중복 실행하지 않는다.
설계 기준: 6.3(한 번만 유효한 전환, 뒤늦은 Slack 단추에는 완료자 · 시각과 현 상태), 10.4(후속 질문), 10.5(최종 전환은 한 번),
22.3(웹에서 처리하면 대기 중인 Slack 발송 취소, 이전 판의 결정을 최신 판에 적용하지 않음), 통합개발기준 S12(채널에는 허용된 것만 본인에게).
실제 Slack 워크스페이스에는 보내지 않는다. Slack 호출은 모두 가짜 함수다.
"""
from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from adapters.slack_actions import SlackActions
from adapters.slack_lookup import SlackLookup
from core import decision_once as do
from core import slack_actions as sa
from core import slack_followup as fu
from core.api_server import create_app
from core.engine import EngineResult
from core.slack_blocks import read_value, render_notices
from core.work_calendar import KST

from .conftest import make_engine

LEAD, KIM, PARK = "lead@example.com", "kim@example.com", "park@example.com"
WED_10 = datetime(2027, 1, 6, 10, 0, tzinfo=KST)
H = {e: {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": e}
     for e in (LEAD, KIM, PARK)}
PID = "p_syn"


class Slack:
    """DM 보내기 · 메시지 고치기를 기록하는 가짜."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str, list]] = []
        self.updated: list[tuple[str, str, str, list]] = []

    async def dm(self, uid, text, blocks):
        self.sent.append((uid, text, blocks or []))
        return {"ok": True, "channel": "D" + uid, "ts": f"{len(self.sent)}.0"}

    async def update(self, channel, ts, text, blocks=None):
        self.updated.append((channel, ts, text, blocks or []))
        return True

    def to(self, uid):
        return [s for s in self.sent if s[0] == uid]

    def buttons(self, uid, action_id):
        return [read_value(e.get("value", "")) for _, _, bl in self.to(uid) for b in bl if b.get("type") == "actions"
                for e in b["elements"] if e.get("action_id") == action_id]


def people(eng) -> None:
    eng.ops.upsert_user(LEAD, display_name="한팀장", role="lead", slack_user_id="ULEAD")
    eng.ops.upsert_user(KIM, display_name="김연구", role="member", slack_user_id="UKIM")
    eng.ops.upsert_user(PARK, display_name="박설계", role="member", slack_user_id="UPARK")
    eng.bb.get_project(PID, "[합성] 가상 시제품")


def wire(eng) -> Slack:
    slack = Slack()
    eng.dm_sender, eng.message_updater = slack.dm, slack.update
    eng.notices.clock = lambda: WED_10
    return slack


@pytest.fixture
def client(settings):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    eng = make_engine(settings)
    people(eng)
    slack = wire(eng)
    with TestClient(create_app(eng)) as c:
        c.engine, c.slack = eng, slack
        yield c


def flush(eng, slack) -> None:
    async def go():
        await eng.notices.flush(slack.dm, render_notices, WED_10)
        await eng.drain_background(5)
    asyncio.run(go())


def open_gate(eng, run_id: str = "run_a") -> dict:
    """실행 하나가 승인 대기에서 멈춘 상태를 만든다(엔진 실행 없이)."""
    gate = {"kind": "ppt_approval", "thread_id": "web-1", "plan": {"intent_summary": "[합성] 제안서 검토"}}
    eng._active[PID] = {"run_id": run_id}
    eng._set_gate(PID, gate)
    eng._active.pop(PID, None)
    return eng.bb.get_project(PID).pending_human_gate


def fake_resume(eng, then_gate: str = "") -> list:
    """게이트를 닫고(다음 게이트를 열 수도 있다) 실행 횟수를 센다. 모델 · 에이전트는 부르지 않는다."""
    calls: list = []

    async def _resume_locked(project_id, action, feedback, on_progress):
        calls.append((project_id, action, feedback))
        p = eng.bb.get_project(project_id)
        p.pending_human_gate = None
        eng.bb.save_project(p)
        if then_gate:
            open_gate(eng, then_gate)
        return EngineResult("completed", "다음 단계 완료(가상)", project_id)

    eng._resume_locked = _resume_locked
    return calls


def wait_until(fn, timeout: float = 5.0) -> None:
    end = time.time() + timeout
    while time.time() < end:
        if fn():
            return
        time.sleep(0.05)
    raise AssertionError("시간 안에 끝나지 않음")


def adapter_for(eng):
    """SlackActions · SlackLookup 가 쓰는 만큼만 흉내 낸 어댑터."""
    return SimpleNamespace(engine=eng, team_id="T0SYN", _bind=lambda u: None, can_notify=lambda pid, tid: False,
                           dm_blocks=AsyncMock())


# ================================================================ 1. 결정 기록
def test_ledger_claims_once_and_tells_who(settings):
    led = do.DecisionLedger(settings.db_path)
    assert led.claim("gate", PID, "g1", verb="승인", actor=LEAD, actor_name="한팀장", via="web") is None
    prior = led.claim("gate", PID, "g1", verb="승인", actor=KIM, actor_name="김연구", via="slack_dm")
    assert prior["actor_name"] == "한팀장" and prior["via"] == "web" and prior["state"] == "claimed"
    assert "처리된 결정" in do.already_text(prior) and "웹에서 승인하는 중입니다" in do.already_text(prior)
    led.release("gate", PID, "g1", KIM)          # 남이 잡은 것은 놓지 못한다
    assert led.get("gate", PID, "g1")["actor"] == LEAD
    led.settle("gate", PID, "g1")
    assert "한팀장님이" in do.already_text(led.last("gate", PID)) and "웹에서 승인했습니다" in do.already_text(led.last("gate", PID))
    # 잡은 채로 멈춘 기록: 시간이 지났고 대상이 아직 열려 있을 때만 다음 사람이 이어받는다
    old = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat(timespec="seconds")
    led2 = do.DecisionLedger(settings.db_path, clock=lambda: old)
    assert led2.claim("gate", PID, "g2", verb="승인", actor=LEAD, actor_name="한팀장", via="web") is None
    assert led.claim("gate", PID, "g2", verb="승인", actor=KIM, actor_name="김연구", via="web", still_open=lambda: False)
    assert led.claim("gate", PID, "g2", verb="승인", actor=KIM, actor_name="김연구", via="web", still_open=lambda: True) is None


def test_gate_gets_unique_mark_and_dm_button_carries_it(settings):
    eng = make_engine(settings)
    people(eng)
    slack = wire(eng)
    gate = open_gate(eng)
    flush(eng, slack)
    assert gate["run_id"] == "run_a" and gate["gate_id"] == "run_a:ppt_approval"   # 알림 전에 실행 번호가 채워진다
    value = slack.buttons("ULEAD", sa.GATE_APPROVE)[0]
    assert value["g"] == "run_a:ppt_approval" and value["r"] == "run_a"
    assert not slack.to("UKIM")                                                    # 승인 권한이 없는 사람에게는 가지 않는다


# ================================================================ 2. 승인 대기: 웹 · DM · 과제 스레드가 한 번만
def test_web_then_slack_dm_runs_once_and_late_button_tells_who(client):
    eng, slack = client.engine, client.slack
    calls = fake_resume(eng)
    open_gate(eng)
    flush(eng, slack)
    value = slack.buttons("ULEAD", sa.GATE_APPROVE)[0]
    r = client.post(f"/api/projects/{PID}/gate/approve", headers=H[LEAD])
    assert r.status_code == 200
    wait_until(lambda: len(calls) == 1 and eng.bb.get_project(PID).pending_human_gate is None)
    # 웹에서 한 번 더: 같은 결정이므로 409 와 누가 했는지
    again = client.post(f"/api/projects/{PID}/gate/approve", headers=H[LEAD])
    assert again.status_code == 409 and again.json()["detail"]["code"] == "already_decided"
    assert again.json()["detail"]["by"] == "한팀장" and again.json()["detail"]["via"] == "web"
    # 늦게 누른 DM 단추: 실행하지 않고 본인에게 먼저 한 사람을 알린다
    acts = SlackActions(adapter_for(eng))
    gate, why = acts._gate_check(eng.ops.get_user(LEAD), value)
    assert gate is None and why.startswith("이미 처리된 결정입니다. 한팀장님이") and "웹에서 승인했습니다" in why
    assert len(calls) == 1


def test_slack_dm_first_then_web_is_refused(client):
    eng = client.engine
    calls = fake_resume(eng)
    gate = open_gate(eng)
    acts = SlackActions(adapter_for(eng))
    value = {"p": PID, "t": "web-1", "r": gate["run_id"], "g": do.gate_token(gate)}
    why = asyncio.run(acts._resume(None, "ULEAD", eng.ops.get_user(LEAD), value, gate, "approve"))
    assert why == "" and len(calls) == 1
    r = client.post(f"/api/projects/{PID}/gate/approve", headers=H[LEAD])
    assert r.status_code == 409 and r.json()["detail"]["via"] == "slack_dm"
    assert "Slack DM에서 승인했습니다" in r.json()["detail"]["message"]
    # 같은 DM 단추를 두 번 눌러도(연속 클릭) 두 번째는 실행하지 않는다
    again = asyncio.run(acts._resume(None, "ULEAD", eng.ops.get_user(LEAD), value, gate, "approve"))
    assert again.startswith("이미 처리된 결정입니다") and len(calls) == 1


def test_simultaneous_web_and_slack_claim_only_one(client):
    """DM 쪽이 게이트를 잡고 아직 실행하기 전에 웹에서 눌러도, 먼저 잡은 쪽만 전환을 일으킨다."""
    eng = client.engine
    calls = fake_resume(eng)
    gate = open_gate(eng)
    assert do.claim_gate(eng, PID, gate, verb="승인", actor=LEAD, actor_name="한팀장", via="slack_dm") is None
    r = client.post(f"/api/projects/{PID}/gate/approve", headers=H[LEAD])
    assert r.status_code == 409
    assert r.json()["detail"]["message"] == "이미 처리된 결정입니다. " + do.who_did(do.ledger(eng).get(do.GATE, PID, do.gate_token(gate)))
    assert r.json()["detail"]["message"].endswith("Slack DM에서 승인하는 중입니다.")
    assert calls == [] and eng.bb.get_project(PID).pending_human_gate


def test_replaced_gate_is_not_approved_by_old_button(client):
    """22.3: 승인 대기였던 판이 바뀌면 이전 단추의 결정을 새 게이트에 적용하지 않는다."""
    eng = client.engine
    calls = fake_resume(eng, then_gate="run_b")
    old = open_gate(eng, "run_a")
    old_value = {"p": PID, "t": "web-1", "r": old["run_id"], "g": do.gate_token(old)}
    acts = SlackActions(adapter_for(eng))
    assert asyncio.run(acts._resume(None, "ULEAD", eng.ops.get_user(LEAD), old_value, old, "approve")) == ""
    new = eng.bb.get_project(PID).pending_human_gate
    assert new["run_id"] == "run_b" and len(calls) == 1
    gate, why = acts._gate_check(eng.ops.get_user(LEAD), old_value)       # 옛 단추
    assert gate is None and why.startswith("이미 처리된 결정입니다")
    # 웹 화면이 본 게이트 번호를 보내면 같은 규칙이다
    r = client.post(f"/api/projects/{PID}/gate/approve", headers=H[LEAD], json={"run_id": do.gate_token(old)})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "already_decided"
    assert eng.bb.get_project(PID).pending_human_gate["run_id"] == "run_b" and len(calls) == 1


def test_engine_rechecks_gate_inside_lock(settings):
    eng = make_engine(settings)
    people(eng)
    calls = fake_resume(eng)
    open_gate(eng, "run_a")
    res = asyncio.run(eng.resume(PID, "approve", expect_run_id="run_x:ppt_approval"))
    assert res.kind == "info" and calls == [] and eng.bb.get_project(PID).pending_human_gate   # 다른 게이트면 손대지 않는다
    res = asyncio.run(eng.resume(PID, "approve", expect_run_id="run_a:ppt_approval"))
    assert res.kind == "completed" and len(calls) == 1


def test_blocked_resume_releases_claim_so_it_can_be_pressed_again(client):
    eng = client.engine
    open_gate(eng)

    async def blocked(project_id, action, feedback, on_progress):
        return EngineResult("blocked", "가상 차단", project_id)

    eng._resume_locked = blocked
    gate = eng.bb.get_project(PID).pending_human_gate
    acts = SlackActions(adapter_for(eng))
    value = {"p": PID, "r": gate["run_id"], "g": do.gate_token(gate)}
    assert asyncio.run(acts._resume(None, "ULEAD", eng.ops.get_user(LEAD), value, gate, "approve")) == ""
    assert do.ledger(eng).get(do.GATE, PID, do.gate_token(gate)) is None                  # 게이트가 그대로라 놓았다
    assert client.post(f"/api/projects/{PID}/gate/approve", headers=H[LEAD]).status_code == 200


def test_thread_gate_button_checks_account_and_permission(settings):
    """과제 스레드의 승인 단추도 누를 때 연결된 계정 · 승인 권한을 판정한다(전에는 판정이 없었다)."""
    from adapters.slack_app import SlackAdapter

    settings.slack_bot_token, settings.slack_app_token = "xoxb-test", "xapp-test"
    eng = make_engine(settings)
    people(eng)
    calls = fake_resume(eng)
    gate = open_gate(eng)
    ad = SlackAdapter(settings, eng)
    value = {"g": do.gate_token(gate)}
    assert ad._gate_claim(PID, value, "UNOBODY", "승인")[2].startswith("AX 계정이 연결된")
    assert ad._gate_claim(PID, value, "UKIM", "승인")[2].startswith("승인 권한")
    row, got, why = ad._gate_claim(PID, value, "ULEAD", "승인")
    assert got is not None and why == ""
    assert ad._gate_claim(PID, value, "ULEAD", "승인")[2].startswith("이미 처리된 결정입니다")   # 연속 클릭
    assert ad._gate_claim(PID, {"g": "run_z:ppt_approval"}, "ULEAD", "승인")[1] is None            # 다른 게이트의 단추
    assert calls == []


# ================================================================ 3. 병목 해소 · 협조 요청
def test_bottleneck_resolved_once_across_web_and_dm(client):
    eng, slack = client.engine, client.slack
    b = eng.bottlenecks.create(project_id=PID, title="[합성] 시료 입고 대기", owner_email=KIM)
    r = client.post(f"/api/bottlenecks/{b['id']}/resolve", headers=H[LEAD], json={"feedback": "가상 입고 완료"})
    assert r.status_code == 200
    again = client.post(f"/api/bottlenecks/{b['id']}/resolve", headers=H[LEAD], json={"feedback": "다시"})
    assert again.status_code == 409 and again.json()["detail"]["by"] == "한팀장"
    assert eng.bottlenecks.get(b["id"])["resolution_note"] == "가상 입고 완료"                  # 두 번째가 덮어쓰지 않는다
    acts = SlackActions(adapter_for(eng))
    msg = acts.resolve_bottleneck(eng.ops.get_user(KIM), eng.bottlenecks.get(b["id"]), "DM 에서 해소")
    assert msg.startswith("이미 처리된 결정입니다. 한팀장님이") and "웹에서 해소 처리했습니다" in msg
    rows, _ = eng.changes.list(project_id=PID, entity="bottleneck", limit=20, allowed=["approve_gates"])
    assert sum(1 for x in rows if any(c.get("after") == "해소됨" for c in x["changes"])) == 1


def test_bottleneck_store_resolves_only_open(settings):
    eng = make_engine(settings)
    b = eng.bottlenecks.create(project_id=PID, title="[합성] 협력사 회신")
    row, fresh = eng.bottlenecks.resolve_once(b["id"], "가상")
    assert fresh and row["status"] == "resolved"
    row2, fresh2 = eng.bottlenecks.resolve_once(b["id"], "다시")
    assert not fresh2 and row2["resolution_note"] == "가상" and row2["resolved_at"] == row["resolved_at"]


def test_queued_dm_is_cancelled_when_decided_elsewhere(settings):
    """조용한 시간에 쌓인 승인 DM 은 웹에서 먼저 처리하면 보내지 않는다(22.3)."""
    eng = make_engine(settings)
    people(eng)
    slack = wire(eng)
    night = datetime(2027, 1, 6, 23, 30, tzinfo=KST)
    eng.notices.clock = lambda: night
    gate = open_gate(eng)
    queued = [n for n in eng.notices.recent(LEAD) if n["kind"] == "gate"]
    assert queued and queued[0]["status"] == "queued"
    eng._slack_hook("gate_closed", PID, gate, "승인", "한팀장")
    assert [n["status"] for n in eng.notices.recent(LEAD) if n["kind"] == "gate"] == ["cancelled"]
    asyncio.run(eng.notices.flush(slack.dm, render_notices, night + timedelta(hours=12)))
    assert slack.sent == []


def test_late_collab_button_does_not_answer_again(client):
    eng, slack = client.engine, client.slack
    assert client.put(f"/api/projects/{PID}/pm", json={"pm_email": KIM}, headers=H[LEAD]).status_code == 200
    col = client.post(f"/api/projects/{PID}/collab-requests", headers=H[KIM],
                      json={"assignee_email": PARK, "title": "[합성] 도면 검토", "due_date": "2027-01-15"}).json()
    flush(eng, slack)
    accept = next(v for v in slack.buttons("UPARK", sa.COLLAB) if v["act"] == "accept")
    assert accept["v"] == col["version"]
    # 받는 사람이 웹에서 먼저 수락
    r = client.post(f"/api/collab-requests/{col['id']}/respond", headers=H[PARK], json={"action": "accept"})
    assert r.status_code == 200, r.text
    before = len(eng.collab.get_collab(col["id"])["responses"])
    acts = SlackActions(adapter_for(eng))
    err = asyncio.run(acts._respond("UPARK", eng.collab.get_collab(col["id"]), "accept", request_id="slack:late.1",
                                    expected_version=accept["v"]))
    assert err.startswith("다른 사람이 먼저 답해") and len(eng.collab.get_collab(col["id"])["responses"]) == before


# ================================================================ 4. 검토할 제안 (08) 의 Slack 결정
def receive(eng, who=KIM, name="김연구") -> dict:
    acct = eng.ops.account_id(who)
    return eng.proposals.receive(PID, acct, name, {"title": "[합성] 개구 위치 재검토", "proposed": "개구 중심을 1.2 mm 옮긴 안 비교"})


def decide(eng, acts, user, value, **kw) -> str:
    """Slack 처리 함수는 Slack 의 비동기 처리기 안에서 불린다. 같은 모양으로 부르고 뒤따른 DM 작업을 기다린다."""
    async def go():
        out = acts.decide_proposal(user, value, **kw)
        await eng.drain_background(5)
        return out
    return asyncio.run(go())


def test_proposal_dm_goes_to_reviewers_and_one_decision_wins(client):
    eng, slack = client.engine, client.slack
    p = receive(eng)
    wait_until(lambda: any(n["kind"] == "proposal" for n in eng.notices.recent(PARK)))  # 작업 스레드 → 서버 루프에서 DM 준비
    flush(eng, slack)
    assert not slack.to("UKIM")                                             # 제안자 본인에게는 검토 DM 이 가지 않는다
    take = slack.buttons("UPARK", sa.PROPOSAL)
    assert [v["a"] for v in take] == ["take"] and [v["a"] for v in slack.buttons("ULEAD", sa.PROPOSAL)] == ["take"]
    acts = SlackActions(adapter_for(eng))
    assert decide(eng, acts, "UPARK", take[0]) == ""                     # 박설계가 Slack 에서 검토를 맡음
    flush(eng, slack)
    assert eng.proposals.get(PID, p["id"])["status"] == "reviewing"
    assert any("검토 맡기" in u[2] for u in slack.updated)                  # 다른 검토자의 DM 은 결과로 고쳐지고 단추가 없다
    nxt = [v["a"] for v in slack.buttons("UPARK", sa.PROPOSAL)][1:]
    assert nxt == ["ask", "hold"]                                           # 일반 팀원: 채택 · 반려 권한 없음
    # 같은 「검토 맡기」를 팀장이 늦게 누르면 지금 상태와 먼저 한 사람
    late = decide(eng, acts, "ULEAD", slack.buttons("ULEAD", sa.PROPOSAL)[0])
    assert late.startswith("이미 처리된 제안입니다.") and "박설계님이" in late and "검토 중" in late
    # 웹에서 팀장이 채택 → Slack 의 보류 단추는 늦은 단추가 된다
    cur = eng.proposals.get(PID, p["id"])
    r = client.post(f"/api/projects/{PID}/proposals/{p['id']}/actions", headers=H[LEAD],
                    json={"action": "adopt", "decision_no": cur["decision_no"]})
    assert r.status_code == 200, r.text
    wait_until(lambda: any("채택" in u[2] for u in slack.updated))          # 웹 결정도 Slack DM 을 결과로 고친다
    hold = [v for v in slack.buttons("UPARK", sa.PROPOSAL) if v["a"] == "hold"][-1]
    msg = decide(eng, acts, "UPARK", hold, reason="가상 보류", recheck="금요일")
    assert msg.startswith("이미 처리된 제안입니다.") and "채택" in msg
    assert eng.proposals.get(PID, p["id"])["status"] == "adopted"
    events = eng.proposals.get(PID, p["id"])["events"]
    assert [e["action"] for e in events] == ["received", "take", "adopt"]   # 같은 결정이 두 번 기록되지 않는다


def test_proposal_apply_is_not_offered_in_slack_and_ask_tells_proposer_without_text(client):
    eng, slack = client.engine, client.slack
    p = receive(eng)
    acts = SlackActions(adapter_for(eng))
    cur = eng.proposals.get(PID, p["id"])
    assert decide(eng, acts, "ULEAD", {"p": PID, "id": p["id"], "a": "apply", "n": cur["decision_no"]}).startswith("이 결정은 AX")
    assert decide(eng, acts, "ULEAD", {"p": PID, "id": p["id"], "a": "take", "n": cur["decision_no"]}) == ""
    cur = eng.proposals.get(PID, p["id"])
    assert decide(eng, acts, "ULEAD", {"p": PID, "id": p["id"], "a": "ask", "n": cur["decision_no"]},
                  reason="[합성] 측정 위치를 알려 주세요") == ""
    flush(eng, slack)
    to_kim = slack.to("UKIM")
    assert to_kim and "보완 요청" in to_kim[-1][1] and "측정 위치" not in to_kim[-1][1]


def test_proposal_decision_needs_project_view(client):
    eng = client.engine
    eng.ops.set_project_private(PID, True)
    p = receive(eng, who=LEAD, name="한팀장")
    acts = SlackActions(adapter_for(eng))
    cur = eng.proposals.get(PID, p["id"])
    assert decide(eng, acts, "UPARK", {"p": PID, "id": p["id"], "a": "take", "n": cur["decision_no"]}).startswith("찾을 수 없거나")
    assert eng.proposals.get(PID, p["id"])["status"] == "received"


# ================================================================ 5. 후속 질문
@pytest.mark.parametrize("text,kind,terms,window", [
    ("P17 지난주보다 달라진 건?", "changes", ["P17"], "7d"),
    ("이 스레드에서 지난주보다 달라진 건?", "changes", [], "7d"),
    ("칫솔 과제 오늘 바뀐 거 있어?", "changes", ["칫솔"], "today"),
    ("막힌 것 해소해 줘", "resolve", [], "7d"),
    ("P17 병목 해소해줘", "resolve", ["P17"], "7d"),
    ("내가 처리할 거 있어?", "decisions", [], "7d"),
    ("승인 대기 뭐 있어?", "decisions", [], "7d"),
])
def test_followup_classify(text, kind, terms, window):
    f = fu.classify(text)
    assert f is not None and (f.kind, f.terms, f.window) == (kind, terms, window)


@pytest.mark.parametrize("text", ["P17 어디까지 됐어?", "병목 해소됐어?", "변경 사항 정리해서 보고서 만들어줘", "새 아이디어로 올려줘",
                                  "고마워", "P17 지난주 변경\n회로 첨부"])
def test_not_followup(text):
    assert fu.classify(text) is None


def lookup_env(settings):
    eng = make_engine(settings)
    people(eng)
    eng.bb.get_project("p_priv", "[합성] 비공개 과제")
    eng.ops.set_project_private("p_priv", True)
    eng.ax.promote(PID, eng.ax.project_meta(PID)["track_type"], "EZT-26-17")
    client = SimpleNamespace(chat_postEphemeral=AsyncMock(), chat_postMessage=AsyncMock())
    return eng, SlackLookup(adapter_for(eng)), client


def ask(look, client, text, user="UKIM"):
    intent = look.wants(text)
    assert intent is not None
    assert asyncio.run(look.handle(client, channel="C0SYN", thread_ts="1.0", user=user, text=text, place="channel",
                                   intent=intent))
    kw = client.chat_postEphemeral.await_args.kwargs
    assert kw["user"] == user and not client.chat_postMessage.await_count     # 본인에게만, 채널 게시 없음
    return kw


def test_changes_followup_reads_change_log_without_creating_anything(settings):
    eng, look, client = lookup_env(settings)
    eng.bottlenecks.create(project_id=PID, title="[합성] 지그 수리")
    n_projects = len(eng.bb.list_project_rows(include_test=True))
    kw = ask(look, client, "EZT-26-17 지난주보다 달라진 건?")
    assert "지난 7일 변경" in kw["text"] and "병목" in kw["text"]
    assert len(eng.bb.list_project_rows(include_test=True)) == n_projects    # 조회로 과제 · 방이 생기지 않는다


def test_resolve_followup_offers_button_only_to_owner_or_lead_and_changes_nothing(settings):
    eng, look, client = lookup_env(settings)
    mine = eng.bottlenecks.create(project_id=PID, title="[합성] 시료 입고", owner_email=KIM)
    other = eng.bottlenecks.create(project_id=PID, title="[합성] 협력사 회신", owner_email=PARK)
    kw = ask(look, client, "EZT-26-17 막힌 것 해소해 줘")
    acc = [b["accessory"] for b in kw["blocks"] if b.get("accessory")]
    assert [read_value(a["value"])["id"] for a in acc] == [mine["id"]]      # 본인 담당에만 단추
    assert all(eng.bottlenecks.get(x["id"])["status"] == "open" for x in (mine, other))   # 묻기만으로 해소되지 않는다
    client.chat_postEphemeral.reset_mock()
    kw = ask(look, client, "EZT-26-17 막힌 것 해소해 줘", user="ULEAD")
    assert len([b for b in kw["blocks"] if b.get("accessory")]) == 2         # 팀장은 둘 다
    for b in (mine, other):
        eng.bottlenecks.resolve_once(b["id"], "가상")
    client.chat_postEphemeral.reset_mock()
    kw = ask(look, client, "EZT-26-17 막힌 것 해소해 줘")
    assert "열린 병목이 없습니다" in kw["text"] and not kw.get("blocks")      # 이미 해소됐으면 결과만


def test_my_decisions_lists_only_what_i_can_decide(settings):
    eng, look, client = lookup_env(settings)
    open_gate(eng)
    p = eng.bb.get_project("p_priv")
    p.pending_human_gate = {"kind": "ppt_approval", "run_id": "run_p", "gate_id": "run_p:ppt_approval"}
    eng.bb.save_project(p)
    eng.bottlenecks.create(project_id=PID, title="[합성] 내 병목", owner_email=KIM)
    kw = ask(look, client, "내가 처리할 거 있어?")                          # 팀원: 승인 권한 없음 → 게이트 없음
    ids = [e.get("action_id") for b in kw["blocks"] if b.get("type") == "actions" for e in b["elements"]]
    assert sa.GATE_APPROVE not in ids and sa.BOTTLENECK in ids and "1건" in kw["text"]
    client.chat_postEphemeral.reset_mock()
    kw = ask(look, client, "내가 처리할 거 있어?", user="ULEAD")
    gates = [read_value(e["value"]) for b in kw["blocks"] if b.get("type") == "actions" for e in b["elements"]
             if e.get("action_id") == sa.GATE_APPROVE]
    assert [g["p"] for g in gates] == [PID, "p_priv"] or [g["p"] for g in gates] == ["p_priv", PID]
    client.chat_postEphemeral.reset_mock()
    eng.ops.upsert_user(PARK, display_name="박설계", role="member", slack_user_id="UPARK")
    kw = ask(look, client, "내가 처리할 거 있어?", user="UPARK")
    assert "없습니다" in kw["text"] and "비공개" not in json.dumps(kw, ensure_ascii=False)

"""Platform 4.45.0: AX 알림 · 승인을 Slack DM 에서 처리 (ADR 056, 계획안 4.44 단계).

승인 대기 · 협조 요청 · 병목 담당 DM 의 처리 버튼, 처리 뒤 DM 고치기, 권한 재판정, Slack 출처 기록을 본다.
Slack 은 가짜 함수로 대신하고, 과제 · 사람 이름은 모두 지어낸 것이다.
"""
from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from adapters.slack_actions import SlackActions
from core import slack_actions as sa
from core.api_server import create_app
from core.work_calendar import KST

from .conftest import make_engine

LEAD, KIM, PARK = "lead@example.com", "kim@example.com", "park@example.com"
WED_10 = datetime(2027, 1, 6, 10, 0, tzinfo=KST)
H = {e: {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": e}
     for e in (LEAD, KIM, PARK)}
GATE = {"kind": "ppt_approval", "run_id": "run_1", "thread_id": "web-1", "plan": {"intent_summary": "합성 제안서 검토"}}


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

    def actions(self, uid):
        return [e.get("action_id") for _, _, bl in self.to(uid) for b in bl if b.get("type") == "actions"
                for e in b["elements"]]


def wire(engine) -> Slack:
    slack = Slack()
    engine.dm_sender, engine.message_updater = slack.dm, slack.update
    engine.notices.clock = lambda: WED_10
    return slack


@pytest.fixture
def engine(settings):
    settings.lead_emails = (LEAD,)
    eng = make_engine(settings)
    eng.ops.upsert_user(LEAD, display_name="한팀장", role="lead", slack_user_id="ULEAD")
    eng.ops.upsert_user(KIM, display_name="김연구", role="member", slack_user_id="UKIM")
    eng.ops.upsert_user(PARK, display_name="박설계", role="member", slack_user_id="UPARK")
    eng.bb.get_project("p_syn", "[합성] 가상 시제품")
    return eng


def run(engine, coro):
    async def go():
        out = await coro()
        await engine.drain_background(5)
        return out
    return asyncio.run(go())


# ================================================================ 1. 알림 정책
def test_action_notices_are_not_bundled(engine):
    n = engine.notices
    n.clock = lambda: WED_10
    a = n.submit(KIM, "collab", "첫 요청", slack_user_id="UKIM", project_id="p", blocks=[{"type": "divider"}])
    b = n.submit(KIM, "collab", "둘째 요청", slack_user_id="UKIM", project_id="p", blocks=[{"type": "divider"}])
    c = n.submit(KIM, "collab", "버튼 없음 1", slack_user_id="UKIM", project_id="p")
    d = n.submit(KIM, "collab", "버튼 없음 2", slack_user_id="UKIM", project_id="p")
    groups = n.due(WED_10)
    sizes = sorted(len(g) for g in groups)
    assert sizes == [1, 1, 2] and {a["reason"], b["reason"]} == {""}
    assert n.merged_into(a["id"]) == 0 and c and d


# ================================================================ 2. 승인 대기
def test_gate_dm_goes_to_approvers_once_and_closes_on_decision(engine):
    slack = wire(engine)

    async def open_gate():
        engine._set_gate("p_syn", dict(GATE))
        engine._set_gate("p_syn", dict(GATE))     # 같은 게이트를 다시 저장해도 한 번만
    run(engine, open_gate)
    assert [u for u, *_ in slack.sent] == ["ULEAD"]                      # 승인 권한이 있는 사람만
    assert sa.GATE_APPROVE in slack.actions("ULEAD") and sa.GATE_REVISE in slack.actions("ULEAD")
    assert "제안 내용 승인 대기" in slack.sent[0][1] and "합성 제안서 검토" in slack.sent[0][1]

    async def decide():
        engine._slack_hook("gate_closed", "p_syn", GATE, "승인", "한팀장")
    run(engine, decide)
    ch, ts, text, blocks = slack.updated[0]
    assert (ch, ts) == ("DULEAD", "1.0") and text.startswith("승인 완료")
    assert "승인 완료" in blocks[0]["text"]["text"] and "한팀장" in blocks[0]["text"]["text"]
    assert all(b["type"] != "actions" for b in blocks)


def test_stage_input_gate_has_no_approve_button(engine):
    blocks = sa.gate_blocks(engine, "p_syn", {"kind": "stage_input", "run_id": "r"})
    assert not any(b["type"] == "actions" and any(e.get("action_id") == sa.GATE_APPROVE for e in b["elements"])
                   for b in blocks)


def test_gate_button_rechecks_permission_and_freshness(engine):
    adapter = SimpleNamespace(engine=engine)
    acts = SlackActions(adapter)
    engine.bb.get_project("p_syn").pending_human_gate = None
    proj = engine.bb.get_project("p_syn")
    proj.pending_human_gate = dict(GATE)
    engine.bb.save_project(proj)
    value = {"p": "p_syn", "t": "web-1", "r": "run_1"}
    assert acts._gate_check(engine.ops.get_user(KIM), value)[1].startswith("승인 권한")
    assert acts._gate_check(engine.ops.get_user(LEAD), {**value, "r": "old"})[1].startswith("이미 처리된")
    gate, why = acts._gate_check(engine.ops.get_user(LEAD), value)
    assert gate is not None and why == ""


# ================================================================ 3. 협조 요청 · 병목 (웹과 Slack 이 같은 경로)
@pytest.fixture
def client(settings):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    eng = make_engine(settings)
    eng.ops.upsert_user(LEAD, display_name="한팀장", role="lead", slack_user_id="ULEAD")
    eng.ops.upsert_user(KIM, display_name="김연구", role="member", slack_user_id="UKIM")
    eng.ops.upsert_user(PARK, display_name="박설계", role="member", slack_user_id="UPARK")
    eng.bb.get_project("p_syn", "[합성] 가상 시제품")
    slack = wire(eng)
    with TestClient(create_app(eng)) as c:
        c.engine, c.slack = eng, slack
        yield c


def flush(c):
    from core.slack_blocks import render_notices

    async def go():
        await c.engine.notices.flush(c.slack.dm, render_notices, WED_10)
        await c.engine.drain_background(5)
    asyncio.run(go())


def test_collab_buttons_follow_the_turn_and_old_dm_is_closed(client):
    c, slack = client, client.slack
    assert c.put("/api/projects/p_syn/pm", json={"pm_email": KIM}, headers=H[LEAD]).status_code == 200
    col = c.post("/api/projects/p_syn/collab-requests", headers=H[KIM],
                 json={"assignee_email": PARK, "title": "가상 도면 검토", "due_date": "2027-01-15"}).json()
    flush(c)
    assert slack.actions("UPARK")[:3] == [sa.COLLAB] * 3
    first = json.loads(next(e["value"] for _, _, bl in slack.to("UPARK") for b in bl if b.get("type") == "actions"
                            for e in b["elements"] if e.get("action_id") == sa.COLLAB))
    assert first == {"id": col["id"], "act": "accept", "v": col["version"]}  # 5.0 단위 16: 상태 번호(늦은 단추 대조)
    # 받는 사람이 Slack 에서 기한 조율 제안 → 요청자(PM)에게 동의 · 다시 제안 버튼, 받는 사람 DM 은 거둠
    acts = SlackActions(SimpleNamespace(engine=c.engine))
    err = asyncio.run(acts._respond("UPARK", c.engine.collab.get_collab(col["id"]), "propose", due="2027-01-20",
                                    note="시료 도착 뒤", request_id="slack:1"))
    assert err == ""
    flush(c)
    item = c.engine.collab.get_collab(col["id"])
    assert item["status"] == "discussing"
    kim = [s for s in slack.to("UKIM") if any(b.get("type") == "actions" for b in s[2])]
    assert kim and "다시 제안" in json.dumps(kim[-1][2], ensure_ascii=False)
    assert any(t.startswith("기한 조율 제안함") for _, _, t, _ in slack.updated)
    # 다른 사람은 받는 사람 몫을 처리할 수 없다 (권한은 누를 때 다시 판정)
    assert "만" in asyncio.run(acts._respond("UKIM", item, "accept", request_id="slack:2"))
    # 변경 이력: Slack 출처
    rows = c.engine.changes._rows("SELECT via, actor_email FROM change_log WHERE entity LIKE 'collab%' ORDER BY id DESC")
    assert rows and rows[0]["via"] == "slack" and rows[0]["actor_email"] == PARK


def test_bottleneck_owner_gets_dm_and_resolve_closes_it(client):
    c, slack = client, client.slack
    b = c.post("/api/bottlenecks", headers=H[LEAD],
               json={"project_id": "p_syn", "title": "가상 부품 입고 지연", "category": "parts", "owner_email": KIM}).json()
    mine = c.post("/api/bottlenecks", headers=H[KIM], json={"project_id": "p_syn", "title": "내가 맡은 병목"}).json()
    flush(c)
    assert sa.BOTTLENECK in slack.actions("UKIM") and len(slack.to("UKIM")) == 1      # 스스로 맡은 병목은 DM 없음
    acts = SlackActions(SimpleNamespace(engine=c.engine))
    row = c.engine.bottlenecks.get(b["id"])
    assert "담당자나 팀장만" in acts.resolve_bottleneck(c.engine.ops.get_user(PARK), row, "")

    async def resolve():
        return acts.resolve_bottleneck(c.engine.ops.get_user(KIM), row, "대체 부품 확보")
    assert asyncio.run(resolve()) == ""
    assert c.engine.bottlenecks.get(b["id"])["status"] == "resolved"
    assert slack.updated and slack.updated[-1][2].startswith("해소 처리됨")
    assert mine["id"] != b["id"]


def test_web_resolve_also_closes_dm(client):
    c, slack = client, client.slack
    b = c.post("/api/bottlenecks", headers=H[LEAD],
               json={"project_id": "p_syn", "title": "가상 지연", "category": "parts", "owner_email": PARK}).json()
    flush(c)
    assert c.post(f"/api/bottlenecks/{b['id']}/resolve", headers=H[LEAD], json={"feedback": "해결"}).status_code == 200
    for _ in range(50):   # 고치기는 서버의 백그라운드 작업으로 돈다
        if slack.updated:
            break
        time.sleep(0.05)
    assert slack.updated and slack.updated[-1][2].startswith("해소 처리됨") and "한팀장" in json.dumps(slack.updated[-1][3], ensure_ascii=False)

"""Platform 1.17.0 (처음 1.16.0으로 작성): 내 기기 연결(멀티 디바이스).
켜진 내 기기 자동 배정 · 모든 기기가 꺼지면 대기열 · 「팀 엔진으로 실행」은 본인이 누를 때만 + 하루 횟수 한도 · 본인 기기끼리만."""
import asyncio
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core import connect_jobs
from core.api_server import create_app
from core.db_utils import connect
from core.llm_clients import LLMError
from core.versions import CONNECT

from .conftest import make_engine
from .test_connect import INFO, ME, PC, accounts, auth, issue  # noqa: F401
from .test_v092 import KIM, KIM_H, LEE, LEE_H, TUNNEL

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def fast_queue(monkeypatch):
    monkeypatch.setattr(connect_jobs, "QUEUE_POLL_S", 0.05)


def _pc(c, host, who=KIM_H):
    code = c.post(ME + "/pair", headers=who, json={}).json()["code"]
    token = c.post(PC + "/claim", headers={**TUNNEL, "Authorization": "Bearer " + code},
                   json={"hostname": host, "version": CONNECT}).json()["token"]
    device = next(d["id"] for d in c.get(ME, headers=who).json()["devices"] if d["hostname"] == host)
    report = {"items": [{"provider": "codex", "installed": True, "logged_in": True}]}
    assert c.post(PC + "/accounts", headers=auth(token), json=report).is_success
    return token, device


def _pending(c, token):
    return c.post(PC + "/jobs", headers=auth(token), json=INFO).json()


def _finish(c, token, job, answer):
    for action in ("start", "complete"):
        assert c.post(PC + "/jobs/" + job, headers=auth(token),
                      json={"action": action, "answer": answer if action == "complete" else ""}).is_success


def _offline(c, device=None):
    with closing(connect(DB[0])) as conn, conn:
        conn.execute("UPDATE connect_devices SET seen=0" + (" WHERE id=?" if device else ""), (device,) if device else ())


DB: list = []


@pytest.fixture
def two(accounts, settings):
    c, engine = accounts
    DB[:] = [settings.db_path]
    a = _pc(c, "DESK-01")
    b = _pc(c, "NOTE-02")
    assert c.put(ME + "/route?device=@auto", headers=KIM_H).is_success
    return c, engine, a, b


def test_device_list_shows_auto_route_and_logins_per_device(two):
    c, _, (_, a), (_, b) = two
    me = c.get(ME, headers=KIM_H).json()
    assert me["auto_route"] and me["route"] == "@auto"
    assert {d["id"]: d["logins"] for d in me["devices"]} == {a: {"codex": True}, b: {"codex": True}}
    assert all("last_used" in d for d in me["devices"])
    assert c.get(ME, headers=LEE_H).json()["devices"] == []


@pytest.mark.asyncio
async def test_auto_route_spreads_concurrent_work_over_my_online_devices(two):
    c, engine, (ta, a), (tb, b) = two
    first = asyncio.create_task(engine.llm.connect_run(KIM, "하나"))
    await asyncio.sleep(0.1)
    second = asyncio.create_task(engine.llm.connect_run(KIM, "둘"))
    await asyncio.sleep(0.1)
    ja, jb = _pending(c, ta), _pending(c, tb)
    assert ja.get("job") and jb.get("job") and ja["ax"] and jb["ax"]
    assert {ja["prompt"], jb["prompt"]} == {"하나", "둘"}
    _finish(c, ta, ja["job"], "A")
    _finish(c, tb, jb["job"], "B")
    got = {await asyncio.wait_for(first, 3), await asyncio.wait_for(second, 3)}
    assert got == {("A", "codex"), ("B", "codex")}


@pytest.mark.asyncio
async def test_offline_device_is_skipped_and_other_people_devices_never_used(two):
    c, engine, (ta, a), (tb, b) = two
    lee_token, _ = _pc(c, "LEE-PC", LEE_H)
    _offline(c, a)
    task = asyncio.create_task(engine.llm.connect_run(KIM, "노트북으로"))
    await asyncio.sleep(0.15)
    assert "job" not in c.post(PC + "/jobs", headers=auth(lee_token), json=INFO).json()
    item = _pending(c, tb)
    assert item["prompt"] == "노트북으로"
    # 해제 · 꺼진 기기는 남의 작업을 가져갈 수 없다
    assert c.post(PC + "/jobs/" + item["job"], headers=auth(lee_token), json={"action": "start"}).status_code == 409
    _finish(c, tb, item["job"], "ok")
    assert await asyncio.wait_for(task, 3) == ("ok", "codex")
    assert await engine.llm.connect_run(LEE, "route 없음") is None


@pytest.mark.asyncio
async def test_queue_waits_until_a_device_comes_back_and_notifies(two):
    c, engine, (ta, a), (tb, b) = two
    _offline(c)
    q = engine.events.subscribe()
    task = asyncio.create_task(engine.llm.connect_run(KIM, "보관할 요청"))
    await asyncio.sleep(0.2)
    queue = c.get(ME + "/queue", headers=KIM_H).json()
    assert len(queue["items"]) == 1 and not queue["items"][0]["team_ok"]
    assert c.get(ME + "/queue", headers=LEE_H).json()["items"] == []
    assert c.post(PC + "/ping", headers=auth(tb), json={"hostname": "NOTE-02", "version": CONNECT}).is_success
    await asyncio.sleep(0.2)
    item = _pending(c, tb)
    assert item["prompt"] == "보관할 요청"
    _finish(c, tb, item["job"], "다시 켜짐")
    assert await asyncio.wait_for(task, 3) == ("다시 켜짐", "codex")
    states = []
    while not q.empty():
        ev = q.get_nowait()
        if ev.get("type") == "personal_ai":
            states.append(ev["state"])
            assert ev["owner"] == KIM and "보관할 요청" not in str(ev)
    assert states[0] == "queued" and states[-1] == "done"
    assert c.get(ME + "/queue", headers=KIM_H).json()["items"] == []


@pytest.mark.asyncio
async def test_queue_cancel_and_timeout(two, monkeypatch):
    c, engine, *_ = two
    _offline(c)
    task = asyncio.create_task(engine.llm.connect_run(KIM, "취소"))
    await asyncio.sleep(0.15)
    wait = c.get(ME + "/queue", headers=KIM_H).json()["items"][0]["id"]
    assert c.delete(ME + "/queue/" + wait, headers=LEE_H).status_code == 404
    assert c.delete(ME + "/queue/" + wait, headers=KIM_H).is_success
    with pytest.raises(LLMError, match="취소"):
        await asyncio.wait_for(task, 3)
    monkeypatch.setenv("CONNECT_QUEUE_WAIT_S", "0")
    with pytest.raises(LLMError, match="켜진 내 기기가 없어"):
        await asyncio.wait_for(engine.llm.connect_run(KIM, "바로 만료"), 3)


@pytest.mark.asyncio
async def test_team_engine_only_by_hand_and_daily_limit(two, monkeypatch):
    c, engine, *_ = two
    monkeypatch.setenv("TEAM_ENGINE_DAILY_PASSES", "1")
    _offline(c)
    # 아이디어방 · Slack 같은 개인 전용 호출은 팀 엔진으로 넘기지 않는다
    personal = asyncio.create_task(engine.llm.connect_run(KIM, "개인 전용"))
    await asyncio.sleep(0.15)
    wait = c.get(ME + "/queue", headers=KIM_H).json()["items"][0]
    assert c.post(ME + "/team-engine?wait=" + wait["id"], headers=KIM_H).status_code == 409
    c.delete(ME + "/queue/" + wait["id"], headers=KIM_H)
    with pytest.raises(LLMError):
        await asyncio.wait_for(personal, 3)
    # 에이전트 작업(team_ok)은 대기 중일 때 본인이 누르면 팀 엔진(None → 기존 팀 경로)으로 넘어간다
    agent = asyncio.create_task(engine.llm.connect_run(KIM, "에이전트", team_ok=True))
    await asyncio.sleep(0.15)
    wait = c.get(ME + "/queue", headers=KIM_H).json()["items"][0]
    assert wait["team_ok"]
    assert c.post(ME + "/team-engine?wait=" + wait["id"], headers=LEE_H).status_code == 404
    res = c.post(ME + "/team-engine?wait=" + wait["id"], headers=KIM_H).json()
    assert res["team"]["used"] == 1 and res["team"]["left"] == 0 and res["team"]["active_until"]
    assert await asyncio.wait_for(agent, 3) is None
    # 30분 동안은 기기를 기다리지 않고 바로 팀 경로, 개인 전용 호출은 여전히 내 기기만
    assert await engine.llm.connect_run(KIM, "다음 단계", team_ok=True) is None
    assert c.delete(ME + "/team-engine", headers=KIM_H).json()["team"]["active_until"] == 0
    assert c.post(ME + "/team-engine", headers=KIM_H).status_code == 429


def test_second_login_switches_to_auto_and_startup_keeps_auto(accounts, settings):
    c, _ = accounts
    ta, a = _pc(c, "DESK-01")
    assert c.put(ME + "/route?device=" + a, headers=KIM_H).is_success
    tb, b = _pc(c, "NOTE-02")
    assert c.post(f"{ME}/devices/{b}/account", headers=KIM_H, json={"provider": "codex", "action": "login"}).is_success
    job = _pending(c, tb)["job"]
    assert c.post(PC + "/jobs/" + job, headers=auth(tb), json={"action": "start"}).is_success
    report = {"items": [{"provider": "codex", "installed": True, "logged_in": True}]}
    assert c.post(PC + "/accounts", headers=auth(tb), json=report).is_success
    assert c.get(ME, headers=KIM_H).json()["route"] == "@auto"
    # 서버를 다시 시작해도 자동 배정이 「PC 다시 연결 필요」로 바뀌지 않는다
    engine = make_engine(settings)
    with TestClient(create_app(engine)) as again:
        assert again.get(ME, headers=KIM_H).json()["route"] == "@auto"
    # 기기 하나를 해제해도 자동 배정은 남은 기기로 계속된다
    assert c.delete(f"{ME}/devices/{a}", headers=KIM_H).is_success
    me = c.get(ME, headers=KIM_H).json()
    assert me["route"] == "@auto" and [d["id"] for d in me["devices"]] == [b]


def test_dashboard_wiring():
    dash = ROOT / "dashboard" / "src"
    client = (dash / "api" / "client.ts").read_text(encoding="utf-8")
    assert "teamEngine" in client and "connectQueue" in client and "auto_route" in client
    card = (dash / "components" / "MyDevices.tsx").read_text(encoding="utf-8")
    assert "켜진 내 기기 자동 배정" in card and "팀 엔진으로 실행" in card
    assert "<MyDevicesPanel" in (dash / "pages" / "MyAiConnectionPage.tsx").read_text(encoding="utf-8")
    act = (dash / "lib" / "aiActivity.ts").read_text(encoding="utf-8")
    assert '"queued"' in act and '"team"' in act

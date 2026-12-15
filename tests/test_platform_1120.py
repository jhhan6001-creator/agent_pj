"""Platform 1.12.0: 「AX 코어 엔진」과 「내 AI(내 PC)」 동작 표시.
서버는 내 PC AI 작업 단계(승인 대기 → 실행 중 → 완료/실패)를 그 팀원 화면에만 알린다. 프롬프트 · 답변은 싣지 않는다."""
import asyncio
from pathlib import Path

import pytest

from core.worker_hub import current_project, set_current_project

from .test_connect import INFO, ME, PC, accounts, auth, claim, issue  # noqa: F401
from .test_v092 import KIM, KIM_H

ROOT = Path(__file__).resolve().parents[1]
DASH = ROOT / "dashboard" / "src"


def _drain(q):
    out = []
    while not q.empty():
        ev = q.get_nowait()
        if ev.get("type") == "personal_ai":
            out.append(ev)
    return out


def _pc(c):
    token = claim(c, issue(c)).json()["token"]
    device = c.get(ME, headers=KIM_H).json()["devices"][0]["id"]
    assert c.put(ME + "/route?device=" + device, headers=KIM_H).is_success
    return token


async def _run(engine, project, prompt):
    set_current_project(project)
    return await engine.llm.connect_run(KIM, prompt)


@pytest.mark.asyncio
async def test_personal_ai_steps_are_owner_scoped_and_carry_no_text(accounts):
    c, engine = accounts
    token = _pc(c)
    q = engine.events.subscribe()
    task = asyncio.create_task(_run(engine, "web_proj_1", "비밀 프롬프트 SECRET"))
    await asyncio.sleep(0.05)
    item = c.post(PC + "/jobs", headers=auth(token), json=INFO).json()
    await asyncio.sleep(0.4)
    assert c.post(PC + "/jobs/" + item["job"], headers=auth(token), json={"action": "start"}).is_success
    await asyncio.sleep(0.5)
    assert c.post(PC + "/jobs/" + item["job"], headers=auth(token),
                  json={"action": "complete", "answer": "답변 ANSWER"}).is_success
    assert await asyncio.wait_for(task, 3) == ("답변 ANSWER", "codex")
    evs = _drain(q)
    assert [e["state"] for e in evs] == ["approval", "running", "done"]
    for e in evs:
        assert e["owner"] == KIM and e["project_id"] == "web_proj_1" and e["provider"] == "codex"
        assert e["pc"] and e["job"] == item["job"][:8]
        assert "SECRET" not in str(e) and "ANSWER" not in str(e)


@pytest.mark.asyncio
async def test_declined_job_reports_failed(accounts):
    c, engine = accounts
    token = _pc(c)
    q = engine.events.subscribe()
    task = asyncio.create_task(_run(engine, "web_proj_2", "q"))
    await asyncio.sleep(0.05)
    item = c.post(PC + "/jobs", headers=auth(token), json=INFO).json()
    assert c.post(PC + "/jobs/" + item["job"], headers=auth(token), json={"action": "decline"}).is_success
    with pytest.raises(Exception):
        await asyncio.wait_for(task, 3)
    states = [e["state"] for e in _drain(q)]
    assert states[0] == "approval" and states[-1] == "failed" and "done" not in states


def test_current_project_roundtrip():
    set_current_project("p1")
    assert current_project() == "p1"
    set_current_project("")
    assert current_project() == ""


def test_ws_filters_owner_events_and_dashboard_wiring():
    api = (ROOT / "core" / "api_server.py").read_text(encoding="utf-8")
    assert 'ev.get("owner") and ev["owner"] != identity(ctx)' in api
    signals = (DASH / "components" / "AiSignals.tsx").read_text(encoding="utf-8")
    for name in ("EngineGlyph", "PersonalGlyph", "AiDock", "AiHeaderChip", "ProjectAiMark"):
        assert f"export function {name}" in signals
    assert "AX 코어 엔진" in signals and "내 AI" in signals
    app = (DASH / "App.tsx").read_text(encoding="utf-8")
    assert "feedAiEvent(e)" in app and "setBusyProjects(" in app
    assert "<AiDock" in (DASH / "layouts" / "AppShell.tsx").read_text(encoding="utf-8")
    assert "<AiHeaderChip" in (DASH / "layouts" / "MobileAppShell.tsx").read_text(encoding="utf-8")
    working = (DASH / "components" / "AiWorking.tsx").read_text(encoding="utf-8")
    assert "실행 승인을 기다리는 중" in working and "personalFor" in working
    css = (DASH / "index.css").read_text(encoding="utf-8")
    reduced = css[css.rindex("@media (prefers-reduced-motion: reduce)"):]
    assert ".ai-glyph .eg-orbit" in reduced and "pg-packet" in reduced


@pytest.mark.asyncio
async def test_completed_connection_check_does_not_block_ax(accounts):
    c, engine = accounts
    token = _pc(c)
    device = c.get(ME, headers=KIM_H).json()["route"]
    assert c.post(f"{ME}/devices/{device}/check", headers=KIM_H, json={"provider": "codex"}).is_success
    check = c.post(PC + "/jobs", headers=auth(token), json=INFO).json()
    url = PC + "/jobs/" + check["job"]
    assert c.post(url, headers=auth(token), json={"action": "start"}).is_success
    answer = check["prompt"].rsplit(" ", 1)[1]
    assert c.post(url, headers=auth(token), json={"action": "complete", "answer": answer}).json()["check_ok"]
    task = asyncio.create_task(_run(engine, "idea_x", "초안 작성"))
    await asyncio.sleep(0.05)
    job = c.post(PC + "/jobs", headers=auth(token), json=INFO).json()
    assert job["ax"] and not job["check"]
    url = PC + "/jobs/" + job["job"]
    assert c.post(url, headers=auth(token), json={"action": "start"}).is_success
    assert c.post(url, headers=auth(token), json={"action": "complete", "answer": "초안"}).is_success
    assert await asyncio.wait_for(task, 3) == ("초안", "codex")

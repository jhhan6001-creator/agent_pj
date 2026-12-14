"""Platform 1.9.0 / Connect 0.9.0: one-button subscription connect, account display, model · effort, calendar authorship."""
from pathlib import Path

from .test_connect import INFO, ME, PC, accounts, auth, claim, issue  # noqa: F401
from .test_v092 import KIM, KIM_H, LEE_H


def _device(c):
    return next(d["id"] for d in c.get(ME, headers=KIM_H).json()["devices"])


def test_claude_connect_button_runs_login_on_pc_and_shows_account(accounts):
    c, _ = accounts
    token = claim(c, issue(c)).json()["token"]
    device = _device(c)
    url = ME + "/devices/" + device + "/account"
    assert c.post(url, headers=LEE_H, json={"provider": "claude", "action": "login"}).status_code == 404
    assert c.post(url, headers=KIM_H, json={"provider": "claude", "action": "login"}).is_success
    ping = c.post(PC + "/ping", headers=auth(token), json=INFO).json()
    assert ping["kind"] == "login" and ping["provider"] == "claude"
    item = c.post(PC + "/jobs", headers=auth(token), json=INFO).json()
    assert item["kind"] == "login" and item["provider"] == "claude"
    assert c.post(PC + "/jobs/" + item["job"], headers=auth(token), json={"action": "start"}).is_success
    report = {"items": [
        {"provider": "claude", "installed": True, "logged_in": True, "account": "kim@personal.test", "plan": "max",
         "method": "claude.ai", "version": "2.1.346 (Claude Code)"},
        {"provider": "codex", "installed": True, "logged_in": False},
        {"provider": "evil", "installed": True, "logged_in": True},
    ]}
    assert c.post(PC + "/accounts", headers=auth("rdc_wrong"), json=report).status_code == 401
    assert c.post(PC + "/accounts", headers=auth(token), json=report).is_success
    me = c.get(ME, headers=KIM_H).json()
    claude = me["accounts"]["claude"]
    assert claude["logged_in"] and claude["account"] == "kim@personal.test" and claude["plan"] == "max"
    assert claude["hostname"] == INFO["hostname"] and "evil" not in me["accounts"]
    # 1.10.0: 로그인이 확인되면 로그인 작업은 끝나고 응답 확인(고정 질문)이 바로 이어진다
    job = me["devices"][0]["job"]
    assert job["kind"] == "check" and job["provider"] == "claude" and job["state"] == "pending"
    # 다른 팀원에게는 보이지 않는다
    assert c.get(ME, headers=LEE_H).json()["accounts"] == {}


def test_account_values_are_sanitised(accounts):
    c, _ = accounts
    token = claim(c, issue(c)).json()["token"]
    bad = {"items": [{"provider": "claude", "installed": True, "logged_in": True, "account": "not an email <x>",
                      "plan": "max; drop", "method": "oauth"}]}
    assert c.post(PC + "/accounts", headers=auth(token), json=bad).is_success
    claude = c.get(ME, headers=KIM_H).json()["accounts"]["claude"]
    assert claude["account"] == "" and claude["plan"] == ""


def test_model_and_effort_are_whitelisted_and_sent_to_pc(accounts):
    c, _ = accounts
    token = claim(c, issue(c)).json()["token"]
    device = _device(c)
    me = c.get(ME, headers=KIM_H).json()
    assert {o["id"] for o in me["model_options"]["models"]["claude"]} >= {"", "opus", "sonnet", "haiku"}
    assert c.put(ME + "/models", headers=KIM_H, json={"provider": "claude", "model": "rm -rf", "effort": ""}).status_code == 422
    assert c.put(ME + "/models", headers=KIM_H, json={"provider": "claude", "model": "opus", "effort": "high"}).is_success
    assert c.get(ME, headers=KIM_H).json()["models"]["claude"] == {"model": "opus", "effort": "high"}
    assert c.get(ME, headers=LEE_H).json()["models"]["claude"] == {"model": "", "effort": ""}
    assert c.post(ME + "/devices/" + device + "/check", headers=KIM_H, json={"provider": "claude"}).is_success
    item = c.post(PC + "/jobs", headers=auth(token), json=INFO).json()
    assert item["model"] == "opus" and item["effort"] == "high" and item["kind"] == "check"


def test_preferred_provider_follows_pc_login(accounts):
    c, engine = accounts
    token = claim(c, issue(c)).json()["token"]
    device = _device(c)
    jobs_ai = None
    from core.connect_jobs import Jobs
    from core.ai_prefs import AiPrefs

    jobs = Jobs()
    jobs.ai = jobs_ai = AiPrefs(engine.settings.db_path)
    prefs = engine.workers.prefs
    # Claude 만 로그인된 PC → Claude 로 보낸다
    jobs_ai.save_accounts(KIM, device, "LAB-01", [{"provider": "claude", "installed": True, "logged_in": True},
                                                  {"provider": "codex", "installed": True, "logged_in": False}])
    assert jobs.preferred(device, prefs, KIM) == "claude"
    jobs_ai.save_accounts(KIM, device, "LAB-01", [{"provider": "codex", "installed": True, "logged_in": True}])
    assert jobs.preferred(device, prefs, KIM) == "codex"
    assert token


def test_connect_source_runs_claude_code_not_web():
    src = Path(__file__).resolve().parents[1].joinpath("connect", "windows", "Connect.cs").read_text(encoding="utf-8")
    assert "ClaudeWeb" not in src and "claude.ai/new" not in src
    assert '"auth login --claudeai"' in src and '"auth status --json"' in src
    assert "--strict-mcp-config" in src and "--no-session-persistence" in src
    assert "SafeModel" in src and "SafeEffort" in src


def test_calendar_records_author_owner_and_note_writer(settings):
    from fastapi.testclient import TestClient
    from core.api_server import create_app
    from .conftest import make_engine

    settings.lead_emails = ("lead@x.test",)
    engine = make_engine(settings)
    engine.ops.upsert_user("lead@x.test", display_name="팀장 김", role="lead")
    engine.ops.upsert_user("park@x.test", display_name="박연구", role="member")
    item = engine.ops.upsert_item(item_type="milestone", title="시제품 측정", due_date="2026-12-20",
                                  actor="lead@x.test", owner_email="park@x.test")
    assert item["created_by"] == "lead@x.test" and item["owner_email"] == "park@x.test" and item["notes_by"] == ""
    item = engine.ops.upsert_item(item_type="milestone", item_id=item["id"], title=item["title"],
                                  agenda_or_notes="측정 장비 예약 필요", actor="park@x.test")
    assert item["notes_by"] == "park@x.test" and item["notes_at"] and item["updated_by"] == "park@x.test"
    assert item["created_by"] == "lead@x.test" and item["owner_email"] == "park@x.test"
    again = engine.ops.upsert_item(item_type="milestone", item_id=item["id"], title=item["title"], status="done",
                                   actor="lead@x.test")
    assert again["notes_by"] == "park@x.test"  # 메모가 그대로면 메모 작성자는 바뀌지 않는다
    client = TestClient(create_app(engine)).__enter__()
    res = client.get("/api/calendar/events?start=2026-12-01&end=2027-01-01").json()
    ev = next(e for e in res["events"] if e["extendedProps"].get("ref_id") == item["id"])
    assert ev["extendedProps"]["owner_email"] == "park@x.test" and ev["extendedProps"]["notes_by"] == "park@x.test"
    assert res["people"]["park@x.test"] == "박연구" and res["people"]["lead@x.test"] == "팀장 김"
    people = client.get("/api/team/people").json()["people"]
    assert {"email": "park@x.test", "name": "박연구"} in people
    assert client.post("/api/milestones", json={"title": "x", "owner_email": "nobody@x.test"}).status_code == 400
    created = client.post("/api/milestones", json={"title": "기구 협의", "item_type": "meeting", "due_date": "2026-12-22",
                                                   "owner_email": "park@x.test"}).json()
    assert created["created_by"] == "lead@x.test" and created["owner_email"] == "park@x.test"
    engine.bb.get_project("C0PROJ1", "RF 패치")
    owner = client.put("/api/projects/C0PROJ1/owner", json={"owner_email": "park@x.test"}).json()
    assert owner["owner_email"] == "park@x.test" and owner["owner_set_by"] == "lead@x.test"
    client.__exit__(None, None, None)

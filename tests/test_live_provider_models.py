from .test_connect import accounts, auth, INFO, KIM, KIM_H, ME, PC  # noqa: F401
from .test_platform_1100 import _device, _report


def test_gemini_state_distinguishes_setup_and_an_admin_block(accounts, monkeypatch):
    client, _ = accounts
    monkeypatch.delenv("RDAX_AGY_TERMS_CONFIRMED", raising=False)
    assert client.get(ME, headers=KIM_H).json()["agy_availability"] == "setup_required"
    monkeypatch.setenv("RDAX_AGY_TERMS_CONFIRMED", "1")
    state = client.get(ME, headers=KIM_H).json()
    assert state["agy_availability"] == "ready"
    assert state["agy_allowed"] and not state["install_allowed"]["agy"]
    assert client.put(f"/api/admin/providers/{KIM}/agy",json={"allowed":False}).is_success
    state = client.get(ME, headers=KIM_H).json()
    assert state["agy_availability"] == "blocked" and not state["agy_allowed"]


def test_claude_models_are_reported_and_validated_by_device(accounts):
    client, engine = accounts
    token, device = _device(client)
    _report(client, token, "claude", True, models=[
        {"id":"claude-sonnet-20261220","label":"Claude Sonnet","efforts":["low", "high"]},
        {"id":"haiku","label":"Claude Haiku","efforts":[]},
        {"id":"bad --model"}
    ])
    opts = client.get(ME, headers=KIM_H).json()["model_options"]
    assert opts["source"]["claude"] == "pc"
    assert [m["id"] for m in opts["models"]["claude"]] == ["","claude-sonnet-20261220","haiku"]
    body = {"provider":"claude", "model":"haiku", "effort":"high"}
    assert client.put(ME+"/models", headers=KIM_H, json=body).status_code == 422
    body.update(model="claude-sonnet-20261220",effort="high")
    assert client.put(ME+"/models", headers=KIM_H, json=body).is_success
    from core.ai_prefs import AiPrefs
    prefs = AiPrefs(engine.settings.db_path)
    assert prefs.model(KIM,"claude",device) == ("claude-sonnet-20261220","high")
    assert prefs.model(KIM,"claude","another") == ("","")


def test_periodic_report_does_not_complete_interactive_login(accounts):
    client, _ = accounts
    token, device = _device(client)
    url = f"{ME}/devices/{device}/account"
    status = client.post(url,headers=KIM_H,json={"provider":"claude","action":"login"})
    assert status.is_success, status.text
    assert client.post(PC+"/accounts",headers=auth(token),json={"refresh_only":True,"items":[
        {"provider":"claude","logged_in":True,"models":[{"id":"sonnet"}]}]}).is_success
    assert client.post(PC+"/jobs",headers=auth(token),json=INFO).json()["kind"] == "login"

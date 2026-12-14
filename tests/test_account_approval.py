from fastapi.testclient import TestClient

from core.api_server import create_app
from core.versions import CONNECT
from .conftest import make_engine
from .test_v092 import KIM, KIM_H, LEE_H, TUNNEL

POLICY = "/api/admin/approval"
USERS = "/api/admin/users"
AUTH = "/api/auth/me"
SIGNUP = "/api/auth/signup"
ADMIN = {**TUNNEL, "Cf-Access-Authenticated-User-Email": "lead@example.org"}


def test_approval_lifecycle(settings):
    settings.require_cf_access = True
    settings.lead_emails = ("lead@example.org",)
    engine = make_engine(settings)
    with TestClient(create_app(engine)) as c:
        assert c.put(POLICY, headers=KIM_H, json={"required": True}).status_code == 403
        assert c.put(POLICY, headers=ADMIN, json={"required": True}).is_success
        assert not engine.ops.slack_allowed("U123")
        assert c.get(AUTH, headers=KIM_H).json()["account_status"] == "unregistered"
        assert c.get("/api/tracks", headers=KIM_H).status_code == 403
        assert c.post(SIGNUP, headers=KIM_H, json={"role": "lead"}).is_success
        assert c.post(SIGNUP, headers=KIM_H).status_code == 403
        assert c.get(USERS, headers=ADMIN).json()["users"][0]["account_status"] == "pending"
        url = USERS + "/" + KIM
        assert c.put(url, headers=LEE_H, json={"is_active": True}).status_code == 403
        assert c.post(url + "/reject", headers=ADMIN).is_success
        assert c.post(url + "/approve", headers=ADMIN).status_code == 409
        assert c.post(SIGNUP, headers=LEE_H).is_success
        lee = USERS + "/lee@example.com"
        assert c.post(lee + "/approve", headers=ADMIN).is_success
        assert c.post(lee + "/reject", headers=ADMIN).status_code == 409
        assert c.get(AUTH, headers=LEE_H).json()["active"]
        assert c.get(AUTH, headers=KIM_H).json()["account_status"] == "rejected"
        assert c.post(SIGNUP, headers=KIM_H).status_code == 403
        assert c.put(url, headers=ADMIN, json={"is_active": True, "slack_user_id": "U123"}).is_success
        assert engine.ops.slack_allowed("U123")
        assert c.get(AUTH, headers=KIM_H).json()["role"] == "member"
        assert c.get("/api/tracks", headers=KIM_H).is_success
        assert c.get(USERS, headers=KIM_H).status_code == 403
        assert c.put(USERS + "/lee@example.com", headers=ADMIN, json={"slack_user_id": "U123"}).status_code == 409
        code = c.post("/api/me/connect/pair", headers=KIM_H).json()["code"]
        info = {"hostname": "LAB", "version": CONNECT}
        pc = "/api/worker/connect/"
        token = c.post(pc+"claim", headers={"Authorization": "Bearer "+code}, json=info).json()["token"]
        mcp = c.app.state.mcp_tokens.issue(KIM)["token"]
        assert c.put(url, headers=ADMIN, json={"is_active": False}).is_success
        assert not engine.ops.slack_allowed("U123")
        assert c.app.state.mcp_tokens.verify(mcp) is None
        assert c.get(AUTH, headers=KIM_H).json()["account_status"] == "suspended"
        assert c.get("/api/tracks", headers=KIM_H).status_code == 403
        assert c.post(pc+"ping", headers={"Authorization": "Bearer "+token}, json=info).status_code == 401
        assert c.delete(USERS + "/lead@example.org", headers=ADMIN).status_code == 409
        assert c.put(url, headers=ADMIN, json={"is_active": True}).is_success
        assert not c.get("/api/me/connect", headers=KIM_H).json()["devices"]
        assert c.delete(url, headers=ADMIN).is_success
        assert c.get("/api/tracks", headers=KIM_H).status_code == 403
    with TestClient(create_app(engine)) as c:
        assert c.get(USERS, headers=ADMIN).json()["approval_required"]
        assert c.put(POLICY, headers=ADMIN, json={"required": False}).is_success
        assert c.get(AUTH, headers=KIM_H).json()["active"]


def test_requires_company_login(settings):
    settings.require_cf_access = False
    with TestClient(create_app(make_engine(settings))) as c:
        assert c.put(POLICY, json={"required": True}).status_code == 409


def test_slack_approval_does_not_fall_back_to_single_user(settings):
    from .test_v09 import setup_adapter, ALICE, BOB

    engine, adapter, _ = setup_adapter(settings)
    engine.ops.set_approval(True)
    assert adapter.is_lead(ALICE) and not adapter.is_lead(BOB)
    engine.ops.upsert_user("alice@example.test", is_active=False)
    assert not adapter.is_lead(ALICE) and not adapter.is_lead(BOB)
    assert not engine.ops.slack_allowed(ALICE) and engine.ops.slack_allowed(BOB)

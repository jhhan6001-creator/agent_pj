"""Platform 4.25.0: 팀원도 새 아이디어방을 만든다 (AI 실행 지시 권한과 분리, 작성자 기록)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.rbac import PERMISSIONS, PermissionStore

from .conftest import make_engine

SRC = Path(__file__).resolve().parents[1] / "dashboard" / "src"
LEAD = "lead@example.com"
KIM = "kim@example.com"


def _headers(email: str) -> dict[str, str]:
    return {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": email}


LEAD_H, KIM_H = _headers(LEAD), _headers(KIM)


@pytest.fixture
def client(settings):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(KIM, slack_user_id="UKIM", display_name="김연구", role="member")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def test_member_opens_idea_room_and_is_recorded_as_author(client):
    r = client.post("/api/ideas", headers=KIM_H, json={"name": "실리콘 접착 검토", "note": "접착제 후보 비교"})
    assert r.status_code == 200, r.text
    pid = r.json()["project_id"]
    room = next(p for p in client.get("/api/projects", headers=KIM_H).json() if p["project_id"] == pid)
    assert room["lifecycle_stage"] == "IDEA"
    ev = client.engine.bb.recent_events(pid)[-1]
    actor = json.dumps(ev, ensure_ascii=False, default=str)
    assert "김연구" in actor and "web_lead" not in actor and '"lead"' not in actor
    # 만든 방에 이어서 의견을 올릴 수 있다
    assert client.post(f"/api/projects/{pid}/idea/notes", headers=KIM_H, json={"text": "추가 의견", "files": []}).status_code == 200


def test_member_still_cannot_run_ai_commands_or_start_projects(client):
    pid = client.post("/api/ideas", headers=KIM_H, json={"name": "방"}).json()["project_id"]
    assert client.post(f"/api/projects/{pid}/command", headers=KIM_H, json={"message": "조사해줘"}).status_code == 403
    assert client.post("/api/projects/kickoff", headers=KIM_H, json={"name": "새 과제"}).status_code == 403
    assert client.post(f"/api/projects/{pid}/promote", headers=KIM_H, json={}).status_code == 403


def test_lead_can_turn_it_off(client):
    r = client.put("/api/admin/permissions", headers=LEAD_H, json={"member": {"create_ideas": False}})
    assert r.status_code == 200
    assert client.post("/api/ideas", headers=KIM_H, json={"name": "방"}).status_code == 403
    assert client.post("/api/ideas", headers=LEAD_H, json={"name": "방"}).status_code == 200


def test_permission_table_saved_before_upgrade_gets_the_new_default(tmp_path):
    """운영 서버의 data/permissions.json 은 새 항목을 모른다. 저장된 다른 값은 지키고 새 항목은 기본값을 쓴다."""
    old = {role: {k: v[i] for k, v in PERMISSIONS.items() if k != "create_ideas"} for i, role in ((1, "lead"), (2, "member"))}
    old["member"]["view_rag_map"] = True
    path = tmp_path / "permissions.json"
    path.write_text(json.dumps(old), encoding="utf-8")
    member = PermissionStore(path).for_role("member")
    assert member["create_ideas"] and member["view_rag_map"] and not member["run_commands"]


def test_screens_use_the_new_permission():
    home = (SRC / "pages" / "StatusHome.tsx").read_text(encoding="utf-8")
    shell = (SRC / "layouts" / "MobileAppShell.tsx").read_text(encoding="utf-8")
    assert home.count('can("create_ideas")') == 5
    assert '{can("create_ideas") && <option value="__new">' in shell
    assert '"create_ideas"' in (SRC / "api" / "client.ts").read_text(encoding="utf-8")

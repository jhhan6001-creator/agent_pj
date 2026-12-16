"""v0.6: DB 마이그레이션, 동적 RBAC, Team Pulse, 미팅/마일스톤, 산출물 큐레이터·부분 공유, 계측 리포트, RAG 정화."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.blackboard import Blackboard
from core.db_v6_migration import migrate
from core.mcp_client import MCPGateway
from core.ops_store import OpsStore, extract_micro_milestones, infer_rag_category, normalize_due_date
from core.rbac import PermissionStore
from mcp_servers.artifact_curator_server import ArtifactCuratorService, strip_sensitive
from mcp_servers.lab_data_server import LabDataService

from .conftest import make_engine
from .test_v04 import POC_MSG, _event, _wait

TUNNEL = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7"}
LEAD = {**TUNNEL, "Cf-Access-Authenticated-User-Email": "lead@example.com"}
MEMBER = {**TUNNEL, "Cf-Access-Authenticated-User-Email": "member@example.com"}

V05_SCHEMA = """
CREATE TABLE projects (project_id TEXT PRIMARY KEY, data_json TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE artifacts (artifact_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, artifact_type TEXT NOT NULL,
    version INTEGER NOT NULL, status TEXT NOT NULL, data_json TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE events_log (event_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, thread_id TEXT NOT NULL,
    actor_json TEXT NOT NULL, message TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE learned_rules (rule_id TEXT PRIMARY KEY, domain TEXT NOT NULL, rule_text TEXT NOT NULL,
    source_project_id TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL);
"""


def _app(settings, engine=None, **kw):
    settings.lead_emails = ("lead@example.com",)
    engine = engine or make_engine(settings)
    return engine, create_app(engine, **kw)


# ------------------------------------------------------------------ 마이그레이션
def test_migration_on_existing_v05_db(tmp_path):
    db = tmp_path / "data" / "blackboard.db"
    db.parent.mkdir(parents=True)
    conn = sqlite3.connect(db)
    conn.executescript(V05_SCHEMA)
    conn.execute("INSERT INTO artifacts VALUES ('art_p_hw_v1','p','hw',1,'verified','{}','2026-12-01')")
    conn.execute("INSERT INTO learned_rules VALUES ('r1','hw','42도 이하','p','approved','2026-12-01')")
    conn.commit()
    conn.close()

    res = migrate(db)
    assert res["changed"] and res["from_version"] == 0 and set(res["added_columns"]) == {"sub_category", "visibility"}
    assert res["backfilled"] == 1 and Path(res["backup"]).exists()
    with sqlite3.connect(res["backup"]) as b:  # 백업은 마이그레이션 전 구조 그대로
        assert "sub_category" not in {r[1] for r in b.execute("PRAGMA table_info(artifacts)")}
    with sqlite3.connect(db) as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == 6
        assert c.execute("SELECT sub_category, visibility, data_json FROM artifacts").fetchone() == \
            ("circuit_review", "team", "{}")
        assert c.execute("SELECT rule_text FROM learned_rules").fetchone()[0] == "42도 이하"  # 기존 데이터 유지
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"users", "team_activity_logs", "milestones_and_meetings", "rag_catalog"} <= tables
    again = migrate(db)  # 두 번째는 아무것도 안 함 (백업도 다시 안 만듦)
    assert not again["changed"] and again["backup"] is None
    assert len(list((db.parent / "backups").glob("*.db"))) == 1
    Blackboard(db, tmp_path / "ws").close()  # 마이그레이션된 DB 를 그대로 연다


# ------------------------------------------------------------------ 권한표
def test_permission_store_merge_and_update(tmp_path):
    store = PermissionStore(tmp_path / "data" / "permissions.json")
    assert store.for_role("lead")["edit_delete_rag"] and not store.for_role("member")["edit_delete_rag"]
    assert store.for_role("member")["view_team_pulse"] and not store.for_role("nobody")["view_team_pulse"]
    store.update({"member": {"view_rag_map": True}})
    assert PermissionStore(tmp_path / "data" / "permissions.json").for_role("member")["view_rag_map"]
    saved = json.loads((tmp_path / "data" / "permissions.json").read_text(encoding="utf-8"))
    assert saved["member"]["view_rag_map"] is True
    with pytest.raises(ValueError):
        store.update({"lead": {"manage_users_permissions": False}})  # 관리자 모드 잠김 방지
    with pytest.raises(ValueError):
        store.update({"member": {"no_such_flag": True}})
    # config/permissions.json 은 코드의 기본표와 같은 키를 가진다
    from core.rbac import DEFAULT_PERMISSIONS_FILE, PERMISSIONS
    shipped = json.loads(DEFAULT_PERMISSIONS_FILE.read_text(encoding="utf-8"))
    assert set(shipped["lead"]) == set(PERMISSIONS) == set(shipped["member"])


# ------------------------------------------------------------------ RBAC (lead vs member)
def test_rbac_lead_vs_member(settings):
    _, app = _app(settings)
    with TestClient(app) as client:
        me = client.get("/api/auth/me").json()  # 이 PC 직접 접속 → LOCAL_DEV_ROLE=lead
        assert me["role"] == "lead" and me["local"] and me["permissions"]["manage_users_permissions"]
        assert client.get("/api/auth/me", headers=LEAD).json()["role"] == "lead"  # LEAD_EMAILS
        m = client.get("/api/auth/me", headers=MEMBER).json()
        assert m["role"] == "member" and not m["permissions"]["view_api_costs"]

        blocked = [("GET", "/api/admin/permissions"), ("GET", "/api/admin/users"), ("GET", "/api/telemetry/costs"),
                   ("GET", "/api/admin/rag/stats"), ("GET", "/api/rag/documents"),
                   ("POST", "/api/admin/rag/documents/doc_x/action"), ("DELETE", "/api/rag/documents/a.pdf"),
                   ("POST", "/api/projects/p1/command"), ("POST", "/api/projects/p1/gate/approve"),
                   ("PUT", "/api/projects/p1/charter"), ("POST", "/api/rules/r1/approve"),
                   ("POST", "/api/artifacts/share"), ("POST", "/api/milestones")]
        for method, url in blocked:
            body = {"message": "x"} if url.endswith("command") else {"artifact_ids": ["a"]} if "share" in url else \
                {"action": "quarantine"} if "action" in url else {"title": "x"} if "milestones" in url else {}
            r = client.request(method, url, headers=MEMBER, json=body)
            assert r.status_code == 403, (method, url, r.status_code)
        # 팀원도 볼 수 있는 것
        for url in ("/api/projects", "/api/team-pulse", "/api/milestones", "/api/library", "/api/rules"):
            assert client.get(url, headers=MEMBER).status_code == 200, url
        assert client.get("/api/admin/permissions", headers=LEAD).status_code == 200
        assert client.get("/api/telemetry/costs", headers=LEAD).status_code == 200
        # 팀장이 이 PC 에서 '팀원 화면 미리보기'
        prev = client.get("/api/auth/me", headers={"X-Dev-Role": "member"}).json()
        assert prev["role"] == "member" and prev["preview"]
        assert client.get("/api/telemetry/costs", headers={"X-Dev-Role": "member"}).status_code == 403
        # 외부(터널) 요청은 X-Dev-Role 로 권한을 바꿀 수 없다
        assert client.get("/api/auth/me", headers={**MEMBER, "X-Dev-Role": "lead"}).json()["role"] == "member"


def test_permission_toggle_and_user_mapping_apply_immediately(settings):
    _, app = _app(settings)
    with TestClient(app) as client:
        assert client.get("/api/telemetry/costs", headers=MEMBER).status_code == 403
        r = client.put("/api/admin/permissions", json={"member": {"view_api_costs": True}}, headers=LEAD)
        assert r.status_code == 200 and r.json()["roles"]["member"]["view_api_costs"]
        assert client.get("/api/telemetry/costs", headers=MEMBER).status_code == 200  # 재시작 없이 즉시
        assert client.put("/api/admin/permissions", json={"lead": {"manage_users_permissions": False}},
                          headers=LEAD).status_code == 400
        assert settings.permissions_path.exists()
        # 팀원 매핑: member 를 lead 로 올리고, 비활성화하면 모두 차단
        u = client.put("/api/admin/users/member@example.com",
                       json={"slack_user_id": "U1", "display_name": "김회로", "discipline": "hw", "role": "lead"},
                       headers=LEAD).json()
        assert u["role"] == "lead" and u["discipline"] == "hw"
        assert client.get("/api/admin/users", headers=MEMBER).status_code == 200
        client.put("/api/admin/users/member@example.com", json={"is_active": False}, headers=LEAD)
        assert client.get("/api/projects", headers=MEMBER).status_code == 403
        assert client.put("/api/admin/users/x@y.com", json={"role": "boss"}, headers=LEAD).status_code == 400
        assert client.delete("/api/admin/users/member@example.com", headers=LEAD).status_code == 200


def test_private_project_hidden_from_member(settings):
    engine, app = _app(settings)
    engine.bb.get_project("p_secret", "비밀 과제")
    engine.bb.get_project("p_open", "공개 과제")
    with TestClient(app) as client:
        assert client.put("/api/admin/projects/p_secret/private", json={"is_private": True},
                          headers=MEMBER).status_code == 403
        assert client.put("/api/admin/projects/p_secret/private", json={"is_private": True}, headers=LEAD).status_code == 200
        ids = {p["project_id"] for p in client.get("/api/projects", headers=MEMBER).json()}
        assert ids == {"p_open"}
        assert client.get("/api/projects/p_secret", headers=MEMBER).status_code == 403
        assert client.get("/api/projects/p_secret/flow", headers=MEMBER).status_code == 403
        lead = {p["project_id"]: p for p in client.get("/api/projects", headers=LEAD).json()}
        assert lead["p_secret"]["is_private"] is True
        # view_private_projects 를 켜면 바로 보인다
        client.put("/api/admin/permissions", json={"member": {"view_private_projects": True}}, headers=LEAD)
        assert client.get("/api/projects/p_secret", headers=MEMBER).status_code == 200


def test_websocket_strips_costs_for_member(settings):
    engine, app = _app(settings)
    with TestClient(app) as client:
        with client.websocket_connect("/ws/events", headers=MEMBER) as ws:
            assert ws.receive_json()["role"] == "member"
            engine.events.broadcast({"type": "execution", "project_id": "p1", "cost_usd": 1.2, "input_tokens": 10,
                                     "message": "hi"})
            ev = ws.receive_json()
            assert ev["message"] == "hi" and "cost_usd" not in ev and "input_tokens" not in ev
        with client.websocket_connect("/ws/events", headers=LEAD) as ws:
            ws.receive_json()
            engine.events.broadcast({"type": "execution", "project_id": "p1", "cost_usd": 1.2})
            assert ws.receive_json()["cost_usd"] == 1.2


# ------------------------------------------------------------------ Team Pulse (Slack 활동 수집)
class _SlackClient:
    def __init__(self):
        self.posts: list[dict[str, Any]] = []

    async def users_info(self, user):
        return {"user": {"profile": {"display_name": f"name_{user}"}}}

    async def conversations_info(self, channel):
        return {"channel": {"name": "poc-rf-cooling"}}

    async def chat_postMessage(self, **kw):
        self.posts.append(kw)
        return {"ts": "1.1"}


async def test_slack_message_hook_records_activity_and_milestones(settings):
    from adapters.slack_app import SlackAdapter

    settings.slack_bot_token, settings.slack_app_token = "xoxb-test", "xapp-test"
    engine = make_engine(settings)
    engine.ops.upsert_user("hw@example.com", slack_user_id="UHW", display_name="박회로", discipline="hw")
    adapter = SlackAdapter(settings, engine=engine)
    adapter.bot_user_id = "UBOT"
    client = _SlackClient()
    q = engine.events.subscribe()
    await adapter._on_message({"user": "UHW", "channel": "C0RF", "ts": "1.1",
                               "text": "RF 드라이버 IC 스펙 교정했습니다\nTODO: Eval-Kit 발주 ~12/15"}, client)
    await adapter._on_message({"user": "UPL", "channel": "C0RF", "ts": "1.2", "subtype": "file_share", "text": "",
                               "files": [{"name": "thermal.csv"}]}, client)
    await adapter._on_message({"user": "UPL", "channel": "C0RF", "ts": "1.3", "text": "<@UBOT> 리뷰해줘"}, client)
    await adapter._on_message({"bot_id": "B1", "channel": "C0RF", "ts": "1.4", "text": "봇 메시지"}, client)
    await adapter._on_message({"user": "UHW", "channel": "C0RF", "ts": "1.1", "text": "중복"}, client)
    pulse = engine.ops.team_pulse()
    by = {m["slack_user_id"]: m for m in pulse["members"]}
    assert by["UHW"]["name"] == "박회로" and by["UHW"]["discipline"] == "hw" and by["UHW"]["status"] == "active"
    assert by["UHW"]["last_channel"] == "#poc-rf-cooling" and "RF 드라이버" in by["UHW"]["last_summary"]
    assert by["UPL"]["name"] == "name_UPL" and by["UPL"]["last_action"] == "file_upload"
    assert len(pulse["timeline"]) == 2  # 봇 멘션·봇 메시지·중복은 제외
    ms = engine.ops.list_items(item_type="milestone")
    assert len(ms) == 1 and ms[0]["title"] == "Eval-Kit 발주" and ms[0]["owner_discipline"] == "hw"
    assert ms[0]["source"] == "slack_extracted" and ms[0]["due_date"].endswith("-12-15")
    assert any(e.get("type") == "team_activity" for e in [q.get_nowait() for _ in range(q.qsize())])
    # 게이트 승인 버튼도 활동으로 기록
    await adapter.record_activity(client, "UHW", "C0RF", "approve", "게이트 승인")
    pulse = engine.ops.team_pulse()
    assert {m["slack_user_id"]: m for m in pulse["members"]}["UHW"]["last_action"] == "approve"


def test_team_pulse_api_masks_private_projects(settings):
    engine, app = _app(settings)
    engine.bb.get_project("C_SECRET")
    engine.ops.log_activity(slack_user_id="U1", user_name="김기구", discipline="me", project_id="C_SECRET",
                            channel_name="#secret", action_type="message", summary="비밀 내용")
    engine.ops.set_project_private("C_SECRET", True)
    with TestClient(app) as client:
        m = client.get("/api/team-pulse", headers=MEMBER).json()
        assert m["members"][0]["last_summary"] == "(비공개 과제 활동)" and m["timeline"][0]["channel_name"] == "비공개 채널"
        assert client.get("/api/team-pulse", headers=LEAD).json()["members"][0]["last_summary"] == "비밀 내용"


def test_due_date_and_milestone_extraction():
    from datetime import date

    today = date(2026, 12, 9)
    assert normalize_due_date("12/15", today) == "2026-12-15"
    assert normalize_due_date("12월 15일", today) == "2026-12-15"
    assert normalize_due_date("D-3", today) == "2026-12-12"
    assert normalize_due_date("1/5", today) == "2027-01-05"
    assert normalize_due_date("2026-12-31", today) == "2026-12-31" and normalize_due_date("언젠가", today) == ""
    items = extract_micro_milestones("회의 정리\n- [ ] 1차 온도 측정 (12월 20일)\n할 일: 지그 도면 수정\n그냥 대화")
    assert [i["title"] for i in items] == ["1차 온도 측정", "지그 도면 수정"]
    assert items[0]["due_date"].endswith("-12-20") and items[1]["due_date"] == ""


# ------------------------------------------------------------------ 미팅/마일스톤
def test_milestones_api(settings):
    _, app = _app(settings)
    with TestClient(app) as client:
        r = client.post("/api/milestones", json={"item_type": "milestone", "project_id": "p1", "title": "Eval-Kit 발주",
                                                 "owner_discipline": "hw", "due_date": "12/15"}, headers=LEAD)
        assert r.status_code == 200
        mid = r.json()["id"]
        client.post("/api/milestones", json={"item_type": "meeting", "project_id": "p1", "title": "냉각 방식 결정",
                                             "attendees": ["hw", "me"], "agenda_or_notes": "- 펠티어 vs 팬"}, headers=LEAD)
        data = client.get("/api/milestones", headers=MEMBER).json()
        assert len(data["meetings"]) == 1 and data["meetings"][0]["attendees"] == ["hw", "me"]
        assert data["milestones"][0]["due_date"].endswith("-12-15") and data["can_manage"] is False
        assert client.patch(f"/api/milestones/{mid}", json={"status": "done"}, headers=MEMBER).status_code == 403
        assert client.patch(f"/api/milestones/{mid}", json={"status": "done"}, headers=LEAD).json()["status"] == "done"
        data = client.get("/api/milestones", headers=LEAD).json()
        assert data["milestones"] == [] and data["progress"] == {"done": 1, "total": 1}
        assert client.patch(f"/api/milestones/{mid}", json={"status": "bad"}, headers=LEAD).status_code == 400


async def test_escalation_auto_registers_meeting(settings):
    engine = make_engine(settings, reject_first=3)
    result = await engine.handle_event(_event("p1", "RF 기전 기술 조사 해줘"))
    assert result.gate["kind"] == "escalation"
    meetings = engine.ops.list_items(project_id="p1", item_type="meeting")
    assert len(meetings) == 1 and meetings[0]["source"] == "ai_detected"
    assert "hw" in meetings[0]["attendees"] and "lead" in meetings[0]["attendees"]
    assert meetings[0]["title"].startswith("리뷰 에스컬레이션 판단") and meetings[0]["agenda_or_notes"].startswith("- ")


# ------------------------------------------------------------------ 세부 산출물 · 부분 공유
REPORT_MD = """# RF 열 테스트
## 결과
- 최대 표면 온도 41.2 °C
- 시제품 예산 2,000만원 기준
| 항목 | 값 |
|---|---|
| 온도 | 41.2 |
| 단가 | 12,000원 |
## 사업성 검토
매출 3억 예상
### 세부
시장 점유율
## 결론
합격
![그래프](plot.png)
"""


def _make_png(path: Path) -> Path:
    from PIL import Image

    Image.new("RGB", (8, 8), (200, 0, 0)).save(path)
    return path


def test_strip_sensitive():
    clean, removed = strip_sensitive(REPORT_MD)
    assert "예산" not in clean and "단가" not in clean and "매출" not in clean and "점유율" not in clean
    assert "41.2 °C" in clean and "## 결론" in clean and "합격" in clean and removed >= 5


def test_curator_and_partial_share(settings, tmp_path):
    engine, app = _app(settings)
    rep_dir = tmp_path / "lab"
    rep_dir.mkdir()
    (rep_dir / "rf_thermal_report.md").write_text(REPORT_MD, encoding="utf-8")
    _make_png(rep_dir / "plot.png")
    cur = ArtifactCuratorService(settings, bb=engine.bb, ops=engine.ops)
    (engine.bb.artifacts_dir("p1") / "detail").mkdir(parents=True, exist_ok=True)
    reg = cur.classify_and_register_artifact("p1", str(rep_dir / "rf_thermal_report.md"), "RF 열 테스트")
    assert reg["sub_category"] == "thermal_test" and reg["group"] == "test"
    # 이미지가 같은 폴더에 있어야 패키지에 들어간다
    _make_png(Path(reg["path"]).parent / "plot.png")
    secret = cur.classify_and_register_artifact("p1", str(rep_dir / "rf_thermal_report.md"), "BOM 단가표",
                                                "bom_draft", "lead_only")
    assert engine.bb.get_verified_summaries("p1") == {}  # 세부 산출물은 에이전트 컨텍스트에 안 들어감
    with TestClient(app) as client:
        lib = client.get("/api/library", headers=MEMBER).json()
        assert [i["artifact_id"] for i in lib["items"]] == [reg["artifact_id"]] and not lib["can_share"]
        assert len(client.get("/api/library", headers=LEAD).json()["items"]) == 2
        assert client.get("/api/library?group=circuit", headers=LEAD).json()["items"][0]["sub_category"] == "bom_draft"
        sec_art = engine.bb.get_artifact(secret["artifact_id"])
        url = client.get("/api/projects/p1/artifacts", headers=LEAD).json()["artifacts"][0]["file_url"]
        assert url and client.get(url, headers=LEAD).status_code == 200
        assert client.get(url, headers=MEMBER).status_code == 403  # 팀장 전용 파일 직접 접근 차단
        assert client.get(f"/api/projects/p1/artifacts/{sec_art.artifact_id}", headers=MEMBER).status_code == 403
        assert all(a["artifact_id"] != secret["artifact_id"]
                   for a in client.get("/api/projects/p1/artifacts", headers=MEMBER).json()["artifacts"])

        r = client.post("/api/artifacts/share", json={"artifact_ids": [reg["artifact_id"]], "share_title": "열 테스트 공유"},
                        headers=LEAD)
        assert r.status_code == 200
        share = r.json()
        assert share["url"].startswith("/share/") and share["removed_sensitive_lines"] >= 5
        page = client.get(share["url"])
        assert page.status_code == 200 and "열 테스트 공유" in page.text and "41.2" in page.text
        assert "예산" not in page.text and "매출" not in page.text and "data:image/png;base64," in page.text
        # 터널 경유 + Cloudflare 로그인 없음 → 기본은 차단
        settings.require_cf_access = True
    with TestClient(create_app(engine)) as client:
        assert client.get(share["url"], headers=TUNNEL).status_code == 403
        assert client.get(share["url"], headers=MEMBER).status_code == 200  # 팀원 로그인 시 열람
    settings.public_share_links = True
    with TestClient(create_app(engine)) as client:
        assert client.get(share["url"], headers=TUNNEL).status_code == 200  # 공개 링크 옵션
        assert client.get("/api/projects", headers=TUNNEL).status_code == 403  # 다른 경로는 여전히 차단
        lead_local = client.get("/api/artifacts/shares").json()
        assert lead_local[0]["token"] == share["token"] and "html_path" not in lead_local[0]
        assert client.delete(f"/api/artifacts/shares/{share['token']}").status_code == 200
        assert client.get(share["url"], headers=TUNNEL).status_code == 410
        meta = client.patch(f"/api/artifacts/{reg['artifact_id']}/meta", json={"visibility": "lead_only"}).json()
        assert meta["visibility"] == "lead_only"


# ------------------------------------------------------------------ 계측 CSV → 테스트 리포트
def test_lab_report_from_csv(settings, tmp_path):
    engine, app = _app(settings)
    csv_path = tmp_path / "thermal_log.csv"
    lines = ["Instrument,FLIR E8", "Rate,1Hz", "", "time_s,temp_c,voltage (V)"]
    lines += [f"{i},{36 + i * 0.1:.1f},{3.7 - i * 0.001:.3f}" for i in range(80)]
    csv_path.write_text("\n".join(lines), encoding="utf-8")
    svc = LabDataService(settings, curator=ArtifactCuratorService(settings, bb=engine.bb, ops=engine.ops))
    res = svc.generate_test_report_from_csv("p1", str(csv_path), "RF 1차 온도 측정",
                                            {"temp_c": {"max": 42, "unit": "°C"}, "voltage": {"min": 3.6},
                                             "humidity": {"max": 60}})
    assert res["time_column"] == "time_s" and res["columns"] == ["temp_c", "voltage (V)"]
    assert res["verdict"] == "FAIL"  # 최대 43.9°C > 42
    assert res["stats"]["temp_c"]["max"] == pytest.approx(43.9) and res["unmatched_spec_keys"] == ["humidity"]
    md = Path(res["report_path"]).read_text(encoding="utf-8")
    assert "종합 판정: FAIL" in md and "❌ FAIL" in md and "✅ PASS" in md and Path(res["plot_path"]).stat().st_size > 1000
    assert "설정값 2줄" in md
    art = res["artifact"]
    assert art["sub_category"] == "thermal_test" and art["group"] == "test"
    with TestClient(app) as client:
        flow = client.get("/api/projects/p1/flow", headers=MEMBER).json()
        test_stage = next(s for s in flow["stages"] if s["key"] == "verify")
        assert test_stage["artifact_count"] == 1 and test_stage["status"] == "done"
        assert test_stage["artifacts"][0]["title"].startswith("RF 1차 온도 측정")
    # CP949 / 헤더 없는 CSV
    raw = tmp_path / "scope.csv"
    raw.write_bytes("\n".join(f"{i * 0.001},{(i % 10) * 0.1}" for i in range(50)).encode("cp949"))
    res2 = svc.generate_test_report_from_csv("p1", str(raw), "오실로 파형", {"*": {"ripple_pct_max": 5000}},
                                             register=False)
    assert res2["verdict"] == "PASS" and "artifact" not in res2


# ------------------------------------------------------------------ 운영 흐름 바
def test_flow_after_poc_run(settings):
    engine, app = _app(settings)
    with TestClient(app) as client:
        client.post("/api/projects/p9/command", json={"message": POC_MSG})
        _wait(client, "p9", lambda p: p["signal"] == "gate_waiting" and not p["busy"])
        flow = client.get("/api/projects/p9/flow").json()
        st = {s["key"]: s for s in flow["stages"]}
        assert st["ideation"]["status"] == "done" and st["research"]["status"] == "done"
        assert st["research"]["artifact_count"] >= 1 and st["result_ppt"]["status"] == "waiting"
        assert flow["current_index"] >= 1
        # 웹 지시도 Team Pulse 에 남는다
        pulse = client.get("/api/team-pulse").json()
        commands = [row for row in pulse["timeline"]
                    if row["project_id"] == "p9" and row["action_type"] == "command"]
        assert len(commands) == 1
        assert commands[0]["actor_email"] == "lead@example.com"
        assert commands[0]["source"] == "dashboard"
        assert commands[0]["channel_name"] == "웹 대시보드"
        slack = client.get("/api/team-pulse?source=slack").json()
        assert all(row["id"] != commands[0]["id"] for row in slack["timeline"])


# ------------------------------------------------------------------ RAG 정화 (카탈로그 · 청크 수정 · 격리 · 삭제)
async def _ingest(engine, path: Path, tier: str = "company", project_id: str = "GLOBAL", domain: str = "general"):
    return await engine.mcp.ingest_document(str(path), tier, project_id, domain)


def test_rag_admin_end_to_end(settings, tmp_path):
    import asyncio

    engine, app = _app(settings)
    doc = tmp_path / "RF_thermal_test_report.md"
    doc.write_text("# RF 열 테스트\n\n표면 온도 최대 52도 (오기)\n\n## 결론\n쿨링 필요", encoding="utf-8")
    other = tmp_path / "IEC60335_spec.md"
    other.write_text("# 규격\n\n접촉 온도 상한 규정", encoding="utf-8")
    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(_ingest(engine, doc))
        loop.run_until_complete(_ingest(engine, other))
    finally:
        loop.close()
    manifest = settings.data_dir / "ingest_manifest.json"
    manifest.write_text(json.dumps({"_company_kb/RF_thermal_test_report.md": {"sha256": "x", "tier": "company",
                                                                             "domain": "general"},
                                    "_company_kb/other.md": {"sha256": "y", "tier": "company"}}), encoding="utf-8")
    # v0.5 이전에 적재해 카탈로그에 없는 문서도 동기화되는지 확인하려고 카탈로그를 비운다
    engine.ops._exec("DELETE FROM rag_catalog")
    with TestClient(app) as client:
        assert client.get("/api/admin/rag/stats", headers=MEMBER).status_code == 403
        stats = client.get("/api/admin/rag/stats", headers=LEAD).json()
        assert stats["total"]["docs"] == 2 and stats["sync"]["documents"] == 2
        cats = {(c["tier"], c["category"]) for c in stats["cells"]}
        assert ("company", "test_report") in cats and ("company", "spec") in cats
        docs = {d["source_file"]: d for d in client.get("/api/admin/rag/documents?tier=company").json()}
        doc_id = docs[doc.name]["doc_id"]
        chunks = client.get(f"/api/admin/rag/documents/{doc_id}/chunks").json()
        assert chunks and "52도" in chunks[0]["text"]
        cid = chunks[0]["chunk_id"]

        # 1) 청크 수정 → 재임베딩 → 검색에 수정 내용 반영
        r = client.put(f"/api/admin/rag/documents/{doc_id}/chunks/{cid}",
                       json={"corrected_text": "표면 온도 최대 42도 ZETA42 측정값 교정"}, headers=MEMBER)
        assert r.status_code == 403
        r = client.put(f"/api/admin/rag/documents/{doc_id}/chunks/{cid}",
                       json={"corrected_text": "표면 온도 최대 42도 ZETA42 측정값 교정"})
        assert r.status_code == 200 and r.json()["reembedded"]
        chunks = client.get(f"/api/admin/rag/documents/{doc_id}/chunks").json()
        assert chunks[0]["edited"] and "ZETA42" in chunks[0]["text"]

        def search(q: str) -> list[dict]:
            lp = asyncio.new_event_loop()
            try:
                return lp.run_until_complete(engine.mcp.search_knowledge(q, "p1", top_k=10))
            finally:
                lp.close()

        assert any("ZETA42" in h["text"] for h in search("ZETA42 표면 온도"))
        assert client.get("/api/admin/rag/stats?sync=false").json()["total"]["hits"] >= 1

        # 2) 격리 → 검색에서 제외 / 복구 → 다시 검색
        assert client.post(f"/api/admin/rag/documents/{doc_id}/action", json={"action": "quarantine"}).json()["status"] \
            == "quarantined"
        assert not any(h["source_file"] == doc.name for h in search("ZETA42 표면 온도"))
        assert client.get("/api/admin/rag/stats").json()["total"]["quarantined"] == 1  # 동기화해도 격리 유지
        client.post(f"/api/admin/rag/documents/{doc_id}/action", json={"action": "restore"})
        assert any(h["source_file"] == doc.name for h in search("ZETA42 표면 온도"))

        # 3) 카테고리 수동 변경
        assert client.put(f"/api/admin/rag/documents/{doc_id}/category", json={"category": "paper"}).json()["category"] \
            == "paper"
        assert client.put(f"/api/admin/rag/documents/{doc_id}/category", json={"category": "x"}).status_code == 400

        # 4) 영구 삭제 → 벡터 + 카탈로그 + manifest 기록
        res = client.post(f"/api/admin/rag/documents/{doc_id}/action", json={"action": "delete_permanent"}).json()
        assert res["deleted_chunks"] >= 1 and res["manifest_removed"] == 1
        assert not any(h["source_file"] == doc.name for h in search("ZETA42 표면 온도"))
        assert doc.name not in {d["source_file"] for d in client.get("/api/admin/rag/documents").json()}
        assert list(json.loads(manifest.read_text(encoding="utf-8"))) == ["_company_kb/other.md"]
        assert client.post(f"/api/admin/rag/documents/{doc_id}/action", json={"action": "bogus"}).status_code == 400


def test_infer_rag_category():
    assert infer_rag_category("RF_thermal_test.pdf") == "test_report"
    assert infer_rag_category("KR1020230001234.pdf") == "patent"
    assert infer_rag_category("2025_journal_RF_paper.pdf") == "paper"
    assert infer_rag_category("TPS61088_datasheet.pdf") == "datasheet"
    assert infer_rag_category("2024_사업계획.pptx") == "ppt"
    assert infer_rag_category("주간회의록.md") == "meeting"
    assert infer_rag_category("misc.pdf", "domain", "regulatory") == "spec"


# ------------------------------------------------------------------ 신규 MCP 서버 (inprocess 게이트웨이)
async def test_new_mcp_servers_inprocess(settings, tmp_path):
    gw = MCPGateway(settings, transport="inprocess", llm=make_engine(settings).llm)
    try:
        m = await gw.call("meeting", "register_needed_meeting",
                          {"project_id": "p1", "title": "Go/No-Go", "attendees": ["HW", "me"], "agenda": "- 결정"})
        assert m["attendees"] == ["hw", "me"] and m["source"] == "ai_detected"
        ms = await gw.call("meeting", "upsert_micro_milestone",
                           {"project_id": "p1", "title": "1차 온도 측정", "owner_discipline": "fw", "due_date": "D-2"})
        done = await gw.call("meeting", "upsert_micro_milestone",
                             {"project_id": "p1", "title": "1차 온도 측정", "status": "done", "milestone_id": ms["id"]})
        assert done["status"] == "done" and done["owner_discipline"] == "fw"
        listed = await gw.call("meeting", "list_meetings_and_milestones", {"project_id": "p1"})
        assert len(listed["meetings"]) == 1 and listed["milestones"] == []

        csv_path = tmp_path / "battery_discharge.csv"
        csv_path.write_text("t,voltage\n" + "\n".join(f"{i},{4.2 - i * 0.01:.2f}" for i in range(40)), encoding="utf-8")
        rep = await gw.call("lab", "generate_test_report_from_csv",
                            {"project_id": "p1", "csv_path": str(csv_path), "test_name": "배터리 방전",
                             "target_spec": {"voltage": {"min": 3.5}}})
        assert rep["verdict"] == "PASS" and rep["artifact"]["sub_category"] == "battery_test"
        listed = (await gw.call("curator", "list_detail_artifacts", {"project_id": "p1"}))["items"]  # v0.62 Envelope
        assert listed[0]["artifact_id"] == rep["artifact"]["artifact_id"]
        share = await gw.call("curator", "create_partial_share_package",
                              {"artifact_ids": [rep["artifact"]["artifact_id"]], "share_title": "방전 결과"})
        assert share["url"].startswith("/share/") and Path(share["html_path"]).exists()

        doc = tmp_path / "datasheet_TPS.md"
        doc.write_text("# TPS61088\n\n승압 컨버터 10A", encoding="utf-8")
        await gw.call("rag", "ingest_document", {"file_path": str(doc), "tier": "domain", "project_id": "GLOBAL",
                                                 "domain": "hw"})
        stats = await gw.call("rag", "get_rag_category_stats", {})
        assert stats["total"]["docs"] == 1 and stats["cells"][0]["category"] == "datasheet"
        docs = (await gw.call("rag", "list_rag_documents", {"tier": "domain"}))["items"]
        chunks = (await gw.call("rag", "inspect_document_chunks", {"doc_id": docs[0]["doc_id"]}))["items"]
        assert "승압" in chunks[0]["text"]
        q = await gw.call("rag", "quarantine_or_delete_document",
                          {"doc_id": docs[0]["doc_id"], "action": "quarantine"})
        assert q["status"] == "quarantined"
    finally:
        await gw.close()


def test_ops_store_shares_and_users(tmp_path):
    ops = OpsStore(tmp_path / "bb.db")
    with pytest.raises(ValueError):
        ops.upsert_user("not-an-email")
    u = ops.upsert_user("A@Example.com", display_name="에이", discipline="fw")
    assert u["email"] == "a@example.com" and ops.get_user("a@EXAMPLE.com")["discipline"] == "fw"
    assert ops.upsert_user("a@example.com", role="lead")["display_name"] == "에이"  # 일부만 수정
    ops.close()

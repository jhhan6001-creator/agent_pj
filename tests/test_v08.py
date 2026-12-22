"""v0.8: 아이디어방(IDEA) 마이그레이션 · BYOK 암호화/라우팅 · 팀원 MCP 토큰 + commit_external_work · 드릴다운 API."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.config import Settings
from core.crypto_vault import CredentialStore, Vault, mask_key
from core.db_v08_migration import SCHEMA_VERSION, check, migrate
from core.llm_clients import LLMClient, MockLLMClient, requester_scope, system_scope
from core.schemas import Actor, IncomingEvent, SummaryCardLLM

from .conftest import make_engine

CHAN = "C0IDEAROOM1"
LEAD = "lead@example.com"
MEMBER = "kim@example.com"
MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def _wait_until(fn, timeout: float = 30):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.2)
    raise AssertionError("timeout")


# ------------------------------------------------------------------ 마이그레이션
def test_migration_renames_incubating_to_idea_and_creates_tables(tmp_path):
    from core.db_v07_migration import migrate as migrate_v07

    db = tmp_path / "data" / "blackboard.db"
    migrate_v07(db)  # user_version 8
    conn = sqlite3.connect(db)
    conn.execute("INSERT INTO projects(project_id, data_json, updated_at, lifecycle_stage) VALUES "
                 "('C0OLDIDEA1', '{\"project_id\":\"C0OLDIDEA1\",\"project_name\":\"x\"}', '2026-12-01', 'INCUBATING')")
    conn.commit()
    conn.close()
    res = migrate(db)
    assert res["changed"] and res["from_version"] == 8 and res["renamed_ideas"] == 1 and Path(res["backup"]).exists()
    info = check(db)
    assert info["version"] == SCHEMA_VERSION == 9 and not info["missing_tables"] and not info["missing_columns"]
    assert info["lifecycle_counts"] == {"IDEA": 1}
    assert not migrate(db)["changed"]


def test_ax_store_legacy_stage_and_ezt_code(settings):
    engine = make_engine(settings)
    engine.bb.get_project("p1")
    engine.ax.set_lifecycle("p1", "INCUBATING")  # 예전 이름도 받아서 IDEA 로 저장
    assert engine.ax.lifecycle("p1") == "IDEA"
    yy = time.localtime().tm_year % 100
    assert engine.ax.next_project_code() == f"EZT-{yy:02d}-01"


# ------------------------------------------------------------------ BYOK 보관소
def test_vault_encrypts_and_never_returns_plain_key(tmp_path, settings):
    vault = Vault("", key_dir=tmp_path / "secrets")
    assert (tmp_path / "secrets" / "credential_master.key").exists() and vault.source == "file"
    assert Vault("", key_dir=tmp_path / "secrets").decrypt(vault.encrypt("sk-abc")) == "sk-abc"  # 같은 파일 키 재사용
    settings.ensure_dirs()
    store = CredentialStore(settings.db_path, vault)
    out = store.upsert(MEMBER, "openai", "sk-proj-api03-SECRETVALUE9a2f", preferred_model="gpt-5.5-mini")
    assert out["masked_key"] == "sk-...9a2f" and "SECRET" not in json.dumps(store.list_for(MEMBER))
    raw = sqlite3.connect(settings.db_path).execute("SELECT encrypted_api_key FROM user_llm_credentials").fetchone()[0]
    assert "SECRET" not in raw
    keys = store.active_keys(MEMBER)
    assert keys[0]["api_key"].endswith("9a2f") and keys[0]["engine_provider"] == "openai"
    store.upsert(MEMBER, "openai", is_active=False)
    assert store.active_keys(MEMBER) == []
    with pytest.raises(ValueError):
        store.upsert(MEMBER, "bogus", "x")
    assert mask_key("AIzaSyABCDEFGH1234") == "AIz...1234"


# ------------------------------------------------------------------ BYOK 라우팅
class _Creds:
    def __init__(self, keys):
        self.keys = keys

    def active_keys(self, email):
        return self.keys.get(email, [])


def _key(provider, engine_provider, key="k-personal", model=""):
    return {"provider": provider, "engine_provider": engine_provider, "api_key": key, "preferred_model": model}


async def test_mock_billing_follows_requester():
    llm = MockLLMClient()
    llm.credentials = _Creds({MEMBER: [_key("openai", "openai")], "or@example.com": [_key("openrouter", "openrouter")]})
    _, u = await llm.generate_text("openai", "m", "s", "u")
    assert u["billed_to"] == "team"
    with requester_scope(MEMBER):
        _, u = await llm.generate_text("openai", "m", "s", "u")
        assert u["billed_to"] == MEMBER and u["byok"] == "openai"
        _, u = await llm.generate_text("gemini", "m", "s", "u")  # 개인 Gemini 키 없음 → 팀 키
        assert u["billed_to"] == "team"
        with system_scope():  # 시스템 작업은 개인 키를 쓰지 않는다
            _, u = await llm.generate_text("openai", "m", "s", "u")
            assert u["billed_to"] == "team"
    with requester_scope("or@example.com"):  # OpenRouter 키 하나로 모든 제공사
        _, u = await llm.generate_text("gemini", "m", "s", "u")
        assert u["byok"] == "openrouter" and u["billed_to"] == "or@example.com"


class _KeyedClient(LLMClient):
    """개인 키 호출은 실패(401), 팀 키 호출은 성공 → 팀 키로 대체되는지."""

    def __init__(self, settings, fail_personal: bool):
        super().__init__(settings)
        self.fail_personal = fail_personal
        self.calls: list[tuple[str, str, str]] = []

    async def _text_once(self, provider, model, system_prompt, user_prompt, temperature=0.3, api_key=None):
        self.calls.append((provider, model, api_key or "team"))
        if api_key and self.fail_personal:
            import httpx
            import openai

            resp = httpx.Response(401, request=httpx.Request("POST", "https://api.openai.com"))
            raise openai.AuthenticationError("invalid api key", response=resp, body=None)
        return "ok", {"provider": provider, "model": model, "input_tokens": 1, "output_tokens": 1}


async def test_real_client_uses_personal_key_then_falls_back_to_team():
    s = Settings(api_keys={"claude": "", "gemini": "", "openai": "team-key"}, llm_retry_base_s=0.0, llm_max_retries=1)
    ok = _KeyedClient(s, fail_personal=False)
    ok.credentials = _Creds({MEMBER: [_key("openai", "openai", "k-mine", "gpt-5.5-pro")]})
    with requester_scope(MEMBER):
        _, u = await ok.generate_text("openai", "gpt-5.5", "s", "u")
    assert ok.calls == [("openai", "gpt-5.5-pro", "k-mine")] and u["billed_to"] == MEMBER
    bad = _KeyedClient(s, fail_personal=True)
    bad.credentials = ok.credentials
    with requester_scope(MEMBER):
        _, u = await bad.generate_text("openai", "gpt-5.5", "s", "u")
        assert u["billed_to"] == "team" and u["byok_failed"] == "openai"
        assert [c[2] for c in bad.calls] == ["k-mine", "team"]
        bad.calls.clear()  # 키 오류가 난 개인 키는 잠시 건너뛴다
        await bad.generate_text("openai", "gpt-5.5", "s", "u")
        assert [c[2] for c in bad.calls] == ["team"]


async def test_slack_mention_bills_member_and_team_fallback_limit(settings):
    settings.team_fallback_daily_limit_usd = 0.000001
    settings.router_tier = "balanced"  # Engine 3.0.0: 라우터 Fast 티어(팀 공용)와 별개로 BYOK 과금 경로를 확인한다
    engine = make_engine(settings)
    engine.ops.upsert_user(MEMBER, slack_user_id="U0KIM", display_name="김연구", role="member")
    engine.credentials.upsert(MEMBER, "openrouter", "sk-or-member-key-1234")  # v0.92: 개인 키는 GPT/Gemini/OpenRouter
    ev = IncomingEvent(event_id="e1", project_id="cli_byok", thread_id="t1", source="slack",
                       actor=Actor(id="slack_U0KIM", name="U0KIM", role="lead"), message="저출력 RF 리프팅 PoC 기술 검토해줘")
    await engine.handle_event(ev)
    payers = {c.get("billed_to") for c in engine.llm.calls if c["provider"] == "claude"}  # claude 요청도 OpenRouter(GPT)로
    assert MEMBER in payers
    rows = sqlite3.connect(settings.db_path).execute(
        "SELECT DISTINCT billed_to FROM execution_events WHERE input_tokens > 0").fetchall()
    assert (MEMBER,) in rows
    # 개인 키 없는 팀원 + 팀 공용 한도 초과 → 차단 안내
    engine.telemetry.record_event({"run_id": "r", "project_id": "cli_x", "agent_id": "router", "status": "passed",
                                   "provider": "claude", "model": "claude-sonnet-5-5", "input_tokens": 100000,
                                   "output_tokens": 1000, "billed_to": "team"})
    ev2 = ev.model_copy(update={"event_id": "e2", "actor": Actor(id="slack_U0NOKEY", name="x", role="lead")})
    res = await engine.handle_event(ev2)
    assert res.kind == "blocked" and "내 모델 설정" in res.message


async def test_idea_room_summary_uses_background_model(settings):
    settings.incubation_mode = True
    engine = make_engine(settings)
    engine.bb.get_project(CHAN)
    engine.bb.log_event(IncomingEvent(event_id="x1", project_id=CHAN, thread_id="t", source="slack",
                                      actor=Actor(id="slack_U1", name="김연구", role="hw"), message="실리콘 접착 강도 비교해보자"))
    with requester_scope(MEMBER):
        res = await engine.summarize_idea_room(CHAN, "t")
    assert res.kind == "info" and "요약" in res.message and res.next_actions
    last = engine.llm.calls[-1]
    assert last["model"] == settings.resolve_background()[1] and last["billed_to"] == "team"


# ------------------------------------------------------------------ API · 팀원 MCP
def _mcp(client, method, params=None, token=None, rid=1):
    headers = dict(MCP_HEADERS)
    if token:
        headers["X-User-Token"] = token
    r = client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})
    if r.status_code != 200:
        return r.status_code, r.text
    text = r.text
    if text.startswith("event:") or "data:" in text[:20]:
        text = next(ln[5:].strip() for ln in text.splitlines() if ln.startswith("data:"))
    return r.status_code, json.loads(text)


def _tool_json(body):
    res = body["result"]
    if res.get("structuredContent"):
        return res["structuredContent"].get("result", res["structuredContent"])
    return json.loads(res["content"][0]["text"])


def test_my_model_settings_tokens_and_member_mcp_commit(settings):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(MEMBER, slack_user_id="U0KIM", display_name="김연구", role="member")
    engine.bb.get_project("C0ACTIVE01", "GaN 발진회로")
    app = create_app(engine)
    with TestClient(app) as client:
        # Track A: 개인 키 등록 → 마스킹만 돌아옴 → 연결 테스트(모의) → 삭제
        r = client.put("/api/me/llm", json={"provider": "openai", "api_key": "sk-proj-VERYSECRET77aa"})
        assert r.status_code == 200 and r.json()["masked_key"] == "sk-...77aa"
        me = client.get("/api/me/llm").json()
        assert me["email"] == LEAD and "VERYSECRET" not in json.dumps(me)
        assert client.post("/api/me/llm/openai/test").json()["ok"]
        assert client.get("/api/me/llm").json()["credentials"][0]["last_test_ok"] is True
        assert client.put("/api/me/llm", json={"provider": "nope", "api_key": "x"}).status_code == 400
        # Track B: 토큰 발급 (원문은 한 번만) → 목록엔 힌트만
        issued = client.post("/api/me/mcp/tokens", json={"label": "Claude Code"}).json()
        token = issued["token"]
        assert token.startswith("ezt_") and any(sn["client"] == "codex" for sn in issued["snippets"])
        assert token in issued["snippets"][0]["snippet"]
        listed = client.get("/api/me/mcp").json()
        assert listed["tokens"][0]["token_hint"].startswith("ezt_") and token not in json.dumps(listed)
        # MCP: 토큰 없으면 401
        assert client.post("/mcp", headers=MCP_HEADERS, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).status_code == 401
        code, body = _mcp(client, "tools/list", token=token)
        assert code == 200, body
        names = {t["name"] for t in body["result"]["tools"]}
        assert {"commit_external_work", "rd_rag_search", "rd_list_projects", "rd_context_pack"} <= names
        code, body = _mcp(client, "tools/call", {"name": "rd_list_projects", "arguments": {}}, token=token, rid=2)
        assert any(p["project_id"] == "C0ACTIVE01" for p in _tool_json(body)["items"])
        code, body = _mcp(client, "tools/call", {"name": "commit_external_work", "arguments": {
            "project_id": "C0ACTIVE01", "stage": "research", "title": "GaN 발진 문헌 정리",
            "content_md": "- 13.56 MHz 에서 효율 90 % (DOI:10.1/xyz)\n- 방열 설계 필요", "client": "claude-code"}},
            token=token, rid=3)
        out = _tool_json(body)
        assert out["ok"] and out["artifact_type"] == "research"
        art = engine.bb.get_artifact(out["artifact_id"])
        assert art.author_model == "external:claude-code" and art.summary.key_findings[0].startswith("13.56")
        # 폐기한 토큰은 바로 막힌다
        client.delete(f"/api/me/mcp/tokens/{issued['token_id']}")
        assert _mcp(client, "tools/list", token=token)[0] == 401
        # 웹 폴백: 컨텍스트 복사 + 붙여넣기 커밋
        pack = client.get("/api/projects/C0ACTIVE01/context-pack").json()["markdown"]
        assert "GaN 발진 문헌 정리" in pack
        r = client.post("/api/projects/C0ACTIVE01/external-commit",
                        json={"stage": "hw", "title": "ChatGPT 회로 검토", "content_md": "1. 게이트 저항 10Ω"}).json()
        assert r["artifact_type"] == "hw"


def test_member_token_respects_private_projects(settings):
    engine = make_engine(settings)
    engine.ops.upsert_user(MEMBER, slack_user_id="U0KIM", display_name="김연구", role="member")
    engine.bb.get_project("C0SECRET01", "비공개")
    engine.ops.set_project_private("C0SECRET01", True)
    tok = create_app(engine).state.mcp_tokens.issue(MEMBER, "gemini")["token"]
    app = create_app(engine)
    with TestClient(app) as client:
        code, body = _mcp(client, "tools/call", {"name": "rd_list_projects", "arguments": {}}, token=tok)
        assert all(p["project_id"] != "C0SECRET01" for p in _tool_json(body)["items"])
        code, body = _mcp(client, "tools/call", {"name": "commit_external_work", "arguments": {
            "project_id": "C0SECRET01", "stage": "research", "title": "t", "content_md": "x"}}, token=tok, rid=2)
        assert body["result"].get("isError")


def test_drilldown_endpoints_and_promote_with_edits(settings):
    settings.incubation_mode = True
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(MEMBER, slack_user_id="U0KIM", display_name="김연구", role="member", discipline="hw")
    engine.ops.log_activity(slack_user_id="U0KIM", action_type="mention", summary="GaN 결과 공유", project_id=CHAN,
                            channel_name="#poc-gan", user_name="김연구")
    engine.credentials.upsert(MEMBER, "gemini", "AIzaSyMEMBERKEY0001")
    engine.bb.get_project(CHAN)
    engine.ax.save_brief(CHAN, {"title": "실리콘 접착 검토", "recommended_track": "material_me", "necessity": "n"})
    app = create_app(engine)
    with TestClient(app) as client:
        pulse = client.get("/api/team-pulse").json()
        kim = next(m for m in pulse["members"] if m["slack_user_id"] == "U0KIM")
        assert kim["status"] == "active" and len(kim["daily"]) == 7 and kim["daily"][-1] == 1
        assert kim["byok_providers"] == ["gemini"] and len(pulse["days"]) == 7
        detail = client.get(f"/api/team/members/{kim['key']}").json()
        assert detail["timeline"][0]["summary"] == "GaN 결과 공유" and "AIza" not in json.dumps(detail)
        tel = client.get("/api/agents/telemetry").json()
        assert [a["label"] for a in tel["agents"]][:4] == ["Lead Researcher", "HW / FW / ME", "Reviewer", "PPT Builder"]
        assert all(len(a["hours"]) == 24 for a in tel["agents"])
        assert client.get("/api/pending-actions").json() == []
        assert "by_payer" in client.get("/api/telemetry/costs").json()
        # 발의: 팀장이 고친 과제명 · 코드 반영
        r = client.post(f"/api/projects/{CHAN}/promote", json={
            "track_type": "material_me", "run_research": False, "project_code": "EZT-26-07",
            "brief_updates": {"title": "실리콘 접착 신뢰성 검증", "background": "기존 접착제 박리"}})
        assert r.json()["status"] == "started"
        _wait_until(lambda: engine.ax.project_meta(CHAN)["lifecycle_stage"] == "ACTIVE" and not engine.is_busy(CHAN))
        meta = engine.ax.project_meta(CHAN)
        assert meta["project_code"] == "EZT-26-07" and meta["brief"]["title"] == "실리콘 접착 신뢰성 검증"
        segs = client.get("/api/overview/segments").json()
        seg = next(x for x in segs if x["project_id"] == CHAN)
        assert len(seg["segments"]) >= 4 and 0 <= seg["progress_pct"] <= 100
        # 팀원 미리보기: 내 모델 설정은 팀원도 가능, 승인 대기 큐 approve 불가
        assert client.get("/api/me/llm", headers={"X-Dev-Role": "member"}).status_code == 200


def test_promote_draft_generates_brief(settings):
    settings.incubation_mode = True
    engine = make_engine(settings)
    engine.bb.get_project(CHAN)
    app = create_app(engine)
    with TestClient(app) as client:
        d = client.get(f"/api/projects/{CHAN}/promote-draft").json()
        assert not d["has_brief"] and d["suggested_code"].startswith("EZT-") and len(d["tracks"]) == 5
        d = client.post(f"/api/projects/{CHAN}/promote-draft").json()
        assert d["has_brief"] and d["brief"]["title"] and d["lifecycle_stage"] == "IDEA"
        assert client.post(f"/api/projects/{CHAN}/promote", json={"project_code": "bad code"}).status_code == 400


def test_new_idea_room_from_web(settings):
    engine = make_engine(settings)
    app = create_app(engine)
    with TestClient(app) as client:
        r = client.post("/api/ideas", json={"name": "실리콘 접착 아이디어", "note": "의료용 실리콘 접착제 후보 비교"}).json()
        assert r["lifecycle_stage"] == "IDEA"
        p = next(x for x in client.get("/api/projects").json() if x["project_id"] == r["project_id"])
        assert p["lifecycle_stage"] == "IDEA" and p["project_name"] == "실리콘 접착 아이디어"
        assert client.post("/api/ideas", json={"name": " "}).status_code == 400
        assert client.post("/api/ideas", json={"name": "x"}, headers={"X-Dev-Role": "member"}).status_code == 200  # 4.25.0: 팀원도 만든다

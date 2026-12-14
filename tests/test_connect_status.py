"""Connect 공급자 연결 상태 서버 뼈대(core/connect_status.py): 기능 플래그, 변환 계층, 정책, 개인정보, 권한."""
from __future__ import annotations

import importlib.util
import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core import connect_status as cs
from core.api_server import create_app

from .conftest import make_engine

ROOT = Path(__file__).resolve().parents[1]
TUNNEL = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7"}
LEAD = "lead@example.com"
KIM = "kim@example.com"
LEAD_H = {**TUNNEL, "Cf-Access-Authenticated-User-Email": LEAD}
KIM_H = {**TUNNEL, "Cf-Access-Authenticated-User-Email": KIM}

# worker/provider_status.py --json 이 실제로 내는 모양 (2026-12-14 Windows 실측 값을 합성 계정으로 바꿈)
CODEX_ROW = {"provider": "codex", "allowed": True, "installed": True, "version": "0.175.0",
             "install_source": "official_installer", "auth": {"state": "signed_in", "method": "subscription"},
             "plan": {"value": "free", "source": "official"},
             "limits": [{"window_minutes": 43200, "used_percent": 46, "resets_at": "2027-01-09T07:34:07+00:00",
                         "source": "official"}],
             "checked_at": "2026-12-13T16:10:00+00:00", "check_kind": "passive", "error_code": None, "message": None}
CLAUDE_ROW = {"provider": "claude", "allowed": True, "installed": True, "version": "2.1.341",
              "auth": {"state": "signed_in", "method": "subscription"}, "plan": {"value": None, "source": "unknown"},
              "limits": [], "checked_at": "2026-12-13T16:10:00+00:00", "error_code": None, "message": None}
AGY_ROW = {"provider": "antigravity", "installed": True, "version": "1.5.29", "auth": {"state": "unknown"},
           "message": "로그인 여부를 자동으로 확인할 수 없습니다. 문의: someone@example.com token=abcdefghijklmn"}


def report(*rows, schema="rdax.provider-status/0", device_id="desk-01"):
    return {"schema": schema, "device": {"id": device_id, "name": "DESKTOP-TEST", "os": "Windows 11"},
            "providers": list(rows)}


@pytest.fixture
def client(settings, monkeypatch):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(KIM, slack_user_id="UKIM", display_name="kim", role="member")
    monkeypatch.delenv("CONNECT_STATUS_ENABLED", raising=False)
    monkeypatch.delenv("CONNECT_ALLOWED_PROVIDERS", raising=False)
    with TestClient(create_app(engine)) as c:
        c.db_path = settings.db_path
        yield c


def _token(c: TestClient, headers: dict) -> dict:
    tok = c.post("/api/me/worker/token", json={"label": "pc"}, headers=headers).json()["token"]
    return {"Authorization": f"Bearer {tok}"}


def _tables(db: Path) -> set[str]:
    with sqlite3.connect(db) as conn:
        return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_flag_off_hides_routes_and_leaves_db_untouched(client):
    assert client.post("/api/connect/provider-status", json=report(CODEX_ROW)).status_code == 404
    assert client.get("/api/me/connect/providers", headers=KIM_H).status_code == 404
    assert client.get("/api/admin/connect/providers", headers=LEAD_H).status_code == 404
    assert "connect_provider_status" not in _tables(client.db_path)


def test_report_policy_privacy_and_views(client, monkeypatch):
    monkeypatch.setenv("CONNECT_STATUS_ENABLED", "true")
    auth = _token(client, KIM_H)
    assert client.post("/api/connect/provider-status", json=report(CODEX_ROW)).status_code == 401
    assert client.post("/api/connect/provider-status", json=report(CODEX_ROW),
                       headers={"Authorization": "Bearer nope"}).status_code == 401
    r = client.post("/api/connect/provider-status", json=report(CODEX_ROW, CLAUDE_ROW, AGY_ROW), headers=auth)
    assert r.status_code == 200, r.text
    got = {p["provider"]: p for p in r.json()["providers"]}
    # 기본 허용은 Codex 하나 (로드맵 1.2). Claude 는 PC 가 allowed=true 라고 보내도 서버 정책이 이긴다
    assert got["codex"]["usable"] is True and got["codex"]["allowed"] is True
    assert got["claude"]["allowed"] is False and got["claude"]["usable"] is False and got["claude"]["error_code"] == "not_allowed"
    assert "someone@example.com" not in r.text and "abcdefghijklmn" not in r.text

    mine = client.get("/api/me/connect/providers", headers=KIM_H).json()
    assert mine["allowed_providers"] == ["codex"] and mine["summary"]["usable"] == 1
    codex = next(i for i in mine["items"] if i["provider"] == "codex")
    assert codex["plan_value"] == "free" and codex["limits"][0]["used_percent"] == 46
    assert codex["device"]["id"] == "desk-01" and codex["last_success_at"] is None

    assert client.get("/api/admin/connect/providers", headers=KIM_H).status_code == 403
    admin = client.get("/api/admin/connect/providers", headers=LEAD_H).json()
    row = next(i for i in admin["items"] if i["provider"] == "codex")
    assert row["user_email"] == KIM and row["plan_source"] == "official" and row["usable"] is True
    assert "plan_value" not in row and "limits" not in row  # 계약안 5장: 관리자에게 기본 비공개

    # 정책 변경은 조회 시점에 바로 반영
    monkeypatch.setenv("CONNECT_ALLOWED_PROVIDERS", "codex,claude")
    mine = client.get("/api/me/connect/providers", headers=KIM_H).json()
    claude = next(i for i in mine["items"] if i["provider"] == "claude")
    assert claude["allowed"] is True and claude["usable"] is True and claude["error_code"] is None


def test_unknown_schema_and_bad_payloads_are_400(client, monkeypatch):
    monkeypatch.setenv("CONNECT_STATUS_ENABLED", "1")
    auth = _token(client, KIM_H)
    r = client.post("/api/connect/provider-status", json=report(CODEX_ROW, schema="connect/9"), headers=auth)
    assert r.status_code == 400 and "rdax.provider-status/0" in r.json()["detail"]
    assert client.post("/api/connect/provider-status", json=report({"provider": "x"}), headers=auth).status_code == 400
    assert client.post("/api/connect/provider-status", json=report(CODEX_ROW, device_id="../x"), headers=auth).status_code == 400
    assert client.post("/api/connect/provider-status", json=report(), headers=auth).status_code == 400


def test_register_adapter_is_the_only_change_needed_for_a_new_protocol(tmp_path, monkeypatch):
    def adapt(body):  # 예: Connect 가 공급자별 dict 로 보내는 가상의 형식
        return {"id": body["machine"]}, [{"provider": k, **v} for k, v in body["status"].items()]

    monkeypatch.setitem(cs.PROTOCOL_ADAPTERS, "connect.example/1", adapt)
    device, items = cs.parse_report({"schema": "connect.example/1", "machine": "pc-7",
                                     "status": {"codex": {"installed": True, "auth": {"state": "signed_out"},
                                                          "error_code": "signed_out", "checked_at": 1799480047}}})
    assert device["id"] == "pc-7" and items[0]["auth_state"] == "signed_out"
    assert items[0]["checked_at"] == "2027-01-09T07:34:07+00:00"
    view = cs.apply_policy(items[0], {"codex"})
    assert view["usable"] is False and "로그인" in view["message"]

    store = cs.ConnectStatusStore(tmp_path / "x.db")
    store.save(KIM, device, items)
    store.record_success(KIM, "codex", device_id="pc-7", at="2026-12-14T00:00:00+00:00")
    row = store.rows(KIM)[0]
    assert cs.view(row, {"codex"}, admin=True)["last_success_at"] == "2026-12-14T00:00:00+00:00"
    store.close()


def test_worker_report_matches_server_adapter(tmp_path):
    spec = importlib.util.spec_from_file_location("rdax_provider_status_r", ROOT / "worker" / "provider_status.py")
    ps = importlib.util.module_from_spec(spec)
    sys.modules["rdax_provider_status_r"] = ps
    spec.loader.exec_module(ps)
    rows = ps.check_all(which=lambda _name: None)
    device, items = cs.parse_report(ps.build_report(rows, device_id="pc-1"))
    assert device["id"] == "pc-1" and [i["provider"] for i in items] == list(cs.PROVIDERS)
    assert all(i["error_code"] == "not_installed" for i in items)


def test_windows_report_adapter():
    device, items = cs.parse_report({"schema": "rdax.windows/0.5", "device": {"id": "lab"},
                                     "provider": "codex", "status": "authenticated",
                                     "token": "untrusted", "allowed": True, "email": "hidden@example.test"})
    assert device["id"] == "lab" and items[0]["auth_state"] == "signed_in"
    assert not cs.apply_policy(items[0], set())["usable"]
    assert "untrusted" not in str(items) and "hidden@" not in str(items)
    with pytest.raises(cs.ProtocolError):
        cs.parse_report({"schema": "rdax.windows/0.5", "device": {"id": "lab"},
                         "provider": "agy", "status": "authenticated"})

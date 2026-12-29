"""Platform 1.7.0: 라이브 오피스 개인 화면 설정 · 연간 간트 · 모바일 현장 사진 · 모바일 PC 연결 보호."""
from __future__ import annotations

import base64
import struct
import zlib
from datetime import date
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from core.annual_plan import build_annual
from core.api_server import create_app
from core.ui_prefs import clean_prefs

from .conftest import make_engine

ROOT = Path(__file__).resolve().parents[1]
TUNNEL = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7"}
LEAD = "lead@example.com"
KIM = "kim@example.com"
LEAD_H = {**TUNNEL, "Cf-Access-Authenticated-User-Email": LEAD}
KIM_H = {**TUNNEL, "Cf-Access-Authenticated-User-Email": KIM}


def png(w: int = 64, h: int = 64) -> str:
    """합성 단색 PNG data URL."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\x01\x02\x03" * w for _ in range(h))
    body = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    return "data:image/png;base64," + base64.b64encode(body).decode()


@pytest.fixture
def client(settings):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(KIM, slack_user_id="UKIM", display_name="kim", role="member")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


# ------------------------------------------------------------------ 개인 화면 설정 (캐릭터 꾸미기)
def test_ui_prefs_saved_per_email_and_isolated(client):
    r = client.get("/api/me/ui-prefs", headers=KIM_H)
    assert r.status_code == 200
    assert r.json()["preset"] == "minimal" and r.json()["agents"] == {} and r.json()["office_collapsed"] is False
    body = {"preset": "pixel", "office_collapsed": True,
            "agents": {"researcher": {"color": "#60a5fa", "accessory": "glasses", "nickname": "<b>리서치</b>왕", "avatar": png()},
                       "unknown_agent": {"color": "#FFFFFF"}}}
    r = client.put("/api/me/ui-prefs", json=body, headers=KIM_H)
    assert r.status_code == 200, r.text
    saved = client.get("/api/me/ui-prefs", headers=KIM_H).json()
    assert saved["preset"] == "pixel" and saved["office_collapsed"] is True
    assert set(saved["agents"]) == {"researcher"}  # 모르는 에이전트 키는 버린다
    look = saved["agents"]["researcher"]
    assert look["color"] == "#60A5FA" and look["accessory"] == "glasses" and look["avatar"].startswith("data:image/png")
    assert "<" not in look["nickname"] and ">" not in look["nickname"]
    # 다른 팀원(팀장) 화면에는 영향 없음
    assert client.get("/api/me/ui-prefs", headers=LEAD_H).json()["preset"] == "minimal"


def test_full_body_character_round_trip(client):
    image = BytesIO()
    Image.new("RGBA", (128, 160), (0, 120, 135, 80)).save(image, format="WEBP")
    artwork = "data:image/webp;base64," + base64.b64encode(image.getvalue()).decode("ascii")
    body = {"agents": {"hw_eng": {"bodyImage": artwork, "avatar": png(), "classic": False}}}
    response = client.put("/api/me/ui-prefs", json=body, headers=KIM_H)
    assert response.status_code == 200, response.text
    look = client.get("/api/me/ui-prefs", headers=KIM_H).json()["agents"]["hw_eng"]
    assert look["bodyImage"].startswith("data:image/webp;base64,")
    assert look["avatar"] == png() and look["classic"] is False
    assert "hw_eng" not in client.get("/api/me/ui-prefs", headers=LEAD_H).json()["agents"]
    body["agents"]["hw_eng"]["bodyImage"] = look["bodyImage"]
    saved_again = client.put("/api/me/ui-prefs", json=body, headers=KIM_H)
    assert saved_again.json()["agents"]["hw_eng"]["bodyImage"] == look["bodyImage"]
    body["agents"]["hw_eng"]["bodyImage"] = png()
    assert client.put("/api/me/ui-prefs", json=body, headers=KIM_H).status_code == 400


@pytest.mark.parametrize("agents", [
    {"hw_eng": {"color": "red"}},
    {"hw_eng": {"accessory": "sword"}},
    {"hw_eng": {"avatar": "data:image/svg+xml;base64," + base64.b64encode(b"<svg onload='x'/>").decode()}},
    {"hw_eng": {"avatar": png(128, 128)}},
    {"hw_eng": {"avatar": "data:image/png;base64,AAAA"}},
])
def test_ui_prefs_rejects_bad_values(client, agents):
    r = client.put("/api/me/ui-prefs", json={"preset": "minimal", "agents": agents}, headers=KIM_H)
    assert r.status_code == 400


def test_ui_prefs_rejects_unknown_preset_and_needs_login(client):
    assert client.put("/api/me/ui-prefs", json={"preset": "neon"}, headers=KIM_H).status_code == 400
    assert client.get("/api/me/ui-prefs", headers=TUNNEL).status_code in (401, 403)


def test_clean_prefs_trims_nickname():
    out = clean_prefs({"preset": "mascot", "agents": {"reviewer": {"nickname": "  가나다라마바사아자차카타파하  "}}})
    assert out["agents"]["reviewer"]["nickname"] == "가나다라마바사아자차카타"


# ------------------------------------------------------------------ 연간 간트
def test_build_annual_spans_status_and_summary():
    today = date(2026, 12, 14)
    projects = [
        {"project_id": "a", "project_name": "RF 리프팅", "lifecycle_stage": "ACTIVE", "target_demo_weeks": 20},
        {"project_id": "b", "project_name": "온열 패드", "lifecycle_stage": "ACTIVE", "target_demo_weeks": None},
        {"project_id": "c", "project_name": "끝난 과제", "lifecycle_stage": "ARCHIVED"},
        {"project_id": "i", "project_name": "아이디어", "lifecycle_stage": "IDEA"},
        {"project_id": "old", "project_name": "작년 과제", "lifecycle_stage": "ACTIVE"},
    ]
    first = {"a": "2026-03-02", "b": "2026-10-01", "c": "2026-01-05", "i": "2026-05-01", "old": "2024-01-01"}
    ms = [{"id": "m1", "item_type": "milestone", "project_id": "a", "title": "1차 목업", "due_date": "2026-06-30", "status": "open"},
          {"id": "m2", "item_type": "milestone", "project_id": "c", "title": "최종", "due_date": "2026-04-30", "status": "done"},
          {"id": "x", "item_type": "meeting", "project_id": "a", "title": "회의", "due_date": "2027-02-01", "status": "open"}]
    bns = [{"id": "b1", "project_id": "b", "title": "부품 입고 지연", "reported_date": "2026-11-20", "status": "open",
            "alert": "red", "span_end": "2026-12-20"}]
    out = build_annual(2026, projects, first, ms, bns, today=today)
    rows = {r["project_id"]: r for r in out["rows"]}
    assert set(rows) == {"a", "b", "c"}  # 아이디어방 · 연도 밖 과제 제외
    assert rows["a"]["start"] == "2026-03-02" and rows["a"]["end"] == "2026-07-20"  # 20주 > 마지막 마일스톤
    assert rows["a"]["estimated"] is False and [m["title"] for m in rows["a"]["milestones"]] == ["1차 목업"]
    assert rows["b"]["estimated"] is True and rows["b"]["status"] == "delayed"
    assert rows["b"]["bottlenecks"][0]["end"] == "2026-12-20" and rows["b"]["bottlenecks"][0]["open"]
    assert rows["c"]["status"] == "done"
    assert out["summary"] == {"total": 3, "active": 1, "done": 1, "delayed": 1}
    assert build_annual(2025, projects, first, ms, bns, today=today)["rows"] == []


def test_annual_endpoint(client):
    eng = client.engine
    eng.bb.get_project("proj_annual", "합성 과제")
    eng.ops.upsert_item(item_type="milestone", title="합성 마일스톤", project_id="proj_annual", due_date="2026-09-01")
    r = client.get("/api/calendar/annual?year=2026&include_test=true", headers=LEAD_H)
    assert r.status_code == 200, r.text
    row = next(x for x in r.json()["rows"] if x["project_id"] == "proj_annual")
    assert row["milestones"][0]["date"] == "2026-09-01"
    assert client.get("/api/calendar/annual?year=1900", headers=LEAD_H).status_code == 400


# ------------------------------------------------------------------ 모바일 현장 사진
def test_photo_upload_saves_to_project_inputs(client):
    eng = client.engine
    eng.bb.get_project("proj_photo", "사진 과제")
    jpeg = b"\xff\xd8\xff\xe0" + b"\x00" * 64 + b"\xff\xd9"
    data = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()
    r = client.post("/api/projects/proj_photo/photos", json={"name": "scope.jpg", "data_url": data, "caption": "합성 파형",
                                                             "post_to_slack": False}, headers=LEAD_H)
    assert r.status_code == 200, r.text
    stored = r.json()["stored_name"]
    assert (eng.bb.inputs_dir("proj_photo") / stored).read_bytes() == jpeg
    assert eng.ops.original_name(stored) == "scope.jpg"


@pytest.mark.parametrize("data_url", [
    "data:image/svg+xml;base64," + base64.b64encode(b"<svg/>").decode(),
    "data:image/jpeg;base64," + base64.b64encode(b"not a jpeg").decode(),
    "data:text/html;base64,PGgxPg==",
])
def test_photo_upload_rejects_non_photos(client, data_url):
    client.engine.bb.get_project("proj_photo2", "사진 과제")
    r = client.post("/api/projects/proj_photo2/photos", json={"data_url": data_url, "post_to_slack": False}, headers=LEAD_H)
    assert r.status_code == 400


# ------------------------------------------------------------------ 모바일 PC 연결 보호
def test_dashboard_never_claims_or_unpairs_from_mobile_code():
    src = ROOT / "dashboard" / "src"
    files = {p: p.read_text(encoding="utf-8") for p in src.rglob("*.ts*")}
    # 웹 대시보드는 PC 등록(claim) API 를 부르지 않는다 — Connect 앱만 부른다
    assert not [p for p, t in files.items() if "/api/worker/connect/claim" in t]
    quick = files[src / "components" / "AiQuickSheet.tsx"]
    for call in ("forgetDevice", "pairDevice", "routeConnect", "cancelPair"):
        assert call not in quick
    page = files[src / "pages" / "MyAiConnectionPage.tsx"]
    assert "{!mobile && <button className=\"btn-danger ml-auto\"" in page and "disabled={mobile || busy" in page

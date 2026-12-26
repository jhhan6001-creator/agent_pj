"""Platform 1.11.0: 과제 이름 한글 표시 · 이름 고치기 · 아이디어방 자유의견(개인 AI만) · 제안서 초안 · 정식 발의 인계."""
from __future__ import annotations

import base64
import time
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.db_utils import connect
from core.idea_room import build_digest_prompt, build_draft_prompt, decode_upload, extract_text, idea_markdown
from core.project_names import display_name, looks_like_id
from core.versions import CONNECT

from .conftest import make_engine

ROOT = Path(__file__).resolve().parents[1]
TUNNEL = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7"}
LEAD = "lead@example.com"
KIM = "kim@example.com"
LEAD_H = {**TUNNEL, "Cf-Access-Authenticated-User-Email": LEAD}
KIM_H = {**TUNNEL, "Cf-Access-Authenticated-User-Email": KIM}


def data_url(raw: bytes, mime: str = "application/octet-stream") -> str:
    return f"data:{mime};base64," + base64.b64encode(raw).decode()


@pytest.fixture
def client(settings):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(KIM, slack_user_id="UKIM", display_name="김연구", role="member")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        c.settings = settings
        yield c


def give_pc(client, email: str) -> list[str]:
    """합성 Connect PC 하나를 그 팀원의 개인 구독 PC로 지정하고, 가짜 개인 AI 를 끼운다. 받은 프롬프트를 돌려준다."""
    now = int(time.time())
    with closing(connect(client.settings.db_path)) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO connect_devices VALUES (?,?,?,?,?,?,?)",
                     (f"dev-{email}", email, f"hash-{email}", "LAB-PC", CONNECT, now + 86400, now))
        conn.execute("INSERT OR REPLACE INTO connect_route VALUES (?,?)", (email, f"dev-{email}"))
    seen: list[str] = []

    async def fake(who, prompt):
        seen.append(prompt)
        return ("- **핵심 의견**: 합성 정리" if "정리 도우미" in prompt else "# 합성 제안서\n## 한 줄 요약\n테스트"), "codex"

    client.engine.llm.connect_run = fake
    return seen


def wait(client, pid, headers, pred, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        room = client.get(f"/api/projects/{pid}/idea", headers=headers).json()
        if pred(room):
            return room
        time.sleep(0.05)
    raise AssertionError(room)


# ------------------------------------------------------------------ 과제 이름
def test_display_name_never_shows_raw_ids():
    assert looks_like_id("C08ABCDEF12") and looks_like_id("C08ABCDEF12:1734567890.1234") and looks_like_id("web_1734567890")
    assert not looks_like_id("고주파 리프팅 PoC")
    assert display_name("C08ABCDEF12", "C08ABCDEF12", {}, {}) == "제목 미정 과제"
    assert display_name("C08ABCDEF12:1.2", "C08ABCDEF12:1.2", {"lifecycle_stage": "IDEA"}, {}) == "제목 미정 아이디어"
    assert display_name("C08ABCDEF12", "C08ABCDEF12", {}, {"C08ABCDEF12": "rf-lifting"}) == "#rf-lifting"
    assert display_name("C08ABCDEF12", "C08ABCDEF12", {"brief_title": "고주파 리프팅 PoC"}, {}) == "고주파 리프팅 PoC"
    assert display_name("p1", "LED 마스크 개선", {}, {}) == "LED 마스크 개선"


def test_project_list_and_brief_use_readable_name_and_rename(client):
    eng = client.engine
    eng.bb.get_project("C08ABCDEF12", "C08ABCDEF12")
    names = {p["project_id"]: p["project_name"] for p in client.get("/api/projects", headers=LEAD_H).json()}
    assert names["C08ABCDEF12"] == "제목 미정 과제"
    r = client.put("/api/projects/C08ABCDEF12/name", json={"name": "C0ZZZZZZZ9"}, headers=LEAD_H)
    assert r.status_code == 400  # ID 모양 이름은 거절
    r = client.put("/api/projects/C08ABCDEF12/name", json={"name": "  고주파   리프팅 PoC "}, headers=LEAD_H)
    assert r.status_code == 200, r.text
    assert client.get("/api/projects/C08ABCDEF12/brief", headers=LEAD_H).json()["project_name"] == "고주파 리프팅 PoC"
    names = {p["project_id"]: p["project_name"] for p in client.get("/api/projects", headers=LEAD_H).json()}
    assert names["C08ABCDEF12"] == "고주파 리프팅 PoC"


# ------------------------------------------------------------------ 아이디어방 자유의견 · 개인 AI
def test_upload_checks_type_signature_and_extracts_text(tmp_path):
    name, raw = decode_upload("측정.txt", data_url("피크 전압 48V".encode()))
    assert name == "측정.txt" and raw
    for bad in [("x.exe", data_url(b"MZ")), ("a.pdf", data_url(b"not pdf")), ("a.png", "nodata")]:
        with pytest.raises(Exception):
            decode_upload(*bad)
    p = tmp_path / "memo.md"
    p.write_text("# 합성 메모\n주파수 1MHz", encoding="utf-8")
    assert "1MHz" in extract_text(p)


def test_prompts_carry_files_and_mark_images():
    files = [{"name": "파형.png", "stored": "a_파형.png", "kind": "image"}, {"name": "스펙.pdf", "stored": "b_스펙.pdf", "kind": "doc"}]
    p = build_digest_prompt("과제", "김연구", "의견 본문", files, {"b_스펙.pdf": "출력 5W"})
    assert "의견 본문" in p and "출력 5W" in p and "그림을 직접 볼 수 없으니" in p
    d = build_draft_prompt("과제", "개요", [{"author_name": "김", "digest": "정리 A", "files": files}], "이전 초안")
    assert "정리 A" in d and "이전 초안" in d and "<team_opinions>" in d
    md = idea_markdown("과제", [{"author_name": "김", "digest": "정리 A", "files": []}],
                       {"content_md": "# 초안", "provider": "codex", "author_name": "김", "version": 2})
    assert "최신 제안서 초안 v2" in md and "GPT" in md and "정리 A" in md


def test_note_without_pc_is_saved_but_not_sent_to_team_api(client):
    eng = client.engine
    eng.bb.get_project("idea_x1", "아이디어 합성")
    called = []

    async def never(*a):
        called.append(a)
        return None
    eng.llm.connect_run = never
    r = client.post("/api/projects/idea_x1/idea/notes", json={"text": "LED 파장 바꿔 보자",
                    "files": [{"name": "메모.txt", "data_url": data_url("630nm 대신 850nm".encode())}]}, headers=KIM_H)
    assert r.status_code == 200, r.text
    assert r.json()["digesting"] is False
    room = client.get("/api/projects/idea_x1/idea", headers=KIM_H).json()
    note = room["notes"][0]
    assert note["status"] == "waiting" and note["mine"] and note["files"][0]["kind"] == "doc"
    assert room["my_llm"]["ready"] is False and room["my_llm"]["reason"] == "no_pc"
    assert not called  # 개인 PC가 없으면 어떤 AI도 부르지 않는다
    assert client.post("/api/projects/idea_x1/idea/drafts", headers=KIM_H).status_code == 409
    f = note["files"][0]
    assert client.get(f["url"], headers=KIM_H).content == "630nm 대신 850nm".encode()
    assert client.get("/api/projects/idea_x1/idea/files/..%2F..%2Fsecret", headers=KIM_H).status_code == 404


def test_note_digest_and_draft_run_on_members_own_pc(client):
    eng = client.engine
    eng.bb.get_project("idea_x2", "아이디어 합성")
    prompts = give_pc(client, KIM)
    r = client.post("/api/projects/idea_x2/idea/notes", json={"text": "출력 5W로 낮추자",
                    "files": [{"name": "조건.csv", "data_url": data_url("항목,값\n출력,5W".encode())}]}, headers=KIM_H)
    assert r.json()["digesting"] is True
    room = wait(client, "idea_x2", KIM_H, lambda x: x["notes"][0]["status"] == "done")
    assert room["notes"][0]["digest"].startswith("- **핵심 의견**") and room["notes"][0]["provider"] == "codex"
    assert "출력,5W" in prompts[0] and "출력 5W로 낮추자" in prompts[0]
    # 다른 팀원(팀장)은 김연구의 의견을 자기 AI로 다시 정리할 수 없다 — 올린 사람 구독만
    assert client.post(f"/api/projects/idea_x2/idea/notes/{room['notes'][0]['id']}/digest", headers=LEAD_H).status_code == 403
    assert client.post("/api/projects/idea_x2/idea/drafts", headers=KIM_H).status_code == 200
    room = wait(client, "idea_x2", KIM_H, lambda x: x["drafts"] and x["drafts"][0]["status"] == "done")
    d = room["drafts"][0]
    assert d["version"] == 1 and d["content_md"].startswith("# 합성 제안서") and d["note_count"] == 1
    assert "합성 정리" in prompts[-1]
    # 정식 발의 뒤 에이전트가 읽는 기억에 들어간다
    mem = (eng.memory.idea_room_path("idea_x2")).read_text(encoding="utf-8")
    assert "# 합성 제안서" in mem and "합성 정리" in mem
    xml, _ = eng.memory.build_context_block("idea_x2")
    assert "합성 제안서" in xml


def test_only_author_or_lead_deletes(client):
    eng = client.engine
    eng.bb.get_project("idea_x3", "아이디어 합성")
    eng.llm.connect_run = None
    nid = client.post("/api/projects/idea_x3/idea/notes", json={"text": "합성 의견"}, headers=LEAD_H).json()["id"]
    assert client.delete(f"/api/projects/idea_x3/idea/notes/{nid}", headers=KIM_H).status_code == 403
    assert client.delete(f"/api/projects/idea_x3/idea/notes/{nid}", headers=LEAD_H).status_code == 200


def test_dashboard_drops_external_chat_buttons_and_adds_ai_indicator():
    src = ROOT / "dashboard" / "src"
    bar = (src / "components" / "ExternalWorkBar.tsx").read_text(encoding="utf-8")
    assert "이어가기" not in bar and "chatgpt.com" not in bar and "claude.ai/new" not in bar
    ws = (src / "pages" / "ProjectWorkspace.tsx").read_text(encoding="utf-8")
    assert "IdeaRoomPanel" in ws and "AiWorking" in ws
    shell = (src / "layouts" / "AppShell.tsx").read_text(encoding="utf-8")
    assert "일정 및 달력" in shell and "병목 달력" not in shell
    research = (src / "pages" / "ResearchDbPage.tsx").read_text(encoding="utf-8")
    grades = (src / "lib" / "evidence.ts").read_text(encoding="utf-8")  # 4.30.0: 등급 이름은 근거 눈금 한 곳에만 적는다
    assert "\"Grade " not in research + grades and '"A등급"' in grades and 'from "../lib/evidence"' in research
    # 4.30.0 (ADR 050): 문서 맨 위에 그리는 일은 모든 창이 함께 쓰는 SheetDialog 가 맡는다 (사무실 그림에 가리지 않게)
    cc = (src / "components" / "CharacterCustomizer.tsx").read_text(encoding="utf-8")
    frame = (src / "components" / "SheetDialog.tsx").read_text(encoding="utf-8")
    assert "<SheetDialog" in cc and "createPortal(" in frame and "document.body" in frame


def test_revision_uses_team_history_and_rejects_stale_edit(client):
    pid = "idea_revise"
    client.engine.bb.get_project(pid, "의견을 반영한 제안서")
    prompts = give_pc(client, KIM)
    url = f"/api/projects/{pid}/idea"
    first = client.post(url + "/notes", headers=LEAD_H, json={"text": "발열 검증"}).json()["id"]
    assert client.post(url + "/drafts", headers=KIM_H).is_success
    room = wait(client, pid, LEAD_H, lambda x: x["drafts"][0]["status"] == "done")
    parent = room["drafts"][0]["id"]
    assert room["notes"][0]["id"] == first
    client.post(url + "/notes", headers=LEAD_H, json={"text": "온도 센서 추가"})
    revision = {"base_id": parent, "feedback": "시험 조건을 구체화해 줘"}
    assert client.post(url + "/drafts", headers=KIM_H, json=revision).is_success
    room = wait(client, pid, LEAD_H, lambda x: x["drafts"][0]["status"] == "done")
    assert [d["version"] for d in room["drafts"]] == [2, 1]
    assert room["drafts"][0]["feedback"] == revision["feedback"]
    assert room["drafts"][0]["note_ids"] == [n["id"] for n in room["notes"]]
    assert all(phrase in prompts[-1] for phrase in ("발열 검증", "온도 센서 추가", "합성 제안서", revision["feedback"]))
    assert client.post(url + "/drafts", headers=KIM_H, json=revision).status_code == 409


def test_long_discussion_includes_newest_opinion():
    notes = [{"id": n, "body": f"본문{n} " + "가" * 4000, "digest": f"정리{n} " + "나" * 2000} for n in range(80)]
    prompt = build_draft_prompt("제목", "개요" * 3000, notes, "이전 초안" * 1600, "최신 요청")
    assert len(prompt) <= 30000
    assert all(f"본문{n} " in prompt and f"정리{n} " in prompt for n in range(80))
    assert "최신 요청" in prompt and "이전 초안" in prompt


def test_large_team_history_is_batched_on_same_subscription(client):
    pid = "idea_batches"
    client.engine.bb.get_project(pid, "여러 의견")
    prompts = give_pc(client, KIM)
    store = client.app.state.idea_store
    for i in range(300):
        store.add_note(pid, KIM, "김연구", f"의견-{i} " + "가" * 300, [])
    assert client.post(f"/api/projects/{pid}/idea/drafts", headers=KIM_H).is_success
    room = wait(client, pid, LEAD_H, lambda x: x["drafts"][0]["status"] == "done")
    assert room["drafts"][0]["note_count"] == 300
    assert len(prompts) == 9
    assert "의견-299 " in prompts[-2] and "팀 의견 묶음" in prompts[-1]
    assert all(len(p) <= 30000 for p in prompts)

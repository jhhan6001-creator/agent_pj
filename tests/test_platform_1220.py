"""Platform 1.22.0 · 업무 시나리오 재검토안 2차 묶음 완료 조건 검사.

- 월요일: 열지 못한 첨부를 AI가 반영했다고 표시하지 않음, 첨부 정리 후 '초안 이후 자료 N건 추가 분석'
- 수요일: 전송 시도 번호로 통신 재시도 1건 처리 (파일 · 활동 각 1건), 다른 과제 첨부 허용, 활동 출처 유지
- 목요일 오후: 같은 완료 요청 2회 → 1회 처리, 지난 요약의 작성 시각 · 이후 변경 표시
- 금요일 오전: 대상 장 없음 · 참조 자료 누락 → AI 호출 전 중단 + 메모 보존, 장 번호 변경 시 무관한 장 미적용
실제 Slack · 메일 · 개인 AI에는 접속하지 않는다 (MockLLM · 가짜 Connect).
"""
from __future__ import annotations

import base64
import io
import json
import time
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.db_utils import connect
from core.engine import PptTargetMismatch, changed_slide_numbers, check_ppt_target, load_deck
from core.idea_room import attachment_status, build_draft_prompt, unread_files
from core.schemas import Actor, IncomingEvent
from core.urgent_tasks import urgent_task_blocks
from core.versions import CONNECT

from .conftest import make_engine

TUNNEL = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7"}
LEAD = "lead@example.com"
KIM = "kim@example.com"
LEAD_H = {**TUNNEL, "Cf-Access-Authenticated-User-Email": LEAD}
KIM_H = {**TUNNEL, "Cf-Access-Authenticated-User-Email": KIM}
MOBILE_UA = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Mobile/15E148"}


def data_url(raw: bytes, mime: str = "application/octet-stream") -> str:
    return f"data:{mime};base64," + base64.b64encode(raw).decode()


def jpeg_bytes(color: tuple[int, int, int] = (200, 30, 30)) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (16, 16), color).save(buf, "JPEG")
    return buf.getvalue()


@pytest.fixture
def client(settings):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(KIM, slack_user_id="UKIM", display_name="김연구", role="member")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        c.settings = settings
        yield c


def give_pc(client, email: str, prompts: list[str]) -> None:
    now = int(time.time())
    with closing(connect(client.settings.db_path)) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO connect_devices VALUES (?,?,?,?,?,?,?)",
                     (f"dev-{email}", email, f"hash-{email}", "LAB-PC", CONNECT, now + 86400, now))
        conn.execute("INSERT OR REPLACE INTO connect_route VALUES (?,?)", (email, f"dev-{email}"))

    async def fake(who, prompt):
        prompts.append(prompt)
        return ("- **핵심 의견**: 합성 정리 39.7°C" if "정리 도우미" in prompt else "# 합성 제안서\n## 한 줄 요약\n테스트"), "codex"

    client.engine.llm.connect_run = fake


def wait(client, pid, headers, pred, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        room = client.get(f"/api/projects/{pid}/idea", headers=headers).json()
        if pred(room):
            return room
        time.sleep(0.05)
    raise AssertionError("시간 초과")


# ------------------------------------------------------------------ 월요일
def test_unread_attachment_flagged_excluded_and_later_analysis_reported(client):
    eng = client.engine
    pid = "idea_mon"
    eng.bb.get_project(pid, "아이디어 합성")
    prompts: list[str] = []
    # 김연구는 개인 PC 미연결 → 의견 · CSV 는 저장되지만 정리 대기
    with closing(connect(client.settings.db_path)) as conn, conn:
        conn.execute("DELETE FROM connect_route WHERE email=?", (KIM,))
    give_pc(client, LEAD, prompts)
    r = client.post(f"/api/projects/{pid}/idea/notes", json={"text": "시험 결과 참고",
                    "files": [{"name": "시험결과.csv", "data_url": data_url("항목,값\n최고온도,39.7".encode())}]}, headers=KIM_H)
    assert r.status_code == 200 and r.json()["digesting"] is False
    room = client.get(f"/api/projects/{pid}/idea", headers=LEAD_H).json()
    att = room["attachments"]
    assert att["notes"] == 1 and att["files"] == 1 and len(att["unread"]) == 1
    assert att["unread"][0]["note_id"] == room["notes"][0]["id"] and att["unread"][0]["reason"] == "정리 전"

    # 팀장이 초안 요청 → 파일명은 '내용 미확인·반영 금지'로만 전달, 측정값 없음, 제외 사실 기록
    assert client.post(f"/api/projects/{pid}/idea/drafts", headers=LEAD_H).status_code == 200
    room = wait(client, pid, LEAD_H, lambda x: x["drafts"] and x["drafts"][0]["status"] == "done")
    draft_prompt = prompts[-1]
    assert "시험결과.csv (내용 미확인·반영 금지)" in draft_prompt and "39.7" not in draft_prompt
    assert "내용을 반영했다고 쓰지 말고" in draft_prompt
    d = room["drafts"][0]
    assert [x["name"] for x in d["excluded_files"]] == ["시험결과.csv"] and d["analyzed_after"] == 0

    # 팀장이 김연구의 구독으로 대신 정리할 수 없다
    nid = room["notes"][0]["id"]
    assert client.post(f"/api/projects/{pid}/idea/notes/{nid}/digest", headers=LEAD_H).status_code == 403

    # 김연구가 나중에 자기 PC로 정리 → 의견 수는 그대로, 초안 이후 자료 1건 추가 분석
    time.sleep(1.1)  # digested_at 이 초안 시각보다 뒤가 되도록 (초 단위 기록)
    give_pc(client, KIM, prompts)
    assert client.post(f"/api/projects/{pid}/idea/notes/{nid}/digest", headers=KIM_H).status_code == 200
    room = wait(client, pid, LEAD_H, lambda x: x["notes"][0]["status"] == "done")
    assert len(room["notes"]) == 1
    assert room["attachments"]["unread"] == []
    assert room["drafts"][0]["analyzed_after"] == 1
    assert room["notes"][0]["files"][0]["read"] is True


def test_unreadable_doc_in_digested_note_still_flagged():
    note = {"id": 3, "status": "done", "files": [
        {"name": "a.hwp", "stored": "x_a.hwp", "kind": "doc", "read": False},
        {"name": "b.csv", "stored": "x_b.csv", "kind": "doc", "read": True},
        {"name": "c.png", "stored": "x_c.png", "kind": "image"},
        {"name": "old.csv", "stored": "x_old.csv", "kind": "doc"},  # 1.22 이전 정리분은 읽은 것으로 본다
    ]}
    assert [f["name"] for f in unread_files(note)] == ["a.hwp"]
    st = attachment_status([note])
    assert st["files"] == 3 and st["unread"][0]["reason"] == "글자 추출 불가"
    prompt = build_draft_prompt("과제", "", [{**note, "author_name": "김", "body": "의견", "created_at": "2026-12-16"}], "")
    assert "a.hwp (내용 미확인·반영 금지)" in prompt and "b.csv (내용" not in prompt


# ------------------------------------------------------------------ 수요일
def test_photo_retry_with_same_attempt_is_one_file_one_activity(client):
    eng = client.engine
    pid, pid2 = "p_wed", "p_wed2"
    eng.bb.get_project(pid, "현장 과제")
    eng.bb.get_project(pid2, "다른 과제")
    body = {"name": "wave.jpg", "data_url": data_url(jpeg_bytes(), "image/jpeg"), "caption": "파형",
            "post_to_slack": False, "client_request_id": "try-001"}
    h = {**LEAD_H, **MOBILE_UA}
    r1 = client.post(f"/api/projects/{pid}/photos", json=body, headers=h)
    r2 = client.post(f"/api/projects/{pid}/photos", json=body, headers=h)  # 응답 유실 후 같은 시도 재전송
    assert r1.status_code == 200 and r2.status_code == 200, (r1.text, r2.text)
    assert r2.json()["duplicate"] is True and r2.json()["stored_name"] == r1.json()["stored_name"]
    files = [p for p in eng.bb.inputs_dir(pid).iterdir() if p.suffix == ".jpg"]
    assert len(files) == 1
    acts = eng.ops.list_activity(project_ids={pid}, limit=50)
    assert len(acts) == 1, acts
    assert acts[0]["source"] == "mobile" and acts[0]["action_type"] == "file_upload"

    # 같은 사진을 다른 과제에 의도적으로 첨부 → 별도 건으로 허용
    r3 = client.post(f"/api/projects/{pid2}/photos", json=body, headers=h)
    assert r3.status_code == 200 and not r3.json().get("duplicate")
    assert len([p for p in eng.bb.inputs_dir(pid2).iterdir() if p.suffix == ".jpg"]) == 1

    # 새 시도 번호(새로 찍은 전송)는 새 파일
    r4 = client.post(f"/api/projects/{pid}/photos", json={**body, "client_request_id": "try-002"}, headers=h)
    assert r4.status_code == 200 and not r4.json().get("duplicate")
    assert len([p for p in eng.bb.inputs_dir(pid).iterdir() if p.suffix == ".jpg"]) == 2


def test_failed_attempt_releases_claim_for_retry(client):
    eng = client.engine
    pid = "p_wed3"
    eng.bb.get_project(pid, "현장 과제")
    bad = {"name": "x.jpg", "data_url": "data:image/jpeg;base64," + base64.b64encode(b"notjpeg").decode(),
           "post_to_slack": False, "client_request_id": "try-bad"}
    assert client.post(f"/api/projects/{pid}/photos", json=bad, headers=LEAD_H).status_code == 400
    ok = {**bad, "data_url": data_url(jpeg_bytes(), "image/jpeg")}
    r = client.post(f"/api/projects/{pid}/photos", json=ok, headers=LEAD_H)
    assert r.status_code == 200 and not r.json().get("duplicate")


def test_memo_activity_not_logged_as_slack(client):
    eng = client.engine
    pid = "p_wed4"
    eng.bb.get_project(pid, "현장 과제")
    r = client.post(f"/api/projects/{pid}/notes", json={"text": "현장 메모", "post_to_slack": False}, headers={**LEAD_H, **MOBILE_UA})
    assert r.status_code == 200
    acts = eng.ops.list_activity(project_ids={pid}, limit=50)
    assert len(acts) == 1 and acts[0]["source"] == "mobile"


# ------------------------------------------------------------------ 목요일 오후
def test_urgent_completion_idempotent_and_summary_staleness(client):
    eng = client.engine
    t = eng.urgent.create(title="고객사 자료 취합", items=[{"title": "시험 성적서", "assignee_name": "김연구"},
                                                     {"title": "도면", "assignee_name": "박설계"}])
    iid = t["items"][0]["id"]
    r1 = client.patch(f"/api/urgent-tasks/{t['id']}/items/{iid}", json={"status": "done"}, headers=LEAD_H)
    r2 = client.patch(f"/api/urgent-tasks/{t['id']}/items/{iid}", json={"status": "done"}, headers=LEAD_H)
    assert r1.json()["progress_pct"] == 50 and r2.json()["progress_pct"] == 50
    assert r2.json().get("unchanged") is True
    # Slack 버튼은 목표 상태를 싣는다 (완료 버튼 = done, 취소 버튼 = open)
    blocks = urgent_task_blocks(eng.urgent.get(t["id"]))
    vals = [json.loads(e["value"]) for b in blocks if b.get("type") == "actions" for e in b["elements"]
            if e.get("action_id", "").startswith("urgent_toggle_")]
    assert [v["status"] for v in vals] == ["open", "done"]
    # 같은 Slack 완료 클릭 2회도 1회 처리
    eng.urgent.toggle_item(t["id"], t["items"][1]["id"], status="done")
    again = eng.urgent.toggle_item(t["id"], t["items"][1]["id"], status="done")
    assert again["progress_pct"] == 100 and again["unchanged"] is True
    # 명시적 취소만 되돌린다
    back = client.patch(f"/api/urgent-tasks/{t['id']}/items/{iid}", json={"status": "open"}, headers=LEAD_H).json()
    assert back["progress_pct"] == 50

    # 지난 요약: 작성 시각 표시, 이후 변경 시 stale
    s = client.post(f"/api/urgent-tasks/{t['id']}/synthesize", json={}, headers=LEAD_H).json()
    assert s["summary_at"] and "작성 시각" in s["summary_md"] and s["summary_stale"] is False
    assert "1/2 완료 (50%)" in s["summary_md"]
    after = client.patch(f"/api/urgent-tasks/{t['id']}/items/{iid}", json={"status": "done"}, headers=LEAD_H).json()
    assert after["summary_stale"] is True and after["progress_pct"] == 100


# ------------------------------------------------------------------ 금요일 오전
def _ppt_project(eng, pid: str):
    import asyncio

    asyncio.run(eng.handle_event(IncomingEvent(
        event_id=f"e_{pid}", project_id=pid, thread_id=f"t_{pid}", source="cli",
        actor=Actor(id="lead_01", name="팀장", role="lead"), message="RF PoC 제안")))
    asyncio.run(eng.resume(pid, "approve"))
    ppt = [a for a in eng.bb.list_artifacts(pid) if a.artifact_type == "ppt"][-1]
    deck = load_deck(ppt)
    assert deck is not None and len(deck.slides) >= 2
    return ppt, deck


def test_ppt_revise_stops_before_ai_when_target_or_reference_missing(client):
    eng = client.engine
    pid = "p_fri"
    ppt, deck = _ppt_project(eng, pid)
    calls_before = len(eng.llm.calls)
    n_ppt = len([a for a in eng.bb.list_artifacts(pid) if a.artifact_type == "ppt"])

    r = client.post(f"/api/projects/{pid}/ppt/revise", json={"slide_no": 100, "feedback": "100번 장 표 수정"}, headers=LEAD_H)
    assert r.status_code == 409 and r.json()["detail"]["reason"] == "slide_missing"
    assert r.json()["detail"]["memo_saved"] is True
    r = client.post(f"/api/projects/{pid}/ppt/revise",
                    json={"slide_no": 1, "feedback": "참조 반영", "attachments": ["없는파일.md"]}, headers=LEAD_H)
    assert r.status_code == 409 and r.json()["detail"]["missing"] == ["없는파일.md"]

    assert len(eng.llm.calls) == calls_before  # AI 호출 없음
    assert len([a for a in eng.bb.list_artifacts(pid) if a.artifact_type == "ppt"]) == n_ppt
    msgs = [e["message"] for e in eng.bb.recent_events(pid, limit=20)]
    assert any("보류된 PPT 수정 요청 #100" in m and "100번 장 표 수정" in m for m in msgs)
    assert any("참조 반영" in m and "참조 자료 누락" in m for m in msgs)


def test_ppt_revise_not_applied_to_unrelated_slide_after_renumbering(client):
    eng = client.engine
    pid = "p_fri2"
    ppt, deck = _ppt_project(eng, pid)
    s1, s2 = deck.slides[0], deck.slides[1]
    calls_before = len(eng.llm.calls)
    # 이전 판본 기준 요청: 제목은 2번 장인데 번호는 1 (다른 사람이 장을 끼워 넣은 상황)
    r = client.post(f"/api/projects/{pid}/ppt/revise", json={
        "slide_no": s1.slide_no, "feedback": "수치 보완", "base_artifact_id": "old_ppt_id", "slide_title": s2.action_title,
    }, headers=LEAD_H)
    assert r.status_code == 409, r.text
    det = r.json()["detail"]
    assert det["reason"] == "slide_moved" and det["suggested_slide_no"] == s2.slide_no
    assert len(eng.llm.calls) == calls_before

    # 판본만 바뀌고 식별 정보가 없으면 적용하지 않는다
    with pytest.raises(PptTargetMismatch) as ei:
        check_ppt_target(ppt, slide_no=s1.slide_no, base_artifact_id="old_ppt_id")
    assert ei.value.reason == "version_changed"

    # 현재 판본 · 맞는 제목이면 진행, 바뀐 장 목록을 돌려준다
    r = client.post(f"/api/projects/{pid}/ppt/revise", json={
        "slide_no": s2.slide_no, "feedback": "수치 보완", "base_artifact_id": ppt.artifact_id, "slide_title": s2.action_title,
    }, headers=LEAD_H)
    assert r.status_code == 200, r.text
    assert isinstance(r.json()["changed_slides"], list)
    bundle = client.get(f"/api/projects/{pid}/artifacts", headers=LEAD_H).json()
    assert bundle["deck_ref"]["artifact_id"] != ppt.artifact_id
    assert isinstance(bundle["changed_slides"], list)


def test_slide_memo_kept_on_original_version_with_new_position(client):
    eng = client.engine
    pid = "p_fri3"
    ppt, deck = _ppt_project(eng, pid)
    s1, s2 = deck.slides[0], deck.slides[1]
    r = client.post(f"/api/projects/{pid}/slides/{s1.slide_no}/feedback", json={
        "text": "단위 통일", "post_to_slack": False, "artifact_id": "old_ppt_id", "slide_title": s2.action_title,
    }, headers=LEAD_H)
    assert r.status_code == 200
    body = r.json()
    assert body["stale"] is True and body["suggested_slide_no"] == s2.slide_no
    msgs = [e["message"] for e in eng.bb.recent_events(pid, limit=20)]
    assert any("단위 통일" in m and "판본 old_ppt_id" in m for m in msgs)
    ok = client.post(f"/api/projects/{pid}/slides/{s2.slide_no}/feedback", json={
        "text": "정상 메모", "post_to_slack": False, "artifact_id": ppt.artifact_id, "slide_title": s2.action_title,
    }, headers=LEAD_H).json()
    assert ok["stale"] is False


def test_changed_slide_numbers():
    from core.schemas import SlideDeckSpec

    a = SlideDeckSpec.model_validate({"deck_title": "d", "subtitle": "", "slides": [
        {"slide_no": 1, "layout_type": "exec_summary", "action_title": "A", "bullets": ["x"]},
        {"slide_no": 2, "layout_type": "exec_summary", "action_title": "B", "bullets": ["y"]}]})
    b = SlideDeckSpec.model_validate({"deck_title": "d", "subtitle": "", "slides": [
        {"slide_no": 1, "layout_type": "exec_summary", "action_title": "A", "bullets": ["x"]},
        {"slide_no": 2, "layout_type": "exec_summary", "action_title": "B", "bullets": ["y2"]},
        {"slide_no": 3, "layout_type": "exec_summary", "action_title": "C"}]})
    assert changed_slide_numbers(a, b) == [2, 3]
    assert changed_slide_numbers(None, None) == []

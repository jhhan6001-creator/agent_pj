"""Platform 4.29.0: 변경 이력 — 누가 · 언제 · 무엇을 어떻게 바꿨는지 (ADR 049). 자료는 모두 합성이다."""
from __future__ import annotations

import json
import sqlite3
import time
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from core import change_log
from core.api_server import create_app
from core.change_log import ChangeLog, Entity, Field, acting, by_ai, by_person, derived, tracking
from core.db_utils import connect as db_connect
from core.text_diff import brief, word_diff

from .conftest import make_engine

LEAD, KIM, PARK, NEW = "lead@example.com", "kim@example.com", "park@example.com", "new.person@example.com"
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Mobile/15E148"


def _headers(email: str, ua: str = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)") -> dict[str, str]:
    return {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": email,
            "User-Agent": ua}


L, K, P, N = (_headers(e) for e in (LEAD, KIM, PARK, NEW))


@pytest.fixture
def client(settings):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="한지호", role="lead", discipline="lead", slack_user_id="ULEAD")
    engine.ops.upsert_user(KIM, display_name="김연구", role="member", discipline="hw", slack_user_id="UKIM")
    engine.ops.upsert_user(PARK, display_name="박설계", role="member", discipline="me")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def ok(res, code: int = 200):
    assert res.status_code == code, f"{res.status_code} {res.text[:300]}"
    return res.json()


def rows(client, h=L, **params) -> list[dict]:
    return ok(client.get("/api/changes", headers=h, params={"limit": 200, **params}))["items"]


def last(client, entity: str, **params) -> dict:
    return next(r for r in rows(client, **params) if r["entity"] == entity)


def diff(row: dict) -> dict[str, tuple[str, str]]:
    return {c["label"]: (c["before"], c["after"]) for c in row["changes"]}


def new_room(client, name: str = "두피 진단기", h=K) -> str:
    return ok(client.post("/api/ideas", headers=h, json={"name": name}))["project_id"]


def settle(client, pid: str, artifact: str = "") -> None:
    """뒤에서 도는 합성 AI 작업이 끝날 때까지 (artifact: 그 작업의 마지막 산출물)."""
    for _ in range(600):
        idle = not client.engine.busy_by(pid) and pid not in client.engine._active
        if idle and (not artifact or any(a.artifact_type == artifact for a in client.engine.bb.list_artifacts(pid))):
            return
        time.sleep(0.05)
    raise AssertionError("AI 작업이 끝나지 않았습니다.")


# ================================================================ 1. 웹에서 한 일이 사람 이름 · 앞뒤 값과 함께 남는다
def test_schedule_keeps_who_and_before_after_even_after_delete(client):
    ok(client.put("/api/admin/permissions", headers=L, json={"member": {"manage_milestones_meetings": True}}))
    pid = new_room(client)
    item = ok(client.post("/api/milestones", headers=L, json={
        "item_type": "milestone", "project_id": pid, "title": "1차 시제품", "due_date": "2026-12-28", "owner_email": KIM}))
    ok(client.patch(f"/api/milestones/{item['id']}", headers=_headers(KIM, IPHONE),
                    json={"due_date": "2027-01-05", "agenda_or_notes": "금형 일정에 맞춤"}))
    ok(client.delete(f"/api/milestones/{item['id']}", headers=P))

    gone, moved, made = rows(client, entity="item", entity_id=item["id"])
    assert (made["verb"], made["actor"]["name"], made["actor"]["role"], made["via"]) == ("등록", "한지호", "lead", "dashboard")
    assert diff(made) == {"구분": ("", "마일스톤"), "날짜": ("", "2026-12-28"), "담당자": ("", "김연구")}
    assert (moved["verb"], moved["actor"]["email"], moved["actor"]["name"], moved["via"]) == ("수정", KIM, "김연구", "mobile")
    assert diff(moved) == {"날짜": ("2026-12-28", "2027-01-05"), "메모": ("", "금형 일정에 맞춤")}
    assert (gone["verb"], gone["actor"]["name"], gone["title"]) == ("삭제", "박설계", "1차 시제품")
    assert diff(gone)["날짜"] == ("2027-01-05", "")  # 지운 일정의 마지막 값이 남는다
    assert made["project_name"] == "두피 진단기"


def test_saving_the_same_value_leaves_no_row(client):
    item = ok(client.post("/api/milestones", headers=L, json={"item_type": "meeting", "title": "주간 회의", "due_date": "2026-12-28"}))
    ok(client.patch(f"/api/milestones/{item['id']}", headers=L, json={"title": "주간 회의", "due_date": "2026-12-28"}))
    assert [r["verb"] for r in rows(client, entity="item", entity_id=item["id"])] == ["등록"]


def test_project_settings_plan_and_collaboration(client):
    pid = ok(client.post("/api/projects/kickoff", headers=L, json={
        "name": "RF 리프팅 디바이스", "final_deliverable": "시제품 1대", "deliverable_kind": "tangible"}))["project_id"]
    client.post(f"/api/projects/{pid}/plan/draft", headers=L, json={"target_date": "2027-02-26"})
    plan = ok(client.get(f"/api/projects/{pid}/plan", headers=K))["plan"]
    made = last(client, "plan", project_id=pid)
    assert made["verb"] == "단계 구성" and made["by_ai"] and made["actor"]["name"] == "한지호"  # AI 가 짰고 시킨 사람은 한지호
    assert "1. " in diff(made)["단계 구성"][1]

    sid = plan["stages"][1]["stage_id"]
    ok(client.put(f"/api/projects/{pid}/plan/stages/{sid}", headers=K,
                  json={"title": "제어보드 회로 설계", "owner_email": KIM, "base": plan["updated_at"]}))
    stage = last(client, "plan_stage", project_id=pid)
    assert not stage["by_ai"] and stage["actor"]["name"] == "김연구"
    assert diff(stage)["단계 이름"][1] == "제어보드 회로 설계" and diff(stage)["담당자"] == ("", "김연구")

    ok(client.post(f"/api/projects/{pid}/plan/comments", headers=P, json={"body": "검토 단계를 하나 더 넣어 주세요"}))
    said = last(client, "plan_comment", project_id=pid)
    assert (said["verb"], said["actor"]["name"], diff(said)) == ("남김", "박설계", {"의견": ("", "검토 단계를 하나 더 넣어 주세요")})
    locked = ok(client.post(f"/api/projects/{pid}/plan/lock", headers=L, json={}))
    assert last(client, "plan", project_id=pid)["verb"] == "확정"
    assert [r["locked_by_name"] for r in ok(client.get(f"/api/projects/{pid}/plan", headers=K))["plan"]["revisions"]] == ["한지호"], locked
    # 확정한 계획을 따라 자동으로 맞춘 달력 일정은 과제 목록에서 접고, 그 일정의 이력에서는 보인다
    assert not [r for r in rows(client, project_id=pid) if r["entity"] == "item"]
    auto = [r for r in rows(client, project_id=pid, auto=True) if r["entity"] == "item"]
    assert auto and all(r["auto"] == "확정한 계획에 맞춤" for r in auto)

    ok(client.put(f"/api/projects/{pid}/pm", headers=L, json={"pm_email": KIM}))
    ok(client.put(f"/api/projects/{pid}/name", headers=L, json={"name": "RF 리프팅 2세대"}))
    assert diff(last(client, "owner", project_id=pid)) == {"담당자": ("", "김연구")}
    assert diff(last(client, "project", project_id=pid)) == {"과제 이름": ("RF 리프팅 디바이스", "RF 리프팅 2세대")}
    ok(client.put(f"/api/admin/projects/{pid}/private", headers=L, json={"is_private": True}))
    assert diff(last(client, "privacy", project_id=pid)) == {"공개 범위": ("팀 전체", "비공개")}
    ok(client.put(f"/api/admin/projects/{pid}/private", headers=L, json={"is_private": False}))

    ask = ok(client.post(f"/api/projects/{pid}/collab-requests", headers=K, json={
        "assignee_email": PARK, "title": "하우징 내경 확인", "description": "32 mm 가능한지", "due_date": "2026-12-28"}))
    ok(client.post(f"/api/collab-requests/{ask['id']}/respond", headers=P, json={
        "action": "propose", "note": "12/30 이면 가능합니다", "proposed_due_date": "2026-12-30", "request_id": "r1"}))
    reply, first = [r for r in rows(client, project_id=pid) if r["entity"] == "collab"]
    assert (first["verb"], first["actor"]["name"], diff(first)["받는 사람"][1]) == ("보냄", "김연구", "박설계")
    assert (reply["verb"], reply["actor"]["name"], reply["summary"]) == ("조율 제안", "박설계", "12/30 이면 가능합니다")

    up = ok(client.post(f"/api/projects/{pid}/inputs", headers=P, files={"file": ("치수표.txt", b"width 32", "text/plain")},
                        data={"category": "drawing"}))
    settle(client, pid)
    ok(client.delete(f"/api/projects/{pid}/inputs/{up['id']}", headers=L))
    removed, added = [r for r in rows(client, project_id=pid) if r["entity"] == "input"]
    assert (added["verb"], added["title"], added["actor"]["name"]) == ("올림", "치수표.txt", "박설계")
    assert (removed["verb"], removed["actor"]["name"]) == ("삭제", "한지호")


def test_goal_values_read_as_the_screen_says_them(client):
    """핵심 목표를 고치면 이력에도 활동 기록에도 화면에 쓰인 말로 남는다 (proto_budget_krw 같은 코드가 아니다)."""
    pid = ok(client.post("/api/projects/kickoff", headers=L, json={
        "name": "LED 마스크", "final_deliverable": "시제품 1대", "deliverable_kind": "tangible"}))["project_id"]
    ok(client.put(f"/api/projects/{pid}/charter", headers=L, json={"proto_budget_krw": 12000000, "target_demo_weeks": 10}))
    row = last(client, "project", project_id=pid)
    assert row["actor"]["name"] == "한지호" and set(diff(row)) == {"시제품 예산", "시연 목표"}, diff(row)
    said = next(a["summary"] for a in client.engine.ops.list_activity(project_ids={pid}) if "핵심 목표" in a["summary"])
    assert "시제품 예산" in said and "proto_budget_krw" not in said


def test_team_work_rules_permissions_and_accounts(client):
    pid = new_room(client)
    b = ok(client.post("/api/bottlenecks", headers=K, json={"project_id": pid, "title": "렌즈 입고 지연", "category": "parts"}))
    ok(client.post(f"/api/bottlenecks/{b['id']}/resolve", headers=L, json={"feedback": "대체품 확보"}))
    done = last(client, "bottleneck")
    assert done["actor"]["name"] == "한지호" and diff(done)["상태"][1] == "해소됨" and diff(done)["해소 내용"] == ("", "대체품 확보")

    u = ok(client.post("/api/urgent-tasks", headers=K, json={
        "title": "전시회 샘플 준비", "items": [{"title": "샘플 5개 조립"}, {"title": "명함 주문"}]}))
    ok(client.patch(f"/api/urgent-tasks/{u['id']}/items/{u['items'][0]['id']}", headers=P, json={"status": "done"}))
    checked = rows(client, entity="urgent", entity_id=u["id"])[0]
    assert (checked["verb"], checked["actor"]["name"], checked["title"]) == ("완료", "박설계", "전시회 샘플 준비 › 샘플 5개 조립")
    # 「모두 완료」 는 남은 항목만 그 사람이 끝낸 것으로 적는다. 먼저 끝낸 사람은 그대로 둔다
    whole = ok(client.patch(f"/api/urgent-tasks/{u['id']}", headers=L, json={"status": "done", "complete_all_items": True}))
    assert [(i["title"], i["done_by"], bool(i["done_at"])) for i in whole["items"]] == [
        ("샘플 5개 조립", "박설계", True), ("명함 주문", "한지호", True)]

    rule = ok(client.post("/api/rules", headers=K, json={"domain": "hw", "rule_text": "LED 전류는 정격의 80% 이하로"}))
    ok(client.post(f"/api/rules/{rule['rule_id']}/approve", headers=L))
    ok(client.put(f"/api/rules/{rule['rule_id']}", headers=L, json={"rule_text": "LED 전류는 정격의 70% 이하로"}))
    ok(client.delete(f"/api/rules/{rule['rule_id']}", headers=L))
    removed, edited, approved, proposed = rows(client, entity="rule", entity_id=rule["rule_id"])
    assert proposed["actor"]["name"] == "김연구" and diff(approved) == {"상태": ("승인 대기", "적용 중")}
    assert diff(edited)["내용"] == ("LED 전류는 정격의 80% 이하로", "LED 전류는 정격의 70% 이하로") and removed["verb"] == "삭제"

    ok(client.put("/api/admin/permissions", headers=L, json={"member": {"run_commands": True, "view_artifacts": True}}))
    perm = last(client, "permission")
    assert perm["actor"]["name"] == "한지호" and len(perm["changes"]) == 1 and perm["changes"][0]["after"] == "허용"
    ok(client.put("/api/admin/permissions", headers=L, json={"member": {"run_commands": False}}))

    ok(client.put(f"/api/admin/users/{PARK}", headers=L, json={"display_name": "박설계", "role": "lead", "discipline": "me"}))
    assert diff(last(client, "user")) == {"역할": ("팀원", "팀장")}
    # 권한 · 계정 이력은 그 일을 맡은 사람에게만 보인다
    assert not {"permission", "user"} & {r["entity"] for r in rows(client, K)}


def test_server_tool_installs_say_who_and_which_tool_by_name(client, monkeypatch):
    """서버 PC 설치 단추(4.28.0): 누른 사람과 도구 이름이 남는다. 새로 시작한 설치가 없으면 남기지 않는다."""
    tools, installer = client.app.state.toolchains, client.app.state.toolchain_installer
    assert all(tools.name(t) != t or t == "ngspice" for t in tools.tool_ids())  # 이력에 아이디가 그대로 보이지 않는다
    missing = ["ngspice", "kicad_cli"]
    monkeypatch.setattr(installer, "missing", lambda *, approved: missing)
    monkeypatch.setattr(installer, "start", lambda ids, *, approved: {"started": bool(ids), "job": None})
    monkeypatch.setattr(tools, "check_installable", lambda tool_id, *, approved: {})
    ok(client.post("/api/admin/toolchains/install-all", headers=L, json={}))
    missing = []
    assert ok(client.post("/api/admin/toolchains/install-all", headers=L, json={}))["started"] is False
    ok(client.post("/api/admin/toolchains/arm_none_eabi_gcc/install", headers=L, json={}))
    ok(client.put("/api/admin/toolchains/policy", headers=L, json={"auto_provision_open_tools": True}))
    seen = [r for r in rows(client) if r["entity"] == "toolchain"]
    assert [(r["title"], r["verb"], r["summary"], diff(r)) for r in seen] == [
        ("", "수정", "", {"자동 채우기": ("끔", "켬")}), ("Arm GCC", "설치 시작", "", {}),
        ("", "서버에 모두 설치 시작", "ngspice · KiCad", {})]
    assert {r["actor"]["name"] for r in seen} == {"한지호"}
    assert not [r for r in rows(client, K) if r["entity"] == "toolchain"]  # 팀장만 보는 화면의 이력은 팀장만 본다


def test_notes_ideas_and_files(client):
    pid = new_room(client)
    ok(client.post(f"/api/projects/{pid}/notes", headers=_headers(KIM, IPHONE), json={"text": "배율 50배가 적당", "post_to_slack": False}))
    memo = last(client, "memo", project_id=pid)
    assert (memo["verb"], memo["summary"], memo["actor"]["name"], memo["via"]) == ("남김", "배율 50배가 적당", "김연구", "mobile")
    note = ok(client.post(f"/api/projects/{pid}/idea/notes", headers=P, json={"text": "렌즈를 두 개로", "files": []}))
    nid = (note.get("note") or note)["id"]
    ok(client.delete(f"/api/projects/{pid}/idea/notes/{nid}", headers=P))
    gone, said = [r for r in rows(client, project_id=pid) if r["entity"] == "idea_note"]
    assert said["verb"] == "남김" and diff(said)["의견"] == ("", "렌즈를 두 개로")
    assert gone["verb"] == "삭제" and diff(gone)["의견"] == ("렌즈를 두 개로", "")  # 지운 의견도 이력에는 남는다


def test_ai_run_shows_the_agent_and_the_person_who_asked(client):
    pid = new_room(client, "RF 리프팅", L)
    ok(client.put(f"/api/projects/{pid}/lifecycle", headers=L, json={"lifecycle_stage": "ACTIVE"}))
    ask = "홈뷰티 RF 리프팅 디바이스 PoC 제안서 만들어줘. 예산 2000만원, 8주"
    ok(client.post(f"/api/projects/{pid}/command", headers=L, json={"message": ask}))
    settle(client, pid, "hw")
    run = last(client, "run", project_id=pid)
    assert (run["verb"], run["summary"], run["actor"]["name"], run["by_ai"]) == ("시작", ask, "한지호", False)
    made = [r for r in rows(client, project_id=pid) if r["entity"] == "artifact"]
    assert made and all(r["verb"] == "작성" and r["by_ai"] and r["agent"] and r["actor"]["name"] == "한지호" for r in made)
    assert client.engine.telemetry.latest_run(pid)["requested_name"] == "한지호"

    ok(client.post(f"/api/projects/{pid}/gate/approve", headers=L))
    settle(client, pid, "ppt")
    gate = last(client, "gate", project_id=pid)
    assert (gate["verb"], gate["actor"]["name"], gate["by_ai"]) == ("승인", "한지호", False)
    approved = [r for r in rows(client, project_id=pid, auto=True) if r["auto"] == "승인" and r["entity"] == "artifact"]
    assert approved and all(diff(r)["상태"][1] == "승인됨" for r in approved)
    # 산출물 목록에도 시킨 사람이 붙는다
    asked = {"email": LEAD, "name": "한지호", "ai": True}
    assert {a["made_by"]["name"] for a in ok(client.get(f"/api/projects/{pid}/artifacts", headers=L))["artifacts"]} == {"한지호"}
    assert all(a["made_by"] == asked for a in ok(client.get("/api/library", headers=L, params={"project_id": pid}))["items"])
    # 「AI 가 한 일」 만 골라 보기
    assert all(r["by_ai"] for r in rows(client, project_id=pid, actor="ai"))


# ================================================================ 2. 볼 수 있는 것만 보인다
def test_private_project_lead_only_artifact_and_team_view(client):
    pid = new_room(client, "비공개 검토", L)
    client.engine.ops.set_project_private(pid, True)
    assert client.get("/api/changes", headers=K, params={"project_id": pid}).status_code in (403, 404)
    assert pid not in {r["project_id"] for r in rows(client, K)}
    hidden = rows(client, project_id=pid)[0]["id"]
    assert client.get(f"/api/changes/{hidden}", headers=K).status_code in (403, 404)
    client.engine.ops.set_project_private(pid, False)

    from core.schemas import Actor, Artifact, SummaryCard
    with acting(LEAD):
        for kind, title in (("hw", "합성 회로"), ("business", "합성 원가표")):
            client.engine.bb.save_artifact(Artifact(
                artifact_id=f"art_{kind}", project_id=pid, artifact_type=kind, status="verified", content_path="x.md",
                author=Actor(id="agent_x", name="X", role="ai_agent", is_human=False), author_model="mock:m",
                summary=SummaryCard(headline=title, key_findings=["합성"])))
    client.engine.ops.set_artifact_meta("art_business", visibility="lead_only")
    member = [r["title"] for r in rows(client, K, project_id=pid, auto=True) if r["entity"] == "artifact"]
    assert any("합성 회로" in t for t in member) and not any("원가표" in t for t in member)
    assert any("원가표" in r["title"] for r in rows(client, L, project_id=pid, auto=True))

    ok(client.put("/api/admin/permissions", headers=L, json={"member": {"view_team_pulse": False}}))
    assert client.get("/api/changes", headers=K).status_code == 403
    assert client.get("/api/changes", headers=K, params={"project_id": pid}).status_code == 200


def test_list_pages_filters_and_full_text(client):
    pid = new_room(client)
    long = "가" * 900
    for i in range(7):
        ok(client.post(f"/api/projects/{pid}/notes", headers=K if i % 2 else P, json={"text": f"{i} {long}", "post_to_slack": False}))
    page = ok(client.get("/api/changes", headers=L, params={"project_id": pid, "limit": 3}))
    assert len(page["items"]) == 3 and page["next"] and page["items"][0]["cut"] and page["items"][0]["summary"].endswith("…")
    assert {p["name"] for p in page["people"]} >= {"김연구", "박설계"} and page["areas"]["talk"] == "의견" and page["started_at"]
    seen, cursor = [r["id"] for r in page["items"]], page["next"]
    while cursor:
        page = ok(client.get("/api/changes", headers=L, params={"project_id": pid, "limit": 3, "before": cursor}))
        seen, cursor = seen + [r["id"] for r in page["items"]], page["next"]
    assert seen == sorted(set(seen), reverse=True) and len(seen) == len(rows(client, project_id=pid))
    assert ok(client.get(f"/api/changes/{seen[0]}", headers=K))["summary"] == f"6 {long}"
    assert {r["actor"]["email"] for r in rows(client, project_id=pid, actor=PARK)} == {PARK}
    assert {r["area"] for r in rows(client, project_id=pid, area="talk")} == {"talk"}
    assert client.get("/api/changes/999999", headers=L).status_code == 404


def test_long_text_shows_only_the_words_that_changed(client):
    """목록은 긴 글을 줄여 보내므로, 뒤쪽에서 바뀐 글이 그대로인 것처럼 보이면 안 된다."""
    pid = new_room(client)
    head = "합성 가설 문장입니다. " * 90
    for tail in ("출력 2 W 로 시작", "출력 3 W 로 시작"):
        project = client.engine.bb.get_project(pid)
        with acting(LEAD, name="한지호"):
            client.engine.bb.apply_charter_updates(project, {"core_hypothesis": head + tail})
            client.engine.bb.save_project(project)
    listed = last(client, "project", project_id=pid)
    change = next(c for c in listed["changes"] if c["label"] == "핵심 가설")
    kinds = [k for k, _ in change["pieces"]]
    assert listed["cut"] and kinds == ["same", "del", "add", "same"] and sum(len(t) for _, t in change["pieces"]) < 200
    assert [t.strip() for k, t in change["pieces"] if k != "same"] == ["2", "3"] and " … " in change["pieces"][0][1]
    whole = next(c for c in ok(client.get(f"/api/changes/{listed['id']}", headers=K))["changes"] if c["label"] == "핵심 가설")
    assert (whole["before"], whole["after"]) == (head + "출력 2 W 로 시작", head + "출력 3 W 로 시작")
    assert "".join(t for k, t in whole["pieces"] if k != "del") == whole["after"]


def _apply(before: str, after: str) -> tuple[str, list[tuple[str, str]]]:
    pieces = word_diff(before, after)
    return "".join(t for k, t in pieces if k != "del"), [(k, t.strip()) for k, t in pieces if k != "same"]


def test_word_diff_is_exact_and_readable():
    # 뒤에 이어 쓴 글: 앞 낱말이 지워진 것처럼 보이지 않는다
    assert _apply("전원부 검토 완료", "전원부 검토 완료 후 발주") == ("전원부 검토 완료 후 발주", [("add", "후 발주")])
    assert _apply("A 안과 B 안을 비교", "B 안을 비교") == ("B 안을 비교", [("del", "A 안과")])
    assert _apply("줄 하나\n줄 둘", "줄 하나 줄 둘")[1] == []  # 줄바꿈만 다르면 바뀐 말이 없다
    # 마침표를 찍고 이어 쓴 글: 앞 낱말은 그대로다. 부호만 바꾼 곳은 부호만 달라진다
    assert _apply("사양을 정한다", "사양을 정한다. 눈 안전부터 본다")[1] == [("add", ". 눈 안전부터 본다")]
    assert _apply("검토 끝. 발주 전", "검토 끝, 발주 전")[1] == [("del", "."), ("add", ",")]
    # 거의 새로 쓴 글은 섞지 않고 앞 글 · 뒤 글로 나눈다
    assert [k for k, _ in word_diff("렌즈 수급이 늦어짐", "전시회 샘플 다섯 개를 먼저 조립한다")] == ["del", "add"]
    # 멀리 떨어진 두 곳이 바뀌어도 그 사이가 지워지거나 새로 쓴 것으로 보이지 않는다
    words = [f"낱말{i}" for i in range(1500)]
    other = list(words)
    other[3:3], other[1400] = ["끼운", "말"], "바꾼말"
    text, changed = _apply(" ".join(words), " ".join(other))
    assert text == " ".join(other) and changed == [("add", "끼운 말"), ("del", "낱말1398"), ("add", "바꾼말")]
    short, hidden = brief(word_diff(" ".join(words), " ".join(other)))
    assert hidden and [k for k, _ in short] == ["same", "add", "same", "del", "add", "same"] and sum(len(t) for _, t in short) < 400
    # 통째로 바꾼 긴 글: 지운 말을 줄여 새 말이 함께 보인다
    short, hidden = brief(word_diff("옛글 " * 400, "새글 " * 400))
    assert hidden and [len(t) < 420 for _, t in short] == [True, True] and len(short[0][1]) < 100
    started = time.perf_counter()
    word_diff(" ".join(f"a{i % 7}" for i in range(4000)), " ".join(f"a{i % 5}" for i in range(4000)))
    assert time.perf_counter() - started < 2


def test_there_is_no_way_to_edit_or_delete_history(client):
    pid = new_room(client)
    methods = {m for r in client.app.routes if "/changes" in getattr(r, "path", "") and "/artifacts/" not in r.path
               for m in (r.methods or ())}
    assert methods <= {"GET", "HEAD"}
    with closing(sqlite3.connect(client.engine.settings.db_path)) as conn:
        for sql in ("UPDATE change_log SET actor_name = 'x'", "DELETE FROM change_log"):
            with pytest.raises(sqlite3.DatabaseError, match="변경 이력은"):
                conn.execute(sql)
    assert rows(client, project_id=pid)


# ================================================================ 3. 과제 목록 · 지금 누가 · 내 계정
def test_project_list_shows_people_and_never_guesses(client):
    pid = new_room(client)
    ok(client.put(f"/api/projects/{pid}/owner", headers=L, json={"owner_email": PARK}))
    client.engine.bb.get_project("old_project", "예전 과제")  # 만든 사람 기록이 없는 과제
    got = {p["project_id"]: p for p in ok(client.get("/api/projects", headers=K))}
    room = got[pid]
    assert (room["owner"]["name"], room["created_by"]["name"], room["last_change"]["actor"]["name"]) == ("박설계", "김연구", "한지호")
    assert room["busy_by"] is None and got["old_project"]["created_by"] is None and got["old_project"]["owner"] is None

    async def hold():
        change_log.set_who(KIM, via="dashboard")
        await client.engine._locks[pid].acquire()
    client.portal.call(hold)
    busy = next(p for p in ok(client.get("/api/projects", headers=L)) if p["project_id"] == pid)["busy_by"]
    assert busy["name"] == "김연구" and busy["since"]
    client.engine._locks[pid].release()
    assert next(p for p in ok(client.get("/api/projects", headers=L)) if p["project_id"] == pid)["busy_by"] is None


def test_team_now_shows_who_is_here_and_where(client):
    pid = new_room(client, h=L)
    ok(client.get("/api/team/now", headers=K, params={"viewing": pid}))
    people = {p["email"]: p for p in ok(client.get("/api/team/now", headers=L, params={"viewing": ""}))["people"]}
    assert people[KIM]["online"] and people[KIM]["project_id"] == pid and people[KIM]["project_name"] == "두피 진단기"
    assert people[LEAD]["me"] and people[LEAD]["project_id"] == "" and people[LEAD]["last_change"]["entity"] == "project"
    assert not people[PARK]["online"] and people[PARK]["last_change"] is None
    assert not {"device", "client_ip", "user_agent"} & set(people[KIM])  # 기기 · IP 는 관리자 관제에만 있다
    # 볼 수 없는 과제 이름은 새지 않는다
    client.engine.ops.set_project_private(pid, True)
    ok(client.get("/api/team/now", headers=L, params={"viewing": pid}))
    seen = {p["email"]: p for p in ok(client.get("/api/team/now", headers=K))["people"]}
    assert seen[LEAD]["online"] and seen[LEAD]["project_id"] == "" and seen[LEAD]["project_name"] == ""
    # 팀 활동을 볼 수 없으면 나만
    ok(client.put("/api/admin/permissions", headers=L, json={"member": {"view_team_pulse": False}}))
    assert [p["email"] for p in ok(client.get("/api/team/now", headers=K))["people"]] == [KIM]


def test_account_tells_which_login_and_whether_it_is_registered(client):
    me = ok(client.get("/api/auth/me", headers=K))["account"]
    assert me == {"email": KIM, "name": "김연구", "member": True, "avatar_sha": ""}
    stranger = ok(client.get("/api/auth/me", headers=N))["account"]
    assert stranger["email"] == NEW and stranger["member"] is False  # 등록 안 된 이메일로 들어온 것을 화면이 알린다


def test_account_avatar_is_owned_by_current_identity(client):
    from core.project_thumbs import PRESET_DIR

    png = (PRESET_DIR / "rf_handpiece.webp").read_bytes()
    url = "/api/me/avatar"
    upload = {"file": ("sample.webp", png, "image/webp")}
    sha = ok(client.post(url, files=upload, headers=K))["sha"]
    assert sha and ok(client.get("/api/auth/me", headers=K))["account"]["avatar_sha"] == sha
    photo = client.get(url, headers=K)
    assert photo.status_code == 200 and photo.headers["cache-control"] == "private, no-store"
    assert client.get(url, headers=P).status_code == 404
    assert client.post(url, files={"file": ("bad.png", b"bad", "image/png")}, headers=K).status_code == 400
    assert client.get(url, headers=K).content == photo.content
    ok(client.delete(url, headers=P))
    assert client.get(url, headers=K).status_code == 200
    ok(client.delete(url, headers=K))
    assert client.get(url, headers=K).status_code == 404


def test_project_ai_thumbnail_is_a_preview_and_respects_edit_rights(client, monkeypatch):
    from core.project_thumbs import PRESET_DIR

    pid = new_room(client, "센서 프로토타입")
    url = f"/api/projects/{pid}/thumb"
    engine = client.engine
    engine.ax.save_brief(pid, {"purpose": "센서 헤드 개요", "evidence": "미전송 자료"})
    engine.settings.mock_llm = False
    engine.settings.api_keys = {"gemini": "synthetic-key"}
    png = (PRESET_DIR / "biosensor_probe.webp").read_bytes()
    calls = []

    async def generate(prompt, *, reference_webp):
        calls.append((prompt, reference_webp))
        return png, "image/webp", {"provider": "gemini", "model": "gemini-3-pro-image"}

    monkeypatch.setattr(engine.llm, "generate_image", generate)
    body = {"preset": "biosensor_probe"}
    ok(client.put("/api/admin/permissions", headers=L, json={"member": {"edit_project_plans": False}}))
    assert client.post(f"{url}/generate", json=body, headers=P).status_code == 403
    assert client.post(f"{url}/generate", json={"preset": "../private"}, headers=K).status_code == 400
    assert not calls
    result = client.post(f"{url}/generate", json=body, headers=K)
    assert result.status_code == 200 and result.headers["content-type"] == "image/webp"
    assert calls[0][1] == png
    assert "센서 헤드 개요" in calls[0][0] and "미전송 자료" not in calls[0][0]
    assert ok(client.get(url, headers=K))["thumb"] is None
    assert ok(client.post(url, files={"file": ("generated.webp", result.content, "image/webp")}, headers=K))["thumb"]["sha"]


def test_personal_image_preview_never_uses_team_api(client, monkeypatch):
    import base64

    from core.project_thumbs import PRESET_DIR

    pid = new_room(client, "합성 LED 모듈")
    engine = client.engine
    ref = (PRESET_DIR / "led_phototherapy.webp").read_bytes()
    seen = []

    async def personal(email, project, prompt, reference):
        seen.append((email, project, prompt, reference))
        return ref

    def no_team(*args, **kwargs):
        raise AssertionError("Unexpected team API call")

    monkeypatch.setattr(engine, "connect_thumbnail_available", lambda email: email == KIM)
    monkeypatch.setattr(engine, "connect_thumbnail_run", personal)
    monkeypatch.setattr(engine.llm, "generate_image", no_team)
    url = f"/api/projects/{pid}/thumb"
    assert ok(client.get(url, headers=K))["can_generate_personal"]
    res = client.post(f"{url}/generate-personal", headers=K, json={"preset": "led_phototherapy"})
    assert res.is_success and res.headers["content-type"].startswith("text/event-stream")
    preview = next(json.loads(line[6:]) for line in res.text.splitlines() if line.startswith("data: "))
    assert base64.b64decode(preview["base64"]).startswith(b"RIFF")
    assert seen[0][:2] == (KIM, pid) and seen[0][3] == ref and "합성 LED 모듈" in seen[0][2]
    assert ok(client.get(url, headers=K))["thumb"] is None


def test_reference_is_forwarded_to_the_gemini_image_model(settings, monkeypatch):
    import asyncio
    from types import SimpleNamespace as Row
    from core.llm_clients import LLMClient

    settings.api_keys = {"gemini": "synthetic-key"}
    client = LLMClient(settings)
    reference = b"reference-webp"

    async def content(**kwargs):
        prompt, image = kwargs["contents"]
        assert prompt == "studio prompt"
        assert image.inline_data.data == reference
        assert image.inline_data.mime_type == "image/webp"
        assert kwargs["model"] == settings.image_model
        assert kwargs["config"].image_config.aspect_ratio == "1:1"
        return Row(candidates=[Row(content=Row(parts=[Row(inline_data=Row(data=b"generated", mime_type="image/png"))]))])

    monkeypatch.setattr(client, "_gem", lambda: Row(aio=Row(models=Row(generate_content=content))))
    data, mime, usage = asyncio.run(client.generate_image("studio prompt", reference_webp=reference))
    assert (data, mime, usage["billed_to"]) == (b"generated", "image/png", "team")


def test_activity_before_this_feature_is_listed_without_guessing(client):
    pid = new_room(client)
    for at, kind, text in (("2026-12-01T01:00:00+00:00", "approve", "승인"), ("2026-12-01T02:00:00+00:00", "message", "대화 한 줄"),
                           (None, "approve", "이력이 시작된 뒤의 승인")):
        client.engine.ops.log_activity(actor_email=LEAD, action_type=kind, summary=text, project_id=pid, source="dashboard",
                                       created_at=at)
    items = ok(client.get(f"/api/projects/{pid}/changes/earlier", headers=K))["items"]
    assert [(i["name"], i["text"], i["at"][:10]) for i in items] == [("한지호", "승인", "2026-12-01")]


# ================================================================ 4. 저장하는 모든 주소를 기록하거나, 하지 않는 이유가 있다
RECORDED = """
approval run_benchmark_api delete_golden approve_improvement dismiss_improvement put_permissions put_private policy rag_action
rag_category rag_update_chunk recursive_improve_api admin_sync_slack_members toolchain_policy toolchain_install toolchain_pin
toolchain_install_all delete_user put_user approve_signup designate_admin reject_signup admin_update_work_profile_notes create_share revoke_share
artifact_meta signup create_bottleneck delete_bottleneck update_bottleneck resolve_bottleneck respond_collab_api
retry_collab_schedule_api decide_evidence_revision new_idea capture_member_intent create_milestone delete_milestone
update_milestone parts_library_upload project_kickoff brief_regenerate revise_project_brief_live cancel_run my_job_stop put_charter
create_project_collab_api command start_design design_upload design_units design_pair design_align design_comment design_review
design_roles design_pin design_pin_check
design_rules external_commit accept fw_board fw_run fw_upload fw_change gate_approve gate_revise add_golden new_draft add_note
remove_note redigest me_handoff_submit me_handoff_withdraw upload_project_input_api delete_project_input_api put_lifecycle rename_project project_note
put_project_owner project_photo plan_update_header plan_preview_run plan_ai_revise plan_add_comment plan_resolve_comment
plan_convert plan_draft plan_handoff plan_lock plan_add_stage plan_delete_stage plan_update_stage plan_move_stage
plan_stage_progress set_project_pm_api revise_ppt_endpoint promote retry_run rerun slide_feedback put_track rag_delete add_rule
delete_rule edit_rule approve_rule reject_rule create_urgent_task_api delete_urgent_task_api update_urgent_task_api
add_urgent_item_api delete_urgent_item_api toggle_urgent_item_api synthesize_urgent_task_api revision upload_dropzone upload_thumb use_thumb
set_scheduler_job add_weekly_items update_weekly_item lock_weekly upload_weekly_template import_weekly_items
add_procedures update_procedure put_procedure_body
baseline_open baseline_drop baseline_item_put baseline_item_remove baseline_relations baseline_recheck baseline_verify baseline_approve
baseline_link_apply
flash_switch flash_pc flash_board flash_hex flash_hex_decide flash_request flash_cancel flash_behavior flash_close flash_release
flash_begin flash_stop flash_result
lab_plan_open lab_plan_edit lab_plan_drop lab_plan_approve lab_run
fw_make_spec fw_make_run fw_make_offer
fw_template_save fw_template_apply
part_case_add part_case_review
proposal_new proposal_act
""".split()
NOT_RECORDED = {
    "내 계정만의 설정 · 메일 · 연결 (남에게 보이지 않는 값)": """
        add_copilot_directive delete_copilot_directive toggle_copilot_directive seen_impression copilot_telemetry copilot_chat
        edit_memory delete_memory accept_memory decline_memory undo_memory
        set_consent record_event answer add_case delete_case interpret compare forget
        ai_auth_cancel ai_auth_submit ai_auth_start ai_auth_disconnect ai_auth_test revoke account_action request_check install
        install_all submit remove submit_login_code set_models cancel_pair issue set_priority cancel_wait route team_engine_off
        team_engine forget_copilot_memory put_my_llm delete_my_llm test_my_llm delete_my_mail_account save_my_mail_account
        delete_my_mail_contact add_my_mail_contact import_my_mail_contacts import_my_mail_contacts_file sync_my_mail_contacts
        generate_my_mail_draft update_my_mail_draft save_my_mail_draft_imap send_my_mail_draft save_my_mail_signature
        extract_my_mail_signature test_my_mail_account issue_token revoke_token my_next_action_feedback quick_ask put_prefs
        put_my_worker issue_worker_token upload_avatar delete_avatar put_notify_prefs""",
    "본인 읽음 표시 · 반응": "plan_read_comments plan_react_comment mark_change_read baseline_read my_job_seen me_proposal_read",
    "읽거나 미리 보기만 함": "toolchain_check parse_bottleneck parse_urgent_task_api promote_draft_generate plan_preview "
                            "parts_recommend design_view_make generate_thumb generate_personal_thumb baseline_link_preview lab_preview "
                            "schedule_read schedule_find schedule_preview ecount_check parts_ledger_preview part_case_replay copilot_review proposal_places "
                            "planar_view planar_reapply solids_preview fw_chain_draft assembly_preview fab_read sim_preview",
    "내 PC 연결 프로그램끼리의 신호": """
        connect_report report_accounts claim disconnect pending decline download wait_for_job decide login_step ping report
        update_manifest update_file enqueue flash_pending flash_file flash_engine_file""",
    "이미 남긴 일의 알림만 다시 보냄": "retry_notification",
    "계측 원본만 보관함 (결과를 낼 때 결과 기록에 파일 이름 · 지문을 남김)": "lab_upload",
    "바깥 원천(연구소 일정 시트)을 다시 읽어 스냅샷만 바꿈": "sheet_sync_now",
    "본인 주간보고 입력 (제출 시각 · 경로를 입력 기록에 함께 남김)": "submit_weekly",
    "본인만 보는 제출 전 주간보고 초안 (판 번호 · 고친 칸 · 경로를 초안 기록에 함께 남김)": "edit_weekly_draft split_weekly_draft",
    "내 주간보고 AI 작성 설정 · 「내 AI로 작성」 (본인만 보는 값, 실행은 예약 실행 기록에 남김)":
        "put_weekly_ai_settings generate_weekly_draft answer_weekly_question revise_weekly_draft decide_weekly_proposal",
    "입력을 모아 초안 파일만 새 판으로 만듦 (판 번호 · 만든 사람을 초안 기록에 남김)": "make_weekly_draft",
    "양식 복사본에 고정 시험 줄만 넣어 보는 시험 파일 (원본 · 팀 초안 판본은 바뀌지 않음, 만든 사람 · 시각을 시험 기록에 남김)": "weekly_template_trial",
    "따로 있는 감사 기록 · 원장에 남음": "vault_upload vault_revoke vault_visibility answer_commitment_action check_commitment_action "
                                  "add_project_commitment_event",
    "AI 가 다시 계산하는 업무 성향": "admin_refresh_work_profiles",
    "절차 질문 · 답변 평가 · 검토 닫기 (질문 기록 표에 질문자 · 시각 · 평가자 · 처리자를 함께 남김)":
        "ask_procedure rate_procedure_answer close_procedure_review",
    "AI 관측 기록 자체 (비교 실행은 실행자 · 시각을, 판정은 판정자 · 시각을 관측 기록에 함께 남김)": "ai_observe_run ai_observe_verdict",
    "정밀 검사 솔리드 · 검사 기록 자체 (솔리드는 판 번호 · 고친 사람 · 시각을, 검사 기록은 그때의 솔리드 판 · 지문 · 기록자를 함께 남기고 지우지 않음)":
        "solids_add solids_put solids_delete solid_record solid_recheck",
    "조립 경로 · 시뮬레이션 기록 자체 (AP-n 은 그때의 솔리드 판 · 지문 · 단계 · 기록자를, SIM-n 은 조건 · 결과 지문 · 기록자를 함께 남기고 지우지 않음, 감사 기록에도 남김 — ADR 101)":
        "assembly_record sim_record sim_rerun",
    "내 비서 카드 · 제안 숨김 · 습관 답 · 기억 지우기 (본인만 보는 값)": "assistant_prefs assistant_hide assistant_unhide assistant_offer assistant_forget",
    "본인만 보는 개인 초안 (팀 기록은 바뀌지 않음, 4.86.0)": "keep_my_edit_draft drop_my_edit_draft",
    "비서 일정 저장 · 변경 · 취소 (만든 사람 · 시각 · 취소한 사람을 일정 기록에 남기고 감사 기록에도 남김. 취소해도 지우지 않음)":
        "schedule_create schedule_move schedule_cancel",
    "나의 워크스페이스 개인방 · 갈래 · 방 기억 (본인만 보는 개인 자료, 팀 변경 이력에 남기지 않음 — ADR 083)":
        " ".join(["me_room_start", "me_room_patch", "me_room_delete", "me_room_restore", "me_room_draft", "me_room_read", "me_room_send",
                  "me_room_regenerate", "me_room_edit", "me_room_select", "me_room_fork", "me_room_stop", "me_room_memory_add",
                  "me_room_memory_patch", "me_room_memory_forget", "me_room_memory_forget_all"]),
    "개인방 자료 올리기 · 다시 올리기 · 치우기 · 보내기 전 미리보기 (본인만 보는 개인 자료, 팀 변경 이력에 남기지 않음 — ADR 091)":
        "me_asset_upload me_asset_table me_asset_retry me_asset_delete me_room_preview",
    "팀에 제안 미리보기 (보내기 전 본인만 보는 사본 준비, 팀 변경 이력에 남기지 않음. 보내기 · 철회는 아이디어방 의견 이력에 남김 — ADR 092)":
        "me_handoff_preview",
    "팀장 1:1 질문 · 상담 메모 (작성한 팀장만 보는 자료, 팀 변경 이력에 남기지 않음 — ADR 089)": "add_lead_note delete_lead_note",
    "팀장 지원 약속 · 근거 정정 (지원 · 정정 표에 요청자 · 받는 사람 · 답 · 판단 사유 · 시각을 남기고, 약속과 정정 판단은 감사 기록에도 남김 — ADR 089)":
        "add_lead_support close_lead_support answer_my_support request_my_correction decide_lead_correction",
    "평면 검토 기록 · 재검사 · 결정 (기록 표에 만든 사람 · 시각 · 근거판 · 칸 값을 남기고 감사 기록에도 남김. 기준판은 바꾸지 않음 — ADR 094)":
        "planar_record planar_recheck planar_decide",
    "구매 건 · ERP 대응표 · 이카운트 등록 (건 · 표마다 판 번호 · 고친 사람 · 시각, 등록은 작업 기록에 보낸 사람 · 결과를 남기고 감사 기록에도 남김)":
        "erp_map_put erp_item_link purchase_open purchase_edit purchase_table purchase_rows purchase_draft purchase_codes purchase_external "
        "ecount_sync ecount_purchase ecount_job_resolve",
    "운영 전환 스위치 · 시범 명단 · 중지 징후 (전후 상태 · 바꾼 사람 · 이유를 전환 기록에 남기고 감사 기록에도 남김, ADR 095)":
        "rollout_set rollout_pilot rollout_signal",
    "본인 화면 세대 선택 · 이전 화면 대화를 개인방에 보관 (본인만 보는 값 · 개인 자료, ADR 095)": "set_my_ui keep_conversation",
}


def test_every_write_route_is_recorded_or_explained(client):
    """새 저장 주소를 만들면 여기서 막힌다. 이력을 남기고 RECORDED 에 넣거나, 남기지 않는 이유를 적는다."""
    routes = {r.endpoint.__name__ for r in client.app.routes
              if {"POST", "PUT", "PATCH", "DELETE"} & set(getattr(r, "methods", None) or ())}
    explained = {name for names in NOT_RECORDED.values() for name in names.split()}
    assert not explained & set(RECORDED)
    assert routes - set(RECORDED) - explained == set(), "변경 이력을 남길지 정하지 않은 저장 주소"
    assert (set(RECORDED) | explained) - routes == set(), "없어진 주소"


# ================================================================ 5. 기록 모듈
THING = Entity("thing", "물건", "info", "things", (
    Field("title", "제목"), Field("n", "개수"), Field("who", "담당자", "person"),
    Field("state", "상태", "choice", {"a": "대기", "b": "진행"}, first="a"), Field("tags", "표시", "list")))


@pytest.fixture
def store(tmp_path):
    log = ChangeLog(tmp_path / "x.db")
    conn = db_connect(tmp_path / "x.db")
    with conn:
        conn.execute("CREATE TABLE things(id TEXT PRIMARY KEY, title TEXT, n INTEGER, who TEXT, state TEXT DEFAULT 'a', "
                     "tags TEXT DEFAULT '[]', project_id TEXT DEFAULT 'p1')")
        conn.execute("CREATE TABLE users(email TEXT PRIMARY KEY, display_name TEXT, role TEXT, slack_user_id TEXT, is_active INTEGER)")
        conn.execute("INSERT INTO users VALUES ('kim@example.com', '김연구', 'member', 'UKIM', 1)")

    def run(sql: str, *args, key: str = "t1", **at) -> None:
        with conn, tracking(conn, THING.at(key, **at)):
            conn.execute(sql, args)
    yield log, conn, run
    conn.close()
    log.close()


def test_store_and_history_commit_together(store):
    log, conn, run = store
    with acting(KIM, via="dashboard"):
        run("INSERT INTO things(id, title, n) VALUES ('t1', '나사', 3)")
        with pytest.raises(sqlite3.Error):
            run("INSERT INTO things(id, title) VALUES ('t1', '중복')")
        with pytest.raises(RuntimeError):
            with conn, tracking(conn, THING.at("t1")):
                conn.execute("UPDATE things SET n = 9")
                raise RuntimeError("저장 실패")
    got, _ = log.list()
    assert [r["verb"] for r in got] == ["등록"] and conn.execute("SELECT n FROM things").fetchone()[0] == 3
    assert diff(got[0]) == {"개수": ("", "3")}  # 처음 상태 「대기」 와 제목은 등록 줄에 되풀이하지 않는다


def test_values_read_as_words_and_names_stay_as_they_were(store):
    log, conn, run = store
    with acting("KIM@example.com"):
        run("INSERT INTO things(id, title) VALUES ('t1', '나사')")
        run("UPDATE things SET who = 'kim@example.com', state = 'b', tags = ?", json.dumps(["방수", "kim@example.com"]))
    with conn:
        conn.execute("UPDATE users SET display_name = '김연구 수석' WHERE email = 'kim@example.com'")
    changed, made = log.list()[0]
    assert diff(changed) == {"담당자": ("", "김연구"), "상태": ("대기", "진행"), "표시": ("", "방수, 김연구")}
    assert made["actor"] == {"email": KIM, "name": "김연구", "role": "member"}  # 그때 이름 그대로
    assert log.name_of(KIM) == "김연구 수석"


def test_ai_derived_and_unknown_people(store):
    log, conn, run = store
    run("INSERT INTO things(id, title) VALUES ('t1', '나사')")
    unknown = log.list()[0][0]
    assert unknown["actor"]["name"] == "" and unknown["via"] == "system"  # 모르면 비워 둔다
    with acting(slack_user_id="UKIM", via="slack"), by_ai("HW Eng"):
        run("UPDATE things SET n = 1")
        with by_person():
            run("UPDATE things SET n = 2")
        with derived("따라 맞춤"):
            run("UPDATE things SET n = 3")
    everything, _ = log.list(auto=True)
    auto, person, ai = everything[:3]
    assert (ai["by_ai"], ai["agent"], ai["actor"]["name"], ai["via"]) == (True, "HW Eng", "김연구", "slack")
    assert not person["by_ai"] and auto["auto"] == "따라 맞춤"
    assert [r["id"] for r in log.list()[0]] == [person["id"], ai["id"], unknown["id"]]
    assert [r["id"] for r in log.list(actor="ai", auto=True)[0]] == [auto["id"], ai["id"]]
    with acting(slack_user_id="UNOBODY", via="slack"):
        run("UPDATE things SET n = 4")
    assert log.list()[0][0]["actor"] == {"email": "", "name": "", "role": ""}


def test_actor_crosses_the_mcp_boundary(store):
    log, _conn, run = store
    with acting(KIM, via="dashboard"), by_ai("Researcher"), derived("이유"):
        sent = json.loads(json.dumps(change_log.outgoing()))
    with change_log.incoming(sent):
        run("INSERT INTO things(id, title) VALUES ('t1', '나사')")
    got = log.list(auto=True)[0][0]
    assert (got["actor"]["name"], got["agent"], got["auto"], got["via"]) == ("김연구", "Researcher", "이유", "dashboard")
    with change_log.incoming(None):  # 외부 AI 도구가 직접 부르면 사람을 지어내지 않는다
        run("UPDATE things SET n = 1")
    assert log.list()[0][0]["actor"]["name"] == ""


def test_share_token_never_reaches_the_history(client):
    pid = new_room(client, h=L)
    client.engine.ops.create_share({"token": "secret-token-123", "title": "부분 공유", "artifact_ids": ["a", "b"], "project_id": pid,
                                    "html_path": "x", "md_path": "", "created_by": LEAD, "removed_lines": 0,
                                    "expires_at": "2026-12-29T00:00:00+00:00"})
    assert client.engine.ops.revoke_share("secret-token-123")
    dump = json.dumps(rows(client, project_id=pid), ensure_ascii=False)
    assert "공유 링크" in dump and "2건" in dump and "secret-token" not in dump


async def test_slack_people_are_recorded_by_their_dashboard_name(settings):
    """Slack 에서 누른 사람은 Slack ID 로 팀원을 찾아 같은 이름으로 남긴다."""
    engine = make_engine(settings)
    engine.ops.upsert_user(KIM, display_name="김연구", role="member", slack_user_id="UKIM")
    with acting(slack_user_id="UKIM", via="slack"):
        engine.ops.upsert_item(item_type="meeting", project_id="", title="회의", due_date="2026-12-28")
    row = engine.changes.list(allowed=["view_milestones_meetings"])[0][0]
    assert (row["actor"]["email"], row["actor"]["name"], row["via"]) == (KIM, "김연구", "slack")
    await engine.close()

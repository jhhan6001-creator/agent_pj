"""Engine 3.1.0 / Platform 3.1.0 · RD-AX 3.0 Phase 2: 합의형 과제 계획 (Living Project Blueprint) · GPS.
- 킥오프(최종 산출물 계약) → AI 맞춤 단계 초안(SSE) → 팀원 편집 · 의견 · AI 재정리 → 확정(Lock vN) · 개정 판본
- 단일 진실 원천 4곳: GPS 바 · 일정 · 달력(마일스톤) · 내 담당 단계 · 에이전트 프롬프트 <current_plan_gps>
- 기존 과제는 계획 없이 그대로, 「맞춤 계획으로 전환」은 트랙 진행 상태를 이어 받는다.
모든 데이터는 합성 값이며 실제 API 를 부르지 않는다."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.copilot import CopilotCtx, ToolResult
from core.plan_architect import (MILESTONE_MARK, PlanConflict, PlanDraftLLM, PlanError, PlanStore, current_stage,
                                 preset_stages, schedule_dates)
from core.rbac import PERMISSIONS
from core.schemas import Actor, IncomingEvent

from .conftest import make_engine

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "dashboard" / "src"
TUNNEL = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7"}
LEAD = "lead@example.com"
KIM = "kim@example.com"
LEE = "lee@example.com"
LEAD_H = {**TUNNEL, "Cf-Access-Authenticated-User-Email": LEAD}
KIM_H = {**TUNNEL, "Cf-Access-Authenticated-User-Email": KIM}


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def sse_events(text: str) -> list[tuple[str, dict]]:
    out = []
    for block in text.split("\n\n"):
        lines = block.strip().split("\n")
        if len(lines) < 2:
            continue
        out.append((lines[0][len("event: "):], json.loads(lines[1][len("data: "):])))
    return out


# ---------------------------------------------------------------- 버전 · 권한
def test_versions_310():
    v = tomllib.loads((ROOT / "core" / "versions.toml").read_text(encoding="utf-8"))
    pkg = json.loads((ROOT / "dashboard" / "package.json").read_text(encoding="utf-8"))
    lock = json.loads((ROOT / "dashboard" / "package-lock.json").read_text(encoding="utf-8"))
    py = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    ver = lambda x: tuple(int(n) for n in x.split("."))  # noqa: E731 — 3.1.0 이후 판본에서도 유지
    assert ver(v["engine"]) >= (3, 1, 0) and ver(v["platform"]) >= (3, 1, 0)
    assert v["platform"] == pkg["version"] == lock["version"] == lock["packages"][""]["version"] == py["project"]["version"]
    assert "## 3.1.0" in (ROOT / "docs" / "CHANGELOG_ENGINE.md").read_text(encoding="utf-8")
    assert "## 3.1.0" in (ROOT / "docs" / "CHANGELOG_PLATFORM.md").read_text(encoding="utf-8")


def test_edit_project_plans_permission_everywhere():
    assert PERMISSIONS["edit_project_plans"][1:] == (True, True)
    perms = json.loads((ROOT / "config" / "permissions.json").read_text(encoding="utf-8"))
    assert perms["lead"]["edit_project_plans"] and perms["member"]["edit_project_plans"]
    assert '"edit_project_plans"' in read("api/client.ts")


# ---------------------------------------------------------------- 저장소 단위
@pytest.fixture
def store(tmp_path):
    return PlanStore(tmp_path / "plan.db")


def _three(store: PlanStore, pid: str = "p1") -> dict:
    return store.create(pid, deliverable_kind="tangible", final_deliverable="[합성] 발진 보드 2매",
                        stages=[{"title": "사양 정의", "owner_discipline": "planner", "due_date": "2027-01-10"},
                                {"title": "보드 제작", "owner_discipline": "hw", "owner_email": KIM, "due_date": "2027-01-20"},
                                {"title": "측정", "owner_discipline": "hw", "owner_email": LEE, "due_date": "2027-01-30"}])


def test_store_create_edit_move_delete_and_validation(store):
    plan = _three(store)
    assert plan["status"] == "draft" and plan["version"] == 1 and [s["seq"] for s in plan["stages"]] == [1, 2, 3]
    with pytest.raises(PlanConflict):
        _three(store)  # 과제당 계획 하나
    plan = store.add_stage("p1", {"title": "열해석", "owner_discipline": "me"}, after_seq=1)
    assert [s["title"] for s in plan["stages"]] == ["사양 정의", "열해석", "보드 제작", "측정"]
    sid = plan["stages"][1]["stage_id"]
    plan = store.move_stage("p1", sid, "down")
    assert [s["title"] for s in plan["stages"]][1:3] == ["보드 제작", "열해석"]
    plan = store.update_stage("p1", sid, {"title": "열해석 시뮬레이션", "due_date": "1/15", "status": "done"})
    st = next(s for s in plan["stages"] if s["stage_id"] == sid)
    assert st["title"] == "열해석 시뮬레이션" and st["due_date"].endswith("-01-15") and st["status"] == "todo"  # 진행 상태는 구조 편집으로 못 바꾼다
    plan, _ = store.delete_stage("p1", sid)
    assert [s["seq"] for s in plan["stages"]] == [1, 2, 3]
    for bad in ({"title": ""}, {"title": "x", "owner_discipline": "sales"}, {"title": "x", "due_date": "언젠가"},
                {"title": "x", "owner_email": "no-at"}):
        with pytest.raises(PlanError):
            store.add_stage("p1", bad)
    for _ in range(9):
        store.add_stage("p1", {"title": "추가"})
    with pytest.raises(PlanError):
        store.add_stage("p1", {"title": "13번째"})


def test_store_stale_base_conflict(store):
    plan = _three(store)
    old = plan["updated_at"]
    store.update_header("p1", {"summary": "[합성] 흐름"}, base=old)
    with pytest.raises(PlanConflict) as exc:
        store.update_stage("p1", plan["stages"][0]["stage_id"], {"title": "남의 판"}, base=old)
    assert exc.value.current["summary"] == "[합성] 흐름"


def test_lock_snapshot_progress_and_reopen_as_next_version(store):
    _three(store)
    plan = store.lock("p1", actor=LEAD)
    assert plan["status"] == "locked" and plan["locked_by"] == LEAD and plan["stages"][0]["status"] == "active"
    assert [r["version"] for r in plan["revisions"]] == [1]
    with pytest.raises(PlanConflict):
        store.lock("p1", actor=LEAD)
    # 진행 표시와 바통은 판본을 올리지 않는다
    plan = store.set_progress("p1", plan["stages"][0]["stage_id"], "blocked")
    assert plan["version"] == 1 and plan["status"] == "locked"
    plan, done, nxt = store.handoff("p1")
    assert done["seq"] == 1 and nxt["seq"] == 2 and nxt["status"] == "active" and plan["version"] == 1
    assert current_stage(plan["stages"])["seq"] == 2
    # 구조 변경은 v2 개정 협의로 연다 (v1 스냅숏은 남는다)
    plan = store.update_stage("p1", plan["stages"][2]["stage_id"], {"title": "측정 · 판정"})
    assert plan["version"] == 2 and plan["status"] == "reviewing" and plan["locked_by"] == ""
    assert store.revision("p1", 1)["plan"]["stages"][2]["title"] == "측정"
    plan = store.lock("p1", actor=LEAD)
    assert plan["version"] == 2 and [r["version"] for r in plan["revisions"]] == [2, 1]
    assert next(s for s in plan["stages"] if s["seq"] == 2)["status"] == "active"  # 진행 중 단계는 그대로


def test_lock_requires_final_deliverable_and_stages(store):
    store.create("p2")
    with pytest.raises(PlanError):
        store.lock("p2", actor=LEAD)
    store.update_header("p2", {"final_deliverable": "[합성] 보고서"})
    with pytest.raises(PlanError):
        store.lock("p2", actor=LEAD)


def test_schedule_dates_spread_to_target_or_cumulative():
    from datetime import date

    d = schedule_dates([5, 5, 10], start=date(2027, 1, 1), target="2027-01-21")
    assert d == ["2027-01-06", "2027-01-11", "2027-01-21"]
    assert schedule_dates([3, 4], start=date(2027, 1, 1)) == ["2027-01-04", "2027-01-08"]


def test_preset_follows_track_disciplines():
    st = preset_stages("circuit_device", "[합성] 보드")
    assert len(st) >= 4 and st[0]["owner_discipline"] == "planner" and any(s["owner_discipline"] == "hw" for s in st)
    assert "[합성] 보드" in st[-1]["stage_deliverable"]


# ---------------------------------------------------------------- 엔진 연결 · GPS
def test_gps_text_only_for_agreed_plan_and_injected_first(settings):
    eng = make_engine(settings)
    eng.ops.upsert_user(KIM, slack_user_id="UKIM", display_name="김민수", role="member")
    pid = "p_gps"
    project = eng.bb.get_project(pid, "[합성] GPS 과제")
    _three(eng.plans.store, pid)
    assert eng.plan_gps_text(pid) == ""  # 초안은 에이전트 맥락에 넣지 않는다
    eng.plans.store.lock(pid, actor=LEAD)
    eng.plans.store.handoff(pid)
    txt = eng.plan_gps_text(pid)
    assert txt.startswith("<current_plan_gps>") and "2/3단계 · 보드 제작" in txt and "김민수(회로)" in txt
    assert "완료 기준(다음 단계 전환 조건)" in txt and "바통" not in txt  # Engine 3.3.0 용어 통일
    ev = IncomingEvent(event_id="e1", project_id=pid, thread_id="t1", source="web",
                       actor=Actor(id="u", name="u", role="lead"), message="[합성] 회로 검토")
    assert eng.router.build_prompt(project, ev).startswith("<current_plan_gps>")
    up = eng.runner.build_user_prompt(project, "[합성] 지시", [])
    assert up.startswith("<current_plan_gps>")
    assert eng.reviewer.plan_gps_fn is not None


def test_sync_milestones_links_updates_and_dismisses(settings):
    eng = make_engine(settings)
    pid = "p_ms"
    eng.bb.get_project(pid, "[합성] 일정 과제")
    _three(eng.plans.store, pid)
    assert eng.plans.sync_milestones(pid)["skipped"]  # 초안은 달력에 올리지 않는다
    eng.plans.store.lock(pid, actor=LEAD)
    res = eng.plans.sync_milestones(pid, actor=LEAD)
    assert res["synced"] == 3
    stages = eng.plans.store.stages(eng.plans.store.header(pid)["plan_id"])
    items = {i["id"]: i for i in eng.ops.list_items(project_id=pid, item_type="milestone")}
    first = items[stages[0]["linked_milestone_id"]]
    assert first["title"] == "1단계 · 사양 정의" and first["status"] == "in_progress" and first["agenda_or_notes"].startswith(MILESTONE_MARK)
    assert items[stages[1]["linked_milestone_id"]]["owner_email"] == KIM
    # 단계 진행 → 마일스톤 상태, 단계 삭제 → 마일스톤 취소(기록 보존), 재동기화해도 중복 없음
    eng.plans.store.handoff(pid)
    _, gone = eng.plans.store.delete_stage(pid, stages[2]["stage_id"])
    eng.plans.dismiss_milestone(gone, pid)
    eng.plans.sync_milestones(pid)
    after = {i["id"]: i for i in eng.ops.list_items(project_id=pid, item_type="milestone")}
    assert after[stages[0]["linked_milestone_id"]]["status"] == "done"
    assert after[stages[2]["linked_milestone_id"]]["status"] == "dismissed"
    assert len(after) == 3


def test_ai_draft_falls_back_to_preset_when_llm_fails(settings):
    eng = make_engine(settings)
    pid = "p_fb"
    eng.bb.get_project(pid, "[합성] 대체 과제")
    eng.plans.store.create(pid, final_deliverable="[합성] 보고서")

    async def boom(*a, **k):
        raise RuntimeError("no key")

    eng.llm.generate_structured = boom  # type: ignore[assignment]
    out = asyncio.run(eng.plans.generate_draft_plan(pid, target_date="2027-03-01", email=KIM))
    assert out["mode"] == "preset" and len(out["stages"]) >= 3 and out["stages"][-1]["due_date"] == "2027-03-01"


# ---------------------------------------------------------------- API
@pytest.fixture
def client(settings):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(KIM, slack_user_id="UKIM", display_name="김민수", role="member", discipline="hw")
    engine.ops.upsert_user(LEE, slack_user_id="ULEE", display_name="이지영", role="member", discipline="me")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def _kickoff(client, kind="tangible") -> str:
    r = client.post("/api/projects/kickoff", headers=LEAD_H, json={
        "name": "[합성] GaN 발진 소형화", "purpose": "[합성] 효율 확인", "deliverable_kind": kind,
        "final_deliverable": "[합성] 효율 85% 보드 2매", "target_date": "2027-02-26", "references": "[합성] 사내 메모"})
    assert r.status_code == 200, r.text
    assert r.json()["lifecycle_stage"] == "IDEA" and r.json()["plan"]["stages"] == []
    return r.json()["project_id"]


def test_kickoff_then_streamed_draft(client):
    r = client.post("/api/projects/kickoff", headers=LEAD_H, json={"name": "x", "final_deliverable": " "})
    assert r.status_code == 400
    pid = _kickoff(client)
    n = len(client.engine.llm.calls)
    r = client.post(f"/api/projects/{pid}/plan/draft", headers=LEAD_H, json={"target_date": "2027-02-26"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    evs = sse_events(r.text)
    kinds = [e for e, _ in evs]
    assert kinds[0] == "status" and kinds.count("stage") == 3 and kinds[-1] == "done"
    done = evs[-1][1]
    assert done["mode"] == "llm" and [s["title"] for s in done["plan"]["stages"]][1] == "[MOCK] 회로 설계 · 보드 제작"
    assert done["plan"]["stages"][-1]["due_date"] == "2027-02-26" and done["gps"]["agreed"] is False
    call = client.engine.llm.calls[n]
    assert call["schema"] == "PlanDraftLLM"
    costs = client.engine.telemetry.list_events(pid, limit=20)
    assert any(e.get("agent_id") == "plan_architect" for e in costs)
    # 같은 과제 플로 · 개요서 경로는 그대로 동작한다
    assert client.get(f"/api/projects/{pid}/flow", headers=LEAD_H).status_code == 200


def test_member_edits_comments_but_cannot_lock_and_lead_locks_with_calendar_sync(client):
    pid = _kickoff(client)
    client.post(f"/api/projects/{pid}/plan/draft", headers=LEAD_H, json={})
    plan = client.get(f"/api/projects/{pid}/plan", headers=KIM_H).json()
    assert plan["can_edit"] and not plan["can_lock"]
    p = plan["plan"]
    sid = p["stages"][1]["stage_id"]
    r = client.put(f"/api/projects/{pid}/plan/stages/{sid}", headers=KIM_H,
                   json={"owner_email": KIM, "due_date": "2027-02-05", "base": p["updated_at"]})
    assert r.status_code == 200 and r.json()["plan"]["stages"][1]["owner_name"] == "김민수"
    stale = client.put(f"/api/projects/{pid}/plan/stages/{sid}", headers=KIM_H, json={"title": "늦은 편집", "base": p["updated_at"]})
    assert stale.status_code == 409
    r = client.post(f"/api/projects/{pid}/plan/comments", headers=KIM_H,
                    json={"body": "[합성] 보드 제작 전에 열해석이 먼저 필요합니다", "stage_id": sid})
    assert r.json()["plan"]["open_comments"] == 1 and r.json()["plan"]["comments"][0]["author_name"] == "김민수"
    assert client.post(f"/api/projects/{pid}/plan/lock", headers=KIM_H, json={}).status_code == 403
    r = client.post(f"/api/projects/{pid}/plan/lock", headers=LEAD_H, json={})
    assert r.status_code == 200
    out = r.json()
    assert out["plan"]["status"] == "locked" and out["gps"]["agreed"] and out["gps"]["position"] == 1
    ms = client.engine.ops.list_items(project_id=pid, item_type="milestone")
    assert len(ms) == 3 and all(m["agenda_or_notes"].startswith(MILESTONE_MARK) for m in ms)
    assert any(m["owner_email"] == KIM and m["due_date"] == "2027-02-05" for m in ms)
    # 바통 → 내 담당 단계 (내 업무 데스크 최우선 칸)
    client.post(f"/api/projects/{pid}/plan/handoff", headers=KIM_H)
    mine = client.get("/api/me/plan-stages", headers=KIM_H).json()["stages"]
    assert [s["stage_id"] for s in mine] == [sid] and mine[0]["project_name"] == "[합성] GaN 발진 소형화"
    assert client.get("/api/me/plan-stages", headers={**TUNNEL, "Cf-Access-Authenticated-User-Email": LEE}).json()["stages"] == []


def test_ai_revise_resolves_comments_and_reopens_locked_plan(client):
    pid = _kickoff(client)
    client.post(f"/api/projects/{pid}/plan/draft", headers=LEAD_H, json={})
    assert client.post(f"/api/projects/{pid}/plan/ai-revise", headers=KIM_H, json={}).status_code == 400  # 반영할 의견 없음
    client.post(f"/api/projects/{pid}/plan/lock", headers=LEAD_H, json={})
    client.post(f"/api/projects/{pid}/plan/comments", headers=KIM_H, json={"body": "[합성] 검토 단계 하나 더"})
    r = client.post(f"/api/projects/{pid}/plan/ai-revise", headers=KIM_H, json={})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["resolved"] == 1 and out["plan"]["version"] == 2 and out["plan"]["status"] == "reviewing"
    assert any("의견 반영" in s["title"] for s in out["plan"]["stages"])
    assert out["plan"]["open_comments"] == 0 and out["plan"]["comments"][-1]["author_name"] == "RD-AX AI"
    assert out["gps"]["agreed"]  # v2 협의 중에도 진행 기준은 유지
    # 초안 다시 만들기는 확정본을 덮지 않는다
    assert client.post(f"/api/projects/{pid}/plan/draft", headers=LEAD_H, json={}).status_code == 409


def test_convert_existing_project_keeps_track_and_maps_progress(client):
    eng = client.engine
    eng.bb.get_project("p_old", "[합성] 기존 과제")
    assert client.get("/api/projects/p_old/plan", headers=LEAD_H).json()["plan"] is None
    r = client.post("/api/projects/p_old/plan/convert", headers=KIM_H, json={"final_deliverable": "[합성] 시제품 보드"})
    assert r.status_code == 200
    plan = r.json()["plan"]
    assert plan["deliverable_kind"] == "tangible" and len(plan["stages"]) >= 4 and plan["status"] == "draft"
    assert client.post("/api/projects/p_old/plan/convert", headers=KIM_H, json={}).status_code == 409
    assert client.get("/api/projects/p_old/flow", headers=LEAD_H).status_code == 200  # 트랙 흐름은 그대로


def test_hidden_project_and_missing_permission_are_refused(client):
    pid = _kickoff(client)
    client.engine.ops.set_project_private(pid, True)
    assert client.get(f"/api/projects/{pid}/plan", headers=KIM_H).status_code == 403
    client.engine.ops.set_project_private(pid, False)
    r = client.put("/api/admin/permissions", json={"member": {"edit_project_plans": False}}, headers=LEAD_H)
    assert r.status_code == 200
    assert client.post(f"/api/projects/{pid}/plan/comments", headers=KIM_H, json={"body": "x"}).status_code == 403
    assert client.get(f"/api/projects/{pid}/plan", headers=KIM_H).json()["can_edit"] is False


def test_copilot_update_plan_tool_returns_confirm_not_direct_change(client):
    eng = client.engine
    pid = _kickoff(client)
    seen = []

    async def start(p, m):
        seen.append(m)
        return {}

    ctx = CopilotCtx(email=KIM, role="member", display_name="김민수", discipline="hw", can=lambda k: True,
                     visible=lambda p: True, projects=[], start_command=start, synthesize_urgent=start, milestones=[])
    res = asyncio.run(eng.plans.copilot_revise(ctx, pid, "기구 목업은 2주 안에"))
    assert isinstance(res, ToolResult)
    acts = [e["data"] for e in res.events]
    assert acts[0]["type"] == "navigate" and acts[0]["tab"] == "plan"
    confirm = acts[1]
    assert confirm["type"] == "confirm_action" and confirm["path"] == f"/api/projects/{pid}/plan/ai-revise"
    assert not seen and eng.plans.store.get(pid)["comments"] == []  # 확인 전에는 아무것도 바꾸지 않는다
    deny = CopilotCtx(email=KIM, role="member", display_name="", discipline="", can=lambda k: k != "edit_project_plans",
                      visible=lambda p: True, projects=[], start_command=start, synthesize_urgent=start, milestones=[])
    with pytest.raises(PermissionError):
        asyncio.run(eng.plans.copilot_revise(deny, pid, "x"))
    assert "plan\\/ai-revise" in read("api/client.ts")


def test_mock_plan_schema_is_known():
    from core.llm_clients import MockLLMClient

    out, _ = asyncio.run(MockLLMClient().generate_structured("claude", "m", "s", "<final_deliverable kind=\"무형 산출물\">x</final_deliverable>", PlanDraftLLM))
    assert 3 <= len(out.stages) <= 7 and out.stages[0].title.startswith("[MOCK]")


# ---------------------------------------------------------------- 화면 (문자열 검사)
def test_dashboard_plan_screens_wired():
    ws = read("pages/ProjectWorkspace.tsx")
    assert '"plan"' in ws and "<ProjectGpsBanner" in ws and "<PlanReviewBoard" in ws and "<TrackStepper" in ws and "<BriefView" in ws
    assert 'const overview = curSub === "brief";' in ws
    assert "overview && gpsBar && (mobile ?" in ws  # 개요에서 데스크톱·모바일 모두 진행 요약을 볼 수 있다
    assert ws.index('<PageTabs label="과제 화면"') < ws.index("overview && gpsBar && (mobile ?")
    board = read("components/PlanReviewBoard.tsx")
    for s in ("AI에게 의견 반영해 계획 재정리", "프로세스 확정 (Lock v", "단계 완료 · 다음 전환", "맞춤 계획으로 전환", "status === 409"):
        assert s in board, s
    assert "ArrowUp" in board and "ArrowDown" in board
    banner = read("components/ProjectGpsBanner.tsx")
    assert "최종 산출물" in banner and "현재 집중 TASK" in banner and "맞춤 계획으로 전환" in banner
    modal = read("components/NewProjectKickoffModal.tsx")
    # 4.30.0 (ADR 050): 초점과 대화상자 역할은 모든 창이 함께 쓰는 SheetDialog 가 맡는다
    frame = read("components/SheetDialog.tsx")
    assert "<SheetDialog" in modal and "useSheet(" in modal
    assert "useDialogFocus(box" in frame and "ref={box}" in frame and 'role="dialog"' in frame
    assert "유형 산출물" in modal and "무형 산출물" in modal and "api.planDraft" in modal
    home = read("pages/StatusHome.tsx")
    assert "NewProjectKickoffModal" in home and 'requestProjectTab(id, "plan")' in home

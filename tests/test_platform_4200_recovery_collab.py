"""Platform 4.20.0 · Engine 4.10.0: 깨진 계획 재사용 차단 · 새 계획 미리보기, 협조 요청 동시 의견 · 일정 반영 대기.
모든 자료는 합성 값이고 모델 호출은 모의 클라이언트다."""
from __future__ import annotations

import json
import sqlite3
import threading
import time

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.collab_requests import CollabAndInputsStore
from core.llm_clients import LLMClient, LLMError
from core.schemas import Actor, Artifact, IncomingEvent, SummaryCard, TaskPlan
from core.text_integrity import garbled_in, is_garbled, plan_damage

from .conftest import make_engine

TUNNEL = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7"}
LEAD, KIM, PARK = "lead@example.com", "kim@example.com", "park@example.com"
H = {e: {**TUNNEL, "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, KIM, PARK)}
PID = "p_tooth"


def garble(text: str) -> str:
    """UTF-8 답변을 한글 Windows 문자표로 잘못 읽은 모양."""
    return text.encode("utf-8").decode("cp949", errors="replace")


@pytest.fixture
def client(settings):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="한팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(KIM, display_name="김민수", role="member", discipline="hw")
    engine.ops.upsert_user(PARK, display_name="박지은", role="member", discipline="me")
    engine.bb.get_project(PID, "[합성] 음파 칫솔 시제품")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


# ------------------------------------------------------------------ 한글 손상 판정
@pytest.mark.parametrize("text", [
    "배터리 30일 사용을 만족하는 구동 회로와 펌웨어 구현안을 작성하라.",
    "출력 15 mA ± 5 %, 42 ℃ 이하, 10 µF · 4.7 Ω", "STM32G031 PWM 20 kHz", "硏究開發 計劃 檢討", "試験計画を確認する", "",
])
def test_normal_text_is_not_flagged(text):
    assert not is_garbled(text)


def test_garbled_korean_is_flagged_per_line_and_per_task():
    bad = garble("배터리 30일 사용을 만족하는 구동 회로 구현안을 작성하라.")
    assert is_garbled(bad)
    assert garbled_in({"a": ["정상 문장입니다. " * 40 + "\n" + bad]})  # 긴 정상 글에 묻히지 않는다
    plan = {"intent_summary": "정상 요약", "subtasks": [{"task_id": "t1", "instruction": "정상 지시문"},
                                                    {"task_id": "t2", "instruction": bad}]}
    d = plan_damage(plan)
    assert d["damaged"] and d["task_ids"] == ["t2"] and not d["summary"]
    assert plan_damage(plan, bad)["request_damaged"]


# ------------------------------------------------------------------ 깨진 계획 재사용 차단
def damaged_run(engine, *, request: str = "", thread: str = "web_1") -> str:
    """통과한 전략 결과 1건과 실패한 기획 단계가 있는, 계획 글이 깨진 실행."""
    plan = {"tier": "tier1_targeted", "intent_summary": garble("음파 칫솔 기획과 전략 검토를 진행한다"), "subtasks": [
        {"task_id": "t1", "agent_id": "planner", "instruction": garble("사용자 가설과 성공 기준을 정리하라"), "depends_on": []},
        {"task_id": "t2", "agent_id": "strategist", "instruction": garble("규제와 시장 위험을 검토하라"), "depends_on": []}]}
    if request:
        plan["_request"] = request
    run_id = engine.telemetry.start_run(PID, thread, plan)
    aid = f"art_{PID}_business_v1"
    art = engine.bb.save_artifact(Artifact(
        artifact_id=aid, project_id=PID, artifact_type="business", author=Actor(id="strategist", name="전략", role="ai_agent"),
        author_model="mock:test", status="verified", summary=SummaryCard(headline="규제 위험 2건", key_findings=["표시 광고"]),
        content_path=str(engine.settings.workspace_dir / PID / "artifacts" / f"{aid}.md")), content="# 전략 검토")
    engine.telemetry.record_event({"run_id": run_id, "project_id": PID, "agent_id": "strategist", "task_id": "t2",
                                   "status": "passed", "message": "완료", "data": {"artifact_id": art.artifact_id}})
    engine.telemetry.record_event({"run_id": run_id, "project_id": PID, "agent_id": "planner", "task_id": "t1",
                                   "status": "failed", "message": "PC에서 확인할 수 있는 답변을 받지 못했습니다."})
    engine.telemetry.finish_run(run_id, "error")
    return run_id


def test_damaged_plan_cannot_be_retried_or_rerun_and_no_model_is_called(client, monkeypatch):
    run_id = damaged_run(client.engine, request="음파 칫솔 기획과 전략 검토해줘")
    calls = []
    monkeypatch.setattr(client.engine, "_run_task", lambda *a, **k: calls.append(a))
    assert client.post(f"/api/projects/{PID}/runs/{run_id}/retry", headers=H[LEAD]).status_code == 409
    assert client.post(f"/api/projects/{PID}/runs/{run_id}/tasks/t1/rerun", headers=H[LEAD]).status_code == 409
    # Slack 버튼처럼 엔진을 바로 불러도 막는다
    res = client.portal.call(client.engine.retry_run, PID, run_id)
    assert res.kind == "blocked" and "새 계획 미리보기" in res.message
    assert client.portal.call(client.engine.rerun_task, PID, run_id, "t2").kind == "blocked"
    assert calls == [] and len(client.engine.telemetry.list_runs(PID)) == 1


def test_work_gps_reports_failed_role_cause_kept_result_and_next_action(client):
    run_id = damaged_run(client.engine, request="음파 칫솔 기획과 전략 검토해줘")
    flow = client.get(f"/api/projects/{PID}/flow", headers=H[LEAD]).json()
    h = flow["health"]
    assert h["run_id"] == run_id and h["damaged"] and not h["can_retry"] and h["can_preview"]
    assert [(f["agent_id"], f["kind"]) for f in h["failed"]] == [("planner", "empty")]
    assert [(p["title"], p["needs_check"]) for p in h["preserved"]] == [("규제 위험 2건", True)]
    assert h["request"] == {"text": "음파 칫솔 기획과 전략 검토해줘", "source": "recorded"}
    assert h["route"]["where"] and "비용" in h["route"]["billing"]
    assert flow["last_intent"] == ""  # 깨진 글을 제목으로 쓰지 않는다
    pipe = client.get(f"/api/projects/{PID}/pipeline", headers=H[LEAD]).json()
    assert pipe["health"]["can_retry"] is False and "_request" not in pipe["run"]["plan"]


def test_healthy_failed_run_can_still_be_retried(client):
    eng = client.engine
    plan = {"tier": "tier1_targeted", "intent_summary": "회로 검토", "subtasks": [
        {"task_id": "t1", "agent_id": "planner", "instruction": "성공 기준을 정리하라", "depends_on": []}]}
    run_id = eng.telemetry.start_run(PID, "web_1", plan)
    eng.telemetry.record_event({"run_id": run_id, "project_id": PID, "agent_id": "planner", "task_id": "t1",
                                "status": "failed", "message": "내 PC AI 답변을 과제 형식으로 읽지 못했습니다."})
    eng.telemetry.finish_run(run_id, "error")
    h = client.get(f"/api/projects/{PID}/flow", headers=H[LEAD]).json()["health"]
    assert h["can_retry"] and not h["damaged"] and h["failed"][0]["kind"] == "format" and "request" not in h
    assert client.post(f"/api/projects/{PID}/runs/{run_id}/plan-preview", headers=H[LEAD], json={}).status_code == 409


def wait_preview(client, preview_id):
    for _ in range(100):
        v = client.get(f"/api/projects/{PID}/plan-previews/{preview_id}", headers=H[LEAD]).json()
        if v["status"] != "running":
            return v
        time.sleep(0.05)
    raise AssertionError("미리보기가 끝나지 않았습니다")


def test_new_plan_is_previewed_first_then_runs_once_without_reusing_old_results(client, monkeypatch):
    eng = client.engine
    run_id = damaged_run(eng, request="배터리 30일 음파 칫솔 PoC 제안해줘")
    seen = []

    async def fake_run_plan(project_id, thread_id, plan, completed, attachments, on_progress, **kw):
        from core.engine import EngineResult
        seen.append((plan, dict(completed), kw.get("request")))
        return EngineResult("completed", "끝", project_id, thread_id)

    monkeypatch.setattr(eng, "_run_plan", fake_run_plan)
    r = client.post(f"/api/projects/{PID}/runs/{run_id}/plan-preview", headers=H[LEAD], json={})
    assert r.status_code == 200, r.text
    pid = r.json()["preview_id"]
    v = wait_preview(client, pid)
    assert v["status"] == "ready" and v["steps"] and v["request"] == "배터리 30일 음파 칫솔 PoC 제안해줘"
    assert seen == []  # 확인 전에는 직군 작업을 시작하지 않는다
    first = client.post(f"/api/projects/{PID}/plan-previews/{pid}/run", headers=H[LEAD])
    second = client.post(f"/api/projects/{PID}/plan-previews/{pid}/run", headers=H[LEAD])
    assert first.status_code == 200 and second.status_code in (200, 409)
    for _ in range(100):
        if seen and not eng.is_busy(PID):
            break
        time.sleep(0.05)
    assert len(seen) == 1 and seen[0][1] == {} and seen[0][2] == "배터리 30일 음파 칫솔 PoC 제안해줘"


def test_request_of_older_runs_is_found_in_the_same_thread(client):
    client.engine.bb.log_event(IncomingEvent(event_id="e1", project_id=PID, thread_id="web_9", source="web",
                                             actor=Actor(id="web_lead", name="한팀장", role="lead"), message="옛 요청 원문"))
    damaged_run(client.engine, thread="web_9")
    h = client.get(f"/api/projects/{PID}/flow", headers=H[LEAD]).json()["health"]
    assert h["request"] == {"text": "옛 요청 원문", "source": "thread"}


def test_new_garbled_plan_is_not_stored_or_executed(client, monkeypatch):
    eng = client.engine

    async def bad_route(project, event):
        return TaskPlan.model_validate({"tier": "tier1_targeted", "intent_summary": garble("전략 검토를 진행한다"), "subtasks": [
            {"task_id": "t1", "agent_id": "strategist", "instruction": garble("규제와 시장 위험을 검토하라")}]}), {}

    monkeypatch.setattr(eng.router, "route", bad_route)
    ev = IncomingEvent(event_id="e2", project_id=PID, thread_id="web_2", source="web",
                       actor=Actor(id="web_lead", name="한팀장", role="lead"), message="전략 검토해줘")
    res = client.portal.call(eng.handle_event, ev)
    assert res.kind == "blocked"
    run = eng.telemetry.latest_run(PID)
    assert run["status"] == "error" and not garbled_in(run["plan"]) and run["plan"]["_request"] == "전략 검토해줘"
    h = client.get(f"/api/projects/{PID}/flow", headers=H[LEAD]).json()["health"]
    assert h["damaged"] and h["failed"][0]["kind"] == "garbled" and h["request"]["text"] == "전략 검토해줘"


def test_gate_with_damaged_plan_keeps_waiting(client):
    eng = client.engine
    run_id = damaged_run(eng)
    project = eng.bb.get_project(PID)
    project.pending_human_gate = {"kind": "escalation", "run_id": run_id, "thread_id": "web_1", "completed": {},
                                  "plan": eng.telemetry.get_run(run_id)["plan"], "escalations": []}
    eng.bb.save_project(project)
    assert client.portal.call(eng.resume, PID, "approve").kind == "blocked"
    assert eng.bb.get_project(PID).pending_human_gate["kind"] == "escalation"


def test_garbled_answer_from_personal_pc_is_rejected(settings):
    job = {"system": "s", "user": "규제 위험을 정리하라"}
    LLMClient._reject_garbled("정상 답변 15 mA", job)
    with pytest.raises(LLMError, match="한글이 깨져"):
        LLMClient._reject_garbled(garble("규제 위험은 두 가지로 표시 광고와 인증 기간이다"), job)
    quoted = garble("이 글자를 복원해 주세요 부탁드립니다")
    LLMClient._reject_garbled(quoted, {"system": "s", "user": quoted})  # 깨진 글을 물어본 경우의 인용


# ------------------------------------------------------------------ 협조 요청: 동시 의견 · 일정 반영
def new_collab(client, **over):
    body = {"assignee_email": PARK, "title": "방수 도면 검토", "due_date": "2026-12-26", **over}
    r = client.post(f"/api/projects/{PID}/collab-requests", headers=H[LEAD], json=body)
    assert r.status_code == 200, r.text
    return r.json()


def respond(client, who, cid, **body):
    return client.post(f"/api/collab-requests/{cid}/respond", headers=H[who], json=body)


def test_concurrent_comments_from_two_connections_are_all_kept(client):
    col = new_collab(client)
    other = CollabAndInputsStore(client.engine)  # 다른 프로세스처럼 연결을 따로 연다
    errors = []

    def write(store, who, n):
        try:
            for i in range(n):
                store.respond_collab(col["id"], actor_email=who, action="comment", note=f"{who}-{i}", request_id=f"{who}-{i}")
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    ts = [threading.Thread(target=write, args=(s, w, 15)) for s, w in ((client.engine.collab, LEAD), (other, PARK))]
    [t.start() for t in ts]
    [t.join() for t in ts]
    other.close()
    assert errors == []
    got = client.engine.collab.get_collab(col["id"])
    notes = [r["note"] for r in got["responses"] if r["action"] == "comment"]
    assert sorted(notes) == sorted(f"{w}-{i}" for w in (LEAD, PARK) for i in range(15))
    assert [r["note"] for r in json.loads(got["responses_json"])] == [r["note"] for r in got["responses"]]
    assert got["version"] == col["version"]  # 의견은 다른 사람의 수락을 막지 않는다


def test_resent_request_is_recorded_and_announced_once(client, monkeypatch):
    col = new_collab(client)
    notices = []
    monkeypatch.setattr(client.engine.events, "broadcast", lambda e: notices.append(e) if e["type"] == "personal_notice" else None)
    for _ in range(3):
        r = respond(client, PARK, col["id"], action="accept", request_id="tap-1", expected_version=col["version"])
        assert r.status_code == 200 and r.json()["status"] == "accepted"
    assert [x["action"] for x in r.json()["responses"]] == ["request", "accept"]
    assert len(notices) == 1 and "일정과 할 일에 올렸습니다" in notices[0]["message"]


def test_stale_screen_gets_conflict_instead_of_overwriting(client):
    col = new_collab(client)
    assert respond(client, PARK, col["id"], action="accept", expected_version=col["version"]).status_code == 200
    r = respond(client, LEAD, col["id"], action="cancel", expected_version=col["version"])
    assert r.status_code == 409 and "다른 사람이 먼저" in r.json()["detail"]["message"]  # 4.21.0: 지금 상태 · 늦게 온 조작을 함께 준다
    assert client.engine.collab.get_collab(col["id"])["status"] == "accepted"


def test_schedule_failure_keeps_agreement_and_never_claims_registration(client, monkeypatch):
    eng = client.engine
    col = new_collab(client)
    real = eng.ops.upsert_item

    def broken(**kw):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(eng.ops, "upsert_item", broken)
    notices = []
    monkeypatch.setattr(eng.events, "broadcast", lambda e: notices.append(e.get("message", "")))
    got = respond(client, PARK, col["id"], action="accept", request_id="a1").json()
    assert got["status"] == "accepted" and got["schedule_state"] == "pending" and got["status_label"] == "수락됨 · 일정 반영 대기"
    assert not any("올렸습니다" in n or "등록되었습니다" in n for n in notices)
    assert client.post(f"/api/collab-requests/{col['id']}/schedule", headers=H[PARK]).status_code == 503
    desk = client.get("/api/me/morning-desk", headers=H[PARK]).json()
    assert "일정 반영 대기" in next(f for f in desk["focus"] if f["ref"].get("collab_id") == col["id"])["why"]
    # 복구되면 같은 요청을 다시 보내거나 「일정 다시 등록」으로 일정만 이어서 처리한다
    monkeypatch.setattr(eng.ops, "upsert_item", real)
    again = respond(client, PARK, col["id"], action="accept", request_id="a1").json()
    assert again["schedule_state"] == "synced" and len(again["responses"]) == 2
    items = [m for m in eng.ops.list_items(project_id=PID) if m["source"] == "collab"]
    assert [(m["id"], m["due_date"], m["owner_email"]) for m in items] == [(again["linked_milestone_id"], "2026-12-26", PARK)]
    assert sum("등록되었습니다" in n for n in notices) == 2  # 받은 사람과 요청한 사람에게 한 번씩


def test_schedule_is_not_marked_done_when_calendar_differs(client, monkeypatch):
    eng = client.engine
    col = new_collab(client)
    real = eng.ops.upsert_item
    monkeypatch.setattr(eng.ops, "upsert_item", lambda **kw: real(**{**kw, "due_date": "2026-12-01"}))
    assert respond(client, PARK, col["id"], action="accept").json()["schedule_state"] == "pending"


def test_renegotiation_keeps_confirmed_date_visible_to_both(client):
    col = new_collab(client)
    respond(client, PARK, col["id"], action="accept")
    got = respond(client, PARK, col["id"], action="propose", proposed_due_date="2026-12-29", note="시료 지연").json()
    assert (got["status"], got["confirmed_due"], got["proposed_due_date"]) == ("discussing", "2026-12-26", "2026-12-29")
    assert got["turn_text"] == "현재 12월 26일 유지 · 12월 29일 제안 중 · 한팀장님 답변 대기"
    assert client.engine.ops.get_item(got["linked_milestone_id"])["due_date"] == "2026-12-26"
    park = client.get("/api/me/morning-desk", headers=H[PARK]).json()
    mine = [f for f in park["focus"] if f["ref"].get("collab_id") == col["id"]]
    assert len(mine) == 1 and mine[0]["due_date"] == "2026-12-26" and "29일 제안 중" in mine[0]["why"]
    assert [c["id"] for c in park["collab_waiting"]] == [col["id"]] and park["collab_requests"] == []
    lead = client.get("/api/me/morning-desk", headers=H[LEAD]).json()
    assert [c["id"] for c in lead["collab_requests"]] == [col["id"]]
    # 요청자가 동의한 뒤에만 달력이 바뀐다
    done = respond(client, LEAD, col["id"], action="agree").json()
    assert done["confirmed_due"] == "2026-12-29" and done["schedule_state"] == "synced"
    assert client.engine.ops.get_item(done["linked_milestone_id"])["due_date"] == "2026-12-29"


def test_agreeing_to_a_note_only_proposal_does_not_reuse_an_old_round_date(client):
    col = new_collab(client)
    respond(client, PARK, col["id"], action="propose", proposed_due_date="2026-12-29")
    respond(client, LEAD, col["id"], action="counter", proposed_due_date="2026-12-28")
    respond(client, PARK, col["id"], action="accept")
    respond(client, PARK, col["id"], action="propose", note="재질을 바꾸고 싶습니다")
    assert respond(client, LEAD, col["id"], action="agree").json()["confirmed_due"] == "2026-12-28"


def test_two_requests_with_same_title_get_their_own_schedule(client):
    a, b = new_collab(client), new_collab(client, due_date="2026-12-30")
    ids = {respond(client, PARK, x["id"], action="accept").json()["linked_milestone_id"] for x in (a, b)}
    assert len(ids) == 2
    respond(client, LEAD, a["id"], action="cancel")
    open_items = [m for m in client.engine.ops.list_items(project_id=PID) if m["source"] == "collab" and m["status"] != "dismissed"]
    assert [m["due_date"] for m in open_items] == ["2026-12-30"]


def test_collab_rows_from_earlier_versions_are_migrated(settings, tmp_path):
    """4.19.0 까지의 표(responses_json 묶음 · 새 열 없음)를 그대로 열 수 있다."""
    settings.ensure_dirs()
    old = [{"id": "cr_1", "actor_email": LEAD, "actor_name": "한팀장", "action": "request", "note": "", "proposed_due_date": "2026-12-26", "created_at": "2026-12-20T00:00:00+00:00"},
           {"id": "cr_2", "actor_email": PARK, "actor_name": "박지은", "action": "accept", "note": "가능합니다", "proposed_due_date": "", "created_at": "2026-12-20T01:00:00+00:00"}]
    con = sqlite3.connect(settings.db_path)
    con.execute("CREATE TABLE collab_requests (id TEXT PRIMARY KEY, project_id TEXT NOT NULL, stage_id TEXT NOT NULL DEFAULT '', "
                "requester_email TEXT NOT NULL, requester_name TEXT NOT NULL DEFAULT '', assignee_email TEXT NOT NULL, "
                "assignee_name TEXT NOT NULL DEFAULT '', title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', "
                "due_date TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending', responses_json TEXT NOT NULL DEFAULT '[]', "
                "linked_milestone_id TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
    for cid, raw in (("col_a", json.dumps(old, ensure_ascii=False)), ("col_b", "깨진 JSON")):
        con.execute("INSERT INTO collab_requests VALUES (?, ?, '', ?, '한팀장', ?, '박지은', '도면 검토', '', '2026-12-26', "
                    "'accepted', ?, '', '2026-12-20', '2026-12-20')", (cid, PID, LEAD, PARK, raw))
    con.commit()
    con.close()
    for _ in range(2):  # 다시 켜도 의견이 두 배가 되지 않는다
        engine = make_engine(settings)
        got = engine.collab.get_collab("col_a")
        assert [r["note"] for r in got["responses"]] == ["", "가능합니다"]
        # 일정이 실제로 연결되지 않은 옛 수락은 등록 완료로 보이지 않는다
        assert got["confirmed_due"] == "2026-12-26" and got["schedule_state"] == "pending"
        assert engine.collab.get_collab("col_b")["responses"] == []
        engine.collab.close()

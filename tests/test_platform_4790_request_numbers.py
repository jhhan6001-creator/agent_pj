"""Platform 4.79.0: 공통 요청 번호 · 작업-결과 재연결 (5.0 설계안 작업 단위 04, ADR 079). 계정 · 과제 · 지시는 합성이다."""
from __future__ import annotations

import asyncio
import threading
import time

import pytest
from fastapi.testclient import TestClient

from core import request_numbers as rn
from core.api_server import create_app
from core.background_jobs import INTERRUPTED_MESSAGE, BackgroundJobs, check_state
from core.engine import EngineResult

from .conftest import make_engine
from .screen_code import needs_node, run_screen

LEAD, KIM, LEE = "lead@example.com", "kim@example.com", "lee@example.com"
RID, RID2 = "rq_0123456789abcdef", "rq_fedcba9876543210"


def _h(email: str, rid: str = "") -> dict[str, str]:
    h = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": email}
    return {**h, rn.HEADER: rid} if rid else h


# ---------------------------------------------------------------- 번호 규약 (순수)
def test_request_number_shape_and_where_it_comes_from():
    assert rn.clean(RID) == RID and rn.clean("  " + RID + " ") == RID
    for bad in ("", "short", "a" * 81, "rq_한글번호입니다요", "rq 0123456789", "-rq0123456789"):
        assert rn.clean(bad) == ""
    assert rn.pick({rn.HEADER: RID}, {"request_id": RID2}) == RID  # 헤더가 먼저
    assert rn.pick({rn.HEADER: "bad"}, {"request_id": RID2}) == RID2  # 틀린 헤더는 없는 것
    assert rn.pick({}, {"client_request_id": RID2}) == RID2  # 1.22.0 사진 업로드 이름도 받는다
    assert rn.pick(None, None) == ""


def test_fingerprint_ignores_key_order_and_outer_spaces_only():
    assert rn.fingerprint({"a": " 조사해 줘 ", "b": 1}) == rn.fingerprint({"b": 1, "a": "조사해 줘"})
    assert rn.fingerprint({"a": "조사해 줘"}) != rn.fingerprint({"a": "조사해 줘요"})
    assert rn.fingerprint({"a": "x", "empty": ""}) == rn.fingerprint({"a": "x"})


def test_gate_same_number_same_content_once_other_content_refused(settings):
    settings.ensure_dirs()
    engine = make_engine(settings)
    gate = rn.RequestGate(engine.ops)
    assert gate.claim("job", KIM, "P1", "", {"m": 1}) is None  # 번호 없음 = 종전처럼
    first = gate.claim("job", KIM, "P1", RID, {"m": "가상 지시"})
    assert first.fresh
    assert gate.claim("job", KIM, "P1", RID, {"m": "가상 지시"}).state == "pending"
    gate.finish(first, {"job_id": "bg_1"})
    again = gate.claim("job", KIM, "P1", RID, {"m": "가상 지시"})
    assert again.state == "done" and again.response == {"job_id": "bg_1"}
    assert gate.claim("job", KIM, "P1", RID, {"m": "다른 지시"}).state == "reused"
    assert gate.claim("job", LEE, "P1", RID, {"m": "가상 지시"}).fresh  # 다른 사람 번호와 섞이지 않는다
    assert gate.claim("job", KIM, "P2", RID, {"m": "가상 지시"}).fresh  # 다른 과제
    failed = gate.claim("design", KIM, "P1", RID, {"t": "x"})
    gate.release(failed)
    assert gate.claim("design", KIM, "P1", RID, {"t": "x"}).fresh  # 실패한 접수는 같은 번호로 다시


# ---------------------------------------------------------------- 작업함 보관 · 재시작 · 확인 상태
def test_jobs_survive_restart_and_running_ones_are_marked_interrupted(tmp_path):
    db = tmp_path / "jobs.db"
    bg = BackgroundJobs(db_path=db)
    done = bg.start(owner="KIM@example.com", project_id="P1", title="[가상] 방열 조사", request_id=RID)
    bg.finish(done["job_id"], ok=True, message="완료", result_url="/static/workspace/P1/out.pptx", run_id="run_a",
              result_kind="completed")
    gate = bg.start(owner=KIM, project_id="P1", title="[가상] 승인 대기 작업")
    bg.finish(gate["job_id"], ok=True, run_id="run_b", result_kind="gate")
    running = bg.start(owner=KIM, project_id="P2", title="[가상] 도는 중", request_id=RID2)

    again = BackgroundJobs(db_path=db)  # 서버 재시작
    mine = {j["job_id"]: j for j in again.for_owner(KIM)}
    assert set(mine) == {done["job_id"], gate["job_id"], running["job_id"]}
    assert mine[done["job_id"]]["result_url"] == "/static/workspace/P1/out.pptx" and mine[done["job_id"]]["run_id"] == "run_a"
    assert mine[done["job_id"]]["check_state"] == "to_check"
    assert mine[gate["job_id"]]["check_state"] == "needs_review"
    stopped = mine[running["job_id"]]
    assert stopped["status"] == "failed" and stopped["interrupted"] and stopped["message"] == INTERRUPTED_MESSAGE
    assert again.running_count(KIM) == 0  # 성공으로 꾸미지 않는다
    assert again.for_request(KIM, RID2)["job_id"] == running["job_id"] and again.for_request(LEE, RID2) is None
    assert again.by_run(KIM) == {"run_a": done["job_id"], "run_b": gate["job_id"]} and again.by_run(LEE) == {}
    assert all("owner" not in j for j in mine.values())


def test_seen_only_by_owner_only_after_finish_and_review_stays(tmp_path):
    events: list[dict] = []
    bg = BackgroundJobs(notify=events.append, db_path=tmp_path / "jobs.db")
    a = bg.start(owner=KIM, project_id="P1", title="[가상] 보고서")
    assert bg.mark_seen(a["job_id"], KIM)["check_state"] == "running"  # 도는 중에는 바꾸지 않는다
    bg.finish(a["job_id"], ok=True)
    assert bg.mark_seen(a["job_id"], LEE) is None  # 남의 작업
    n = len(events)
    seen = bg.mark_seen(a["job_id"], KIM)
    assert seen["check_state"] == "seen" and seen["seen_at"] and len(events) == n + 1  # 다른 기기에도 알린다
    assert bg.mark_seen(a["job_id"], KIM)["seen_at"] == seen["seen_at"] and len(events) == n + 1  # 두 번째는 조용히
    g = bg.start(owner=KIM, project_id="P1", title="[가상] 승인")
    bg.finish(g["job_id"], ok=True, result_kind="gate")
    assert bg.mark_seen(g["job_id"], KIM)["check_state"] == "needs_review"  # 열어도 승인은 남는다
    f = bg.start(owner=KIM, project_id="P1", title="[가상] 실패")
    bg.finish(f["job_id"], ok=False, result_kind="error")
    assert check_state(bg.get(f["job_id"])) == "failed"
    assert BackgroundJobs(db_path=tmp_path / "jobs.db").get(a["job_id"])["seen_at"] == seen["seen_at"]  # 재시작 뒤에도


def test_memory_only_jobs_still_work_without_db():
    bg = BackgroundJobs(max_jobs=2)
    ids = [bg.start(owner=KIM, project_id="P1", title=f"[가상] {i}")["job_id"] for i in range(3)]
    assert bg.get(ids[0]) is None and bg.get(ids[2]) is not None  # 보관소 없이도 최근 건만 메모리에


# ---------------------------------------------------------------- 서버: 새로 고침 · 연속 클릭에도 접수 한 건
@pytest.fixture
def client(settings):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="가상 팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(KIM, display_name="가상 김", role="member", discipline="hw")
    calls: list[str] = []
    release = threading.Event()
    release.set()
    outcome = {"kind": "completed", "run_id": "run_syn"}

    async def fake_handle(event, progress=None):
        calls.append(event.message)
        while not release.is_set():
            await asyncio.sleep(0.01)
        return EngineResult(kind=outcome["kind"], message="[가상] 결과", project_id=event.project_id,
                            thread_id=event.thread_id, run_id=outcome["run_id"])

    engine.handle_event = fake_handle
    with TestClient(create_app(engine)) as c:
        c.engine, c.calls, c.release, c.outcome = engine, calls, release, outcome
        yield c


def _jobs(c, email=LEAD) -> list[dict]:
    r = c.get("/api/me/jobs", headers=_h(email))
    assert r.status_code == 200, r.text
    return r.json()["jobs"]


def _wait_done(c, job_id: str, email=LEAD) -> dict:
    for _ in range(200):
        j = next((x for x in _jobs(c, email) if x["job_id"] == job_id), None)
        if j and j["status"] != "running":
            return j
        time.sleep(0.02)
    raise AssertionError("작업이 끝나지 않았습니다.")


def test_double_click_and_resend_make_one_job(client):
    c = client
    c.release.clear()  # 첫 작업이 도는 중에 다시 누른다
    first = c.post("/api/projects/P1/command", headers=_h(LEAD, RID), json={"message": "[가상] 방열 소재 조사"})
    assert first.status_code == 200 and first.json()["repeated"] is False and first.json()["request_id"] == RID
    again = c.post("/api/projects/P1/command", headers=_h(LEAD, RID), json={"message": "[가상] 방열 소재 조사"})
    assert again.status_code == 200, again.text  # 도는 중인데도 409 가 아니라 처음 작업을 돌려준다
    assert again.json()["repeated"] is True and again.json()["job_id"] == first.json()["job_id"]
    c.release.set()
    _wait_done(c, first.json()["job_id"])
    after = c.post("/api/projects/P1/command", headers=_h(LEAD, RID), json={"message": "[가상] 방열 소재 조사"})
    assert after.json()["job_id"] == first.json()["job_id"]  # 끝난 뒤 같은 번호도 한 건
    body_id = c.post("/api/projects/P1/command", headers=_h(LEAD), json={"message": "[가상] 방열 소재 조사", "request_id": RID})
    assert body_id.json()["job_id"] == first.json()["job_id"]  # 본문 번호도 같은 규약
    assert len(c.calls) == 1 and len([j for j in _jobs(c) if j["title"].startswith("[가상] 방열")]) == 1
    assert _jobs(c)[0]["request_id"] == RID


def test_same_number_other_text_is_refused_and_no_number_keeps_old_behaviour(client):
    c = client
    ok = c.post("/api/projects/P1/command", headers=_h(LEAD, RID), json={"message": "[가상] 첫 지시"})
    _wait_done(c, ok.json()["job_id"])
    bad = c.post("/api/projects/P1/command", headers=_h(LEAD, RID), json={"message": "[가상] 다른 지시"})
    assert bad.status_code == 409 and bad.json()["detail"]["code"] == rn.REUSED
    for _ in range(2):  # 번호 없는 옛 화면은 매번 새로 접수(의도한 반복을 막지 않는다)
        r = c.post("/api/projects/P1/command", headers=_h(LEAD), json={"message": "[가상] 반복 지시"})
        _wait_done(c, r.json()["job_id"])
    assert sum(1 for j in _jobs(c) if j["title"] == "[가상] 반복 지시") == 2


def test_failed_acceptance_frees_the_number(client, monkeypatch):
    c = client
    busy = {"on": True}
    real = c.engine.is_busy
    monkeypatch.setattr(c.engine, "is_busy", lambda pid: busy["on"] or real(pid))
    r = c.post("/api/projects/P1/command", headers=_h(LEAD, RID), json={"message": "[가상] 지시"})
    assert r.status_code == 409 and "실행 중" in r.text  # 접수되지 않았다
    busy["on"] = False
    r = c.post("/api/projects/P1/command", headers=_h(LEAD, RID), json={"message": "[가상] 지시"})
    assert r.status_code == 200 and r.json()["repeated"] is False  # 같은 번호로 다시 보내면 이번에 접수


def test_simultaneous_double_submit_starts_one_job(client):
    c = client
    c.release.clear()
    start = threading.Barrier(2)
    out: list = []

    def send():
        start.wait()
        out.append(c.post("/api/projects/P1/command", headers=_h(LEAD, RID2), json={"message": "[가상] 동시 지시"}))

    ts = [threading.Thread(target=send) for _ in range(2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    c.release.set()
    oks = [r.json()["job_id"] for r in out if r.status_code == 200]
    assert oks and len(set(oks)) == 1  # 한 건. 늦은 쪽은 같은 작업 또는 「접수 중」
    assert all(r.status_code == 200 or r.json()["detail"]["code"] == rn.IN_PROGRESS for r in out)
    assert len(c.calls) == 1


def test_result_links_back_to_job_and_seen_is_mine_only(client):
    c = client
    c.outcome.update(kind="gate", run_id="run_gate")
    r = c.post("/api/projects/P1/command", headers=_h(LEAD, RID), json={"message": "[가상] 승인 필요 작업"})
    job = _wait_done(c, r.json()["job_id"])
    assert job["run_id"] == "run_gate" and job["result_kind"] == "gate" and job["check_state"] == "needs_review"
    items = c.get("/api/me/recent-results", headers=_h(LEAD)).json()["items"]
    assert any(i.get("job_id") == job["job_id"] and i["run_id"] == "run_gate" for i in items)  # 같은 실행을 같은 번호로
    assert c.post(f"/api/me/jobs/{job['job_id']}/seen", headers=_h(KIM)).status_code == 404  # 남의 작업
    assert c.post("/api/me/jobs/bg_none/seen", headers=_h(LEAD)).status_code == 404
    seen = c.post(f"/api/me/jobs/{job['job_id']}/seen", headers=_h(LEAD)).json()["job"]
    assert seen["seen_at"] and seen["check_state"] == "needs_review"  # 열어 봐도 승인은 남는다
    c.outcome.update(kind="completed", run_id="run_ok")
    r = c.post("/api/projects/P1/command", headers=_h(LEAD, RID2), json={"message": "[가상] 보고서"})
    done = _wait_done(c, r.json()["job_id"])
    assert done["check_state"] == "to_check"
    assert c.post(f"/api/me/jobs/{done['job_id']}/seen", headers=_h(LEAD)).json()["job"]["check_state"] == "seen"
    kim_items = c.get("/api/me/recent-results", headers=_h(KIM)).json()["items"]
    assert not any(i.get("job_id") for i in kim_items)  # 남이 건 작업의 번호는 붙지 않는다


def test_plan_preview_run_and_design_take_the_same_number(client, monkeypatch):
    c = client
    r1 = c.post("/api/projects/P1/plan-previews/pv_none/run", headers=_h(LEAD, RID))
    assert r1.status_code == 409  # 미리보기가 없으면 접수되지 않는다
    assert c.post("/api/projects/P1/plan-previews/pv_none/run", headers=_h(LEAD, RID)).status_code == 409  # 「접수 중」이 아니라 같은 사유
    c.engine.bb.get_project("P1", "가상 과제")
    monkeypatch.setattr(c.engine, "design_basis", lambda pid: (type("A", (), {"artifact_id": "art_syn"})(), ""))
    made: list[str] = []

    async def fake_design(pid, tid, tech, art, progress=None):
        made.append(tech)
        return EngineResult(kind="completed", message="[가상] 설계", project_id=pid, run_id="run_design")

    monkeypatch.setattr(c.engine, "design_from_research", fake_design)
    c.release.clear()
    d1 = c.post("/api/projects/P1/design", headers=_h(LEAD, RID), json={"message": "[가상] 확정 기술"})
    d2 = c.post("/api/projects/P1/design", headers=_h(LEAD, RID), json={"message": "[가상] 확정 기술"})
    assert d1.status_code == 200, d1.text
    assert d2.status_code == 200 and d2.json()["repeated"] and d2.json()["job_id"] == d1.json()["job_id"]
    done = _wait_done(c, d1.json()["job_id"])
    assert done["run_id"] == "run_design" and made == ["[가상] 확정 기술"]


# ---------------------------------------------------------------- 화면: 번호 고르기 · 확인 상태
@needs_node
def test_screen_reuses_number_until_its_job_finishes():
    got = run_screen({"lib/requestNumber.ts": "pickRequestId, digest, newRequestId"}, """(() => {
      let n = 0; const make = () => 'rq_new' + (++n);
      const book = { k: { id: 'rq_old00001', at: 1000 }, j: { id: 'rq_job00001', at: 1000, job: 'bg_1' } };
      return {
        same: pickRequestId(book, 'k', 2000, () => false, make),
        stale: pickRequestId(book, 'k', 1000 + 16 * 60 * 1000, () => false, make),
        other: pickRequestId(book, 'x', 2000, () => false, make),
        running: pickRequestId(book, 'j', 2000, () => false, make),
        finished: pickRequestId(book, 'j', 2000, (id) => id === 'bg_1', make),
        d1: digest('command\\u0001P1\\u0001가상'), d2: digest('command\\u0001P1\\u0001가상'), d3: digest('command\\u0001P2\\u0001가상'),
        id: newRequestId(),
      };
    })()""")
    assert got["same"] == {"id": "rq_old00001", "reused": True}
    assert got["stale"]["reused"] is False and got["other"]["reused"] is False
    assert got["running"] == {"id": "rq_job00001", "reused": True}
    assert got["finished"]["reused"] is False  # 끝난 작업의 같은 내용 = 일부러 다시 시키는 새 작업
    assert got["d1"] == got["d2"] != got["d3"] and len(got["d1"]) == 16
    assert rn.clean(got["id"]) == got["id"] and got["id"].startswith("rq_")  # 서버 규약에 맞는 모양


@needs_node
def test_screen_check_state_follows_server():
    got = run_screen({"lib/jobsSeen.ts": "jobCheck, jobsToCheck"}, """(() => {
      const j = (o) => ({ job_id: 'x', project_id: 'P1', title: '', kind: 'report', thread_id: '', source: 'web', message: '',
                          started_at: '', finished_at: '', status: 'done', ...o });
      const list = [j({ check_state: 'seen' }), j({ check_state: 'needs_review', seen_at: 't' }), j({ status: 'running' }),
                    j({ status: 'failed', seen_at: 't' }), j({ status: 'failed' }), j({}), j({ needs_review: true })];
      return { states: list.map(jobCheck), count: jobsToCheck(list) };
    })()""")
    assert got["states"] == ["seen", "needs_review", "running", "failed", "failed", "to_check", "needs_review"]
    assert got["count"] == 4  # 검토 남음 2 · 열지 않은 실패 1 · 열지 않은 결과 1


def test_brief_revise_resend_is_one_job(client):
    c = client
    c.engine.bb.get_project("P2", "가상 과제 둘")
    body = {"instruction": "[가상] 목표 전압을 바꿔 줘", "request_id": RID}
    a = c.post("/api/projects/P2/brief/revise", headers=_h(LEAD), json=body)
    b = c.post("/api/projects/P2/brief/revise", headers=_h(LEAD), json=body)
    assert a.status_code == 200, a.text
    assert b.status_code == 200 and b.json()["repeated"] and b.json()["job_id"] == a.json()["job_id"]
    assert b.json()["msg_id"] == a.json()["msg_id"]  # 과제 대화에도 한 줄
    _wait_done(c, a.json()["job_id"])
    assert sum(1 for j in _jobs(c) if j["title"].startswith("개요서 수정")) == 1


# ---------------------------------------------------------------- v1.2 30.1 ④: 중단 뒤 늦게 온 결과
def test_stop_closes_running_jobs_and_late_result_changes_nothing(tmp_path):
    bg = BackgroundJobs(db_path=tmp_path / "jobs.db")
    a = bg.start(owner=KIM, project_id="P1", title="[가상] 비교표")
    other = bg.start(owner=KIM, project_id="P2", title="[가상] 다른 과제")
    stopped = bg.stop_project("P1")
    assert [j["job_id"] for j in stopped] == [a["job_id"]]
    late = bg.finish(a["job_id"], ok=True, run_id="run_late", result_kind="gate")  # 중단 뒤 도착한 승인 대기 결과
    assert late["status"] == "failed" and late["result_kind"] == "cancelled" and late["check_state"] == "failed"
    assert not late["needs_review"] and late["run_id"] == ""
    assert bg.get(other["job_id"])["status"] == "running"  # 다른 과제는 그대로
    c = bg.start(owner=KIM, project_id="P3", title="[가상] 엔진이 중단을 돌려줌")
    assert bg.finish(c["job_id"], ok=True, result_kind="cancelled")["status"] == "failed"  # 접수 ≠ 성공


def test_cancel_route_stops_job_before_late_result(client, monkeypatch):
    c = client
    c.release.clear()
    c.outcome.update(kind="gate", run_id="run_after_stop")
    r = c.post("/api/projects/P1/command", headers=_h(LEAD, RID), json={"message": "[가상] 긴 비교"})
    monkeypatch.setattr(c.engine, "cancel", lambda pid: {"ok": True, "run_id": "run_x", "message": "중단"})
    assert c.post("/api/projects/P1/cancel", headers=_h(LEAD)).status_code == 200
    c.release.set()  # 중단 뒤 결과가 늦게 도착한다
    job = _wait_done(c, r.json()["job_id"])
    time.sleep(0.2)
    job = next(j for j in _jobs(c) if j["job_id"] == job["job_id"])
    assert job["result_kind"] == "cancelled" and job["check_state"] == "failed" and not job["needs_review"]

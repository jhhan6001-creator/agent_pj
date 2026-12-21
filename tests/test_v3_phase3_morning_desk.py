"""Engine 3.2.0 / Platform 3.2.0 · RD-AX 3.0 Phase 3: 출근 첫 화면 「내 업무 데스크」 · 내 백그라운드 AI 작업함 · Connect 대기 개선.
- GET /api/me/morning-desk: 4구역(오늘의 집중 TASK Top 5 · 명령 칩 · 내 과제 GPS · 내 작업함)을 DB 집계만으로 한 번에
- 집중 TASK 카드: 「완료 시 → 다음 단계 · 담당」 + 맥락별 AI 버튼, 비공개 과제 · 권한은 서버에서 먼저 거른다
- 내 작업함: 요청자 본인 작업만 (bg_job 이벤트에 owner → 본인 화면에만)
- Connect: 고정 폴링 대신 상태가 바뀌면 바로 깨우는 신호 + 선택형 롱폴(/jobs/wait). Connect 판본은 그대로
모든 데이터는 합성 값이며 실제 API · Slack · 메일을 부르지 않는다."""
from __future__ import annotations

import asyncio
import json
import sys
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core import connect_jobs
from core.api_server import create_app
from core.background_jobs import BackgroundJobs, guess_kind
from core.connect_jobs import Signal
from core.morning_desk import COMMAND_CHIPS, ai_actions
from core.plan_architect import MILESTONE_MARK

from .conftest import make_engine
from .test_connect import ME, PC, accounts, auth  # noqa: F401
from .test_platform_1170_multi_device import _pc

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
LEE_H = {**TUNNEL, "Cf-Access-Authenticated-User-Email": LEE}


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


# ---------------------------------------------------------------- 버전 · 문서
def test_versions_320_connect_unchanged():
    v = tomllib.loads((ROOT / "core" / "versions.toml").read_text(encoding="utf-8"))
    pkg = json.loads((ROOT / "dashboard" / "package.json").read_text(encoding="utf-8"))
    lock = json.loads((ROOT / "dashboard" / "package-lock.json").read_text(encoding="utf-8"))
    py = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    ver = lambda s: tuple(int(x) for x in s.split("."))  # noqa: E731
    # 3.3.0 부터는 3.2.0 이상 · 동기만 본다 (현재 버전은 test_v33_copilot_desk 가 고정)
    assert ver(v["engine"]) >= (3, 2, 0) and tuple(map(int, v["connect"].split("."))) >= (0, 10, 4)  # 설치본 교체 없이 서버만 바뀐다
    assert ver(v["platform"]) >= (3, 2, 0)
    assert v["platform"] == pkg["version"] == lock["version"] == lock["packages"][""]["version"] == py["project"]["version"]
    for doc in ("CHANGELOG_ENGINE.md", "CHANGELOG_PLATFORM.md"):
        assert "## 3.2.0" in (ROOT / "docs" / doc).read_text(encoding="utf-8")
    status_lines = (ROOT / "docs" / "DEVELOPMENT_STATUS.md").read_text(encoding="utf-8").splitlines()
    assert any(line.startswith("## ") and "Platform 3.2.0 / Engine 3.2.0" in line for line in status_lines)


# ---------------------------------------------------------------- 내 백그라운드 작업함 (단위)
def test_background_jobs_owner_only_order_and_events():
    events: list[dict] = []
    bg = BackgroundJobs(notify=events.append, max_jobs=3)
    a = bg.start(owner="KIM@example.com", project_id="p1", title="[합성] 방열 소재 조사")
    b = bg.start(owner=KIM, project_id="p2", title="[합성] 주간 보고서 초안")
    bg.start(owner=LEE, project_id="p1", title="[합성] 남의 작업")
    assert a["kind"] == "research" and b["kind"] == "report" and a["status"] == "running"
    assert events[0]["type"] == "bg_job" and events[0]["owner"] == KIM and "owner" not in events[0]["job"]
    bg.finish(a["job_id"], ok=True, message="완료")
    bg.finish(a["job_id"], ok=False)  # 이미 끝난 작업은 다시 바뀌지 않는다
    mine = bg.for_owner(KIM)
    assert [j["job_id"] for j in mine] == [b["job_id"], a["job_id"]]  # 진행 중 먼저
    assert mine[1]["status"] == "done" and all("owner" not in j for j in mine)
    assert bg.for_owner(KIM, visible=lambda pid: pid != "p2")[0]["job_id"] == a["job_id"]  # 볼 수 없게 된 과제는 뺀다
    assert bg.for_owner("") == [] and bg.running_count(KIM) == 1
    bg.start(owner=KIM, project_id="p3", title="넘침")
    assert bg.get(a["job_id"]) is None  # 최근 3건만 보관
    assert guess_kind("발표 PPT 만들어") == "ppt" and guess_kind("계획 고쳐줘") == "plan"


def test_ai_actions_follow_context():
    kinds = lambda t: [a["kind"] for a in ai_actions(t)]  # noqa: E731
    assert kinds("[합성] 협력사 견적 회신 확인") == ["mail"]
    assert kinds("[합성] 방열 소재 비교 보고서") == ["report", "research"]
    assert kinds("[합성] 보드 납땜") == ["research"]
    assert ai_actions("[합성] 측정", project_name="[합성] 과제")[0]["prompt"].startswith("빠른 조사: '[합성] 과제'")
    assert [c["label"] for c in COMMAND_CHIPS] == ["오늘 할 일 정리", "주간 보고서 초안", "지연 병목 확인 메일", "최신 기술 빠른 조사"]


# ---------------------------------------------------------------- Connect: 상태 신호 · 롱폴
@pytest.mark.asyncio
async def test_signal_wakes_waiter_from_other_thread_and_times_out():
    sig = Signal()
    assert await sig.wait(0.05) is False
    t0 = time.monotonic()
    threading.Timer(0.05, sig.fire).start()
    assert await sig.wait(5.0) is True
    assert time.monotonic() - t0 < 1.0
    jobs = connect_jobs.Jobs()
    waiter = asyncio.create_task(jobs.signal.wait(5.0))
    await asyncio.sleep(0.01)
    jobs.items["dev"] = object()  # 작업을 넣기만 해도 깨운다
    assert await asyncio.wait_for(waiter, 1.0) is True


def test_long_poll_returns_as_soon_as_a_job_is_queued(accounts):
    c, _ = accounts
    token, device = _pc(c, "DESK-LP")
    t0 = time.monotonic()
    r = c.post(PC + "/jobs/wait?timeout=1", headers=auth(token))
    assert r.status_code == 200 and r.json() == {"ready": False} and time.monotonic() - t0 >= 0.9
    assert c.post(ME + "/devices/" + device + "/jobs", headers=KIM_H, json={"prompt": "[합성] 테스트"}).is_success
    t0 = time.monotonic()
    assert c.post(PC + "/jobs/wait?timeout=20", headers=auth(token)).json() == {"ready": True}
    assert time.monotonic() - t0 < 2.0
    assert c.post(PC + "/jobs/wait", headers=TUNNEL).status_code in (401, 403)  # 등록된 PC만


def test_connect_waits_are_event_driven_not_fixed_sleep():
    src = (ROOT / "core" / "connect_jobs.py").read_text(encoding="utf-8")
    assert "await asyncio.sleep(QUEUE_POLL_S)" not in src and "await asyncio.sleep(0.3)" not in src
    assert "await jobs.signal.wait(QUEUE_POLL_S)" in src and "jobs.signal.fire()" in src


# ---------------------------------------------------------------- 내 업무 데스크 API
@pytest.fixture
def client(settings):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(KIM, slack_user_id="UKIM", display_name="김민수", role="member", discipline="hw")
    engine.ops.upsert_user(LEE, slack_user_id="ULEE", display_name="이지영", role="member", discipline="me")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def _locked_plan(engine, pid: str, name: str) -> None:
    engine.bb.get_project(pid, name)
    engine.plans.store.create(pid, deliverable_kind="tangible", final_deliverable="[합성] 효율 85% 보드 2매", stages=[
        {"title": "사양 정의", "owner_discipline": "planner", "due_date": "2027-01-10"},
        {"title": "방열 소재 비교 검토", "owner_discipline": "hw", "owner_email": KIM, "due_date": "2027-01-20",
         "handoff_criteria": "[합성] 소재 2종 선정"},
        {"title": "기구 시제품", "owner_discipline": "me", "owner_email": LEE, "due_date": "2027-01-30"}])
    engine.plans.store.lock(pid, actor=LEAD)
    engine.plans.store.handoff(pid)  # 1단계 완료 → 2단계(김민수) 진행


def test_morning_desk_focus_handoff_projects_and_privacy(client):
    eng = client.engine
    _locked_plan(eng, "p_desk", "[합성] GaN 발진 소형화")
    _locked_plan(eng, "p_secret", "[합성] 비공개 과제")
    eng.ops.set_project_private("p_secret", True)
    eng.ops.upsert_item(item_type="milestone", title="[합성] 협력사 견적 회신", project_id="p_desk",
                        due_date="2020-01-02", owner_email=KIM)
    eng.ops.upsert_item(item_type="milestone", title="2단계 · 방열 소재 비교 검토", project_id="p_desk",
                        due_date="2020-01-03", owner_email=KIM, agenda_or_notes=f"{MILESTONE_MARK} 계획 단계")

    r = client.get("/api/me/morning-desk", headers=KIM_H)
    assert r.status_code == 200, r.text
    d = r.json()
    assert set(d) >= {"focus", "commands", "projects", "jobs", "elapsed_ms"} and d["elapsed_ms"] < 1500
    stage = next(c for c in d["focus"] if c["kind"] == "stage")
    assert stage["title"] == "2단계 · 방열 소재 비교 검토" and stage["project_id"] == "p_desk"
    assert stage["handoff"]["text"] == "완료 시 → 3단계 · 기구 시제품 · 이지영(기구)" and not stage["handoff"]["final"]
    assert stage["why"] == "완료 기준: [합성] 소재 2종 선정"  # Engine 3.3.0 용어 통일
    assert [a["kind"] for a in stage["actions"]] == ["research", "handoff"]  # 검토 → 조사, 담당 단계 → 단계 완료 · 다음 전환
    over = [c for c in d["focus"] if c["kind"] == "overdue"]
    assert [c["title"] for c in over] == ["[합성] 협력사 견적 회신"]  # 계획이 만든 마일스톤은 단계 카드와 겹치지 않게 뺀다
    assert over[0]["actions"][0]["kind"] == "mail"
    assert d["focus"].index(over[0]) < d["focus"].index(stage)  # 지연이 먼저
    assert all(c["project_id"] != "p_secret" for c in d["focus"])
    assert [p["project_id"] for p in d["projects"]] == ["p_desk"]  # 비공개 과제는 단계 담당이어도 안 보인다
    gps = d["projects"][0]
    assert gps["has_plan"] and gps["final_deliverable"] == "[합성] 효율 85% 보드 2매" and gps["position"] == 2
    assert [s["mine"] for s in gps["stages"]] == [False, True, False] and gps["stages"][1]["is_current"]

    lee = client.get("/api/me/morning-desk", headers=LEE_H).json()
    assert not [c for c in lee["focus"] if c["kind"] in ("stage", "stage_blocked")]  # 아직 내 담당 TASK 아님
    assert lee["projects"][0]["stages"][2]["mine"] and not lee["projects"][0]["stages"][1]["mine"]

    lead = client.get("/api/me/morning-desk", headers=LEAD_H).json()
    assert {p["project_id"] for p in lead["projects"]} <= {"p_desk", "p_secret"}
    assert lead["is_lead"] and len(lead["commands"]) == len(COMMAND_CHIPS)


def test_morning_desk_last_stage_hands_to_final_deliverable(client):
    eng = client.engine
    _locked_plan(eng, "p_last", "[합성] 마지막 단계")
    eng.plans.store.handoff("p_last")  # 3단계(이지영)
    d = client.get("/api/me/morning-desk", headers=LEE_H).json()
    stage = next(c for c in d["focus"] if c["kind"] == "stage")
    assert stage["handoff"]["final"] and stage["handoff"]["text"] == "완료 시 → 최종 산출물 완성: [합성] 효율 85% 보드 2매"


def test_web_command_is_tracked_in_my_jobs_only(client):
    eng = client.engine
    eng.bb.get_project("p_job", "[합성] 작업함 과제")
    r = client.post("/api/projects/p_job/command", headers=LEAD_H, json={"message": "[합성] 방열 소재 조사해줘"})
    assert r.status_code == 200, r.text
    job_id = r.json()["job_id"]
    for _ in range(100):
        jobs = client.get("/api/me/jobs", headers=LEAD_H).json()["jobs"]
        if jobs and jobs[0]["status"] != "running":
            break
        time.sleep(0.05)
    assert jobs[0]["job_id"] == job_id and jobs[0]["project_id"] == "p_job" and jobs[0]["kind"] == "research"
    assert jobs[0]["status"] in ("done", "failed") and "owner" not in jobs[0]
    assert client.get("/api/me/jobs", headers=KIM_H).json() == {"jobs": [], "running": 0}
    desk = client.get("/api/me/morning-desk", headers=LEAD_H).json()
    assert desk["jobs"][0]["job_id"] == job_id


# ---------------------------------------------------------------- 화면
def test_dashboard_desk_tray_and_home_toggle():
    home = read("pages/StatusHome.tsx")
    assert '"내 업무 데스크"' in home and '"팀 전체 현황"' in home and "rdax.homeTab" in home
    assert 'return localStorage.getItem(HOME_TAB_KEY) === "team" ? "team" : "desk"' in home  # 기본값은 내 업무 데스크
    assert "<MorningDesk" in home and home.count("<MorningDesk") == 2  # 데스크톱 · 모바일
    desk = read("components/MorningDesk.tsx")
    assert "api.morningDesk()" in desk and "askCopilot(" in desk and "api.planHandoff(" in desk
    assert "한 번 더 누르면 전환합니다" in desk  # 단계 완료 · 다음 전환은 두 번 눌러야
    assert "<BackgroundJobTray" in desk and 'requestProjectTab(pid, "plan")' in desk
    tray = read("components/BackgroundJobTray.tsx")
    assert "useBgJobs()" in tray and 'requestProjectTab(j.project_id, "flow")' in tray
    bus = read("lib/copilotBus.ts")
    assert "export function askCopilot" in bus and "COPILOT_ASK_EVENT" in bus
    gc = read("components/GlobalCopilot.tsx")
    assert "onCopilotAsk(" in gc and "sendRef.current = send" in gc
    app = read("App.tsx")
    assert 'e.type === "bg_job"' in app and "feedBgJob(e)" in app
    client_ts = read("api/client.ts")
    assert '"/api/me/morning-desk"' in client_ts and '"bg_job"' in client_ts
    for rel in ("components/MorningDesk.tsx", "components/BackgroundJobTray.tsx"):
        src = read(rel)
        for bad in ("text-[9px]", "text-[10px]", "text-[11px]", "text-zinc-600", "text-zinc-700", "h-screen"):
            assert bad not in src, (rel, bad)

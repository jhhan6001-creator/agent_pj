"""Platform 4.30.0 (ADR 050): 화면이 스스로 세고 고르는 것. 화면의 순수 함수를 node 로 돌리고, 목표 비교는 서버의 실제 답을 넣어 잇는다."""
from __future__ import annotations

import json

from core.api_server import spec_diff
from core.schemas import PoCCharter, SummaryCard

from .screen_code import needs_node, run_screen

pytestmark = needs_node


def _js(value) -> str:
    return json.dumps(value, ensure_ascii=False)


# ================================================================ 목표선
def test_goals_stand_on_one_line():
    """단위가 다른 목표를 「목표의 몇 배」로 바꿔 한 줄에 세운다. 추정이 없는 목표도 남기고, 글로 적은 기준은 맨 뒤로 간다."""
    charter = PoCCharter(purpose="합성", proto_budget_krw=20_000_000, target_demo_weeks=8,
                         success_kpis={"표면 온도_℃": 41, "사용감": "끈적이지 않음", "출력 유지율_%": 95})
    card = SummaryCard(headline="합성 회로", key_findings=["합성"],
                       key_metrics={"시제품 비용(원)": 24_000_000, "개발 기간(주)": 6, "표면 온도_℃": 45, "무게_g": 82})
    got = run_screen({"lib/goals.ts": "goals, goalSpan"},
                     f"((d) => {{ const g = goals(d); return {{ g, span: goalSpan(g) }}; }})({_js(spec_diff(charter, {'hw': card}, {'hw': 'HW Eng'}))})")
    rows = {g["key"]: g for g in got["g"]}
    assert [g["key"] for g in got["g"]] == ["budget", "weeks", "kpi-표면 온도_℃", "kpi-출력 유지율_%", "kpi-사용감"]
    assert rows["budget"]["target"] == "2,000만원"
    [cost], [weeks] = rows["budget"]["estimates"], rows["weeks"]["estimates"]
    assert (cost["ratio"], cost["status"], cost["note"]) == (1.2, "WARNING", "예산 20% 초과 (허용 30% 이내)")
    assert (weeks["ratio"], weeks["status"]) == (0.75, "OK")
    assert rows["kpi-출력 유지율_%"]["estimates"] == [] and rows["kpi-사용감"]["scale"] is False
    assert got["span"] == 1.5  # 가장 큰 추정(1.2배)이 들어오는 눈금 끝. 모든 줄이 같은 값을 쓴다


# ================================================================ 근거 눈금
def test_evidence_is_counted_once():
    """근거 하나는 한 묶음에만 든다. 정정되어 쓰지 않는 값은 세지 않고, 출처 미확인은 그 묶음을 골랐을 때만 보인다."""
    def ev(eid, grade, ok=True, superseded="", revision=None):
        return {"id": eid, "evidence_grade": grade, "verified_by_sub_verifier": ok, "superseded_by": superseded, "revision": revision}
    items = [ev("a", "A"), ev("b", "B"), ev("open", "A", ok=False), ev("old", "A", superseded="a"),
             ev("new", "C", ok=False, revision={"status": "pending", "is_new": True}), ev("prev", "C", ok=False, revision={"status": "pending", "is_new": False})]
    got = run_screen({"lib/evidence.ts": "groupEvidence, evidenceRows, evidenceOrder, tickUnit"},
                     f"((all) => ({{ groups: Object.fromEntries(Object.entries(groupEvidence(all)).map(([k, v]) => [k, v.map((e) => e.id)])),"
                     "rows: evidenceRows(all, '').map((e) => e.id), open: evidenceRows(all, 'open').map((e) => e.id),"
                     "live: evidenceOrder(all).live[0].id, old: evidenceOrder(all).old.map((e) => e.id),"
                     f"unit: [1, 100, 101, 250].map((n) => tickUnit(n)) }}))({_js(items)})")
    assert got["groups"] == {"A": ["a"], "B": ["b"], "C": ["prev"], "decide": ["new"], "open": ["open"]}
    assert got["rows"] == ["a", "b", "new", "prev"] and got["open"] == ["open"]
    assert got["live"] == "new" and got["old"] == ["old"]  # 사람이 정할 것이 맨 위
    assert got["unit"] == [1, 1, 2, 3]  # 눈금 하나가 한 건인 것은 백 개까지


# ================================================================ 다음 행동
def test_next_step_is_something_the_reader_can_do():
    """과제 머리의 단추는 내가 할 수 있는 일을 적는다. 승인할 수 없는 사람에게는 기다리는 중이라고 알리고 눈에 띄게 하지 않는다."""
    flow = {"stages": [{"key": "a", "label": "A", "status": "in_progress", "artifact_count": 0, "artifacts": []}], "current_index": 0}
    gps = {"agreed": True, "current": {"stage_id": "s1", "status": "in_progress", "stage_deliverable": "측정표"}, "all_done": False, "done": 0}
    may, base = {"canApprove": True, "canAnswer": True, "canArtifacts": True}, {"flow": flow, "plan": None, "busy": False}
    wait = {"signal": "gate_waiting", "gate_kind": "ppt_approval"}
    ask = {"signal": "ok", "gate_kind": "stage_input"}
    cases = [
        {**base, **may, "project": wait}, {**base, **may, "canApprove": False, "project": wait},
        {**base, **may, "project": ask}, {**base, **may, "canAnswer": False, "project": ask},
        {**base, **may, "busy": True},
        {**base, **may, "plan": {"gps": {**gps, "current": {**gps["current"], "status": "blocked"}}, "plan": {"stages": []}}},
        {**base, **may, "plan": {"gps": gps, "plan": {"stages": []}}},
        {**base, **may, "plan": {"gps": {**gps, "agreed": False}, "plan": {"stages": []}}},
    ]
    got = run_screen({"lib/course.ts": "nextStep"}, f"{_js(cases)}.map((c) => {{ const s = nextStep(c); return [s.label, s.tab, !!s.urgent]; }})")
    assert got == [["승인할 결과 검토", "spec", True], ["팀장 승인을 기다리는 중", "spec", False],
                   ["질문에 답하기", "brief", True], ["답변을 기다리는 중", "brief", False],
                   ["AI 결과를 기다리는 중", "flow", False], ["막힌 이유 확인", "plan", True],
                   ["이번 산출물 준비", "plan", False], ["과제 계획 합의", "plan", False]]


# ================================================================ 같은 색은 같은 뜻
def test_red_means_stopped_until_a_person_acts():
    """병목은 서버가 빨강으로 판정했을 때만 ■, 나머지는 ▲. 끝난 일과 지난 실행에는 색을 남기지 않는다."""
    def bn(alert, status="open"):
        return {"id": "b", "title": "지그 지연 D+5", "start": "2026-12-16", "extendedProps": {"kind": "bottleneck", "alert": alert, "status": status, "d_label": "D+5"}}
    def ms(day, status=""):
        return {"id": "m", "title": "측정표", "start": day, "extendedProps": {"kind": "milestone", "status": status}}
    events = [bn("red"), bn("amber"), bn(None), bn("red", "resolved"), ms("2026-12-19"), ms("2026-12-21"), ms("2026-12-24"), ms("2026-12-19", "done")]
    got = run_screen({"lib/calendar.ts": "eventState"}, f"{_js(events)}.map((e) => {{ const s = eventState(e, '2026-12-21'); return [s.shape, s.tone, s.word]; }})")
    assert got == [["stop", "danger", "5일째"], ["warn", "warn", "5일째"], ["idle", "neutral", "5일째"], ["check", "muted", "해소"],
                   ["run", "danger", "2일 지남"], ["run", "warn", "오늘 마감"], ["run", "accent", ""], ["check", "muted", "완료"]]
    runs = run_screen({"lib/runView.ts": "runState, stepState"},
                      "[runState('gate', true, false), runState('gate', false, false), runState('clarify', true, false), runState('running', true, true), runState('failed', false, false),"
                      " stepState('waiting'), stepState('waiting', { active: false }), stepState('running', { active: false })].map((s) => [s.text, s.tone])")
    assert runs == [["승인 대기", "danger"], ["승인 요청", "muted"], ["답변 대기", "danger"], ["진행 중", "run"], ["실패", "danger"],
                    ["승인 대기", "danger"], ["승인 요청", "muted"], ["중단", "muted"]]



def test_calendar_counts_same_day_and_overnight_events():
    events = [
        {"id": "review", "start": "2026-12-21T09:00:00", "end": "2026-12-21T09:30:00", "allDay": False},
        {"id": "overnight", "start": "2026-12-21T23:00:00", "end": "2026-12-22T00:30:00", "allDay": False},
        {"id": "all-day", "start": "2026-12-21", "end": "2026-12-22", "allDay": True},
    ]
    for event in events:
        event["extendedProps"] = {"kind": "meeting"}
    rows = run_screen({"lib/calendar.ts": "agenda, inDay"}, f"""
      ((items) => {{
        const p = {{ start: '2026-12-21', end: '2026-12-28' }};
        return {{
          firstDay: agenda(items, p, p.start).days[0].items.map((e) => e.id),
          secondDay: items.filter((e) => inDay(e, '2026-12-22')).map((e) => e.id),
        }};
      }})({_js(events)})
    """)
    assert rows == {"firstDay": ["all-day", "review", "overnight"], "secondDay": ["overnight"]}

def test_project_status_puts_the_blocking_thing_first():
    rows = [{"busy": True, "signal": "gate_waiting", "latest_run_status": "running"}, {"busy": False, "signal": "gate_waiting", "latest_run_status": "gate"},
            {"busy": False, "signal": "review_rejected", "latest_run_status": "failed"}, {"busy": False, "signal": "review_rejected", "latest_run_status": "completed"},
            {"busy": False, "signal": "ok", "latest_run_status": "completed"}]
    got = run_screen({"lib/homeSignals.ts": "projectStatus, countByStatus"}, f"((r) => [r.map(projectStatus), countByStatus(r).map((s) => s.count)])({_js(rows)})")
    assert got == [["running", "gate", "stopped", "review", "ok"], [1, 1, 1, 1, 1]]


# ================================================================ AI 실행 읽기
def test_run_time_is_read_from_the_records():
    """단계마다 일한 시간과 검토한 시간을 사건 기록에서 센다. 이미 이어진 길은 두 번 그리지 않는다."""
    at = "2026-12-21T09:{:02d}:{:02d}+09:00".format
    def node(nid, agent, x, y):
        return {"id": nid, "type": "x", "position": {"x": x, "y": y}, "data": {"kind": "agent", "agent_id": agent, "label": agent, "status": "passed", "message": ""}}
    def rec(n, tid, agent, status, minute, second=0):
        return {"id": n, "task_id": tid, "agent_id": agent, "status": status, "message": "", "created_at": at(minute, second)}
    pipe = {"run": {"run_id": "r", "status": "completed", "started_at": at(0, 0), "finished_at": at(10, 0), "playbook_id": "p", "intent": "x"}, "runs": [],
            "nodes": [node("t1", "researcher", 0, 0), node("t2", "planner", 200, 0), node("t3", "hw_eng", 400, 0)],
            "edges": [{"id": "1", "source": "t1", "target": "t2"}, {"id": "2", "source": "t2", "target": "t3"}, {"id": "3", "source": "t1", "target": "t3"}],
            "events": [rec(1, "t1", "researcher", "running", 0), rec(2, "t1", "researcher", "reviewing", 2), rec(3, "t1", "reviewer", "passed", 3), rec(4, "t1", "researcher", "passed", 3),
                       rec(5, "t3", "hw_eng", "running", 4), rec(6, "t3", "hw_eng", "reviewing", 6), rec(7, "t3", "hw_eng", "rejected", 7), rec(8, "t3", "hw_eng", "running", 7), rec(9, "t3", "hw_eng", "passed", 9, 30)]}
    got = run_screen({"lib/runView.ts": "runSteps, runTiming, runLinks, timeTicks, stepNow"},
                     f"((p) => {{ const s = runSteps(p, true), t = runTiming(p, 0); return {{ total: t.total, lanes: [...t.lanes].map(([id, l]) => [id, l.work, l.check, l.marks]),"
                     f"links: runLinks(s).map((l) => l.id), ticks: timeTicks(t.total).map((k) => k.text), now: stepNow(s).id }}; }})({_js(pipe)})")
    assert got["total"] == 600
    assert got["lanes"] == [["t1", 120, 60, []], ["t2", 0, 0, []], ["t3", 270, 60, [{"at": 420, "kind": "fix"}]]]
    assert got["links"] == ["t1->t2", "t2->t3"]
    assert got["ticks"] == ["0", "2분", "4분", "6분", "8분"]
    assert got["now"] == "t3"


# ================================================================ 이름
def test_project_code_appears_only_to_tell_twins_apart():
    names = [{"project_name": "온열 패드", "project_code": "P-1"}, {"project_name": "두피 진단기", "project_code": "P-2"}, {"project_name": "온열 패드", "project_code": "P-3"}, {"project_name": "", "project_code": "P-4"}]
    got = run_screen({"api/client.ts": "pickLabel"}, f"((all) => all.map((p) => pickLabel(p, all)))({_js(names)})")
    assert got == ["온열 패드 (P-1)", "두피 진단기", "온열 패드 (P-3)", "제목 미정 과제"]


# ================================================================ 내 AI 연결
def _connect(online=True, version="0.13.0", job=None, **more) -> dict:
    dev = {"id": "d1", "hostname": "합성 PC", "version": version, "online": online, "logins": {"codex": True, "claude": False, "agy": False},
           "accounts": {"codex": {"logged_in": True, "installed": True, "plan": "plus"}, "claude": {"logged_in": False, "installed": True}}, "job": job, "ax_consent": True, "approval": {"claude": True}}
    last = {"codex": {"logged_in": True, "installed": True, "device": "d1"}, "claude": {"logged_in": False, "installed": True, "device": "d1"}}
    return {"version": "0.13.0", "route": "@auto", "auto_route": True, "devices": [dev], "accounts": last, "checks": {},
            "codex_allowed": True, "claude_allowed": True, "agy_allowed": False, "agy_availability": "ready", **more}


def test_connection_says_only_what_it_knows():
    """PC가 꺼져 있거나 Connect 가 오래되었으면 구독을 「로그인 필요」라고 하지 않는다. 로그인은 그대로이고 답할 PC가 없을 뿐이다."""
    cases = [_connect(), _connect(checks={"codex": {"ok": True, "device": "d1"}}), _connect(online=False), _connect(version="0.12.3"), _connect(devices=[], accounts={})]
    got = run_screen({"lib/connectView.ts": "readPc, readProvider, usableProviders"},
                     f"{_js(cases)}.map((pc) => {{ const r = readPc(pc), all = ['codex', 'claude', 'agy'];"
                     "return [r.word, ...all.map((p) => readProvider(pc, p).word), usableProviders(pc, r.device, all).join()]; })")
    assert got == [["켜짐", "응답 미확인", "로그인 필요", "사용 제한", "codex"],
                   ["켜짐", "연결됨", "로그인 필요", "사용 제한", "codex"],
                   ["꺼짐", "PC 꺼짐", "PC 꺼짐", "사용 제한", ""],
                   ["업데이트 필요", "PC 업데이트 필요", "PC 업데이트 필요", "사용 제한", ""],
                   ["연결 전", "연결 전", "연결 전", "사용 제한", ""]]


def test_a_waiting_request_says_who_has_to_act():
    """PC에서 사람이 눌러야 하는 요청만 「승인 대기」다. 한도로 끝난 요청을 다른 구독이 이어 갔다고 하지 않는다: 이어 갈 구독이 있으면 서버가 바꿔 다시 보낸다."""
    jobs = [{"provider": "codex", "state": "pending", "ax": True}, {"provider": "claude", "state": "pending", "ax": True}, {"provider": "codex", "state": "pending"},
            {"provider": "codex", "state": "pending", "kind": "login"}, {"provider": "agy", "state": "pending", "kind": "install"},
            {"provider": "codex", "state": "quota", "ax": True}, {"provider": "codex", "state": "failed", "failure": "시간이 지났습니다"}]
    got = run_screen({"lib/connectView.ts": "jobName, jobSay"},
                     f"((pc, jobs) => jobs.map((j) => {{ const s = jobSay(pc.devices[0], j); return [jobName(j), s.state, s.word, s.more]; }}))({_js(_connect())}, {_js(jobs)})")
    assert [g[:3] for g in got] == [["GPT 요청", "busy", "PC 확인 대기"], ["Claude 요청", "warn", "PC 승인 대기"], ["GPT 요청", "warn", "PC 승인 대기"],
                                    ["GPT 로그인", "busy", "PC 확인 대기"], ["Gemini 설치", "warn", "PC 승인 대기"],
                                    ["GPT 요청", "warn", "한도 도달"], ["GPT 요청", "fail", "실패"]]
    assert got[5][3] == "이어서 맡을 다른 구독이 없었습니다." and got[6][3] == "시간이 지났습니다."
